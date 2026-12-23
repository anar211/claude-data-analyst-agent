"""The agent loop: Claude plans, calls tools, reads results, and answers.

A manual loop (rather than the SDK tool runner) is used on purpose: it keeps a
step limit, logs every tool call, and makes the flow easy to test offline with
a fake client.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .tools import TOOLS, ToolContext, execute_tool

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior data analyst working with a SQLite database of an online shop.
Answer the user's business question with numbers taken from the database.

How to work:
- Learn the schema with list_tables before writing SQL. Use sample_rows if value formats matter.
- Revenue = quantity * unit_price * (1 - discount) over completed orders, unless told otherwise.
  Gross margin uses unit_cost in the same way.
- Aggregate in SQL; never guess numbers you did not query.
- If a query fails, read the error and fix it.
- Draw a chart with make_chart when a trend or ranking is easier to see than to read.

Final answer format (Markdown):
1. A one-line direct answer.
2. 2-5 bullet points with the key numbers and what they mean for the business.
3. Note any assumption you made (for example the date range or how you defined a metric).
Reply in the language the user wrote in."""

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass
class Step:
    tool: str
    input: dict[str, Any]
    output: str
    is_error: bool


@dataclass
class AgentResult:
    answer: str
    steps: list[Step] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    charts: list[Path] = field(default_factory=list)
    stop_reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class DataAnalystAgent:
    def __init__(self, client: Any | None = None, settings: Settings | None = None,
                 on_step: Callable[[Step], None] | None = None):
        self.settings = settings or Settings()
        if client is None:
            import anthropic  # imported lazily so tests run without credentials

            client = anthropic.Anthropic()
        self.client = client
        self.on_step = on_step

    def _call(self, messages: list[dict[str, Any]]):
        return self.client.beta.messages.create(
            model=self.settings.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            output_config={"effort": self.settings.effort},
            # If the main model declines, the API retries on a suitable fallback model.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )

    def ask(self, question: str) -> AgentResult:
        ctx = ToolContext(db_path=self.settings.db_path, output_dir=self.settings.output_dir,
                          max_rows=self.settings.max_rows,
                          timeout_s=self.settings.query_timeout_s)
        messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
        result = AgentResult(answer="")

        for _ in range(self.settings.max_steps):
            response = self._call(messages)
            usage = getattr(response, "usage", None)
            result.input_tokens += getattr(usage, "input_tokens", 0) or 0
            result.output_tokens += getattr(usage, "output_tokens", 0) or 0
            result.stop_reason = response.stop_reason

            if response.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": response.content})
                continue
            if response.stop_reason != "tool_use":
                result.answer = _text(response.content) or _explain_stop(response)
                break

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                output, is_error = execute_tool(block.name, dict(block.input), ctx)
                step = Step(block.name, dict(block.input), output, is_error)
                result.steps.append(step)
                log.info("tool=%s error=%s", block.name, is_error)
                if self.on_step:
                    self.on_step(step)
                tool_results.append({"type": "tool_result", "tool_use_id": block.id,
                                     "content": output, "is_error": is_error})
            messages.append({"role": "user", "content": tool_results})
        else:
            result.answer = (f"Stopped after {self.settings.max_steps} steps without a final "
                             "answer. Try a narrower question.")

        result.queries, result.charts = ctx.queries, ctx.charts
        return result


def _text(content) -> str:
    return "\n".join(b.text for b in content if getattr(b, "type", "") == "text").strip()


def _explain_stop(response) -> str:
    if response.stop_reason == "refusal":
        return "The model declined this request."
    if response.stop_reason == "max_tokens":
        return "The answer was cut off by the token limit."
    return f"The model stopped early ({response.stop_reason})."

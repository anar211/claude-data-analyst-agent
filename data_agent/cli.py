"""Command line: `data-agent "Which category grew fastest in 2026?"`"""
from __future__ import annotations

import argparse
import sys

from .agent import DataAnalystAgent, Step
from .config import Settings
from .db import ensure_demo_db


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask business questions about the demo shop DB.")
    parser.add_argument("question", nargs="*", help="Question in plain language.")
    parser.add_argument("--quiet", action="store_true", help="Hide tool calls.")
    args = parser.parse_args(argv)

    settings = Settings()
    ensure_demo_db(settings.db_path)

    def show(step: Step) -> None:
        if args.quiet:
            return
        detail = step.input.get("purpose") or step.input.get("title") or step.input.get("table", "")
        mark = "x" if step.is_error else ">"
        print(f"  {mark} {step.tool} {detail}", file=sys.stderr)

    agent = DataAnalystAgent(settings=settings, on_step=show)
    questions = [" ".join(args.question)] if args.question else None
    if questions is None:
        print("Interactive mode. Empty line to exit.")
    while True:
        q = questions.pop() if questions else input("\n? ").strip()
        if not q:
            return 0
        res = agent.ask(q)
        print("\n" + res.answer)
        for chart in res.charts:
            print(f"[chart] {chart}")
        print(f"\n({len(res.steps)} tool calls, {res.input_tokens + res.output_tokens} tokens)",
              file=sys.stderr)
        if args.question:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())

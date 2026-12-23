"""Tool definitions exposed to Claude and their local implementations."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .sql_guard import QueryResult, UnsafeQueryError, get_schema, run_readonly_query

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_tables",
        "description": "List every table in the database with its columns and types. "
                       "Call this first to learn the schema before writing SQL.",
        "input_schema": {"type": "object", "properties": {}, "required": [],
                         "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "sample_rows",
        "description": "Return the first rows of one table to see real values and formats.",
        "input_schema": {
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "Table name from list_tables."},
                "limit": {"type": "integer", "description": "Rows to return, 1-20."},
            },
            "required": ["table", "limit"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "run_sql",
        "description": "Run ONE read-only SQLite query (SELECT or WITH ... SELECT) and get the "
                       "result as a table. Writes, PRAGMAs and multiple statements are rejected. "
                       "Results are capped at 200 rows, so aggregate in SQL.",
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "A single SQLite SELECT query."},
                "purpose": {"type": "string",
                            "description": "One short sentence: what this query checks."},
            },
            "required": ["sql", "purpose"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "make_chart",
        "description": "Draw a chart from a read-only SQL query whose first column is the "
                       "x-axis/label and second column is the numeric value. Saves a PNG.",
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "kind": {"type": "string", "enum": ["line", "bar", "barh"]},
                "title": {"type": "string"},
            },
            "required": ["sql", "kind", "title"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


@dataclass
class ToolContext:
    db_path: Path
    output_dir: Path
    max_rows: int = 200
    timeout_s: float = 5.0
    queries: list[str] = field(default_factory=list)
    charts: list[Path] = field(default_factory=list)


def _query(ctx: ToolContext, sql: str) -> QueryResult:
    result = run_readonly_query(ctx.db_path, sql, max_rows=ctx.max_rows, timeout_s=ctx.timeout_s)
    ctx.queries.append(sql.strip())
    return result


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "chart"


def execute_tool(name: str, args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    """Run a tool and return (text result, is_error)."""
    try:
        if name == "list_tables":
            return json.dumps(get_schema(ctx.db_path), indent=1), False
        if name == "sample_rows":
            table = args["table"]
            if table not in get_schema(ctx.db_path):
                return f"Unknown table '{table}'. Call list_tables.", True
            limit = max(1, min(int(args.get("limit", 5)), 20))
            return _query(ctx, f'SELECT * FROM "{table}" LIMIT {limit}').to_markdown(), False
        if name == "run_sql":
            result = _query(ctx, args["sql"])
            summary = f"{len(result.rows)} rows in {result.elapsed_ms:.0f} ms"
            return f"{summary}\n{result.to_markdown()}", False
        if name == "make_chart":
            return _make_chart(ctx, args["sql"], args["kind"], args["title"]), False
        return f"Unknown tool '{name}'.", True
    except UnsafeQueryError as exc:
        return f"Query rejected: {exc}", True
    except Exception as exc:  # surface SQL errors to the model so it can fix the query
        return f"{type(exc).__name__}: {exc}", True


def _make_chart(ctx: ToolContext, sql: str, kind: str, title: str) -> str:
    result = _query(ctx, sql)
    if len(result.columns) < 2 or not result.rows:
        raise ValueError("Chart query must return at least 2 columns and 1 row.")
    labels = [str(r[0]) for r in result.rows]
    values = [float(r[1] or 0) for r in result.rows]
    fig, ax = plt.subplots(figsize=(9, 4.5), dpi=120)
    if kind == "line":
        ax.plot(labels, values, marker="o", linewidth=2, color="#4C6EF5")
        ax.fill_between(range(len(values)), values, alpha=0.08, color="#4C6EF5")
    elif kind == "barh":
        ax.barh(labels, values, color="#4C6EF5")
        ax.invert_yaxis()
    else:
        ax.bar(labels, values, color="#4C6EF5")
    value_axis = ax.xaxis if kind == "barh" else ax.yaxis
    value_axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title(title, fontsize=13, weight="bold", loc="left")
    ax.set_ylabel(result.columns[1])
    ax.grid(axis="y" if kind != "barh" else "x", alpha=0.25)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if kind != "barh" and len(labels) > 8:
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    fig.tight_layout()
    ctx.output_dir.mkdir(parents=True, exist_ok=True)
    path = ctx.output_dir / f"{len(ctx.charts) + 1:02d}-{_slug(title)}.png"
    fig.savefig(path)
    plt.close(fig)
    ctx.charts.append(path)
    return f"Chart saved to {path} ({len(values)} points)."

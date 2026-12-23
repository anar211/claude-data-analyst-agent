"""Read-only SQL execution with several independent safety layers.

1. Static check: one statement, must start with SELECT or WITH.
2. The database file is opened in SQLite read-only mode (``mode=ro``).
3. An authorizer callback denies every action except reads and functions.
4. A progress handler aborts queries that run longer than the time budget.
5. Results are capped at ``max_rows`` rows.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}
_COMMENTS = re.compile(r"(--[^\n]*)|(/\*.*?\*/)", re.DOTALL)


class UnsafeQueryError(ValueError):
    """Raised when a query is rejected before it runs."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool
    elapsed_ms: float

    def to_markdown(self, limit: int = 30) -> str:
        if not self.columns:
            return "(no columns)"
        head = "| " + " | ".join(self.columns) + " |"
        sep = "| " + " | ".join("---" for _ in self.columns) + " |"
        body = ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in self.rows[:limit]]
        more = len(self.rows) - limit
        tail = [f"... {more} more rows"] if more > 0 else []
        if self.truncated:
            tail.append("(result truncated by row cap)")
        return "\n".join([head, sep, *body, *tail])


def _fmt(value: object) -> str:
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value)


def validate_sql(sql: str) -> str:
    """Return a cleaned single SELECT/WITH statement or raise UnsafeQueryError."""
    cleaned = _COMMENTS.sub(" ", sql).strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeQueryError("Empty query.")
    if ";" in cleaned:
        raise UnsafeQueryError("Only one statement per query is allowed.")
    first = cleaned.split(None, 1)[0].upper()
    if first not in {"SELECT", "WITH"}:
        raise UnsafeQueryError("Only SELECT (or WITH ... SELECT) queries are allowed.")
    return cleaned


def _authorizer(action, *_args):
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def run_readonly_query(db_path: str | Path, sql: str, *, max_rows: int = 200,
                       timeout_s: float = 5.0) -> QueryResult:
    query = validate_sql(sql)
    uri = f"file:{Path(db_path).resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    con.set_authorizer(_authorizer)
    started = time.perf_counter()
    try:
        cur = con.execute(query)
        rows = cur.fetchmany(max_rows + 1)
        columns = [d[0] for d in cur.description or []]
    except sqlite3.DatabaseError as exc:
        if "interrupted" in str(exc):
            raise UnsafeQueryError(f"Query exceeded the {timeout_s:.0f}s time budget.") from exc
        if "not authorized" in str(exc):
            raise UnsafeQueryError("Query tried to do something other than read data.") from exc
        raise
    finally:
        con.close()
    return QueryResult(columns, rows[:max_rows], len(rows) > max_rows,
                       (time.perf_counter() - started) * 1000)


def get_schema(db_path: str | Path) -> dict[str, list[dict]]:
    """Return {table: [{name, type, pk}, ...]} for every user table."""
    con = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name")]
        return {
            t: [{"name": c[1], "type": c[2], "pk": bool(c[5])}
                for c in con.execute(f"PRAGMA table_info('{t}')")]
            for t in tables
        }
    finally:
        con.close()

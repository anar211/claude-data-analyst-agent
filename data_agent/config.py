from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: load .env when python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Settings:
    model: str = field(default_factory=lambda: os.getenv("CLAUDE_MODEL", "claude-opus-5-6"))
    effort: str = field(default_factory=lambda: os.getenv("AGENT_EFFORT", "medium"))
    db_path: Path = field(default_factory=lambda: Path(os.getenv("AGENT_DB_PATH", "data/shop.db")))
    output_dir: Path = field(default_factory=lambda: Path(os.getenv("AGENT_OUTPUT_DIR", "outputs")))
    max_steps: int = field(default_factory=lambda: int(os.getenv("AGENT_MAX_STEPS", "12")))
    max_rows: int = 200
    query_timeout_s: float = 5.0

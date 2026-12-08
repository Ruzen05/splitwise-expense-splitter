"""Runtime configuration for splitwise-expense-splitter."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    db_path: Path
    default_currency: str


def load_settings(db_path: str | Path | None = None) -> Settings:
    """Load settings from `.env` and environment variables."""
    load_dotenv()
    raw_path = db_path or os.getenv("SPLIT_DB_PATH", "data/expenses.db")
    currency = os.getenv("SPLIT_CURRENCY", "USD").upper()
    return Settings(db_path=Path(raw_path), default_currency=currency)

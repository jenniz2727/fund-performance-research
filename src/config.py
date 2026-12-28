"""Load project configuration (config/settings.yaml and config/funds.yaml)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# Project root = the folder that contains src/, config/, data/ ...
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def load_settings() -> dict[str, Any]:
    """Return the parsed settings.yaml as a dictionary."""
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=1)
def load_funds() -> list[dict[str, Any]]:
    """Return the list of fund dictionaries from funds.yaml (order preserved)."""
    with open(ROOT / "config" / "funds.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["funds"]


def fund_tickers() -> list[str]:
    return [f["ticker"] for f in load_funds()]


def fund_by_ticker(ticker: str) -> dict[str, Any]:
    for f in load_funds():
        if f["ticker"] == ticker:
            return f
    raise KeyError(f"{ticker} is not in config/funds.yaml")


def tickers_in_category(*categories: str) -> list[str]:
    return [f["ticker"] for f in load_funds() if f["category"] in categories]


def path(name: str) -> Path:
    """Absolute path for a key in settings['paths'], creating the folder if needed."""
    p = ROOT / load_settings()["paths"][name]
    target_dir = p.parent if p.suffix else p
    target_dir.mkdir(parents=True, exist_ok=True)
    return p

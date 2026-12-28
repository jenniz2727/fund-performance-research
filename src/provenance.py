"""Data provenance manifest.

Every dataset the project downloads or derives is recorded in ``data/raw/manifest.json`` with:
source URL, retrieval timestamp (UTC), observation period, frequency, units, the transformation
applied, and a SHA-256 of the stored file. The manifest also drives cache freshness decisions.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import ROOT, path


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Manifest:
    """Small JSON-backed key -> metadata store."""

    def __init__(self, file: Path | None = None) -> None:
        self.file = file or path("manifest")
        self.entries: dict[str, dict[str, Any]] = {}
        if self.file.exists():
            self.entries = json.loads(self.file.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ queries
    def get(self, key: str) -> dict[str, Any] | None:
        return self.entries.get(key)

    def age_days(self, key: str) -> float | None:
        entry = self.entries.get(key)
        if not entry or "retrieved_at" not in entry:
            return None
        retrieved = datetime.fromisoformat(entry["retrieved_at"])
        return (utc_now() - retrieved).total_seconds() / 86400.0

    def is_fresh(self, key: str, max_age_days: float | None) -> bool:
        """True if the entry exists, its file exists and it is younger than ``max_age_days``.

        ``max_age_days=None`` means the content never expires (e.g. an EDGAR filing).
        """
        entry = self.entries.get(key)
        if not entry:
            return False
        stored = entry.get("local_path")
        if stored and not (ROOT / stored).exists():
            return False
        if max_age_days is None:
            return True
        age = self.age_days(key)
        return age is not None and age <= max_age_days

    # ------------------------------------------------------------------ updates
    def record(self, key: str, **meta: Any) -> None:
        entry = self.entries.get(key, {})
        entry.update({k: v for k, v in meta.items() if v is not None})
        entry.setdefault("retrieved_at", utc_now().isoformat())
        self.entries[key] = entry

    def touch(self, key: str) -> None:
        """Mark an entry as re-validated now (e.g. after an HTTP 304 Not Modified)."""
        if key in self.entries:
            self.entries[key]["retrieved_at"] = utc_now().isoformat()
            self.entries[key]["last_check"] = "not modified"

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(self.entries, indent=2, sort_keys=True), encoding="utf-8")


def relpath(p: Path) -> str:
    """Path relative to the project root, with forward slashes (portable in the manifest)."""
    return Path(p).resolve().relative_to(ROOT).as_posix()

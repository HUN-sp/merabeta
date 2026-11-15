"""Live-call counter with a configurable limit and a warning before the limit.

Every REAL call to Gnani or Groq (never mock mode, never offline mode, never a cache hit) goes through
`CreditGuard.count()` first. The total is kept in a small JSON file so it survives restarts and is shared by
the app, the benchmark tool and the cache pre-warm tool. Raises `LiveCallLimitError` before sending when the
next call would pass the limit.

This counts CALLS, not credits: what one call costs is unverified (see PROGRESS.md, "Needs real testing").
The older character-based `GNANI_CREDIT_LIMIT` for synthesis still exists next to this.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .errors import LiveCallLimitError

log = logging.getLogger("merabeta.credit_guard")

KINDS = ("gnani_stt", "gnani_tts", "gnani_embedding", "groq")


class CreditGuard:
    def __init__(self, path: Path, limit: int | None = None, warn_fraction: float = 0.8):
        self.path = Path(path)
        self.limit = limit
        self.warn_fraction = warn_fraction
        self._warned = False

    # ---- storage (the file is the source of truth, so separate guard objects always agree) ----
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("by_kind"), dict):
                return data
        except (OSError, ValueError):
            pass
        return {"by_kind": {}}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        # OneDrive (and antivirus) can hold the file for a moment: retry briefly instead of failing a live call.
        for attempt in range(20):
            try:
                tmp.replace(self.path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05 * (attempt + 1))

    @property
    def used(self) -> int:
        return sum(int(v) for v in self._load()["by_kind"].values())

    @property
    def warn_at(self) -> int | None:
        if self.limit is None:
            return None
        return max(1, int(self.limit * self.warn_fraction))

    # ---- counting -----------------------------------------------------------------------------
    def count(self, kind: str, n: int = 1) -> None:
        """Register `n` live calls about to be made. Raises before the limit would be passed."""
        data = self._load()
        used = sum(int(v) for v in data["by_kind"].values())
        if self.limit is not None and used + n > self.limit:
            raise LiveCallLimitError(
                f"Live call limit reached ({used}/{self.limit}). Raise LIVE_CALL_LIMIT to continue."
            )
        data["by_kind"][kind] = int(data["by_kind"].get(kind, 0)) + n
        self._save(data)
        used += n
        warn_at = self.warn_at
        if warn_at is not None and used >= warn_at and not self._warned:
            self._warned = True
            log.warning("Live call counter at %d of %d: close to the limit.", used, self.limit)

    def remaining(self) -> int | None:
        return None if self.limit is None else max(0, self.limit - self.used)

    def can_afford(self, n: int) -> bool:
        return self.limit is None or self.used + n <= self.limit

    def reset(self) -> None:
        self._save({"by_kind": {}})
        self._warned = False

    def status(self) -> dict:
        data = self._load()
        used = sum(int(v) for v in data["by_kind"].values())
        warn_at = self.warn_at
        return {
            "used": used,
            "limit": self.limit,
            "remaining": None if self.limit is None else max(0, self.limit - used),
            "warn_at": warn_at,
            "warning": warn_at is not None and used >= warn_at,
            "reached": self.limit is not None and used >= self.limit,
            "by_kind": {k: int(v) for k, v in data["by_kind"].items()},
        }

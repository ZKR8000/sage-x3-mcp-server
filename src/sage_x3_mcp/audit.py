"""Append-only audit trail of every executed write, one JSON object per line."""

from __future__ import annotations

import asyncio
import getpass
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class AuditLog:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = asyncio.Lock()

    async def record(self, event: str, **fields: Any) -> None:
        if self.path is None:
            return
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "event": event,
            "os_user": _os_user(),
            **fields,
        }
        line = json.dumps(entry, ensure_ascii=False, default=str)
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")


def _os_user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # pragma: no cover - depends on the host
        return "unknown"

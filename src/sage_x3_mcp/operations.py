"""Two-step writes: an operation is prepared (validated, previewed) and only executed when
the caller confirms it with the single-use token returned by the preparation.

This keeps a human in the loop for every change to the ERP, whatever the MCP client.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


class OperationError(ValueError):
    """Raised for an unknown, expired or invalid confirmation token."""


@dataclass
class PendingOperation:
    token: str
    kind: str
    payload: dict[str, Any]
    expires_at: float
    result: dict[str, Any] | None = None
    executed_at: float | None = None


class OperationStore:
    """In-memory registry of prepared operations (one per server process)."""

    def __init__(self, ttl_seconds: int = 600, clock=time.time) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._ops: dict[str, PendingOperation] = {}

    def prepare(self, kind: str, payload: dict[str, Any]) -> PendingOperation:
        self._purge()
        op = PendingOperation(
            token=secrets.token_urlsafe(18),
            kind=kind,
            payload=payload,
            expires_at=self._clock() + self._ttl,
        )
        self._ops[op.token] = op
        return op

    def get(self, token: str) -> PendingOperation:
        op = self._ops.get(token)
        if op is None:
            raise OperationError("Unknown confirmation token. Prepare the operation again.")
        if op.result is None and self._clock() > op.expires_at:
            del self._ops[token]
            raise OperationError("Confirmation token expired. Prepare the operation again.")
        return op

    def discard(self, op: PendingOperation) -> None:
        self._ops.pop(op.token, None)

    def mark_executed(self, op: PendingOperation, result: dict[str, Any]) -> None:
        op.result = result
        op.executed_at = self._clock()

    @staticmethod
    def expiry_iso(op: PendingOperation) -> str:
        return datetime.fromtimestamp(op.expires_at, UTC).isoformat(timespec="seconds")

    def _purge(self) -> None:
        now = self._clock()
        # Keep executed operations for one more TTL so that a retried confirmation
        # returns the same result instead of failing.
        stale = [
            t
            for t, o in self._ops.items()
            if (o.result is None and now > o.expires_at)
            or (o.executed_at is not None and now > o.executed_at + self._ttl)
        ]
        for t in stale:
            del self._ops[t]

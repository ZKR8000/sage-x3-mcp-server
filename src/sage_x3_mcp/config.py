"""Configuration read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """Raised when the configuration is incomplete or invalid."""


def _flag(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    backend: str = "demo"
    base_url: str | None = None
    folder: str | None = None
    user: str | None = None
    password: str | None = None
    timeout: float = 20.0
    verify_tls: bool = True
    allow_writes: bool = False
    confirm_ttl: int = 600
    data_dir: Path = Path.home() / ".sage-x3-mcp"
    demo_persist: bool = True

    @property
    def audit_log_path(self) -> Path:
        return self.data_dir / "audit.log.jsonl"

    @property
    def demo_state_path(self) -> Path | None:
        return self.data_dir / "demo_state.json" if self.demo_persist else None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ) if env is None else env
        backend = env.get("SAGEX3_BACKEND", "demo").strip().lower() or "demo"
        if backend not in {"demo", "rest"}:
            raise ConfigError(f"SAGEX3_BACKEND must be 'demo' or 'rest', got {backend!r}")
        try:
            timeout = float(env.get("SAGEX3_TIMEOUT") or 20)
            ttl = int(env.get("SAGEX3_CONFIRM_TTL") or 600)
        except ValueError as exc:
            raise ConfigError(f"Invalid number in configuration: {exc}") from exc
        if not 60 <= ttl <= 3600:
            raise ConfigError("SAGEX3_CONFIRM_TTL must be between 60 and 3600 seconds")
        data_dir = env.get("SAGEX3_DATA_DIR")
        settings = cls(
            backend=backend,
            base_url=(env.get("SAGEX3_BASE_URL") or "").rstrip("/") or None,
            folder=env.get("SAGEX3_FOLDER") or None,
            user=env.get("SAGEX3_USER") or None,
            password=env.get("SAGEX3_PASSWORD") or None,
            timeout=timeout,
            verify_tls=_flag(env.get("SAGEX3_VERIFY_TLS"), True),
            allow_writes=_flag(env.get("SAGEX3_ALLOW_WRITES"), False),
            confirm_ttl=ttl,
            data_dir=Path(data_dir).expanduser() if data_dir else Path.home() / ".sage-x3-mcp",
            demo_persist=_flag(env.get("SAGEX3_DEMO_PERSIST"), True),
        )
        if backend == "rest":
            missing = [
                name
                for name, value in (
                    ("SAGEX3_BASE_URL", settings.base_url),
                    ("SAGEX3_FOLDER", settings.folder),
                    ("SAGEX3_USER", settings.user),
                    ("SAGEX3_PASSWORD", settings.password),
                )
                if not value
            ]
            if missing:
                raise ConfigError("Missing settings for the rest backend: " + ", ".join(missing))
        return settings

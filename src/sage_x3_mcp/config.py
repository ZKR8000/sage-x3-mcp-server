"""Configuration read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(ValueError):
    """Raised when the configuration is incomplete or invalid."""


@dataclass(frozen=True)
class Settings:
    backend: str = "demo"
    base_url: str | None = None
    folder: str | None = None
    user: str | None = None
    password: str | None = None
    timeout: float = 20.0
    verify_tls: bool = True

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ) if env is None else env
        backend = env.get("SAGEX3_BACKEND", "demo").strip().lower()
        if backend not in {"demo", "rest"}:
            raise ConfigError(f"SAGEX3_BACKEND must be 'demo' or 'rest', got {backend!r}")
        settings = cls(
            backend=backend,
            base_url=(env.get("SAGEX3_BASE_URL") or "").rstrip("/") or None,
            folder=env.get("SAGEX3_FOLDER") or None,
            user=env.get("SAGEX3_USER") or None,
            password=env.get("SAGEX3_PASSWORD") or None,
            timeout=float(env.get("SAGEX3_TIMEOUT", "20")),
            verify_tls=env.get("SAGEX3_VERIFY_TLS", "true").strip().lower() != "false",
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

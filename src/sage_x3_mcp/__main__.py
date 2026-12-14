"""Entry point: `sage-x3-mcp` or `python -m sage_x3_mcp`.

Runs over stdio by default (Claude Desktop, MCP Inspector). Pass `--http` to serve the
Streamable HTTP transport instead.
"""

from __future__ import annotations

import argparse
import sys

from .audit import AuditLog
from .backends import create_backend
from .config import ConfigError, Settings
from .operations import OperationStore
from .server import create_server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sage-x3-mcp", description=__doc__)
    parser.add_argument("--http", action="store_true", help="serve Streamable HTTP")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind address")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port")
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    server = create_server(
        create_backend(settings),
        settings.backend,
        allow_writes=settings.allow_writes,
        store=OperationStore(ttl_seconds=settings.confirm_ttl),
        audit=AuditLog(settings.audit_log_path if settings.allow_writes else None),
    )
    if args.http:
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()

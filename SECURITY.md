# Security

## Design principles

- **Read-only unless enabled.** Write tools are not registered unless
  `SAGEX3_ALLOW_WRITES=true`. An assistant cannot call a tool that does not exist.
- **Human approval for every change.** Writes need a `prepare_*` call, then
  `confirm_operation` with a single-use, expiring token. The server instructions tell the
  assistant to confirm only after the user approves, and `confirm_operation` is annotated
  `destructiveHint` so that MCP clients can ask for permission before running it.
- **Checks on the server, not in the prompt.** Business rules run in code at preparation
  and again at confirmation. A prompt cannot bypass them.
- **Least privilege in Sage X3.** Use a dedicated X3 user whose rights match what you want
  the assistant to do. The server cannot do more than that user.
- **Traceability.** Every executed, failed or uncertain write is appended to
  `audit.log.jsonl` with the operation, payload, result and OS user. Passwords are never
  logged.
- **Secrets.** Credentials come from environment variables or the Claude Desktop settings
  screen (stored in the system keychain). `.env` is git-ignored.

## Known limits

- The HTTP transport (`--http`) has no authentication. Use it locally or behind an
  authenticating reverse proxy.
- Tokens live in memory: restarting the server invalidates pending preparations, which is
  the safe outcome.
- On a timeout during a write, the result is reported as uncertain and the token is
  discarded: check Sage X3 before preparing the operation again.

## Reporting a vulnerability

Please open a private security advisory on GitHub rather than a public issue.

# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-14

### Added
- Optional write mode (`SAGEX3_ALLOW_WRITES`, off by default): create a sales order,
  cancel an open sales order, create a customer.
- Two-step writes: `prepare_*` tools validate and preview, `confirm_operation` executes
  with a single-use token that expires (10 minutes by default). Repeating a token returns
  the first result instead of creating a duplicate.
- Business rules: unknown or blocked customer, credit limit, duplicate lines, product
  without price (blocking); stock shortage, price far below base price, possible duplicate
  customer (warnings). Blocking rules are checked again at confirmation.
- Audit log (`audit.log.jsonl`): one JSON line per executed, failed or uncertain write.
- Demo backend: stock allocation on order creation and release on cancellation, atomic
  persistence between sessions.
- REST backend: creation through the `$edit` facet, Sage X3 `$diagnoses` surfaced as
  readable errors (experimental).
- Claude Desktop extension (`manifest.json`, `.mcpb`) with a settings screen, built and
  attached to GitHub releases by CI.

### Changed
- Server title is now "Sage X3 ERP"; instructions describe the write protocol when enabled.

## [0.1.0] - 2026-12-14

### Added
- Read-only MCP server with 9 tools, demo and REST backends, tests and CI.

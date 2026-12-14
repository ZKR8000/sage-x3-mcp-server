# Architecture

## Components

```
src/sage_x3_mcp/
├── __main__.py        Entry point: reads the settings, builds the backend, runs stdio or HTTP
├── config.py          Settings from environment variables, with validation
├── server.py          MCP server: 9 read tools, 4 write tools (opt-in), errors, resource
├── models.py          Pydantic models: records, drafts, prepared operations, results
├── rules.py           Business rules run before and at confirmation of every write
├── operations.py      Single-use, expiring confirmation tokens (two-step writes)
├── audit.py           Append-only JSON Lines audit log
├── backends/
│   ├── __init__.py    X3Backend interface, NotFoundError, backend factory
│   ├── demo.py        Fictitious data, stock allocation, atomic persistence
│   └── rest.py        Sage X3 web API client (Syracuse api1) with a configurable mapping
└── data/demo_data.json
server/main.py         Entry point of the Claude Desktop extension (uv runtime)
manifest.json          Claude Desktop extension manifest (MCPB 0.4) with settings screen
```

## Request flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as AI assistant
    participant S as MCP server
    participant X as Sage X3 web API
    U->>A: "Can we ship 30 scanners?"
    A->>S: tools/call check_availability(PRD-2001, 30)
    S->>X: GET /api1/x3/erp/SEED/STOCK?representation=STOCK.$query&where=(ITMREF eq 'PRD-2001')
    X-->>S: $resources (one row per lot / location)
    S-->>A: Availability (aggregated per site, shortfall)
    A-->>U: "Yes, from FR011 (75 available)"
```

## Design decisions

**Writes are opt-in and two-step.** Changes in an ERP have accounting and stock consequences. Write tools exist only when `SAGEX3_ALLOW_WRITES=true`. Each change is first prepared (validated, previewed, nothing written) and then executed with a single-use token, which keeps a human approval in the loop with any MCP client, including those that do not support elicitation.

**Rules in code, checked twice.** Business rules live in `rules.py`, outside the backends, so they apply identically to demo and REST data. Blocking rules run again at confirmation because stock, credit or the customer status can change between preview and approval.

**Idempotent confirmation.** A confirmed token keeps its result for one more TTL. A client that retries after a lost response gets the same order back instead of a duplicate.

**Uncertain outcomes are stated.** If Sage X3 times out during a write, the server cannot know whether the record was created. It says so, discards the token and logs the event as `uncertain`, rather than letting a retry create a second order.

**Business vocabulary, not X3 columns.** Tools return `customer_code`, `available` or `total_excl_tax` rather than `BPCORD`, `CUMALLQTY` or `ORDNOT`. The assistant does not need to know the X3 data dictionary, and the same tools work with any backend.

**Pluggable backends.** `X3Backend` is a small async interface. The demo backend makes the project usable without a licence and gives the tests deterministic data. The REST backend isolates everything specific to Sage X3.

**Configurable mapping.** X3 classes, representations and columns vary between versions, folders and customisations. They are declared in `DEFAULT_MAPPING` and can be overridden with a JSON file, without changing code.

**Aggregation on the server side.** X3 returns stock per lot and location. The server sums it per site so that the assistant receives one clear figure per site.

**Readable errors.** Expected failures (unknown code, refused rights, timeout) are turned into MCP tool errors with a plain message, so the assistant can explain the problem or retry differently. Unexpected exceptions stay in the server logs.

## Testing strategy

| Level | File | What it checks |
|---|---|---|
| Backend logic | `tests/test_demo_backend.py` | Search, filters, sorting, stock arithmetic, totals |
| REST client | `tests/test_rest_backend.py` | URLs, query parameters, quote escaping, 401/404, `$edit` creation, `$diagnoses`, stock aggregation (mocked HTTP) |
| MCP contract | `tests/test_server.py` | Tool list and annotations, structured output, error results, resource (in-process client) |
| Writes | `tests/test_writes.py` | Tools hidden by default, preview without side effects, confirmation, idempotency, expiry, every business rule, re-check at confirmation, audit, persistence |
| Entry point | `tests/test_stdio.py` | The real command started over stdio, as an MCP client launches it |

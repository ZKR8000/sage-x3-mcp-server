# Architecture

## Components

```
src/sage_x3_mcp/
├── __main__.py        Entry point: reads the settings, builds the backend, runs stdio or HTTP
├── config.py          Settings from environment variables, with validation
├── server.py          MCP server: the 9 tools, error handling, the sagex3://about resource
├── models.py          Pydantic models returned by the tools (business field names)
├── backends/
│   ├── __init__.py    X3Backend interface, NotFoundError, backend factory
│   ├── demo.py        In-memory backend over fictitious JSON data
│   └── rest.py        Sage X3 web API client (Syracuse api1) with a configurable mapping
└── data/demo_data.json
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

**Read-only.** The first goal is to answer questions safely. Write operations in an ERP have accounting and stock consequences, so they are left out of this version and planned behind an explicit opt-in.

**Business vocabulary, not X3 columns.** Tools return `customer_code`, `available` or `total_excl_tax` rather than `BPCORD`, `CUMALLQTY` or `ORDNOT`. The assistant does not need to know the X3 data dictionary, and the same tools work with any backend.

**Pluggable backends.** `X3Backend` is a small async interface. The demo backend makes the project usable without a licence and gives the tests deterministic data. The REST backend isolates everything specific to Sage X3.

**Configurable mapping.** X3 classes, representations and columns vary between versions, folders and customisations. They are declared in `DEFAULT_MAPPING` and can be overridden with a JSON file, without changing code.

**Aggregation on the server side.** X3 returns stock per lot and location. The server sums it per site so that the assistant receives one clear figure per site.

**Readable errors.** Expected failures (unknown code, refused rights, timeout) are turned into MCP tool errors with a plain message, so the assistant can explain the problem or retry differently. Unexpected exceptions stay in the server logs.

## Testing strategy

| Level | File | What it checks |
|---|---|---|
| Backend logic | `tests/test_demo_backend.py` | Search, filters, sorting, stock arithmetic, totals |
| REST client | `tests/test_rest_backend.py` | URLs, query parameters, quote escaping, 401/404 handling, stock aggregation (mocked HTTP) |
| MCP contract | `tests/test_server.py` | Tool list and annotations, structured output, error results, resource (in-process client) |
| Entry point | `tests/test_stdio.py` | The real command started over stdio, as an MCP client launches it |

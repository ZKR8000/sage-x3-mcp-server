# Sage X3 MCP Server

[![CI](https://github.com/ZKR8000/sage-x3-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/ZKR8000/sage-x3-mcp-server/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ZKR8000/sage-x3-mcp-server)](https://github.com/ZKR8000/sage-x3-mcp-server/releases)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that connects AI assistants such as Claude to a **Sage X3 ERP** folder. Ask about customers, products, stock, sales and purchase orders in plain language, and, if you enable it, let the assistant **prepare changes that you confirm one by one**, with business checks and an audit trail.

> **FR.** Serveur MCP qui connecte Claude à un dossier Sage X3 : consultation des clients, articles, stock, commandes de vente et d'achat, et, si vous l'activez, création de commandes et de clients en deux temps (aperçu contrôlé, puis confirmation explicite), avec journal d'audit. S'installe en un double-clic dans Claude Desktop. Un mode démo fonctionne sans licence Sage X3.

```
You:     Order 20 wireless barcode scanners for Garage du Centre, shipped from FR011.
Claude:  → prepare_sales_order(customer_code="C0002", lines=[PRD-2001 × 20], site="FR011")
         Preview: 20 × 189.00 = 3,780.00 EUR excl. tax. Credit after this order: 3,780 / 20,000.
         No stock issue on FR011. Shall I create it?
You:     Yes.
Claude:  → confirm_operation(token)
         Created sales order SOH-260019 (open). 20 units reserved on FR011.
```
[![M8ven Score](https://m8ven.ai/badge/mcp/zkr8000-sage-x3-mcp-server-c7d422?v=a6460966ce3bcd5c27322d71d7c6f38c)](https://m8ven.ai/mcp/zkr8000-sage-x3-mcp-server-c7d422?s=readme)

## Install in Claude Desktop (one click)

1. Download `sage-x3-mcp-server-vX.Y.Z.mcpb` from the [latest release](https://github.com/ZKR8000/sage-x3-mcp-server/releases/latest).
2. Double-click it (or open it from the extensions section of Claude Desktop's settings), then click **Install**.
3. In the extension settings, keep **Data source = demo** to try it, and switch **Allow changes** on if you want the write tools.

The extension uses the uv runtime: Claude Desktop installs Python and the dependencies itself. You do not need to install anything else.

## Tools

**Read (always available)**

| Tool | What it answers |
|---|---|
| `search_customers` / `get_customer` | Find a customer; credit limit, currency, blocked status |
| `search_products` | Find products by reference, description or category |
| `get_stock` | Stock per site: on hand, allocated to open orders, available |
| `check_availability` | Can a quantity be served, from one site or overall, and the shortfall per site |
| `list_sales_orders` / `get_sales_order` | Sales orders by customer, status and period, with lines |
| `list_purchase_orders` | Purchase orders by supplier and status |
| `sales_summary` | Revenue KPIs for a period and top customers |

**Write (only when `SAGEX3_ALLOW_WRITES=true`)**

| Tool | What it does |
|---|---|
| `prepare_sales_order` | Validates a new order and returns a preview, warnings and a confirmation token |
| `prepare_order_cancellation` | Validates the cancellation of an **open** order (reason required) |
| `prepare_customer_creation` | Validates a new customer and flags possible duplicates |
| `confirm_operation` | Executes a prepared operation after the user approved it |

## How writes are kept safe

```mermaid
sequenceDiagram
    participant U as User
    participant A as Assistant
    participant S as MCP server
    participant X as Sage X3
    U->>A: "Create an order for..."
    A->>S: prepare_sales_order(...)
    S->>X: read customer, products, stock, open orders
    S-->>A: preview + warnings + token (nothing written)
    A-->>U: shows the preview, asks for approval
    U->>A: "Yes"
    A->>S: confirm_operation(token)
    S->>X: checks again, then creates the order
    S-->>A: SOH-260019 created
    Note over S: audit.log.jsonl records the change
```

- **Off by default.** In read-only mode the write tools are not even listed.
- **Two steps.** `prepare_*` never writes. `confirm_operation` needs a single-use token that expires (10 minutes by default). Repeating a token returns the first result, so a retry never creates a duplicate.
- **Business rules in code, not in the prompt.** Blocking: unknown or blocked customer, credit limit exceeded (open orders + this order), duplicate lines, product without price, cancelling an order that is not open. Warnings shown to the user: stock shortage, price more than 30 % below the base price, possible duplicate customer. Blocking rules run again at confirmation, in case data changed in between.
- **Audit trail.** Each executed, failed or uncertain write is appended to `audit.log.jsonl` (operation, payload, result, OS user).
- **Explicit annotations.** `confirm_operation` is marked `destructiveHint`, the other tools `readOnlyHint`, so that MCP clients can ask before running a change.

See [SECURITY.md](SECURITY.md) for the full model and its limits.

## Use from the command line or another MCP client

```bash
git clone https://github.com/ZKR8000/sage-x3-mcp-server.git
cd sage-x3-mcp-server
uv run sage-x3-mcp                          # stdio, demo data, read-only
SAGEX3_ALLOW_WRITES=true uv run sage-x3-mcp # with write tools
npx @modelcontextprotocol/inspector uv run sage-x3-mcp   # explore the tools
```

Without uv: `pip install -e ".[dev]"` then `sage-x3-mcp`. Manual Claude Desktop configuration:

```json
{
  "mcpServers": {
    "sage-x3": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/sage-x3-mcp-server", "sage-x3-mcp"],
      "env": { "SAGEX3_BACKEND": "demo", "SAGEX3_ALLOW_WRITES": "true" }
    }
  }
}
```

## Configuration

| Variable | Default | Description |
|---|---|---|
| `SAGEX3_BACKEND` | `demo` | `demo` (fictitious data) or `rest` (live Sage X3) |
| `SAGEX3_ALLOW_WRITES` | `false` | Registers the write tools |
| `SAGEX3_CONFIRM_TTL` | `600` | Token lifetime in seconds (60 to 3600) |
| `SAGEX3_DATA_DIR` | `~/.sage-x3-mcp` | Audit log and demo data |
| `SAGEX3_DEMO_PERSIST` | `true` | Keep demo changes between sessions |
| `SAGEX3_BASE_URL` | | Syracuse server, e.g. `https://x3.example.com:8124` |
| `SAGEX3_FOLDER` | | X3 endpoint (folder), e.g. `SEED` |
| `SAGEX3_USER` / `SAGEX3_PASSWORD` | | A **dedicated** X3 user with only the rights you want to grant |
| `SAGEX3_TIMEOUT` | `20` | Request timeout in seconds |
| `SAGEX3_VERIFY_TLS` | `true` | `false` only for a test server with a self-signed certificate |
| `SAGEX3_MAPPING_FILE` | | JSON file overriding classes, representations and columns |

## Connecting a real Sage X3 folder

The `rest` backend calls the Sage X3 web API (Syracuse, `api1`):

```
GET  {base}/api1/x3/erp/{ENDPOINT}/{CLASS}?representation={REPR}.$query&count=20
GET  {base}/api1/x3/erp/{ENDPOINT}/{CLASS}('{KEY}')?representation={REPR}.$details
POST {base}/api1/x3/erp/{ENDPOINT}/{CLASS}?representation={REPR}.$edit
```

Classes, representations and columns vary between X3 versions, folders and customisations, and each facet (`$query`, `$details`, `$edit`) must be enabled on the representation. The defaults (`BPCUSTOMER`, `ITMMASTER`, `SORDER`/`SOH`, `PORDER`/`POH`, `STOCK`) are a starting point; override what differs with a mapping file ([example](docs/mapping.example.json)). Cancelling an order is not available over REST `api1` and returns a clear error.

> **Status.** The REST backend is covered by tests against a mocked Sage X3 API (URLs, quoting, `$diagnoses`, error codes, aggregation). It has **not yet been validated against a live X3 instance**: test it on a non-production folder first. Feedback from X3 users is welcome.

## Architecture

```mermaid
flowchart LR
    A[AI assistant] -- MCP stdio / HTTP --> S[MCP server]
    S --> R[Business rules]
    S --> T[Operation store<br/>single-use tokens]
    S --> L[(Audit log)]
    S --> B{Backend}
    B -- demo --> D[(Fictitious data, persisted)]
    B -- rest --> X[Sage X3 web API]
```

Details and design decisions: [docs/architecture.md](docs/architecture.md).

## Development

```bash
uv sync --extra dev
uv run ruff check . && uv run ruff format --check .
uv run pytest -q                       # 40 tests
npx @anthropic-ai/mcpb validate manifest.json
npx @anthropic-ai/mcpb pack . dist/sage-x3-mcp-server.mcpb
```

CI runs lint and tests on Python 3.11 to 3.13 and validates the extension manifest. Pushing a tag `vX.Y.Z` builds the `.mcpb` and attaches it to a GitHub release.

## Roadmap

- Validate the default mapping on a live Sage X3 V12 folder
- Invoices and customer outstanding balance
- Purchase order creation
- OAuth2 authentication for Sage X3 cloud deployments

## License

MIT. See [LICENSE](LICENSE). Sage X3 is a trademark of The Sage Group plc. This project is independent and is not affiliated with or endorsed by Sage.

## Author

**Zakaria Guendouz**, ERP consultant (Sage X3) and full-stack developer.
[LinkedIn](https://www.linkedin.com/in/zakaria-guendouz)

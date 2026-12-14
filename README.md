# Sage X3 MCP Server

[![CI](https://github.com/ZKR8000/sage-x3-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/ZKR8000/sage-x3-mcp-server/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that lets AI assistants such as Claude query a **Sage X3 ERP** folder in plain language: customers, products, stock per site, sales orders and purchase orders. All tools are **read-only**.

> **FR.** Serveur MCP qui permet à un assistant IA (Claude, etc.) d'interroger un dossier Sage X3 en langage naturel : clients, articles, stock par site, commandes de vente et d'achat. Lecture seule. Un mode démo avec des données fictives permet de l'essayer sans licence Sage X3.

```
You:     Can we ship 30 wireless barcode scanners this week, and from which site?
Claude:  → check_availability(reference="PRD-2001", quantity=30)
         Yes. Site FR011 has 75 available. Site FR012 has none (shortfall of 30).
```

## Why

Business users ask the same questions every day ("what is in stock?", "what did this customer order last month?", "who are our top customers this quarter?"), and answering them means opening several Sage X3 screens or waiting for a report. This server exposes those answers as MCP tools, so an AI assistant can fetch the data itself and reply in one sentence, while staying inside the permissions of a dedicated read-only X3 user.

## Tools

| Tool | What it answers |
|---|---|
| `search_customers` | Find customers by code, name or city (accents ignored) |
| `get_customer` | One customer: city, country, currency, credit limit, blocked status |
| `search_products` | Find products by reference, description or category |
| `get_stock` | Stock per site: on hand, allocated to open orders, available |
| `check_availability` | Can a quantity be served, from one site or overall, and the shortfall per site |
| `list_sales_orders` | Recent sales orders by customer, status and date range |
| `get_sales_order` | One sales order with its lines |
| `list_purchase_orders` | Recent purchase orders by supplier and status |
| `sales_summary` | Revenue KPIs for a period: order count, total, average order value, top customers |

Every tool returns typed, structured output (Pydantic models) and is annotated `readOnlyHint`. A resource, `sagex3://about`, tells the assistant which backend is active.

## Quick start (demo data, no Sage X3 needed)

```bash
git clone https://github.com/ZKR8000/sage-x3-mcp-server.git
cd sage-x3-mcp-server
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

pytest -q                     # 20 tests
sage-x3-mcp                   # starts the server over stdio
```

Explore the tools with the official MCP Inspector:

```bash
npx @modelcontextprotocol/inspector sage-x3-mcp
```

### Use it in Claude Desktop

Add this to `claude_desktop_config.json`, with the full path to the `sage-x3-mcp` executable of your virtual environment:

```json
{
  "mcpServers": {
    "sage-x3": {
      "command": "/path/to/sage-x3-mcp-server/.venv/bin/sage-x3-mcp",
      "env": { "SAGEX3_BACKEND": "demo" }
    }
  }
}
```

Restart Claude Desktop, then try:

- *"Who are our 3 best customers since September, and how much did each one order?"*
- *"List the latest orders of Cafés Rivoli with their status."*
- *"Do we have enough safety shoes in size 42 on site FR012?"*

## Connect a real Sage X3 folder

The `rest` backend calls the Sage X3 web API (Syracuse, `api1`):

```
GET {base}/api1/x3/erp/{ENDPOINT}/{CLASS}?representation={REPR}.$query&count=20
GET {base}/api1/x3/erp/{ENDPOINT}/{CLASS}('{KEY}')?representation={REPR}.$details
```

Copy `.env.example` to `.env`, or set the variables in your MCP client configuration:

| Variable | Description |
|---|---|
| `SAGEX3_BACKEND` | `demo` (default) or `rest` |
| `SAGEX3_BASE_URL` | Syracuse server, e.g. `https://x3.example.com:8124` |
| `SAGEX3_FOLDER` | X3 endpoint (folder), e.g. `SEED` |
| `SAGEX3_USER` / `SAGEX3_PASSWORD` | A **dedicated read-only** X3 user |
| `SAGEX3_TIMEOUT` | Request timeout in seconds (default 20) |
| `SAGEX3_VERIFY_TLS` | `false` only for a test server with a self-signed certificate |
| `SAGEX3_MAPPING_FILE` | Optional JSON file that overrides classes, representations and columns |

Classes, representations and column names vary between X3 versions and folders, and the `$query` / `$details` facets of a representation must be enabled. The defaults (`BPCUSTOMER`, `ITMMASTER`, `SORDER`/`SOH`, `PORDER`/`POH`, `STOCK`) are a starting point: check them against your folder and override what differs with a mapping file (see [`docs/mapping.example.json`](docs/mapping.example.json)).

> **Status.** The REST backend is covered by tests against a mocked Sage X3 API (URL building, quoting, error codes, aggregation). It has not yet been validated against a live X3 instance. Feedback from X3 users is welcome.

## Architecture

```mermaid
flowchart LR
    A[AI assistant<br/>Claude, IDE, agent] -- MCP stdio / HTTP --> S[MCP server<br/>9 read-only tools]
    S --> B{Backend}
    B -- demo --> D[(Fictitious JSON data)]
    B -- rest --> X[Sage X3 web API<br/>Syracuse api1]
```

Tools speak business vocabulary (`customer_code`, `available`, `total_excl_tax`); each backend maps it to its own source. Details in [`docs/architecture.md`](docs/architecture.md).

## Security

- **Read-only by design.** No tool creates, modifies or deletes data, and each one is annotated as read-only for MCP clients.
- **Least privilege.** Use an X3 user that can only read the representations listed above.
- **Secrets stay out of the code.** Credentials come from environment variables; `.env` is git-ignored.
- **HTTP mode has no authentication.** `--http` is meant for local use or behind an authenticating reverse proxy. Do not expose it to the internet as is.

## Development

```bash
ruff check . && ruff format --check .
pytest -q
docker build -t sage-x3-mcp . && docker run -p 8000:8000 sage-x3-mcp   # demo over HTTP
```

CI runs lint and tests on Python 3.11, 3.12 and 3.13 for every push and pull request.

## Roadmap

- Validate and document the default mapping on a live Sage X3 V12 folder
- Invoices and customer outstanding balance
- Optional write tools (e.g. draft sales order) behind an explicit opt-in flag and user confirmation
- OAuth2 authentication for Sage X3 cloud deployments

## License

MIT. See [LICENSE](LICENSE). Sage X3 is a trademark of The Sage Group plc. This project is independent and is not affiliated with or endorsed by Sage.

## Author

**Zakaria Guendouz**, ERP consultant (Sage X3) and full-stack developer.
[LinkedIn](https://www.linkedin.com/in/zakaria-guendouz)

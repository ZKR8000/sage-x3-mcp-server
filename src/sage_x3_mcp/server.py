"""MCP server exposing read-only Sage X3 tools."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable
from datetime import date
from typing import TypeVar

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__
from .backends import NotFoundError, X3Backend
from .models import (
    Availability,
    Customer,
    Product,
    PurchaseOrder,
    SalesOrder,
    SalesSummary,
    StockLevel,
)

INSTRUCTIONS = """\
Read-only access to a Sage X3 ERP folder: customers, products, stock per site, sales orders
and purchase orders. Amounts are excluding tax. Nothing can be created, modified or deleted.
Use search tools first when you only know a name, then the get_* tools with the exact code.
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)
MAX_LIMIT = 100
T = TypeVar("T")


def _limit(value: int) -> int:
    return max(1, min(int(value), MAX_LIMIT))


async def _safe(call: Awaitable[T]) -> T:
    """Turn expected failures into readable tool errors for the AI assistant."""
    try:
        return await call
    except (NotFoundError, PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from exc
    except httpx.TimeoutException as exc:
        raise ToolError("Sage X3 did not answer in time. Try again or narrow the query.") from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"Sage X3 request failed: {exc}") from exc


def create_server(backend: X3Backend, backend_name: str = "demo") -> MCPServer:
    mcp = MCPServer(
        name="sage-x3",
        title="Sage X3 ERP (read-only)",
        version=__version__,
        instructions=INSTRUCTIONS,
    )

    @mcp.tool(annotations=READ_ONLY)
    async def search_customers(query: str, limit: int = 10) -> list[Customer]:
        """Find customers whose code, name or city contains the text (accents ignored)."""
        return await _safe(backend.search_customers(query, _limit(limit)))

    @mcp.tool(annotations=READ_ONLY)
    async def get_customer(code: str) -> Customer:
        """Return one customer by its exact code, e.g. C0001."""
        return await _safe(backend.get_customer(code))

    @mcp.tool(annotations=READ_ONLY)
    async def search_products(query: str, limit: int = 10) -> list[Product]:
        """Find products whose reference, description or category contains the text."""
        return await _safe(backend.search_products(query, _limit(limit)))

    @mcp.tool(annotations=READ_ONLY)
    async def get_stock(reference: str, site: str | None = None) -> list[StockLevel]:
        """Stock of a product per site: on hand, allocated to open orders, and available."""
        return await _safe(backend.get_stock(reference, site))

    @mcp.tool(annotations=READ_ONLY)
    async def check_availability(
        reference: str, quantity: float, site: str | None = None
    ) -> Availability:
        """Tell whether a quantity can be served from available stock, site by site."""
        if quantity <= 0:
            raise ToolError("quantity must be greater than 0")
        levels = await _safe(backend.get_stock(reference, site))
        by_site = [
            {
                "site": s.site,
                "available": s.available,
                "can_serve": s.available >= quantity,
                "shortfall": max(0.0, quantity - s.available),
            }
            for s in levels
        ]
        total = sum(s.available for s in levels)
        return Availability(
            reference=reference,
            requested=quantity,
            unit=levels[0].unit if levels else None,
            total_available=total,
            can_serve_from_one_site=any(s["can_serve"] for s in by_site),
            can_serve_overall=total >= quantity,
            sites=by_site,
        )

    @mcp.tool(annotations=READ_ONLY)
    async def list_sales_orders(
        customer_code: str | None = None,
        status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 20,
    ) -> list[SalesOrder]:
        """Most recent sales orders, optionally filtered by customer, status
        (open, delivered, invoiced) and order date range (YYYY-MM-DD)."""
        return await _safe(
            backend.list_sales_orders(customer_code, status, date_from, date_to, _limit(limit))
        )

    @mcp.tool(annotations=READ_ONLY)
    async def get_sales_order(number: str) -> SalesOrder:
        """Return one sales order with its lines, by its exact number."""
        return await _safe(backend.get_sales_order(number))

    @mcp.tool(annotations=READ_ONLY)
    async def list_purchase_orders(
        supplier_code: str | None = None, status: str | None = None, limit: int = 20
    ) -> list[PurchaseOrder]:
        """Most recent purchase orders, optionally filtered by supplier and status
        (open, received, invoiced)."""
        return await _safe(backend.list_purchase_orders(supplier_code, status, _limit(limit)))

    @mcp.tool(annotations=READ_ONLY)
    async def sales_summary(date_from: date, date_to: date, top: int = 5) -> SalesSummary:
        """Revenue KPIs for a period: order count, total excluding tax, average order value
        and best customers."""
        if date_from > date_to:
            raise ToolError("date_from must be on or before date_to")
        orders = await _safe(backend.list_sales_orders(None, None, date_from, date_to, 1000))
        per_customer: dict[str, float] = defaultdict(float)
        for o in orders:
            per_customer[o.customer_code] += o.total_excl_tax
        ranking = sorted(per_customer.items(), key=lambda kv: kv[1], reverse=True)[
            : max(1, min(top, 20))
        ]
        top_customers = []
        for code, total in ranking:
            try:
                name = (await backend.get_customer(code)).name
            except NotFoundError:
                name = None
            top_customers.append({"code": code, "name": name, "total": round(total, 2)})
        total = round(sum(o.total_excl_tax for o in orders), 2)
        return SalesSummary(
            date_from=date_from,
            date_to=date_to,
            currency=orders[0].currency if orders else "EUR",
            order_count=len(orders),
            total_excl_tax=total,
            average_order_value=round(total / len(orders), 2) if orders else 0.0,
            top_customers=top_customers,
        )

    @mcp.resource(
        "sagex3://about",
        name="about",
        description="What this server exposes and which backend is active",
        mime_type="text/markdown",
    )
    def about() -> str:
        source = (
            "fictitious demo data" if backend_name == "demo" else "a live Sage X3 folder (REST)"
        )
        return (
            f"# Sage X3 MCP server {__version__}\n\n"
            f"Backend: **{backend_name}** ({source}).\n\n"
            "All tools are read-only. Amounts are excluding tax.\n"
        )

    return mcp

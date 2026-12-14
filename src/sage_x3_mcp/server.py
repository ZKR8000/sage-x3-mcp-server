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
from .audit import AuditLog
from .backends import NotFoundError, NotSupportedError, X3Backend
from .models import (
    Availability,
    Customer,
    CustomerDraft,
    OperationResult,
    OrderLineInput,
    PreparedOperation,
    Product,
    PurchaseOrder,
    SalesOrder,
    SalesOrderDraft,
    SalesSummary,
    StockLevel,
)
from .operations import OperationError, OperationStore
from .rules import check_cancellation, check_customer, check_sales_order

INSTRUCTIONS_READ = """\
Access to a Sage X3 ERP folder: customers, products, stock per site, sales orders and
purchase orders. Amounts are excluding tax. Use search tools first when you only know a
name, then the get_* tools with the exact code.
"""

INSTRUCTIONS_WRITE = """\
Changes are made in two steps. A prepare_* tool validates the request and returns a
preview, warnings and a confirmation_token; nothing is written yet. Show the preview and
every warning to the user, and call confirm_operation only after the user has explicitly
approved this exact operation. Never confirm on your own initiative. Tokens are single use
and expire after a few minutes.
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)
PREPARE = ToolAnnotations(readOnlyHint=True, idempotentHint=False, openWorldHint=True)
COMMIT = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
)
MAX_LIMIT = 100
T = TypeVar("T")


def _limit(value: int) -> int:
    return max(1, min(int(value), MAX_LIMIT))


async def _safe(call: Awaitable[T]) -> T:
    """Turn expected failures into readable tool errors for the AI assistant."""
    try:
        return await call
    except (NotFoundError, NotSupportedError, PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from exc
    except httpx.TimeoutException as exc:
        raise ToolError("Sage X3 did not answer in time. Try again or narrow the query.") from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"Sage X3 request failed: {exc}") from exc


def create_server(
    backend: X3Backend,
    backend_name: str = "demo",
    *,
    allow_writes: bool = False,
    store: OperationStore | None = None,
    audit: AuditLog | None = None,
) -> MCPServer:
    mcp = MCPServer(
        name="sage-x3",
        title="Sage X3 ERP",
        version=__version__,
        instructions=INSTRUCTIONS_READ + (INSTRUCTIONS_WRITE if allow_writes else ""),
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

    if allow_writes:
        _register_write_tools(
            mcp, backend, backend_name, store or OperationStore(), audit or AuditLog(None)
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
        mode = (
            "Writes are **enabled** (two-step: prepare, then confirm)."
            if allow_writes
            else "Writes are **disabled**: all tools are read-only."
        )
        return (
            f"# Sage X3 MCP server {__version__}\n\n"
            f"Backend: **{backend_name}** ({source}).\n\n"
            f"{mode} Amounts are excluding tax.\n"
        )

    return mcp


def _register_write_tools(
    mcp: MCPServer,
    backend: X3Backend,
    backend_name: str,
    store: OperationStore,
    audit: AuditLog,
) -> None:
    def prepared(op, summary: str, preview: dict, warnings: list[str]) -> PreparedOperation:
        return PreparedOperation(
            confirmation_token=op.token,
            operation=op.kind,
            summary=summary,
            preview=preview,
            warnings=warnings,
            expires_at=store.expiry_iso(op),
        )

    @mcp.tool(annotations=PREPARE)
    async def prepare_sales_order(
        customer_code: str,
        lines: list[OrderLineInput],
        site: str | None = None,
        customer_reference: str | None = None,
    ) -> PreparedOperation:
        """Validate a new sales order and return a preview to show the user. Checks the
        customer (exists, not blocked, credit limit), the products, prices and stock.
        Nothing is created until confirm_operation is called with the returned token."""
        draft = SalesOrderDraft(
            customer_code=customer_code,
            lines=lines,
            site=site,
            customer_reference=customer_reference,
        )
        check = await _safe(check_sales_order(backend, draft))
        op = store.prepare("create_sales_order", draft.model_dump(mode="json"))
        p = check.preview
        summary = (
            f"Create a sales order for {p['customer']['name']} ({p['customer']['code']}): "
            f"{len(p['lines'])} line(s), {p['total_excl_tax']:.2f} {p['currency']} excl. tax"
        )
        return prepared(op, summary, p, check.warnings)

    @mcp.tool(annotations=PREPARE)
    async def prepare_order_cancellation(number: str, reason: str) -> PreparedOperation:
        """Validate the cancellation of an open sales order and return a preview.
        Delivered or invoiced orders cannot be cancelled."""
        if len(reason.strip()) < 5:
            raise ToolError("Give a reason of at least 5 characters for the audit trail")
        order = await _safe(check_cancellation(backend, number))
        op = store.prepare(
            "cancel_sales_order", {"number": order["number"], "reason": reason.strip()}
        )
        summary = (
            f"Cancel sales order {order['number']} of customer {order['customer_code']} "
            f"({order['total_excl_tax']:.2f} {order['currency']} excl. tax)"
        )
        return prepared(op, summary, {"order": order, "reason": reason.strip()}, [])

    @mcp.tool(annotations=PREPARE)
    async def prepare_customer_creation(
        name: str,
        code: str | None = None,
        city: str | None = None,
        country: str = "FR",
        currency: str = "EUR",
        credit_limit: float = 0,
    ) -> PreparedOperation:
        """Validate a new customer and return a preview. Warns about possible duplicates.
        Country is an ISO code (FR), currency an ISO code (EUR)."""
        try:
            draft = CustomerDraft(
                name=name,
                code=code.upper() if code else None,
                city=city,
                country=country.upper(),
                currency=currency.upper(),
                credit_limit=credit_limit,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        warnings = await _safe(check_customer(backend, draft))
        op = store.prepare("create_customer", draft.model_dump(mode="json"))
        summary = f"Create customer {draft.name}" + (
            f" with code {draft.code}" if draft.code else ""
        )
        return prepared(op, summary, draft.model_dump(mode="json"), warnings)

    @mcp.tool(annotations=COMMIT)
    async def confirm_operation(confirmation_token: str) -> OperationResult:
        """Execute an operation prepared by a prepare_* tool. Call it only after the user has
        explicitly approved the preview. Repeating a token returns the first result."""
        try:
            op = store.get(confirmation_token)
        except OperationError as exc:
            raise ToolError(str(exc)) from exc
        if op.result is not None:
            return OperationResult(operation=op.kind, status="already_executed", record=op.result)

        try:
            if op.kind == "create_sales_order":
                draft = SalesOrderDraft(**op.payload)
                # Re-check: stock, credit or the customer may have changed since preparation.
                check = await check_sales_order(backend, draft)
                record = await backend.create_sales_order(draft, check.unit_prices)
            elif op.kind == "cancel_sales_order":
                await check_cancellation(backend, op.payload["number"])
                record = await backend.cancel_sales_order(
                    op.payload["number"], op.payload["reason"]
                )
            elif op.kind == "create_customer":
                draft = CustomerDraft(**op.payload)
                record = await backend.create_customer(draft)
            else:  # pragma: no cover - store only holds the kinds above
                raise ToolError(f"Unknown operation {op.kind}")
        except httpx.TimeoutException as exc:
            store.discard(op)
            await audit.record(
                op.kind, status="uncertain", backend=backend_name, payload=op.payload
            )
            raise ToolError(
                "Sage X3 did not answer in time: the operation may or may not have been "
                "recorded. Check in Sage X3 before preparing it again."
            ) from exc
        except Exception as exc:
            store.discard(op)
            await audit.record(
                op.kind, status="failed", backend=backend_name, payload=op.payload, error=str(exc)
            )
            if isinstance(exc, ToolError):
                raise
            if isinstance(exc, (ValueError, NotFoundError, NotSupportedError, PermissionError)):
                raise ToolError(str(exc)) from exc
            raise

        data = record.model_dump(mode="json")
        store.mark_executed(op, data)
        await audit.record(
            op.kind, status="executed", backend=backend_name, payload=op.payload, record=data
        )
        return OperationResult(operation=op.kind, status="executed", record=data)

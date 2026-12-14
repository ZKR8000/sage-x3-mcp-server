"""Data backends. Every backend implements the same read-only interface."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from ..models import (
    Customer,
    CustomerDraft,
    Product,
    PurchaseOrder,
    SalesOrder,
    SalesOrderDraft,
    StockLevel,
)


class NotFoundError(LookupError):
    """Raised when a record does not exist."""


class NotSupportedError(NotImplementedError):
    """Raised when a backend cannot perform an operation."""


class X3Backend(Protocol):
    async def search_customers(self, query: str, limit: int) -> list[Customer]: ...

    async def get_customer(self, code: str) -> Customer: ...

    async def search_products(self, query: str, limit: int) -> list[Product]: ...

    async def get_product(self, reference: str) -> Product: ...

    async def get_stock(self, reference: str, site: str | None) -> list[StockLevel]: ...

    async def list_sales_orders(
        self,
        customer_code: str | None,
        status: str | None,
        date_from: date | None,
        date_to: date | None,
        limit: int,
    ) -> list[SalesOrder]: ...

    async def get_sales_order(self, number: str) -> SalesOrder: ...

    async def list_purchase_orders(
        self, supplier_code: str | None, status: str | None, limit: int
    ) -> list[PurchaseOrder]: ...

    # Writes. They receive data already validated by sage_x3_mcp.rules.

    async def create_sales_order(
        self, draft: SalesOrderDraft, unit_prices: dict[str, float]
    ) -> SalesOrder: ...

    async def cancel_sales_order(self, number: str, reason: str) -> SalesOrder: ...

    async def create_customer(self, draft: CustomerDraft) -> Customer: ...

    async def aclose(self) -> None: ...


def create_backend(settings) -> X3Backend:
    """Build the backend selected in the settings."""
    if settings.backend == "rest":
        from .rest import RestBackend

        return RestBackend(settings)
    from .demo import DemoBackend

    return DemoBackend(state_path=settings.demo_state_path)

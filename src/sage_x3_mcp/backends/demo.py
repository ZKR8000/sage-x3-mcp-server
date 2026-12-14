"""Demo backend: fictitious data loaded from a JSON file.

It lets anyone try the server with Claude Desktop or the MCP Inspector without a Sage X3
licence, and it is the backend used by the test suite.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import date
from importlib import resources

from ..models import Customer, Product, PurchaseOrder, SalesOrder, StockLevel
from . import NotFoundError


def _norm(text: str) -> str:
    """Lowercase and strip accents so that 'hotel' matches 'Hôtel'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


class DemoBackend:
    def __init__(self, data: dict | None = None) -> None:
        if data is None:
            raw = (
                resources.files("sage_x3_mcp.data")
                .joinpath("demo_data.json")
                .read_text(encoding="utf-8")
            )
            data = json.loads(raw)
        self._customers = [Customer(**c) for c in data["customers"]]
        self._products = [Product(**p) for p in data["products"]]
        self._stock = data["stock"]
        self._sales = [SalesOrder(**o) for o in data["sales_orders"]]
        self._purchases = [PurchaseOrder(**o) for o in data["purchase_orders"]]

    async def search_customers(self, query: str, limit: int) -> list[Customer]:
        q = _norm(query)
        hits = [
            c
            for c in self._customers
            if q in _norm(c.code) or q in _norm(c.name) or q in _norm(c.city or "")
        ]
        return hits[:limit]

    async def get_customer(self, code: str) -> Customer:
        for c in self._customers:
            if c.code.upper() == code.upper():
                return c
        raise NotFoundError(f"Customer {code} not found")

    async def search_products(self, query: str, limit: int) -> list[Product]:
        q = _norm(query)
        hits = [
            p
            for p in self._products
            if q in _norm(p.reference) or q in _norm(p.description) or q in _norm(p.category or "")
        ]
        return hits[:limit]

    async def get_stock(self, reference: str, site: str | None) -> list[StockLevel]:
        rows = [
            s
            for s in self._stock
            if s["reference"].upper() == reference.upper()
            and (site is None or s["site"].upper() == site.upper())
        ]
        if not rows:
            where = f" on site {site}" if site else ""
            raise NotFoundError(f"No stock found for {reference}{where}")
        return [
            StockLevel(
                reference=r["reference"],
                site=r["site"],
                on_hand=r["on_hand"],
                allocated=r["allocated"],
                available=r["on_hand"] - r["allocated"],
                unit=r.get("unit"),
            )
            for r in rows
        ]

    async def list_sales_orders(
        self,
        customer_code: str | None,
        status: str | None,
        date_from: date | None,
        date_to: date | None,
        limit: int,
    ) -> list[SalesOrder]:
        orders = [
            o
            for o in self._sales
            if (customer_code is None or o.customer_code.upper() == customer_code.upper())
            and (status is None or o.status == status)
            and (date_from is None or o.order_date >= date_from)
            and (date_to is None or o.order_date <= date_to)
        ]
        orders.sort(key=lambda o: o.order_date, reverse=True)
        return orders[:limit]

    async def get_sales_order(self, number: str) -> SalesOrder:
        for o in self._sales:
            if o.number.upper() == number.upper():
                return o
        raise NotFoundError(f"Sales order {number} not found")

    async def list_purchase_orders(
        self, supplier_code: str | None, status: str | None, limit: int
    ) -> list[PurchaseOrder]:
        orders = [
            o
            for o in self._purchases
            if (supplier_code is None or o.supplier_code.upper() == supplier_code.upper())
            and (status is None or o.status == status)
        ]
        orders.sort(key=lambda o: o.order_date, reverse=True)
        return orders[:limit]

    async def aclose(self) -> None:
        return None

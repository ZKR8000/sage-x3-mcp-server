"""Demo backend: fictitious data loaded from a JSON file.

It lets anyone try the server with Claude Desktop or the MCP Inspector without a Sage X3
licence, and it is the backend used by the test suite. When a state file is configured,
writes are saved to it atomically, so created orders survive a restart of Claude.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import unicodedata
from datetime import date
from importlib import resources
from pathlib import Path

from ..models import (
    Customer,
    CustomerDraft,
    OrderLine,
    Product,
    PurchaseOrder,
    SalesOrder,
    SalesOrderDraft,
    StockLevel,
)
from . import NotFoundError


def _norm(text: str) -> str:
    """Lowercase and strip accents so that 'hotel' matches 'Hôtel'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _packaged_data() -> dict:
    raw = resources.files("sage_x3_mcp.data").joinpath("demo_data.json").read_text("utf-8")
    return json.loads(raw)


def _next_code(existing: list[str], prefix: str, width: int) -> str:
    numbers = [int(m.group(1)) for c in existing if (m := re.fullmatch(rf"{prefix}(\d+)", c))]
    return f"{prefix}{(max(numbers, default=0) + 1):0{width}d}"


class DemoBackend:
    def __init__(self, data: dict | None = None, state_path: Path | None = None) -> None:
        self._state_path = state_path
        if data is None:
            if state_path is not None and state_path.exists():
                data = json.loads(state_path.read_text(encoding="utf-8"))
            else:
                data = _packaged_data()
        self._note = data.get("_note")
        self._customers = [Customer(**c) for c in data["customers"]]
        self._products = [Product(**p) for p in data["products"]]
        self._stock = data["stock"]
        self._sales = [SalesOrder(**o) for o in data["sales_orders"]]
        self._purchases = [PurchaseOrder(**o) for o in data["purchase_orders"]]
        self._lock = asyncio.Lock()

    # ---------- reads ----------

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

    async def get_product(self, reference: str) -> Product:
        for p in self._products:
            if p.reference.upper() == reference.upper():
                return p
        raise NotFoundError(f"Product {reference} not found")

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
        orders.sort(key=lambda o: (o.order_date, o.number), reverse=True)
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

    # ---------- writes ----------

    async def create_sales_order(
        self, draft: SalesOrderDraft, unit_prices: dict[str, float]
    ) -> SalesOrder:
        async with self._lock:
            lines = []
            for line in draft.lines:
                product = await self.get_product(line.reference)
                price = unit_prices[product.reference]
                lines.append(
                    OrderLine(
                        reference=product.reference,
                        description=product.description,
                        quantity=line.quantity,
                        unit_price=price,
                        amount=round(line.quantity * price, 2),
                    )
                )
            customer = await self.get_customer(draft.customer_code)
            order = SalesOrder(
                number=_next_code([o.number for o in self._sales], "SOH-", 6),
                customer_code=customer.code,
                order_date=date.today(),
                status="open",
                currency=customer.currency or "EUR",
                total_excl_tax=round(sum(x.amount for x in lines), 2),
                lines=lines,
            )
            self._sales.append(order)
            self._allocate(order, draft.site, +1)
            self._save()
            return order

    async def cancel_sales_order(self, number: str, reason: str) -> SalesOrder:
        async with self._lock:
            order = await self.get_sales_order(number)
            if order.status != "open":
                raise ValueError(f"Order {order.number} is {order.status} and cannot be cancelled")
            order.status = "cancelled"
            self._allocate(order, None, -1)
            self._save()
            return order

    async def create_customer(self, draft: CustomerDraft) -> Customer:
        async with self._lock:
            codes = [c.code for c in self._customers]
            code = (draft.code or _next_code(codes, "C", 4)).upper()
            if code in codes:
                raise ValueError(f"Customer code {code} already exists")
            customer = Customer(
                code=code,
                name=draft.name,
                city=draft.city,
                country=draft.country,
                currency=draft.currency,
                credit_limit=draft.credit_limit,
                blocked=False,
            )
            self._customers.append(customer)
            self._save()
            return customer

    async def aclose(self) -> None:
        return None

    # ---------- helpers ----------

    def _allocate(self, order: SalesOrder, site: str | None, sign: int) -> None:
        """Reserve (sign=+1) or release (sign=-1) stock for an open order.

        Reservation goes to the requested site, or else to the site with the most
        available stock. Release takes back from the sites in the same order.
        """
        for line in order.lines:
            rows = [s for s in self._stock if s["reference"] == line.reference]
            if not rows:
                continue
            if sign > 0:
                target = next((r for r in rows if site and r["site"] == site), None) or max(
                    rows, key=lambda r: r["on_hand"] - r["allocated"]
                )
                target["allocated"] += line.quantity
            else:
                remaining = line.quantity
                for r in sorted(rows, key=lambda r: r["allocated"], reverse=True):
                    take = min(remaining, r["allocated"])
                    r["allocated"] -= take
                    remaining -= take
                    if remaining <= 0:
                        break

    def _snapshot(self) -> dict:
        return {
            "_note": self._note,
            "customers": [c.model_dump(mode="json") for c in self._customers],
            "products": [p.model_dump(mode="json") for p in self._products],
            "stock": self._stock,
            "sales_orders": [o.model_dump(mode="json") for o in self._sales],
            "purchase_orders": [o.model_dump(mode="json") for o in self._purchases],
        }

    def _save(self) -> None:
        if self._state_path is None:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temporary file then rename: a crash never leaves a half-written file.
        fd, tmp = tempfile.mkstemp(dir=self._state_path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self._snapshot(), fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self._state_path)

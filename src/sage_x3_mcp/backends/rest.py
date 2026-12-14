"""REST backend for a live Sage X3 instance (Syracuse web API, "api1").

URL patterns, as documented in the Sage X3 developer help (V7DEV, "SData web service for
Query" and "SData web service for Details"):

    GET {base}/api1/x3/erp/{ENDPOINT}/{CLASS}?representation={REPR}.$query&count=20
    GET {base}/api1/x3/erp/{ENDPOINT}/{CLASS}('{KEY}')?representation={REPR}.$details

A query returns a JSON feed whose records are in "$resources" and whose next page link is
in "$links.$next.$url".

Classes, representations and column names differ between X3 versions and folders, and
some facets must be enabled by an administrator. Everything that may vary is therefore in
DEFAULT_MAPPING and can be overridden with a JSON file (SAGEX3_MAPPING_FILE). Check the
mapping against your own folder before using this backend in production.
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

import httpx

from ..config import Settings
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
from . import NotFoundError, NotSupportedError

DEFAULT_MAPPING: dict[str, dict[str, Any]] = {
    "customer": {
        "class": "BPCUSTOMER",
        "representation": "BPCUSTOMER",
        "fields": {
            "code": "BPCNUM",
            "name": "BPCNAM",
            "city": "CTY",
            "country": "CRY",
            "currency": "CUR",
            "credit_limit": "OSTAUZ",
            "blocked": "BPCSTA",
        },
        "search_fields": ["BPCNUM", "BPCNAM"],
    },
    "product": {
        "class": "ITMMASTER",
        "representation": "ITMMASTER",
        "fields": {
            "reference": "ITMREF",
            "description": "ITMDES1",
            "category": "TCLCOD",
            "unit": "STU",
            "base_price": "BASPRI",
        },
        "search_fields": ["ITMREF", "ITMDES1"],
    },
    "stock": {
        "class": "STOCK",
        "representation": "STOCK",
        "fields": {
            "reference": "ITMREF",
            "site": "STOFCY",
            "on_hand": "QTYSTU",
            "allocated": "CUMALLQTY",
            "unit": "STU",
        },
    },
    "sales_order": {
        "class": "SORDER",
        "representation": "SOH",
        "fields": {
            "number": "SOHNUM",
            "customer_code": "BPCORD",
            "order_date": "ORDDAT",
            "status": "ORDSTA",
            "currency": "CUR",
            "total_excl_tax": "ORDNOT",
        },
        "site_field": "SALFCY",
        "customer_reference_field": "CUSORDREF",
        "lines": {
            "collection": "SOHLINE",
            "reference": "ITMREF",
            "description": "ITMDES",
            "quantity": "QTY",
            "unit_price": "NETPRI",
        },
    },
    "purchase_order": {
        "class": "PORDER",
        "representation": "POH",
        "fields": {
            "number": "POHNUM",
            "supplier_code": "BPSNUM",
            "order_date": "ORDDAT",
            "status": "CLEFLG",
            "currency": "CUR",
            "total_excl_tax": "TOTLINAMT",
        },
    },
}


def _quote(value: str) -> str:
    """Escape a value for an SData filter or key ('O''Neil')."""
    return value.replace("'", "''")


def load_mapping() -> dict[str, dict[str, Any]]:
    path = os.environ.get("SAGEX3_MAPPING_FILE")
    if not path:
        return DEFAULT_MAPPING
    with open(path, encoding="utf-8") as fh:
        override = json.load(fh)
    merged = {k: dict(v) for k, v in DEFAULT_MAPPING.items()}
    for entity, conf in override.items():
        merged.setdefault(entity, {}).update(conf)
    return merged


class RestBackend:
    def __init__(
        self,
        settings: Settings,
        mapping: dict[str, dict[str, Any]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._s = settings
        self._map = mapping or load_mapping()
        self._client = httpx.AsyncClient(
            base_url=f"{settings.base_url}/api1/x3/erp/{settings.folder}",
            auth=(settings.user or "", settings.password or ""),
            timeout=settings.timeout,
            verify=settings.verify_tls,
            headers={"Accept": "application/json"},
            transport=transport,
        )

    # ---------- HTTP helpers ----------

    async def _query(self, entity: str, where: str | None, count: int) -> list[dict]:
        conf = self._map[entity]
        params: dict[str, Any] = {
            "representation": f"{conf['representation']}.$query",
            "count": count,
        }
        if where:
            params["where"] = where
        resp = await self._client.get(f"/{conf['class']}", params=params)
        self._raise_for_status(resp)
        return resp.json().get("$resources", [])[:count]

    async def _details(self, entity: str, key: str) -> dict:
        conf = self._map[entity]
        resp = await self._client.get(
            f"/{conf['class']}('{_quote(key)}')",
            params={"representation": f"{conf['representation']}.$details"},
        )
        if resp.status_code == 404:
            raise NotFoundError(f"{entity} {key} not found")
        self._raise_for_status(resp)
        return resp.json()

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        if resp.status_code in (401, 403):
            raise PermissionError(
                f"Sage X3 refused the request ({resp.status_code}). Check the user rights "
                "and that the representation facet is enabled."
            )
        resp.raise_for_status()

    def _pick(self, entity: str, row: dict) -> dict:
        return {field: row.get(col) for field, col in self._map[entity]["fields"].items()}

    def _search_filter(self, entity: str, query: str) -> str:
        cols = self._map[entity].get("search_fields", [])
        q = _quote(query)
        return " or ".join(f"({c} like '%{q}%')" for c in cols)

    # ---------- interface ----------

    async def search_customers(self, query: str, limit: int) -> list[Customer]:
        rows = await self._query("customer", self._search_filter("customer", query), limit)
        return [self._customer(r) for r in rows]

    async def get_customer(self, code: str) -> Customer:
        return self._customer(await self._details("customer", code))

    async def search_products(self, query: str, limit: int) -> list[Product]:
        rows = await self._query("product", self._search_filter("product", query), limit)
        return [Product(**self._pick("product", r)) for r in rows]

    async def get_product(self, reference: str) -> Product:
        return Product(**self._pick("product", await self._details("product", reference)))

    async def get_stock(self, reference: str, site: str | None) -> list[StockLevel]:
        f = self._map["stock"]["fields"]
        where = f"({f['reference']} eq '{_quote(reference)}')"
        if site:
            where += f" and ({f['site']} eq '{_quote(site)}')"
        rows = await self._query("stock", where, 200)
        if not rows:
            raise NotFoundError(f"No stock found for {reference}")
        # X3 returns one row per lot/location: aggregate them by site.
        by_site: dict[str, StockLevel] = {}
        for r in rows:
            p = self._pick("stock", r)
            s = by_site.get(p["site"])
            on_hand = float(p["on_hand"] or 0)
            allocated = float(p["allocated"] or 0)
            if s is None:
                by_site[p["site"]] = StockLevel(
                    reference=p["reference"],
                    site=p["site"],
                    on_hand=on_hand,
                    allocated=allocated,
                    available=on_hand - allocated,
                    unit=p.get("unit"),
                )
            else:
                s.on_hand += on_hand
                s.allocated += allocated
                s.available = s.on_hand - s.allocated
        return list(by_site.values())

    async def list_sales_orders(
        self,
        customer_code: str | None,
        status: str | None,
        date_from: date | None,
        date_to: date | None,
        limit: int,
    ) -> list[SalesOrder]:
        f = self._map["sales_order"]["fields"]
        clauses = []
        if customer_code:
            clauses.append(f"({f['customer_code']} eq '{_quote(customer_code)}')")
        if date_from:
            clauses.append(f"({f['order_date']} ge @{date_from.isoformat()}@)")
        if date_to:
            clauses.append(f"({f['order_date']} le @{date_to.isoformat()}@)")
        rows = await self._query("sales_order", " and ".join(clauses) or None, limit)
        orders = [self._sales_order(r) for r in rows]
        if status:
            orders = [o for o in orders if o.status == status]
        return orders

    async def get_sales_order(self, number: str) -> SalesOrder:
        return self._sales_order(await self._details("sales_order", number), with_lines=True)

    async def list_purchase_orders(
        self, supplier_code: str | None, status: str | None, limit: int
    ) -> list[PurchaseOrder]:
        f = self._map["purchase_order"]["fields"]
        where = f"({f['supplier_code']} eq '{_quote(supplier_code)}')" if supplier_code else None
        rows = await self._query("purchase_order", where, limit)
        orders = [
            PurchaseOrder(**{**self._pick("purchase_order", r), "status": str(r.get(f["status"]))})
            for r in rows
        ]
        if status:
            orders = [o for o in orders if o.status == status]
        return orders

    # ---------- writes (experimental: validate on a test folder first) ----------

    async def _create(self, entity: str, body: dict) -> dict:
        conf = self._map[entity]
        resp = await self._client.post(
            f"/{conf['class']}",
            params={"representation": f"{conf['representation']}.$edit"},
            json=body,
        )
        if resp.status_code in (400, 422):
            raise ValueError(f"Sage X3 rejected the record: {self._diagnoses(resp)}")
        self._raise_for_status(resp)
        return resp.json()

    @staticmethod
    def _diagnoses(resp: httpx.Response) -> str:
        """X3 returns business errors in a $diagnoses array."""
        try:
            diags = resp.json().get("$diagnoses", [])
        except ValueError:
            return resp.text[:300]
        return "; ".join(d.get("$message", "") for d in diags) or resp.text[:300]

    async def create_sales_order(
        self, draft: SalesOrderDraft, unit_prices: dict[str, float]
    ) -> SalesOrder:
        f = self._map["sales_order"]["fields"]
        lc = self._map["sales_order"]["lines"]
        body: dict[str, Any] = {
            f["customer_code"]: draft.customer_code,
            f["order_date"]: date.today().isoformat(),
            lc["collection"]: [
                {
                    lc["reference"]: line.reference,
                    lc["quantity"]: line.quantity,
                    lc["unit_price"]: unit_prices[line.reference],
                }
                for line in draft.lines
            ],
        }
        site_col = self._map["sales_order"].get("site_field")
        if draft.site and site_col:
            body[site_col] = draft.site
        ref_col = self._map["sales_order"].get("customer_reference_field")
        if draft.customer_reference and ref_col:
            body[ref_col] = draft.customer_reference
        return self._sales_order(await self._create("sales_order", body), with_lines=True)

    async def cancel_sales_order(self, number: str, reason: str) -> SalesOrder:
        raise NotSupportedError(
            "Cancelling an order is not available through the X3 REST api1 in this version. "
            "Close it in Sage X3 or through a dedicated SOAP web service."
        )

    async def create_customer(self, draft: CustomerDraft) -> Customer:
        f = self._map["customer"]["fields"]
        body = {
            f["name"]: draft.name,
            f["country"]: draft.country,
            f["currency"]: draft.currency,
            f["credit_limit"]: draft.credit_limit,
        }
        if draft.code:
            body[f["code"]] = draft.code
        if draft.city:
            body[f["city"]] = draft.city
        return self._customer(await self._create("customer", body))

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---------- converters ----------

    def _customer(self, row: dict) -> Customer:
        p = self._pick("customer", row)
        # BPCSTA is the "active" flag in X3 (boolean in JSON, or local menu 1 = no, 2 = yes).
        # A customer that is not active is reported as blocked.
        active = p.get("blocked")
        p["blocked"] = active not in (True, 2, "2", "true", "True", None)
        return Customer(**p)

    def _sales_order(self, row: dict, with_lines: bool = False) -> SalesOrder:
        p = self._pick("sales_order", row)
        p["status"] = str(p.get("status"))
        lines: list[OrderLine] = []
        if with_lines:
            lc = self._map["sales_order"]["lines"]
            for line in row.get(lc["collection"], []) or []:
                qty = float(line.get(lc["quantity"]) or 0)
                price = float(line.get(lc["unit_price"]) or 0)
                lines.append(
                    OrderLine(
                        reference=line.get(lc["reference"]),
                        description=line.get(lc["description"]),
                        quantity=qty,
                        unit_price=price,
                        amount=round(qty * price, 2),
                    )
                )
        return SalesOrder(**p, lines=lines)

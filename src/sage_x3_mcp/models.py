"""Typed records returned by the MCP tools.

Field names follow business vocabulary rather than raw Sage X3 column names, so that an
AI assistant can use the results without knowing the X3 data dictionary. The mapping from
X3 columns to these fields lives in the backends.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Customer(BaseModel):
    code: str = Field(description="Customer code (BPCNUM)")
    name: str
    city: str | None = None
    country: str | None = None
    currency: str | None = None
    credit_limit: float | None = None
    blocked: bool = False


class Product(BaseModel):
    reference: str = Field(description="Product reference (ITMREF)")
    description: str
    category: str | None = None
    unit: str | None = Field(default=None, description="Stock unit")
    base_price: float | None = None


class StockLevel(BaseModel):
    reference: str
    site: str = Field(description="Stock site (FCY)")
    on_hand: float = Field(description="Physical quantity in stock")
    allocated: float = Field(description="Quantity reserved for open orders")
    available: float = Field(description="on_hand minus allocated")
    unit: str | None = None


class OrderLine(BaseModel):
    reference: str
    description: str | None = None
    quantity: float
    unit_price: float
    amount: float


class SalesOrder(BaseModel):
    number: str = Field(description="Sales order number (SOHNUM)")
    customer_code: str
    order_date: date
    status: str = Field(description="open, delivered or invoiced")
    currency: str
    total_excl_tax: float
    lines: list[OrderLine] = Field(default_factory=list)


class PurchaseOrder(BaseModel):
    number: str = Field(description="Purchase order number (POHNUM)")
    supplier_code: str
    order_date: date
    status: str = Field(description="open, received or invoiced")
    currency: str
    total_excl_tax: float
    lines: list[OrderLine] = Field(default_factory=list)


class SalesSummary(BaseModel):
    date_from: date
    date_to: date
    currency: str
    order_count: int
    total_excl_tax: float
    average_order_value: float
    top_customers: list[dict] = Field(
        default_factory=list, description="Customers ranked by revenue: code, name, total"
    )


class SiteAvailability(BaseModel):
    site: str
    available: float
    can_serve: bool
    shortfall: float = Field(description="Missing quantity on this site, 0 if it can serve")


class Availability(BaseModel):
    reference: str
    requested: float
    unit: str | None = None
    total_available: float
    can_serve_from_one_site: bool
    can_serve_overall: bool = Field(description="True if all sites together hold enough")
    sites: list[SiteAvailability]


# ---------- write side ----------


class OrderLineInput(BaseModel):
    reference: str
    quantity: float = Field(gt=0)
    unit_price: float | None = Field(
        default=None, ge=0, description="Leave empty to use the product base price"
    )


class SalesOrderDraft(BaseModel):
    customer_code: str
    lines: list[OrderLineInput] = Field(min_length=1)
    site: str | None = Field(default=None, description="Shipping site, used for stock checks")
    customer_reference: str | None = Field(default=None, description="Customer PO number")


class CustomerDraft(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    code: str | None = Field(default=None, description="Leave empty to generate the next code")
    city: str | None = None
    country: str = Field(default="FR", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    credit_limit: float = Field(default=0, ge=0)


class PreparedOperation(BaseModel):
    """What the assistant must show the user before asking for confirmation."""

    confirmation_token: str
    operation: str
    summary: str
    preview: dict
    warnings: list[str] = Field(default_factory=list)
    expires_at: str = Field(description="UTC time after which the token is no longer valid")


class OperationResult(BaseModel):
    operation: str
    status: str = Field(description="executed, or already_executed for a repeated token")
    record: dict

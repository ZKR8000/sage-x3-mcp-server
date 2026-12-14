"""Business rules checked before any write reaches the ERP.

Blocking problems raise RuleViolation. Non-blocking ones are returned as warnings and must
be shown to the user before confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .backends import NotFoundError, X3Backend
from .models import CustomerDraft, SalesOrderDraft


class RuleViolation(ValueError):
    """A business rule forbids the operation."""


@dataclass
class SalesOrderCheck:
    preview: dict
    unit_prices: dict[str, float]
    warnings: list[str] = field(default_factory=list)


async def check_sales_order(backend: X3Backend, draft: SalesOrderDraft) -> SalesOrderCheck:
    try:
        customer = await backend.get_customer(draft.customer_code)
    except NotFoundError as exc:
        raise RuleViolation(str(exc)) from exc
    if customer.blocked:
        raise RuleViolation(f"Customer {customer.code} is blocked: no new order can be entered")

    refs = [line.reference.upper() for line in draft.lines]
    if len(refs) != len(set(refs)):
        raise RuleViolation("Each product may appear only once per order: merge the quantities")

    warnings: list[str] = []
    unit_prices: dict[str, float] = {}
    preview_lines = []
    for line in draft.lines:
        try:
            product = await backend.get_product(line.reference)
        except NotFoundError as exc:
            raise RuleViolation(str(exc)) from exc
        if line.unit_price is not None:
            price = line.unit_price
        elif product.base_price is not None:
            price = product.base_price
        else:
            raise RuleViolation(f"{product.reference} has no base price: give a unit_price")
        if product.base_price and price < product.base_price * 0.7:
            warnings.append(
                f"{product.reference}: unit price {price:.2f} is more than 30% below the "
                f"base price {product.base_price:.2f}"
            )
        unit_prices[product.reference] = price
        amount = round(line.quantity * price, 2)
        preview_lines.append(
            {
                "reference": product.reference,
                "description": product.description,
                "quantity": line.quantity,
                "unit_price": price,
                "amount": amount,
            }
        )
        try:
            levels = await backend.get_stock(product.reference, draft.site)
            available = sum(s.available for s in levels)
        except NotFoundError:
            available = 0.0
        if available < line.quantity:
            where = f" on site {draft.site}" if draft.site else ""
            warnings.append(
                f"{product.reference}: only {available:g} available{where} for "
                f"{line.quantity:g} ordered (backorder of {line.quantity - available:g})"
            )

    total = round(sum(x["amount"] for x in preview_lines), 2)
    open_orders = await backend.list_sales_orders(customer.code, "open", None, None, 1000)
    outstanding = round(sum(o.total_excl_tax for o in open_orders), 2)
    if customer.credit_limit and outstanding + total > customer.credit_limit:
        raise RuleViolation(
            f"Credit limit exceeded for {customer.code}: open orders {outstanding:.2f} + this "
            f"order {total:.2f} > limit {customer.credit_limit:.2f}"
        )

    preview = {
        "customer": {"code": customer.code, "name": customer.name},
        "site": draft.site,
        "customer_reference": draft.customer_reference,
        "currency": customer.currency or "EUR",
        "lines": preview_lines,
        "total_excl_tax": total,
        "credit": {
            "limit": customer.credit_limit,
            "open_orders": outstanding,
            "after_this_order": round(outstanding + total, 2),
        },
    }
    return SalesOrderCheck(preview=preview, unit_prices=unit_prices, warnings=warnings)


async def check_cancellation(backend: X3Backend, number: str) -> dict:
    try:
        order = await backend.get_sales_order(number)
    except NotFoundError as exc:
        raise RuleViolation(str(exc)) from exc
    if order.status != "open":
        raise RuleViolation(
            f"Order {order.number} is {order.status}: only open orders can be cancelled"
        )
    return order.model_dump(mode="json")


async def check_customer(backend: X3Backend, draft: CustomerDraft) -> list[str]:
    warnings: list[str] = []
    if draft.code:
        try:
            await backend.get_customer(draft.code)
        except NotFoundError:
            pass
        else:
            raise RuleViolation(f"Customer code {draft.code} already exists")
    similar = await backend.search_customers(draft.name, 5)
    if similar:
        names = ", ".join(f"{c.code} {c.name}" for c in similar)
        warnings.append(f"Possible duplicate: existing customers with a similar name ({names})")
    if draft.credit_limit == 0:
        warnings.append("No credit limit (0): orders for this customer will not be credit-checked")
    return warnings

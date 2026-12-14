from datetime import date

import pytest

from sage_x3_mcp.backends import NotFoundError


async def test_search_customers_ignores_accents_and_case(demo):
    hits = await demo.search_customers("HOTEL", 10)
    assert [c.code for c in hits] == ["C0003"]


async def test_search_respects_limit(demo):
    assert len(await demo.search_customers("", 3)) == 3


async def test_get_customer_unknown_code(demo):
    with pytest.raises(NotFoundError):
        await demo.get_customer("NOPE")


async def test_stock_available_is_on_hand_minus_allocated(demo):
    for level in await demo.get_stock("PRD-1001", None):
        assert level.available == level.on_hand - level.allocated


async def test_stock_filtered_by_site(demo):
    levels = await demo.get_stock("PRD-1001", "FR012")
    assert {lvl.site for lvl in levels} == {"FR012"}


async def test_sales_orders_are_sorted_newest_first_and_filtered(demo):
    orders = await demo.list_sales_orders(None, None, date(2026, 10, 1), date(2026, 11, 30), 50)
    assert orders, "the demo data should contain orders in this period"
    assert all(date(2026, 10, 1) <= o.order_date <= date(2026, 11, 30) for o in orders)
    assert [o.order_date for o in orders] == sorted((o.order_date for o in orders), reverse=True)


async def test_order_total_matches_lines(demo):
    order = await demo.get_sales_order("SOH-260001")
    assert order.total_excl_tax == pytest.approx(sum(line.amount for line in order.lines))

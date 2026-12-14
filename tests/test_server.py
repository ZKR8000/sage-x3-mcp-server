"""End-to-end tests through a real MCP client connected in process."""

import pytest
from mcp import Client

from sage_x3_mcp.server import create_server

EXPECTED_TOOLS = {
    "search_customers",
    "get_customer",
    "search_products",
    "get_stock",
    "check_availability",
    "list_sales_orders",
    "get_sales_order",
    "list_purchase_orders",
    "sales_summary",
}


def connect(demo) -> Client:
    """In-process MCP client. Used with `async with` inside each test so that the
    session opens and closes in the same task."""
    return Client(create_server(demo))


async def test_all_tools_are_listed_and_read_only(demo):
    async with connect(demo) as client:
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == EXPECTED_TOOLS
        assert all(t.annotations and t.annotations.read_only_hint for t in tools)


async def test_check_availability_reports_shortfall(demo):
    async with connect(demo) as client:
        result = await client.call_tool(
            "check_availability", {"reference": "PRD-2001", "quantity": 30}
        )
        data = result.structured_content
        assert not result.is_error
        assert data["can_serve_overall"] is True
        site_b = next(s for s in data["sites"] if s["site"] == "FR012")
        assert site_b["shortfall"] == 30.0


async def test_sales_summary_totals(demo):
    async with connect(demo) as client:
        result = await client.call_tool(
            "sales_summary", {"date_from": "2026-09-01", "date_to": "2026-12-31", "top": 3}
        )
        data = result.structured_content
        orders = await demo.list_sales_orders(None, None, None, None, 1000)
        assert data["order_count"] == len(orders)
        assert data["total_excl_tax"] == pytest.approx(sum(o.total_excl_tax for o in orders))
        assert len(data["top_customers"]) == 3


async def test_unknown_customer_returns_a_readable_error(demo):
    async with connect(demo) as client:
        result = await client.call_tool("get_customer", {"code": "NOPE"})
        assert result.is_error
        assert "NOPE not found" in result.content[0].text


async def test_invalid_period_is_rejected(demo):
    async with connect(demo) as client:
        result = await client.call_tool(
            "sales_summary", {"date_from": "2026-12-31", "date_to": "2026-01-01"}
        )
        assert result.is_error


async def test_about_resource(demo):
    async with connect(demo) as client:
        res = await client.read_resource("sagex3://about")
        assert "read-only" in res.contents[0].text

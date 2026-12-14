"""REST backend tested against a mocked Sage X3 web API (no network)."""

import httpx
import pytest

from sage_x3_mcp.backends import NotFoundError
from sage_x3_mcp.backends.rest import RestBackend
from sage_x3_mcp.config import Settings

SETTINGS = Settings(
    backend="rest", base_url="https://x3.test:8124", folder="SEED", user="u", password="p"
)


def make_backend(handler) -> RestBackend:
    return RestBackend(SETTINGS, transport=httpx.MockTransport(handler))


async def test_query_url_and_mapping():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json={
                "$resources": [{"BPCNUM": "C1", "BPCNAM": "ACME", "CTY": "Lyon", "BPCSTA": True}]
            },
        )

    backend = make_backend(handler)
    customers = await backend.search_customers("ACME", 5)
    await backend.aclose()

    assert seen["path"] == "/api1/x3/erp/SEED/BPCUSTOMER"
    assert seen["params"]["representation"] == "BPCUSTOMER.$query"
    assert seen["params"]["count"] == "5"
    assert "BPCNAM like '%ACME%'" in seen["params"]["where"]
    assert customers[0].code == "C1" and customers[0].blocked is False


async def test_details_url_escapes_quotes():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api1/x3/erp/SEED/BPCUSTOMER('O''NEIL')"
        assert request.url.params["representation"] == "BPCUSTOMER.$details"
        return httpx.Response(
            200, json={"BPCNUM": "O'NEIL", "BPCNAM": "O'Neil SA", "BPCSTA": False}
        )

    backend = make_backend(handler)
    customer = await backend.get_customer("O'NEIL")
    await backend.aclose()
    assert customer.blocked is True


async def test_404_becomes_not_found():
    backend = make_backend(lambda r: httpx.Response(404))
    with pytest.raises(NotFoundError):
        await backend.get_sales_order("SOH-X")
    await backend.aclose()


async def test_401_becomes_permission_error():
    backend = make_backend(lambda r: httpx.Response(401))
    with pytest.raises(PermissionError):
        await backend.search_products("x", 5)
    await backend.aclose()


async def test_stock_rows_are_aggregated_by_site():
    rows = [
        {"ITMREF": "A", "STOFCY": "S1", "QTYSTU": 10, "CUMALLQTY": 2, "STU": "UN"},
        {"ITMREF": "A", "STOFCY": "S1", "QTYSTU": 5, "CUMALLQTY": 0, "STU": "UN"},
        {"ITMREF": "A", "STOFCY": "S2", "QTYSTU": 3, "CUMALLQTY": 3, "STU": "UN"},
    ]
    backend = make_backend(lambda r: httpx.Response(200, json={"$resources": rows}))
    levels = {lvl.site: lvl for lvl in await backend.get_stock("A", None)}
    await backend.aclose()
    assert levels["S1"].on_hand == 15 and levels["S1"].available == 13
    assert levels["S2"].available == 0


def test_rest_settings_require_credentials():
    from sage_x3_mcp.config import ConfigError

    with pytest.raises(ConfigError):
        Settings.from_env({"SAGEX3_BACKEND": "rest", "SAGEX3_BASE_URL": "https://x"})


async def test_create_sales_order_posts_to_edit_facet():
    from sage_x3_mcp.models import SalesOrderDraft

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["repr"] = request.url.params["representation"]
        seen["body"] = __import__("json").loads(request.content)
        return httpx.Response(
            200,
            json={
                "SOHNUM": "SO1",
                "BPCORD": "C1",
                "ORDDAT": "2026-12-14",
                "ORDSTA": "1",
                "CUR": "EUR",
                "ORDNOT": 20,
                "SOHLINE": [{"ITMREF": "A", "QTY": 2, "NETPRI": 10}],
            },
        )

    backend = make_backend(handler)
    draft = SalesOrderDraft(customer_code="C1", lines=[{"reference": "A", "quantity": 2}])
    order = await backend.create_sales_order(draft, {"A": 10.0})
    await backend.aclose()
    assert (seen["method"], seen["path"], seen["repr"]) == (
        "POST",
        "/api1/x3/erp/SEED/SORDER",
        "SOH.$edit",
    )
    assert seen["body"]["SOHLINE"] == [{"ITMREF": "A", "QTY": 2.0, "NETPRI": 10.0}]
    assert order.number == "SO1" and order.lines[0].amount == 20


async def test_x3_business_errors_are_reported():
    from sage_x3_mcp.models import CustomerDraft

    backend = make_backend(
        lambda r: httpx.Response(
            400,
            json={"$diagnoses": [{"$severity": "error", "$message": "BPADDRESS: Mandatory link"}]},
        )
    )
    with pytest.raises(ValueError, match="Mandatory link"):
        await backend.create_customer(CustomerDraft(name="Test SARL"))
    await backend.aclose()


async def test_cancel_is_not_supported_over_rest():
    from sage_x3_mcp.backends import NotSupportedError

    backend = make_backend(lambda r: httpx.Response(500))
    with pytest.raises(NotSupportedError):
        await backend.cancel_sales_order("SO1", "test")
    await backend.aclose()

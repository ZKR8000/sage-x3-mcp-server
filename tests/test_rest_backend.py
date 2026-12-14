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

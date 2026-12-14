"""Two-step write workflow: prepare, show, confirm."""

import json

import pytest
from mcp import Client

from sage_x3_mcp.audit import AuditLog
from sage_x3_mcp.backends.demo import DemoBackend
from sage_x3_mcp.operations import OperationError, OperationStore
from sage_x3_mcp.server import create_server

ORDER = {
    "customer_code": "C0001",
    "lines": [{"reference": "PRD-1001", "quantity": 10}],
    "site": "FR011",
}


def writable(backend, tmp_path, store=None) -> Client:
    return Client(
        create_server(
            backend,
            allow_writes=True,
            store=store or OperationStore(),
            audit=AuditLog(tmp_path / "audit.jsonl"),
        )
    )


async def test_write_tools_are_absent_by_default(demo):
    async with Client(create_server(demo)) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert not any(n.startswith("prepare_") or n == "confirm_operation" for n in names)


async def test_write_tools_annotations(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    confirm = tools["confirm_operation"].annotations
    assert confirm.destructive_hint is True and confirm.read_only_hint is False
    assert tools["prepare_sales_order"].annotations.read_only_hint is True


async def test_prepare_writes_nothing(demo, tmp_path):
    before = len(await demo.list_sales_orders(None, None, None, None, 1000))
    async with writable(demo, tmp_path) as client:
        result = await client.call_tool("prepare_sales_order", ORDER)
    assert not result.is_error
    assert result.structured_content["preview"]["total_excl_tax"] == pytest.approx(8.5)
    assert len(await demo.list_sales_orders(None, None, None, None, 1000)) == before
    assert not (tmp_path / "audit.jsonl").exists()


async def test_confirm_creates_order_allocates_stock_and_audits(demo, tmp_path):
    stock_before = (await demo.get_stock("PRD-1001", "FR011"))[0].allocated
    async with writable(demo, tmp_path) as client:
        token = (await client.call_tool("prepare_sales_order", ORDER)).structured_content[
            "confirmation_token"
        ]
        result = await client.call_tool("confirm_operation", {"confirmation_token": token})
    record = result.structured_content["record"]
    assert result.structured_content["status"] == "executed"
    assert record["status"] == "open" and record["customer_code"] == "C0001"
    assert (await demo.get_stock("PRD-1001", "FR011"))[0].allocated == stock_before + 10
    audit = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert audit[-1]["status"] == "executed" and audit[-1]["record"]["number"] == record["number"]


async def test_confirming_twice_does_not_duplicate(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        token = (await client.call_tool("prepare_sales_order", ORDER)).structured_content[
            "confirmation_token"
        ]
        first = await client.call_tool("confirm_operation", {"confirmation_token": token})
        second = await client.call_tool("confirm_operation", {"confirmation_token": token})
    assert second.structured_content["status"] == "already_executed"
    assert second.structured_content["record"] == first.structured_content["record"]
    assert len(await demo.list_sales_orders("C0001", "open", None, None, 100)) == 1


async def test_unknown_token_is_rejected(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        result = await client.call_tool("confirm_operation", {"confirmation_token": "forged"})
    assert result.is_error and "Unknown confirmation token" in result.content[0].text


def test_expired_token():
    now = [1000.0]
    store = OperationStore(ttl_seconds=60, clock=lambda: now[0])
    op = store.prepare("create_customer", {})
    now[0] += 61
    with pytest.raises(OperationError, match="expired"):
        store.get(op.token)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({**ORDER, "customer_code": "C0006"}, "is blocked"),
        ({**ORDER, "customer_code": "NOPE"}, "not found"),
        ({**ORDER, "lines": [{"reference": "PRD-1001", "quantity": 70000}]}, "Credit limit"),
        (
            {**ORDER, "lines": [{"reference": "PRD-1001", "quantity": 1}] * 2},
            "only once per order",
        ),
    ],
)
async def test_business_rules_block_preparation(demo, tmp_path, payload, message):
    async with writable(demo, tmp_path) as client:
        result = await client.call_tool("prepare_sales_order", payload)
    assert result.is_error and message in result.content[0].text


async def test_stock_shortage_and_low_price_are_warnings(demo, tmp_path):
    payload = {
        "customer_code": "C0001",
        "lines": [{"reference": "PRD-2001", "quantity": 5, "unit_price": 50}],
        "site": "FR012",
    }
    async with writable(demo, tmp_path) as client:
        result = await client.call_tool("prepare_sales_order", payload)
    warnings = " ".join(result.structured_content["warnings"])
    assert "backorder" in warnings and "below the base price" in warnings


async def test_rules_are_checked_again_at_confirmation(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        token = (await client.call_tool("prepare_sales_order", ORDER)).structured_content[
            "confirmation_token"
        ]
        (await demo.get_customer("C0001")).blocked = True  # changed in X3 meanwhile
        result = await client.call_tool("confirm_operation", {"confirmation_token": token})
    assert result.is_error and "is blocked" in result.content[0].text
    audit = (tmp_path / "audit.jsonl").read_text()
    assert '"status": "failed"' in audit


async def test_cancel_only_open_orders(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        token = (await client.call_tool("prepare_sales_order", ORDER)).structured_content[
            "confirmation_token"
        ]
        number = (
            await client.call_tool("confirm_operation", {"confirmation_token": token})
        ).structured_content["record"]["number"]
        refused = await client.call_tool(
            "prepare_order_cancellation", {"number": "SOH-260001", "reason": "test refus"}
        )
        prep = await client.call_tool(
            "prepare_order_cancellation", {"number": number, "reason": "Client a annulé"}
        )
        done = await client.call_tool(
            "confirm_operation",
            {"confirmation_token": prep.structured_content["confirmation_token"]},
        )
    assert refused.is_error and "only open orders" in refused.content[0].text
    assert done.structured_content["record"]["status"] == "cancelled"


async def test_create_customer_with_duplicate_warning(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        prep = await client.call_tool(
            "prepare_customer_creation",
            {"name": "Boulangeries Martin", "city": "Lyon", "credit_limit": 10000},
        )
        done = await client.call_tool(
            "confirm_operation",
            {"confirmation_token": prep.structured_content["confirmation_token"]},
        )
    assert "Possible duplicate" in prep.structured_content["warnings"][0]
    assert done.structured_content["record"]["code"] == "C0009"


async def test_invalid_country_code_is_rejected(demo, tmp_path):
    async with writable(demo, tmp_path) as client:
        result = await client.call_tool(
            "prepare_customer_creation", {"name": "Test SARL", "country": "France"}
        )
    assert result.is_error


async def test_demo_state_persists_between_sessions(tmp_path):
    state = tmp_path / "state.json"
    first = DemoBackend(state_path=state)
    async with writable(first, tmp_path) as client:
        token = (await client.call_tool("prepare_sales_order", ORDER)).structured_content[
            "confirmation_token"
        ]
        number = (
            await client.call_tool("confirm_operation", {"confirmation_token": token})
        ).structured_content["record"]["number"]
    reloaded = DemoBackend(state_path=state)
    assert (await reloaded.get_sales_order(number)).status == "open"

"""Launch the real entry point over stdio, as Claude Desktop does."""

import sys

from mcp import Client, StdioServerParameters


async def test_server_starts_over_stdio():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "sage_x3_mcp"],
        env={"SAGEX3_BACKEND": "demo"},
    )
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
        result = await client.call_tool("search_products", {"query": "palette"})
    assert len(tools) == 9
    assert result.structured_content["result"][0]["reference"] == "PRD-1002"

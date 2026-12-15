"""Stage 2 integration tests verifying the MCP server over real stdio ClientSession."""

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _parse_tool_json(result) -> dict:
    """Extract and decode JSON text payload from an MCP CallToolResult."""
    assert result.content, "Expected non-empty content from MCP tool call."
    text = result.content[0].text
    if result.is_error and not text.lstrip().startswith("{"):
        brace_index = text.find("{")
        if brace_index != -1:
            text = text[brace_index:]
    return json.loads(text)


@asynccontextmanager
async def open_mcp_session(db_file: Path):
    """Launch the inventory MCP server over stdio and yield an initialized ClientSession."""
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server.server", "--db-path", str(db_file)],
        cwd=str(BACKEND_ROOT),
    )
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


def test_mcp_tool_discovery_and_happy_paths(tmp_path: Path) -> None:
    """Connect over stdio, discover all 6 tools, and execute core inventory operations."""
    db_file = tmp_path / "mcp_test.db"

    async def _run() -> None:
        async with open_mcp_session(db_file) as session:
            tools_result = await session.list_tools()
            tool_names = {tool.name for tool in tools_result.tools}
            assert tool_names == {
                "search_products",
                "get_low_and_out_of_stock_products",
                "get_product_by_sku",
                "update_stock_by_sku",
                "add_product_with_variants",
                "get_categories",
            }

            # 1. get_categories
            cats_res = await session.call_tool("get_categories", {})
            assert not cats_res.is_error
            cats_data = _parse_tool_json(cats_res)
            assert cats_data["status"] == "ok"
            assert cats_data["count"] == 4
            assert "Electronics" in {c["category_name"] for c in cats_data["categories"]}

            # 2. get_low_and_out_of_stock_products
            alerts_res = await session.call_tool(
                "get_low_and_out_of_stock_products", {"status_filter": "all"}
            )
            assert not alerts_res.is_error
            alerts_data = _parse_tool_json(alerts_res)
            assert alerts_data["summary"]["low_stock_count"] > 0
            assert alerts_data["summary"]["out_of_stock_count"] > 0

            # 3. search_products (available in Electronics)
            search_res = await session.call_tool(
                "search_products",
                {"category": "Electronics", "stock_filter": "available"},
            )
            assert not search_res.is_error
            search_data = _parse_tool_json(search_res)
            assert search_data["count"] >= 1
            for item in search_data["items"]:
                assert item["category_name"] == "Electronics"
                assert item["stock_status"] == "available"
                assert item["quantity"] > item["reorder_level"]

            # 4. get_product_by_sku (LAP-001)
            sku_res = await session.call_tool("get_product_by_sku", {"sku": "LAP-001"})
            assert not sku_res.is_error
            sku_data = _parse_tool_json(sku_res)
            assert sku_data["product"]["sku"] == "LAP-001"
            assert sku_data["product"]["price"] == 54999.0
            assert sku_data["product"]["quantity"] == 12

            # 5. update_stock_by_sku (defaults to exact set)
            upd_res = await session.call_tool(
                "update_stock_by_sku", {"sku": "LAP-001", "quantity": 25}
            )
            assert not upd_res.is_error
            upd_data = _parse_tool_json(upd_res)
            assert upd_data["mode"] == "set"
            assert upd_data["previous_quantity"] == 12
            assert upd_data["product"]["quantity"] == 25

            # 6. add_product_with_variants (Wireless Mouse -> Electronics)
            add_res = await session.call_tool(
                "add_product_with_variants",
                {
                    "product_name": "Wireless Mouse",
                    "category_name": "Electronics",
                    "variants": [
                        {
                            "sku": "MOU-101",
                            "price": 1799,
                            "initial_quantity": 50,
                        }
                    ],
                },
            )
            assert not add_res.is_error
            add_data = _parse_tool_json(add_res)
            assert add_data["product"]["category_name"] == "Electronics"
            assert add_data["variants"][0]["sku"] == "MOU-101"
            assert add_data["variants"][0]["price"] == 1799.0
            assert add_data["variants"][0]["quantity"] == 50

        # Restart MCP server against the same DB to verify idempotent seeding preserves updates
        async with open_mcp_session(db_file) as restarted_session:
            lap_after = _parse_tool_json(
                await restarted_session.call_tool("get_product_by_sku", {"sku": "LAP-001"})
            )
            mou_after = _parse_tool_json(
                await restarted_session.call_tool("get_product_by_sku", {"sku": "MOU-101"})
            )
            assert lap_after["product"]["quantity"] == 25
            assert mou_after["product"]["quantity"] == 50

    asyncio.run(_run())


def test_mcp_tool_error_handling_and_constraints(tmp_path: Path) -> None:
    """Invalid inputs, missing SKUs, negative stock, and duplicate SKUs return MCP errors cleanly."""
    db_file = tmp_path / "mcp_errors.db"

    async def _run() -> None:
        async with open_mcp_session(db_file) as session:
            # Missing SKU lookup
            missing_lookup = await session.call_tool(
                "get_product_by_sku", {"sku": "NO-SUCH-SKU"}
            )
            assert missing_lookup.is_error
            assert _parse_tool_json(missing_lookup)["error_type"] == "NotFoundError"

            # Blank SKU lookup
            blank_lookup = await session.call_tool("get_product_by_sku", {"sku": "   "})
            assert blank_lookup.is_error
            assert _parse_tool_json(blank_lookup)["error_type"] == "ValidationError"

            # Missing SKU update
            missing_update = await session.call_tool(
                "update_stock_by_sku", {"sku": "NO-SUCH-SKU", "quantity": 10}
            )
            assert missing_update.is_error
            assert _parse_tool_json(missing_update)["error_type"] == "NotFoundError"

            # Negative stock rejected (set)
            neg_set = await session.call_tool(
                "update_stock_by_sku", {"sku": "LAP-001", "quantity": -1}
            )
            assert neg_set.is_error
            assert _parse_tool_json(neg_set)["error_type"] == "InsufficientStockError"

            # Negative stock rejected (adjust)
            neg_adj = await session.call_tool(
                "update_stock_by_sku",
                {"sku": "LAP-001", "quantity": -999, "mode": "adjust"},
            )
            assert neg_adj.is_error
            assert _parse_tool_json(neg_adj)["error_type"] == "InsufficientStockError"

            # Duplicate SKU atomic rollback in add_product_with_variants
            dup_add = await session.call_tool(
                "add_product_with_variants",
                {
                    "product_name": "Atomic Fail Product",
                    "category_name": "Temp Category",
                    "variants": [
                        {
                            "sku": "TMP-101",
                            "variant_name": "First",
                            "price": 500,
                            "initial_quantity": 5,
                        },
                        {
                            "sku": "LAP-001",
                            "variant_name": "Duplicate",
                            "price": 100,
                            "initial_quantity": 1,
                        },
                    ],
                },
            )
            assert dup_add.is_error
            assert _parse_tool_json(dup_add)["error_type"] == "DuplicateSKUError"

            # Confirm failed product/variant/category was rolled back
            check_tmp = await session.call_tool("get_product_by_sku", {"sku": "TMP-101"})
            assert check_tmp.is_error
            cats = _parse_tool_json(await session.call_tool("get_categories", {}))
            assert "Temp Category" not in {
                c["category_name"] for c in cats["categories"]
            }

            # Schema-level validation (negative price on add_product_with_variants)
            bad_price = await session.call_tool(
                "add_product_with_variants",
                {
                    "product_name": "Invalid Mouse",
                    "category_name": "Electronics",
                    "variants": [
                        {
                            "sku": "BAD-001",
                            "price": -50,
                            "initial_quantity": 10,
                        }
                    ],
                },
            )
            assert bad_price.is_error

    asyncio.run(_run())

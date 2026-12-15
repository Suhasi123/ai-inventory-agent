
"""Tests for the Grok orchestrator and MCP tool loop."""

import asyncio
import ast
from pathlib import Path
import sys

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.mcp_client import MCPClientError, MCPClientManager
from app.ai.orchestrator import (
    InventoryOrchestrator,
    MissingAPIKeyError,
    convert_mcp_tools_to_xai,
)


def tool_response(name: str, arguments: dict, call_id: str = "call-1"):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": __import__("json").dumps(arguments),
                    },
                }],
            }
        }]
    }


def text_response(text: str):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": text,
                "tool_calls": [],
            }
        }]
    }


def test_ai_and_api_have_no_direct_db_imports():
    checked_files = [
        BACKEND_ROOT / "app" / "ai" / "mcp_client.py",
        BACKEND_ROOT / "app" / "ai" / "orchestrator.py",
        BACKEND_ROOT / "app" / "api" / "routes.py",
        BACKEND_ROOT / "app" / "main.py",
    ]

    for file_path in checked_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3")
                    assert not alias.name.startswith("app.db")
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3")
                assert not node.module.startswith("app.db")


def test_mcp_client_lifecycle_and_grok_tool_loop(tmp_path: Path):
    async def run():
        client = MCPClientManager(db_path=tmp_path / "orchestrator.db")
        assert not client.is_connected

        await client.start()
        try:
            assert client.is_connected
            assert len(client.tools) == 6

            grok_tools = convert_mcp_tools_to_xai(client.tools)
            assert len(grok_tools) == 6
            assert all(item["type"] == "function" for item in grok_tools)

            calls = {"count": 0}

            async def fake_generate(payload):
                calls["count"] += 1
                messages = payload["messages"]
                last = messages[-1]

                if calls["count"] == 1:
                    return tool_response("get_categories", {})

                if calls["count"] == 2:
                    assert last["role"] == "tool"
                    assert "Electronics" in last["content"]
                    return tool_response(
                        "search_products",
                        {"category": "Electronics", "stock_filter": "available"},
                        "call-2",
                    )

                if calls["count"] == 3:
                    assert last["role"] == "tool"
                    assert "LAP-001" in last["content"]
                    return text_response("Available Electronics products include LAP-001.")

                if calls["count"] == 4:
                    assert any(
                        item.get("role") == "assistant"
                        and (item.get("content") or "").startswith("Available Electronics")
                        for item in messages
                    )
                    return tool_response(
                        "update_stock_by_sku",
                        {"sku": "LAP-001", "quantity": 25},
                        "call-3",
                    )

                if calls["count"] == 5:
                    assert last["role"] == "tool"
                    assert '"quantity": 25' in last["content"]
                    return text_response("Updated LAP-001 stock to 25 units.")

                raise AssertionError("Unexpected model call")

            orchestrator = InventoryOrchestrator(
                mcp_client=client,
                api_key="test-key",
                generate_fn=fake_generate,
            )

            first = await orchestrator.chat(
                "List available products in Electronics.",
                session_id="test-session",
            )
            assert first.session_id == "test-session"
            assert [item.name for item in first.tools_used] == [
                "get_categories",
                "search_products",
            ]
            assert first.inventory_mutated is False
            assert "LAP-001" in first.reply

            second = await orchestrator.chat(
                "Update LAP-001 quantity to 25.",
                session_id="test-session",
            )
            assert [item.name for item in second.tools_used] == [
                "update_stock_by_sku"
            ]
            assert second.inventory_mutated is True
            assert "25" in second.reply

            verification = await client.call_tool(
                "get_product_by_sku", {"sku": "LAP-001"}
            )
            assert verification.data["product"]["quantity"] == 25

            await orchestrator.reset_session("test-session")
            assert await orchestrator.get_session_length("test-session") == 0

        finally:
            await client.shutdown()

        assert not client.is_connected
        with pytest.raises(MCPClientError):
            await client.call_tool("get_categories", {})

    asyncio.run(run())


def test_loop_limit_and_missing_api_key(tmp_path: Path):
    async def run():
        async with MCPClientManager(
            db_path=tmp_path / "loop.db"
        ) as client:
            no_key = InventoryOrchestrator(client, api_key="")
            with pytest.raises(MissingAPIKeyError):
                await no_key.chat("List categories")

            count = {"value": 0}

            async def endless_tools(payload):
                count["value"] += 1
                return tool_response("get_categories", {})

            orchestrator = InventoryOrchestrator(
                client,
                api_key="test-key",
                max_tool_iterations=3,
                generate_fn=endless_tools,
            )

            result = await orchestrator.chat("Keep calling tools")
            assert count["value"] == 3
            assert len(result.tools_used) == 3
            assert "maximum number of tool steps" in result.reply.lower()

    asyncio.run(run())

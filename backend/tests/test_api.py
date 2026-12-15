
"""FastAPI tests using mocked Grok responses and a real MCP server."""

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.orchestrator import GrokServiceError
from app.main import create_app


def tool_response(name: str, arguments: dict):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "test-call",
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(arguments),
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


def test_fastapi_health_summary_chat_and_reset(tmp_path: Path):
    async def fake_grok(payload):
        messages = payload["messages"]
        last = messages[-1]

        if last["role"] == "tool":
            result = json.loads(last["content"])

            if (
                "product" in result
                and "quantity" in result["product"]
                and result.get("status") != "error"
            ):
                product = result["product"]
                return text_response(
                    f"Stock updated. Current quantity: {product['quantity']}."
                )

            if "variants" in result and result.get("status") != "error":
                sku = result["variants"][0]["sku"]
                return text_response(f"Added Wireless Mouse with SKU {sku}.")

            return text_response("Inventory request completed.")

        user_text = last.get("content", "")

        if "LAP-001 to 25" in user_text:
            return tool_response(
                "update_stock_by_sku",
                {"sku": "LAP-001", "quantity": 25},
            )

        if "Wireless Mouse" in user_text:
            return tool_response(
                "add_product_with_variants",
                {
                    "product_name": "Wireless Mouse",
                    "category_name": "Electronics",
                    "variants": [{
                        "sku": "MOU-101",
                        "price": 1799,
                        "initial_quantity": 50,
                    }],
                },
            )

        return text_response("How can I help with inventory?")

    app = create_app(
        db_path=tmp_path / "api_test.db",
        api_key="test-key",
        model_name="grok-4.7",
        generate_fn=fake_grok,
    )

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        health_data = health.json()
        assert health_data["status"] == "ok"
        assert health_data["mcp_connected"] is True
        assert health_data["xai_configured"] is True
        assert len(health_data["discovered_tools"]) == 6

        summary_before = client.get("/api/inventory/summary")
        assert summary_before.status_code == 200
        before = summary_before.json()
        assert before["total_categories"] == 4
        assert before["total_variants"] == 14
        assert before["available_count"] == 7
        assert before["low_stock_count"] == 4
        assert before["out_of_stock_count"] == 3
        initial_units = before["total_units"]

        chat1 = client.post(
            "/api/chat",
            json={
                "session_id": "demo-session",
                "message": "Update the stock quantity of SKU LAP-001 to 25.",
            },
        )
        assert chat1.status_code == 200
        data1 = chat1.json()
        assert data1["inventory_mutated"] is True
        assert data1["tools_used"][0]["name"] == "update_stock_by_sku"
        assert "25" in data1["reply"]

        chat2 = client.post(
            "/api/chat",
            json={
                "session_id": "demo-session",
                "message": (
                    "Add a Wireless Mouse under Electronics with "
                    "SKU MOU-101, price 1799, and stock quantity 50."
                ),
            },
        )
        assert chat2.status_code == 200
        data2 = chat2.json()
        assert data2["inventory_mutated"] is True
        assert data2["tools_used"][0]["name"] == "add_product_with_variants"

        summary_after = client.get("/api/inventory/summary")
        assert summary_after.status_code == 200
        after = summary_after.json()
        assert after["total_variants"] == 15
        assert after["available_count"] == 8
        assert after["total_units"] == initial_units + 63

        blank = client.post("/api/chat", json={"message": "   "})
        assert blank.status_code == 422

        reset = client.post(
            "/api/chat/reset",
            json={"session_id": "demo-session"},
        )
        assert reset.status_code == 200
        assert reset.json() == {
            "status": "ok",
            "session_id": "demo-session",
        }


def test_missing_api_key_and_grok_error_responses(tmp_path: Path):
    app_no_key = create_app(
        db_path=tmp_path / "no_key.db",
        api_key="",
    )

    with TestClient(app_no_key) as client:
        health = client.get("/api/health").json()
        assert health["mcp_connected"] is True
        assert health["xai_configured"] is False

        response = client.post(
            "/api/chat",
            json={"message": "Show categories"},
        )
        assert response.status_code == 503
        assert "XAI_API_KEY" in response.json()["detail"]

    async def failing_grok(payload):
        raise GrokServiceError("Upstream xAI API failure")

    app_error = create_app(
        db_path=tmp_path / "error.db",
        api_key="test-key",
        generate_fn=failing_grok,
    )

    with TestClient(app_error) as client:
        response = client.post(
            "/api/chat",
            json={"message": "Show categories"},
        )
        assert response.status_code == 502
        assert "xAI API failure" in response.json()["detail"]

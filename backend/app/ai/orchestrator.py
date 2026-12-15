
"""Grok orchestrator using xAI Chat Completions and MCP inventory tools."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import logging
from typing import Any, Awaitable, Callable
from uuid import uuid4

import httpx
from mcp import Tool

from app.ai.mcp_client import MCPClientError, MCPClientManager
from app.ai.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

DEFAULT_XAI_BASE_URL = "https://api.x.ai/v1"
MUTATING_TOOLS = frozenset({
    "update_stock_by_sku",
    "add_product_with_variants",
})
MAX_HISTORY_TURNS = 12

GenerateResponseFn = Callable[
    [dict[str, Any]], Awaitable[dict[str, Any]]
]
# Backward-compatible alias for any existing test imports.
GenerateContentFn = GenerateResponseFn


class OrchestratorError(Exception):
    pass


class MissingAPIKeyError(OrchestratorError):
    pass


class GrokServiceError(OrchestratorError):
    pass


@dataclass(slots=True)
class ToolCallTrace:
    name: str
    arguments: dict[str, Any]
    is_error: bool
    result: dict[str, Any]


@dataclass(slots=True)
class OrchestratorResult:
    session_id: str
    reply: str
    tools_used: list[ToolCallTrace] = field(default_factory=list)
    inventory_mutated: bool = False


def convert_mcp_tools_to_xai(
    mcp_tools: list[Tool],
) -> list[dict[str, Any]]:
    """Convert discovered MCP tools to xAI function declarations."""
    result = []

    for tool in mcp_tools:
        schema = dict(
            tool.input_schema or {
                "type": "object",
                "properties": {},
            }
        )

        result.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": schema,
            },
        })

    return result


def _parse_arguments(raw: Any) -> tuple[dict[str, Any], str | None]:
    if isinstance(raw, dict):
        return raw, None

    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed, None
            return {}, "Tool arguments must be a JSON object."
        except json.JSONDecodeError as exc:
            return {}, f"Invalid tool arguments: {exc}"

    return {}, "Unsupported tool arguments."


def _trim_history(
    history: list[dict[str, Any]],
    max_turns: int = MAX_HISTORY_TURNS,
) -> list[dict[str, Any]]:
    user_indices = [
        i for i, item in enumerate(history)
        if item.get("role") == "user"
    ]

    if len(user_indices) <= max_turns:
        return list(history)

    return list(history[user_indices[-max_turns]:])


class InventoryOrchestrator:
    """Coordinates Grok function calling with the MCP inventory client."""

    def __init__(
        self,
        mcp_client: MCPClientManager,
        api_key: str,
        model_name: str = "grok-4",
        base_url: str = DEFAULT_XAI_BASE_URL,
        max_tool_iterations: int = 6,
        generate_fn: GenerateResponseFn | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._mcp_client = mcp_client
        self._api_key = api_key.strip()
        self._model_name = model_name
        self._base_url = (base_url or DEFAULT_XAI_BASE_URL).rstrip("/")
        self._max_tool_iterations = max_tool_iterations
        self._generate_fn = generate_fn
        self._timeout_seconds = timeout_seconds
        self._sessions: dict[str, list[dict[str, Any]]] = {}
        self._sessions_lock = asyncio.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key) or self._generate_fn is not None

    async def reset_session(self, session_id: str) -> None:
        async with self._sessions_lock:
            self._sessions.pop(session_id, None)

    async def get_session_length(self, session_id: str) -> int:
        async with self._sessions_lock:
            return len(self._sessions.get(session_id, []))

    async def _call_xai(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if self._generate_fn is not None:
            return await self._generate_fn(payload)

        if not self._api_key:
            raise MissingAPIKeyError(
                "XAI_API_KEY is not configured. Add it to your .env file."
            )

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds
            ) as client:
                response = await client.post(
                    url,
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()

            if not isinstance(data, dict):
                raise GrokServiceError(
                    "Unexpected response received from xAI."
                )

            return data

        except httpx.HTTPStatusError as exc:
            logger.error(
                "xAI API HTTP error: status=%s, response=%s",
                exc.response.status_code,
                exc.response.text[:2000],
            )

            raise GrokServiceError(
                f"xAI API request failed: HTTP {exc.response.status_code}. "
                f"Details: {exc.response.text[:2000]}"
            ) from exc

        except httpx.RequestError as exc:
            logger.exception("xAI connection error")
            raise GrokServiceError(
                f"Could not connect to xAI: {exc}"
            ) from exc

    async def chat(
        self,
        message: str,
        session_id: str | None = None,
    ) -> OrchestratorResult:
        clean_message = message.strip()

        if not clean_message:
            raise ValueError("Message cannot be empty.")

        if not self._mcp_client.is_connected:
            raise MCPClientError(
                "Inventory MCP server is not connected."
            )

        if not self.is_configured:
            raise MissingAPIKeyError(
                "XAI_API_KEY is not configured."
            )

        active_session_id = (
            (session_id or "").strip() or str(uuid4())
        )

        async with self._sessions_lock:
            prior_history = list(
                self._sessions.get(active_session_id, [])
            )

        messages = prior_history + [
            {"role": "user", "content": clean_message}
        ]

        tools = convert_mcp_tools_to_xai(self._mcp_client.tools)
        traces: list[ToolCallTrace] = []
        inventory_mutated = False

        for _ in range(self._max_tool_iterations):
            payload = {
                "model": self._model_name,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    *messages,
                ],
                "tools": tools,
                "tool_choice": "auto",
                "parallel_tool_calls": False,
                "temperature": 0.1,
            }

            response = await self._call_xai(payload)

            choices = response.get("choices") or []
            if not choices:
                raise GrokServiceError(
                    "xAI returned no response choices."
                )

            assistant_message = choices[0].get("message") or {}
            tool_calls = assistant_message.get("tool_calls") or []

            if not tool_calls:
                reply = str(
                    assistant_message.get("content") or ""
                ).strip()

                if not reply:
                    reply = (
                        "I could not generate a response. "
                        "Please try again."
                    )

                messages.append({
                    "role": "assistant",
                    "content": reply,
                })

                async with self._sessions_lock:
                    self._sessions[active_session_id] = (
                        _trim_history(messages)
                    )

                return OrchestratorResult(
                    session_id=active_session_id,
                    reply=reply,
                    tools_used=traces,
                    inventory_mutated=inventory_mutated,
                )

            # Preserve the assistant's tool-call message before tool outputs.
            messages.append(assistant_message)

            for tool_call in tool_calls:
                call_id = str(tool_call.get("id", ""))
                function = tool_call.get("function") or {}
                tool_name = str(function.get("name", ""))

                arguments, parse_error = _parse_arguments(
                    function.get("arguments", "{}")
                )

                if parse_error:
                    result_data = {
                        "status": "error",
                        "message": parse_error,
                    }
                    is_error = True
                elif tool_name not in self._mcp_client.tool_names():
                    result_data = {
                        "status": "error",
                        "message": f"Unknown MCP tool: {tool_name}",
                    }
                    is_error = True
                else:
                    try:
                        tool_result = await self._mcp_client.call_tool(
                            tool_name,
                            arguments,
                        )
                        result_data = tool_result.data
                        is_error = tool_result.is_error
                    except MCPClientError as exc:
                        result_data = {
                            "status": "error",
                            "message": str(exc),
                        }
                        is_error = True

                traces.append(ToolCallTrace(
                    name=tool_name,
                    arguments=arguments,
                    is_error=is_error,
                    result=result_data,
                ))

                if not is_error and tool_name in MUTATING_TOOLS:
                    inventory_mutated = True

                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": json.dumps(
                        result_data,
                        default=str,
                    ),
                })

        fallback = (
            "I reached the maximum number of tool steps allowed "
            "for this request. Please split your request and try again."
        )

        async with self._sessions_lock:
            self._sessions[active_session_id] = _trim_history(messages)

        return OrchestratorResult(
            session_id=active_session_id,
            reply=fallback,
            tools_used=traces,
            inventory_mutated=inventory_mutated,
        )


async def fetch_inventory_summary(
    mcp_client: MCPClientManager,
) -> dict[str, Any]:
    """Compute dashboard summary metrics using MCP tools only."""

    categories_res = await mcp_client.call_tool(
        "get_categories", {}
    )
    if categories_res.is_error:
        raise MCPClientError(
            categories_res.data.get(
                "message", "Failed to fetch categories."
            )
        )

    products_res = await mcp_client.call_tool(
        "search_products", {"limit": 200}
    )
    if products_res.is_error:
        raise MCPClientError(
            products_res.data.get(
                "message", "Failed to fetch inventory."
            )
        )

    categories = categories_res.data.get("categories", [])
    items = products_res.data.get("items", [])

    return {
        "total_categories": len(categories),
        "total_products": sum(
            int(cat.get("product_count", 0))
            for cat in categories
        ),
        "total_variants": len(items),
        "total_units": sum(
            int(item.get("quantity", 0))
            for item in items
        ),
        "available_count": sum(
            item.get("stock_status") == "available"
            for item in items
        ),
        "low_stock_count": sum(
            item.get("stock_status") == "low_stock"
            for item in items
        ),
        "out_of_stock_count": sum(
            item.get("stock_status") == "out_of_stock"
            for item in items
        ),
        "categories": categories,
    }

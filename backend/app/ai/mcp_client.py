"""Practical MCP stdio client lifecycle manager for the FastAPI backend."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import sys
from typing import Any

from mcp import ClientSession, StdioServerParameters, Tool
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


class MCPClientError(Exception):
    """Raised when the MCP client cannot initialize, connect, or execute a tool."""


@dataclass(slots=True)
class MCPToolResult:
    """Structured result returned from executing an MCP tool."""

    name: str
    arguments: dict[str, Any]
    is_error: bool
    data: dict[str, Any]
    raw_text: str


def _parse_mcp_payload(raw_text: str, is_error: bool) -> dict[str, Any]:
    """Decode JSON text from an MCP tool response, stripping FastMCP error prefixes."""
    candidate = raw_text.strip()
    if is_error and candidate and not candidate.startswith("{"):
        brace_idx = candidate.find("{")
        if brace_idx != -1:
            candidate = candidate[brace_idx:]
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
        return {"status": "error" if is_error else "ok", "value": parsed}
    except json.JSONDecodeError:
        return {
            "status": "error" if is_error else "ok",
            "message": raw_text,
        }


class MCPClientManager:
    """Manages the lifecycle of the stdio MCP server subprocess and ClientSession."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        server_command: str | None = None,
        server_args: list[str] | None = None,
        tool_timeout_seconds: float = 20.0,
    ) -> None:
        self._db_path = Path(db_path) if db_path is not None else None
        self._server_command = server_command or sys.executable
        if server_args is not None:
            self._server_args = list(server_args)
        else:
            args = ["-m", "app.mcp_server.server"]
            if self._db_path is not None:
                args.extend(["--db-path", str(self._db_path)])
            self._server_args = args

        self._tool_timeout_seconds = tool_timeout_seconds
        self._exit_stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._tools: list[Tool] = []
        self._connected = False
        self._call_lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        """Whether an initialized MCP ClientSession is currently active."""
        return self._connected and self._session is not None

    @property
    def tools(self) -> list[Tool]:
        """Return the cached list of MCP tools discovered on startup."""
        return list(self._tools)

    def tool_names(self) -> list[str]:
        """Return discovered MCP tool names."""
        return [tool.name for tool in self._tools]

    async def start(self) -> None:
        """Spawn the MCP server over stdio, initialize the session, and discover tools."""
        if self._connected:
            return

        stack = AsyncExitStack()
        try:
            server_params = StdioServerParameters(
                command=self._server_command,
                args=self._server_args,
                cwd=str(BACKEND_ROOT),
            )
            read_stream, write_stream = await stack.enter_async_context(
                stdio_client(server_params)
            )
            session = await stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await session.initialize()
            tools_result = await session.list_tools()

            self._exit_stack = stack
            self._session = session
            self._tools = list(tools_result.tools)
            self._connected = True
            logger.info(
                "MCP client initialized with %d tools: %s",
                len(self._tools),
                [tool.name for tool in self._tools],
            )
        except Exception as exc:
            await stack.aclose()
            self._exit_stack = None
            self._session = None
            self._tools = []
            self._connected = False
            raise MCPClientError(f"Failed to start MCP client session: {exc}") from exc

    async def shutdown(self) -> None:
        """Gracefully close the MCP session and terminate the stdio subprocess."""
        stack = self._exit_stack
        self._exit_stack = None
        self._session = None
        self._tools = []
        self._connected = False

        if stack is not None:
            try:
                await stack.aclose()
            except Exception as exc:
                logger.warning("Error while closing MCP client session: %s", exc)
            else:
                logger.info("MCP client session shut down cleanly.")

    async def __aenter__(self) -> MCPClientManager:
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.shutdown()

    async def refresh_tools(self) -> list[Tool]:
        """Re-fetch the available tools from the active MCP session."""
        if not self.is_connected or self._session is None:
            raise MCPClientError("MCP client is not connected.")
        async with self._call_lock:
            result = await self._session.list_tools()
            self._tools = list(result.tools)
            return list(self._tools)

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> MCPToolResult:
        """Invoke an MCP tool over stdio and return its structured JSON result."""
        if not self.is_connected or self._session is None:
            raise MCPClientError("MCP client is not connected.")

        args = arguments or {}
        async with self._call_lock:
            try:
                result = await asyncio.wait_for(
                    self._session.call_tool(name, args),
                    timeout=self._tool_timeout_seconds,
                )
            except TimeoutError as exc:
                raise MCPClientError(
                    f"MCP tool '{name}' timed out after {self._tool_timeout_seconds}s."
                ) from exc
            except Exception as exc:
                raise MCPClientError(
                    f"Failed executing MCP tool '{name}': {exc}"
                ) from exc

        raw_text = ""
        if result.content:
            first_block = result.content[0]
            raw_text = getattr(first_block, "text", str(first_block))

        is_error = bool(result.is_error)
        parsed = _parse_mcp_payload(raw_text, is_error=is_error)
        return MCPToolResult(
            name=name,
            arguments=args,
            is_error=is_error,
            data=parsed,
            raw_text=raw_text,
        )

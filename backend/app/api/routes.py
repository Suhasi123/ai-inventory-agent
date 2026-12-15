"""REST API routes connecting the frontend to Gemini + MCP."""

from fastapi import APIRouter, HTTPException, Request, status

from app.ai.mcp_client import MCPClientError, MCPClientManager
from app.ai.orchestrator import (
    GrokServiceError,
    InventoryOrchestrator,
    MissingAPIKeyError,
    fetch_inventory_summary,
)
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    InventorySummaryResponse,
    ResetChatRequest,
    ResetChatResponse,
    ToolCallSummary,
)

router = APIRouter(prefix="/api", tags=["inventory-agent"])


def _get_mcp_client(request: Request) -> MCPClientManager:
    return request.app.state.mcp_client


def _get_orchestrator(request: Request) -> InventoryOrchestrator:
    return request.app.state.orchestrator


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request) -> HealthResponse:
    """Report MCP connection state, discovered tools, and Gemini readiness."""
    mcp_client = _get_mcp_client(request)
    orchestrator = _get_orchestrator(request)
    mcp_connected = mcp_client.is_connected
    return HealthResponse(
        status="ok" if mcp_connected else "degraded",
        mcp_connected=mcp_connected,
        discovered_tools=mcp_client.tool_names(),
        xai_configured=orchestrator.is_configured,
        model=request.app.state.model_name,
    )


@router.get("/inventory/summary", response_model=InventorySummaryResponse)
async def inventory_summary(request: Request) -> InventorySummaryResponse:
    """Return live inventory KPIs computed strictly through MCP tools."""
    mcp_client = _get_mcp_client(request)
    try:
        summary = await fetch_inventory_summary(mcp_client)
    except MCPClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return InventorySummaryResponse(**summary)


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(payload: ChatRequest, request: Request) -> ChatResponse:
    """Process a natural-language inventory message via Gemini and MCP tools."""
    orchestrator = _get_orchestrator(request)
    try:
        result = await orchestrator.chat(
            message=payload.message,
            session_id=payload.session_id,
        )
    except MissingAPIKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except MCPClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GrokServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return ChatResponse(
        session_id=result.session_id,
        reply=result.reply,
        tools_used=[
            ToolCallSummary(
                name=trace.name,
                arguments=trace.arguments,
                is_error=trace.is_error,
                result=trace.result,
            )
            for trace in result.tools_used
        ],
        inventory_mutated=result.inventory_mutated,
    )


@router.post("/chat/reset", response_model=ResetChatResponse)
async def reset_chat(payload: ResetChatRequest, request: Request) -> ResetChatResponse:
    """Clear stored conversation history for the given session_id."""
    orchestrator = _get_orchestrator(request)
    await orchestrator.reset_session(payload.session_id)
    return ResetChatResponse(status="ok", session_id=payload.session_id)

"""Pydantic request and response models for the FastAPI REST API."""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """User message sent to the AI inventory chat endpoint."""

    message: str = Field(..., min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=128)

    @field_validator("message")
    @classmethod
    def _validate_non_blank_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message cannot be empty or whitespace only.")
        return stripped


class ToolCallSummary(BaseModel):
    """Summary of an MCP tool execution performed during a chat turn."""

    name: str
    arguments: dict[str, Any]
    is_error: bool
    result: dict[str, Any]


class ChatResponse(BaseModel):
    """Assistant reply and MCP tool execution metadata."""

    session_id: str
    reply: str
    tools_used: list[ToolCallSummary] = Field(default_factory=list)
    inventory_mutated: bool = False


class ResetChatRequest(BaseModel):
    """Request to clear conversation history for a chat session."""

    session_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("session_id")
    @classmethod
    def _validate_session_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("session_id cannot be empty.")
        return stripped


class ResetChatResponse(BaseModel):
    """Confirmation that a chat session was reset."""

    status: str
    session_id: str


class HealthResponse(BaseModel):
    """Backend health, MCP connectivity, and LLM configuration status."""

    status: str
    mcp_connected: bool
    discovered_tools: list[str]
    xai_configured: bool
    model: str


class CategorySummary(BaseModel):
    """Category breakdown returned in the inventory summary."""

    category_id: int
    category_name: str
    product_count: int
    variant_count: int


class InventorySummaryResponse(BaseModel):
    """Aggregated inventory KPIs fetched strictly via MCP tools."""

    total_categories: int
    total_products: int
    total_variants: int
    total_units: int
    available_count: int
    low_stock_count: int
    out_of_stock_count: int
    categories: list[CategorySummary]

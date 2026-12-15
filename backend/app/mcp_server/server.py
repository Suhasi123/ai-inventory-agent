"""Custom MCP server exposing inventory management operations via stdio."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys
from typing import Literal

from pydantic import BaseModel, Field

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import (  # noqa: E402
    InventoryError,
    add_product_with_variants as repo_add_product_with_variants,
    get_low_and_out_of_stock_products as repo_get_low_and_out_of_stock_products,
    get_product_by_sku as repo_get_product_by_sku,
    list_categories as repo_list_categories,
    search_products as repo_search_products,
    seed_database,
    update_stock_by_sku as repo_update_stock_by_sku,
)

# Strictly log to stderr so stdout remains clean for MCP stdio JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("inventory-mcp-server")

_CONFIGURED_DB_PATH: Path | None = None

mcp = MCPServer(
    name="inventory-management-server",
    instructions=(
        "Inventory management MCP server backed by SQLite. "
        "Use these tools to inspect categories, search products, check low/out-of-stock "
        "items, look up SKUs, update stock quantities, and add products with variants."
    ),
)


class VariantInput(BaseModel):
    """Input schema for creating a product variant and its initial inventory row."""

    sku: str = Field(
        ...,
        min_length=1,
        description="Unique SKU identifier (e.g., 'MOU-101').",
    )
    variant_name: str = Field(
        default="Standard",
        min_length=1,
        description="Variant descriptor such as color, capacity, or model (default 'Standard').",
    )
    price: float = Field(
        ...,
        ge=0,
        description="Unit price (must be >= 0).",
    )
    initial_quantity: int = Field(
        ...,
        ge=0,
        description="Initial stock quantity on hand (must be >= 0).",
    )
    reorder_level: int = Field(
        default=5,
        ge=0,
        description="Threshold at or below which stock is considered low_stock (default 5).",
    )


def _active_db_path() -> Path:
    """Resolve the active SQLite database path for MCP tool calls."""
    if _CONFIGURED_DB_PATH is not None:
        return _CONFIGURED_DB_PATH
    return get_settings().db_path


def _raise_tool_error(error_type: str, message: str) -> None:
    """Raise a structured MCP ToolError so clients receive isError=True and JSON details."""
    payload = json.dumps(
        {
            "status": "error",
            "error_type": error_type,
            "message": message,
        }
    )
    raise ToolError(payload)


@mcp.tool()
def search_products(
    query: str | None = None,
    category: str | None = None,
    stock_filter: Literal["all", "available", "low_stock", "out_of_stock"] = "all",
    limit: int = 50,
) -> dict:
    """Search inventory products by name, variant, SKU, category, and stock status.

    Stock status definitions:
    - available: quantity > reorder_level
    - low_stock: 0 < quantity <= reorder_level
    - out_of_stock: quantity = 0
    """
    try:
        items = repo_search_products(
            query=query,
            category=category,
            stock_filter=stock_filter,
            limit=limit,
            db_path=_active_db_path(),
        )
    except InventoryError as exc:
        _raise_tool_error(type(exc).__name__, str(exc))

    return {
        "status": "ok",
        "count": len(items),
        "filters": {
            "query": query,
            "category": category,
            "stock_filter": stock_filter,
        },
        "items": items,
    }


@mcp.tool()
def get_low_and_out_of_stock_products(
    status_filter: Literal["all", "low_stock", "out_of_stock"] = "all",
) -> dict:
    """Retrieve low-stock (0 < quantity <= reorder_level) and out-of-stock (quantity = 0) items."""
    try:
        result = repo_get_low_and_out_of_stock_products(
            status_filter=status_filter,
            db_path=_active_db_path(),
        )
    except InventoryError as exc:
        _raise_tool_error(type(exc).__name__, str(exc))

    return {
        "status": "ok",
        "status_filter": status_filter,
        "summary": result["summary"],
        "items": result["items"],
    }


@mcp.tool()
def get_product_by_sku(sku: str) -> dict:
    """Retrieve product details, price, stock quantity, reorder level, and status by SKU."""
    try:
        product = repo_get_product_by_sku(sku=sku, db_path=_active_db_path())
    except InventoryError as exc:
        _raise_tool_error(type(exc).__name__, str(exc))

    if product is None:
        _raise_tool_error("NotFoundError", f"SKU '{sku.strip().upper()}' was not found.")

    return {
        "status": "ok",
        "product": product,
    }


@mcp.tool()
def update_stock_by_sku(
    sku: str,
    quantity: int,
    mode: Literal["set", "adjust"] = "set",
) -> dict:
    """Update stock quantity for an SKU and return the verified database record.

    Defaults to mode='set' (sets exact stock quantity).
    Use mode='adjust' to apply a signed relative delta (e.g., +10 or -3).
    Negative resulting quantities are always rejected.
    """
    try:
        result = repo_update_stock_by_sku(
            sku=sku,
            quantity=quantity,
            mode=mode,
            db_path=_active_db_path(),
        )
    except InventoryError as exc:
        _raise_tool_error(type(exc).__name__, str(exc))

    return {
        "status": "ok",
        "mode": mode,
        "previous_quantity": result["previous_quantity"],
        "product": result["product"],
    }


@mcp.tool()
def add_product_with_variants(
    product_name: str,
    category_name: str,
    variants: list[VariantInput],
    description: str = "",
) -> dict:
    """Add a new product with one or more variants and initial inventory in one transaction.

    Reuses an existing category (case-insensitive) or creates it if new, then verifies
    and returns the persisted product and variant records from SQLite.
    """
    variant_dicts = [variant.model_dump() for variant in variants]
    try:
        created = repo_add_product_with_variants(
            product_name=product_name,
            category_name=category_name,
            variants=variant_dicts,
            description=description,
            db_path=_active_db_path(),
        )
    except InventoryError as exc:
        _raise_tool_error(type(exc).__name__, str(exc))

    return {
        "status": "ok",
        "product": created["product"],
        "variants": created["variants"],
    }


@mcp.tool()
def get_categories() -> dict:
    """Retrieve all available product categories with product and variant counts."""
    categories = repo_list_categories(db_path=_active_db_path())
    return {
        "status": "ok",
        "count": len(categories),
        "categories": categories,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inventory Management MCP Server")
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional override path for the SQLite inventory database.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Initialize/seed the database idempotently and start the MCP stdio server."""
    global _CONFIGURED_DB_PATH
    args = _parse_args(argv)
    if args.db_path is not None:
        _CONFIGURED_DB_PATH = args.db_path

    db_path = _active_db_path()
    seeded = seed_database(db_path)
    logger.info(
        "Inventory MCP server starting (db=%s, initial_seed=%s)",
        db_path,
        seeded,
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

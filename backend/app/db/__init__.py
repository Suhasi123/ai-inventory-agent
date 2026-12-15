"""Database package exports."""

from app.db.connection import db_session, get_connection, transaction
from app.db.repository import (
    DuplicateSKUError,
    InsufficientStockError,
    InventoryError,
    NotFoundError,
    ValidationError,
    add_product_with_variants,
    compute_stock_status,
    get_low_and_out_of_stock_products,
    get_product_by_sku,
    list_categories,
    search_products,
    update_stock_by_sku,
)
from app.db.schema import init_db
from app.db.seed import seed_database

__all__ = [
    "DuplicateSKUError",
    "InsufficientStockError",
    "InventoryError",
    "NotFoundError",
    "ValidationError",
    "add_product_with_variants",
    "compute_stock_status",
    "db_session",
    "get_connection",
    "get_low_and_out_of_stock_products",
    "get_product_by_sku",
    "init_db",
    "list_categories",
    "search_products",
    "seed_database",
    "transaction",
    "update_stock_by_sku",
]

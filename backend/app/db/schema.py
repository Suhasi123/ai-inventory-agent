"""SQLite schema definition and initialization."""

from pathlib import Path

from app.db.connection import db_session

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS categories (
        category_id INTEGER PRIMARY KEY AUTOINCREMENT,
        category_name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        CHECK (LENGTH(TRIM(category_name)) > 0)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS products (
        product_id INTEGER PRIMARY KEY AUTOINCREMENT,
        category_id INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE RESTRICT,
        CHECK (LENGTH(TRIM(product_name)) > 0)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS product_variants (
        variant_id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        sku TEXT NOT NULL UNIQUE COLLATE NOCASE,
        variant_name TEXT NOT NULL,
        price REAL NOT NULL,
        FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE,
        CHECK (LENGTH(TRIM(sku)) > 0),
        CHECK (LENGTH(TRIM(variant_name)) > 0),
        CHECK (price >= 0)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS inventory (
        inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
        variant_id INTEGER NOT NULL UNIQUE,
        quantity INTEGER NOT NULL,
        reorder_level INTEGER NOT NULL DEFAULT 5,
        FOREIGN KEY (variant_id) REFERENCES product_variants(variant_id) ON DELETE CASCADE,
        CHECK (quantity >= 0),
        CHECK (reorder_level >= 0)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_products_category_id ON products(category_id);",
    "CREATE INDEX IF NOT EXISTS idx_products_name ON products(product_name COLLATE NOCASE);",
    "CREATE INDEX IF NOT EXISTS idx_variants_product_id ON product_variants(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_inventory_quantity ON inventory(quantity);",
)


def init_db(db_path: Path | str | None = None) -> None:
    """Create database tables and indexes if they do not already exist."""
    with db_session(db_path, write=True) as conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)

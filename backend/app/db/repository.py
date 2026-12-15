"""Transactional SQLite repository functions for inventory management."""

from pathlib import Path
import sqlite3
from typing import Literal

from app.db.connection import db_session

StockStatus = Literal["available", "low_stock", "out_of_stock"]
StockFilter = Literal["all", "available", "low_stock", "out_of_stock"]
LowStockFilter = Literal["all", "low_stock", "out_of_stock"]
UpdateMode = Literal["set", "adjust"]


class InventoryError(Exception):
    """Base error for inventory repository operations."""


class ValidationError(InventoryError):
    """Raised when input parameters fail domain validation."""


class NotFoundError(InventoryError):
    """Raised when a requested entity does not exist."""


class DuplicateSKUError(InventoryError):
    """Raised when attempting to create a variant with an existing or duplicate SKU."""


class InsufficientStockError(InventoryError):
    """Raised when a stock update would produce a negative quantity."""


_BASE_ITEM_SELECT = """
SELECT
    p.product_id,
    p.product_name,
    p.description,
    c.category_id,
    c.category_name,
    pv.variant_id,
    pv.variant_name,
    pv.sku,
    pv.price,
    i.inventory_id,
    i.quantity,
    i.reorder_level,
    CASE
        WHEN i.quantity = 0 THEN 'out_of_stock'
        WHEN i.quantity <= i.reorder_level THEN 'low_stock'
        ELSE 'available'
    END AS stock_status
FROM inventory i
JOIN product_variants pv ON pv.variant_id = i.variant_id
JOIN products p ON p.product_id = pv.product_id
JOIN categories c ON c.category_id = p.category_id
"""


def compute_stock_status(quantity: int, reorder_level: int) -> StockStatus:
    """Compute stock status consistently with database queries."""
    if quantity == 0:
        return "out_of_stock"
    if quantity <= reorder_level:
        return "low_stock"
    return "available"


def _escape_like(value: str) -> str:
    """Escape SQLite LIKE wildcards using backslash as escape character."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_sku(sku: str) -> str:
    """Trim and uppercase an SKU string, rejecting blank values."""
    if not isinstance(sku, str) or not sku.strip():
        raise ValidationError("SKU must be a non-empty string.")
    return sku.strip().upper()


def _require_non_empty(value: str, field_name: str) -> str:
    """Ensure a string field is non-empty after stripping whitespace."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _require_int(value: int, field_name: str) -> int:
    """Ensure a numeric field is a genuine int (not a bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer.")
    return value


def _row_to_item(row: sqlite3.Row) -> dict:
    """Convert a joined inventory SQLite row into a plain dictionary."""
    return {
        "product_id": row["product_id"],
        "product_name": row["product_name"],
        "description": row["description"],
        "category_id": row["category_id"],
        "category_name": row["category_name"],
        "variant_id": row["variant_id"],
        "variant_name": row["variant_name"],
        "sku": row["sku"],
        "price": float(row["price"]),
        "inventory_id": row["inventory_id"],
        "quantity": int(row["quantity"]),
        "reorder_level": int(row["reorder_level"]),
        "stock_status": row["stock_status"],
    }


def list_categories(db_path: Path | str | None = None) -> list[dict]:
    """Return all categories with product and variant counts."""
    sql = """
    SELECT
        c.category_id,
        c.category_name,
        COUNT(DISTINCT p.product_id) AS product_count,
        COUNT(DISTINCT pv.variant_id) AS variant_count
    FROM categories c
    LEFT JOIN products p ON p.category_id = c.category_id
    LEFT JOIN product_variants pv ON pv.product_id = p.product_id
    GROUP BY c.category_id, c.category_name
    ORDER BY c.category_name COLLATE NOCASE ASC;
    """
    with db_session(db_path, write=False) as conn:
        rows = conn.execute(sql).fetchall()
    return [
        {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "product_count": int(row["product_count"]),
            "variant_count": int(row["variant_count"]),
        }
        for row in rows
    ]


def search_products(
    query: str | None = None,
    category: str | None = None,
    stock_filter: StockFilter = "all",
    limit: int = 50,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Search inventory items by product/variant/SKU query, category, and stock status."""
    valid_filters = ("all", "available", "low_stock", "out_of_stock")
    if stock_filter not in valid_filters:
        raise ValidationError(
            f"Invalid stock_filter '{stock_filter}'. Expected one of {valid_filters}."
        )

    limit = _require_int(limit, "limit")
    if limit < 1 or limit > 200:
        raise ValidationError("limit must be between 1 and 200.")

    conditions: list[str] = []
    params: list[object] = []

    if query is not None and query.strip():
        pattern = f"%{_escape_like(query.strip())}%"
        conditions.append(
            "("
            "p.product_name LIKE ? ESCAPE '\\' COLLATE NOCASE "
            "OR pv.variant_name LIKE ? ESCAPE '\\' COLLATE NOCASE "
            "OR pv.sku LIKE ? ESCAPE '\\' COLLATE NOCASE "
            "OR p.description LIKE ? ESCAPE '\\' COLLATE NOCASE"
            ")"
        )
        params.extend([pattern, pattern, pattern, pattern])

    if category is not None and category.strip():
        cat_pattern = f"%{_escape_like(category.strip())}%"
        conditions.append("c.category_name LIKE ? ESCAPE '\\' COLLATE NOCASE")
        params.append(cat_pattern)

    if stock_filter == "available":
        conditions.append("i.quantity > i.reorder_level")
    elif stock_filter == "low_stock":
        conditions.append("i.quantity > 0 AND i.quantity <= i.reorder_level")
    elif stock_filter == "out_of_stock":
        conditions.append("i.quantity = 0")

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = (
        f"{_BASE_ITEM_SELECT} "
        f"{where_clause} "
        "ORDER BY p.product_name COLLATE NOCASE ASC, pv.sku ASC "
        "LIMIT ?;"
    )
    params.append(limit)

    with db_session(db_path, write=False) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_item(row) for row in rows]


def get_low_and_out_of_stock_products(
    status_filter: LowStockFilter = "all",
    db_path: Path | str | None = None,
) -> dict:
    """Return low-stock and/or out-of-stock products with summary counts."""
    valid_filters = ("all", "low_stock", "out_of_stock")
    if status_filter not in valid_filters:
        raise ValidationError(
            f"Invalid status_filter '{status_filter}'. Expected one of {valid_filters}."
        )

    if status_filter == "out_of_stock":
        condition = "i.quantity = 0"
    elif status_filter == "low_stock":
        condition = "i.quantity > 0 AND i.quantity <= i.reorder_level"
    else:
        condition = "i.quantity <= i.reorder_level"

    sql = (
        f"{_BASE_ITEM_SELECT} "
        f"WHERE {condition} "
        "ORDER BY i.quantity ASC, p.product_name COLLATE NOCASE ASC, pv.sku ASC;"
    )

    with db_session(db_path, write=False) as conn:
        rows = conn.execute(sql).fetchall()

    items = [_row_to_item(row) for row in rows]
    out_of_stock_count = sum(1 for item in items if item["stock_status"] == "out_of_stock")
    low_stock_count = sum(1 for item in items if item["stock_status"] == "low_stock")
    return {
        "summary": {
            "out_of_stock_count": out_of_stock_count,
            "low_stock_count": low_stock_count,
            "total_count": len(items),
        },
        "items": items,
    }


def get_product_by_sku(sku: str, db_path: Path | str | None = None) -> dict | None:
    """Fetch full product, variant, and inventory details for an exact SKU."""
    normalized_sku = _normalize_sku(sku)
    sql = f"{_BASE_ITEM_SELECT} WHERE pv.sku = ? COLLATE NOCASE;"

    with db_session(db_path, write=False) as conn:
        row = conn.execute(sql, (normalized_sku,)).fetchone()
    return _row_to_item(row) if row is not None else None


def update_stock_by_sku(
    sku: str,
    quantity: int,
    mode: UpdateMode = "set",
    db_path: Path | str | None = None,
) -> dict:
    """Set or adjust stock quantity for an SKU and return the verified DB record."""
    normalized_sku = _normalize_sku(sku)
    if mode not in ("set", "adjust"):
        raise ValidationError("mode must be either 'set' or 'adjust'.")
    quantity = _require_int(quantity, "quantity")

    if mode == "set" and quantity < 0:
        raise InsufficientStockError("Stock quantity cannot be negative.")

    with db_session(db_path, write=True) as conn:
        row = conn.execute(
            """
            SELECT pv.variant_id, i.quantity
            FROM product_variants pv
            JOIN inventory i ON i.variant_id = pv.variant_id
            WHERE pv.sku = ? COLLATE NOCASE;
            """,
            (normalized_sku,),
        ).fetchone()

        if row is None:
            raise NotFoundError(f"SKU '{normalized_sku}' was not found.")

        previous_quantity = int(row["quantity"])
        new_quantity = quantity if mode == "set" else previous_quantity + quantity

        if new_quantity < 0:
            raise InsufficientStockError(
                f"Cannot reduce stock for '{normalized_sku}' below 0 "
                f"(current: {previous_quantity}, adjustment: {quantity})."
            )

        conn.execute(
            "UPDATE inventory SET quantity = ? WHERE variant_id = ?;",
            (new_quantity, row["variant_id"]),
        )

    # Re-read from persisted database state after commit for verified output.
    refreshed = get_product_by_sku(normalized_sku, db_path=db_path)
    if refreshed is None:
        raise NotFoundError(f"SKU '{normalized_sku}' could not be verified after update.")

    return {
        "previous_quantity": previous_quantity,
        "product": refreshed,
    }


def add_product_with_variants(
    product_name: str,
    category_name: str,
    variants: list[dict],
    description: str = "",
    db_path: Path | str | None = None,
) -> dict:
    """Atomically create a product, its category (if new), variants, and 1:1 inventory rows."""
    clean_product_name = _require_non_empty(product_name, "product_name")
    clean_category_name = _require_non_empty(category_name, "category_name")
    clean_description = description.strip() if isinstance(description, str) else ""

    if not isinstance(variants, list) or len(variants) == 0:
        raise ValidationError("At least one variant is required.")

    normalized_variants: list[dict] = []
    seen_skus: set[str] = set()
    for index, raw_variant in enumerate(variants):
        if not isinstance(raw_variant, dict):
            raise ValidationError(f"Variant at index {index} must be an object.")

        sku = _normalize_sku(raw_variant.get("sku", ""))
        if sku in seen_skus:
            raise DuplicateSKUError(f"Duplicate SKU '{sku}' in request variants.")
        seen_skus.add(sku)

        raw_variant_name = raw_variant.get("variant_name")
        if raw_variant_name is None:
            variant_name = "Standard"
        else:
            variant_name = _require_non_empty(raw_variant_name, "variant_name")

        raw_price = raw_variant.get("price")
        if isinstance(raw_price, bool) or not isinstance(raw_price, (int, float)):
            raise ValidationError(f"Price for SKU '{sku}' must be a number.")
        price = round(float(raw_price), 2)
        if price < 0:
            raise ValidationError(f"Price for SKU '{sku}' cannot be negative.")

        initial_quantity = _require_int(
            raw_variant.get("initial_quantity"), f"initial_quantity for SKU '{sku}'"
        )
        if initial_quantity < 0:
            raise InsufficientStockError(
                f"Initial stock quantity for SKU '{sku}' cannot be negative."
            )

        raw_reorder = raw_variant.get("reorder_level", 5)
        reorder_level = _require_int(raw_reorder, f"reorder_level for SKU '{sku}'")
        if reorder_level < 0:
            raise ValidationError(f"reorder_level for SKU '{sku}' cannot be negative.")

        normalized_variants.append(
            {
                "sku": sku,
                "variant_name": variant_name,
                "price": price,
                "initial_quantity": initial_quantity,
                "reorder_level": reorder_level,
            }
        )

    with db_session(db_path, write=True) as conn:
        existing_cat = conn.execute(
            "SELECT category_id, category_name FROM categories WHERE category_name = ? COLLATE NOCASE;",
            (clean_category_name,),
        ).fetchone()
        if existing_cat is not None:
            category_id = int(existing_cat["category_id"])
        else:
            cat_cursor = conn.execute(
                "INSERT INTO categories (category_name) VALUES (?);",
                (clean_category_name,),
            )
            category_id = int(cat_cursor.lastrowid)

        prod_cursor = conn.execute(
            """
            INSERT INTO products (category_id, product_name, description)
            VALUES (?, ?, ?);
            """,
            (category_id, clean_product_name, clean_description),
        )
        product_id = int(prod_cursor.lastrowid)

        for variant in normalized_variants:
            existing_sku = conn.execute(
                "SELECT 1 FROM product_variants WHERE sku = ? COLLATE NOCASE;",
                (variant["sku"],),
            ).fetchone()
            if existing_sku is not None:
                raise DuplicateSKUError(f"SKU '{variant['sku']}' already exists.")

            try:
                var_cursor = conn.execute(
                    """
                    INSERT INTO product_variants (product_id, sku, variant_name, price)
                    VALUES (?, ?, ?, ?);
                    """,
                    (
                        product_id,
                        variant["sku"],
                        variant["variant_name"],
                        variant["price"],
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateSKUError(
                    f"SKU '{variant['sku']}' violates uniqueness constraint."
                ) from exc

            variant_id = int(var_cursor.lastrowid)
            conn.execute(
                """
                INSERT INTO inventory (variant_id, quantity, reorder_level)
                VALUES (?, ?, ?);
                """,
                (variant_id, variant["initial_quantity"], variant["reorder_level"]),
            )

    # Re-read the committed rows from SQLite to return verified DB state.
    with db_session(db_path, write=False) as conn:
        rows = conn.execute(
            f"{_BASE_ITEM_SELECT} WHERE p.product_id = ? ORDER BY pv.variant_id ASC;",
            (product_id,),
        ).fetchall()

    items = [_row_to_item(row) for row in rows]
    return {
        "product": {
            "product_id": items[0]["product_id"],
            "product_name": items[0]["product_name"],
            "description": items[0]["description"],
            "category_id": items[0]["category_id"],
            "category_name": items[0]["category_name"],
        },
        "variants": items,
    }

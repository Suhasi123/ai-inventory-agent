"""Stage 1 tests for SQLite schema, idempotent seeding, constraints, and repository operations."""

from pathlib import Path
import sqlite3
import sys

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import (  # noqa: E402
    DuplicateSKUError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
    add_product_with_variants,
    get_connection,
    get_low_and_out_of_stock_products,
    get_product_by_sku,
    init_db,
    list_categories,
    search_products,
    seed_database,
    update_stock_by_sku,
)


@pytest.fixture()
def seeded_db(tmp_path: Path) -> Path:
    """Create and seed an isolated SQLite database per test."""
    db_file = tmp_path / "test_inventory.db"
    inserted = seed_database(db_file)
    assert inserted is True
    return db_file


def test_seed_contains_required_items_and_stock_states(seeded_db: Path) -> None:
    """Seed data includes Electronics, LAP-001, and available/low/out-of-stock states."""
    categories = list_categories(seeded_db)
    category_names = {cat["category_name"] for cat in categories}
    assert "Electronics" in category_names
    assert len(categories) >= 4

    lap = get_product_by_sku("lap-001", db_path=seeded_db)
    assert lap is not None
    assert lap["sku"] == "LAP-001"
    assert lap["category_name"] == "Electronics"
    assert lap["stock_status"] == "available"
    assert lap["quantity"] > lap["reorder_level"]

    all_items = search_products(limit=100, db_path=seeded_db)
    statuses = {item["stock_status"] for item in all_items}
    assert statuses == {"available", "low_stock", "out_of_stock"}


def test_seed_is_strictly_idempotent(seeded_db: Path) -> None:
    """Re-running seed_database must never reset or overwrite existing inventory."""
    update_stock_by_sku("LAP-001", 25, mode="set", db_path=seeded_db)

    second_run = seed_database(seeded_db)
    assert second_run is False

    lap = get_product_by_sku("LAP-001", db_path=seeded_db)
    assert lap is not None
    assert lap["quantity"] == 25


def test_database_constraints_and_foreign_keys(tmp_path: Path) -> None:
    """SQLite enforces foreign keys, uniqueness, and non-negative CHECK constraints."""
    db_file = tmp_path / "constraints.db"
    init_db(db_file)

    conn = get_connection(db_file)
    try:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_enabled == 1

        # Foreign key violation: product referencing non-existent category_id
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO products (category_id, product_name) VALUES (999, 'Orphan');"
            )

        cat_id = conn.execute(
            "INSERT INTO categories (category_name) VALUES ('Electronics');"
        ).lastrowid
        prod_id = conn.execute(
            "INSERT INTO products (category_id, product_name) VALUES (?, 'Router');",
            (cat_id,),
        ).lastrowid

        # Negative price rejected by CHECK constraint
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO product_variants (product_id, sku, variant_name, price)
                VALUES (?, 'RTR-1', 'Dual Band', -10.0);
                """,
                (prod_id,),
            )

        var_id = conn.execute(
            """
            INSERT INTO product_variants (product_id, sku, variant_name, price)
            VALUES (?, 'RTR-1', 'Dual Band', 1999.0);
            """,
            (prod_id,),
        ).lastrowid

        # Duplicate SKU rejected (case-insensitive)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO product_variants (product_id, sku, variant_name, price)
                VALUES (?, 'rtr-1', 'Duplicate', 1999.0);
                """,
                (prod_id,),
            )

        # Negative inventory quantity rejected by CHECK constraint
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO inventory (variant_id, quantity, reorder_level) VALUES (?, -1, 5);",
                (var_id,),
            )

        conn.execute(
            "INSERT INTO inventory (variant_id, quantity, reorder_level) VALUES (?, 5, 2);",
            (var_id,),
        )

        # 1:1 relationship enforced via UNIQUE(variant_id)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO inventory (variant_id, quantity, reorder_level) VALUES (?, 8, 2);",
                (var_id,),
            )
    finally:
        conn.close()


def test_search_and_low_out_of_stock_queries(seeded_db: Path) -> None:
    """Search and alert queries enforce exact stock classification rules."""
    available_electronics = search_products(
        category="Electronics", stock_filter="available", db_path=seeded_db
    )
    assert len(available_electronics) >= 1
    for item in available_electronics:
        assert item["category_name"] == "Electronics"
        assert item["stock_status"] == "available"
        assert item["quantity"] > item["reorder_level"]

    by_sku_fragment = search_products(query="LAP-00", db_path=seeded_db)
    assert {item["sku"] for item in by_sku_fragment} == {"LAP-001", "LAP-002"}

    alerts = get_low_and_out_of_stock_products(status_filter="all", db_path=seeded_db)
    assert alerts["summary"]["out_of_stock_count"] > 0
    assert alerts["summary"]["low_stock_count"] > 0
    assert alerts["summary"]["total_count"] == len(alerts["items"])
    for item in alerts["items"]:
        if item["stock_status"] == "out_of_stock":
            assert item["quantity"] == 0
        else:
            assert item["stock_status"] == "low_stock"
            assert 0 < item["quantity"] <= item["reorder_level"]

    only_out = get_low_and_out_of_stock_products(
        status_filter="out_of_stock", db_path=seeded_db
    )
    assert all(item["quantity"] == 0 for item in only_out["items"])


def test_update_stock_set_adjust_and_negative_guard(seeded_db: Path) -> None:
    """Stock updates persist exact values, compute statuses, and never allow negatives."""
    result = update_stock_by_sku("  lap-001 ", 25, mode="set", db_path=seeded_db)
    assert result["previous_quantity"] == 12
    assert result["product"]["sku"] == "LAP-001"
    assert result["product"]["quantity"] == 25
    assert result["product"]["stock_status"] == "available"

    # Relative adjustment
    adjusted = update_stock_by_sku("LAP-001", -21, mode="adjust", db_path=seeded_db)
    assert adjusted["previous_quantity"] == 25
    assert adjusted["product"]["quantity"] == 4
    assert adjusted["product"]["stock_status"] == "low_stock"

    # Zero is permitted and becomes out_of_stock
    zeroed = update_stock_by_sku("LAP-001", 0, mode="set", db_path=seeded_db)
    assert zeroed["product"]["quantity"] == 0
    assert zeroed["product"]["stock_status"] == "out_of_stock"

    # Negative set rejected
    with pytest.raises(InsufficientStockError):
        update_stock_by_sku("LAP-001", -5, mode="set", db_path=seeded_db)

    # Negative resulting adjustment rejected without changing DB
    update_stock_by_sku("LAP-001", 3, mode="set", db_path=seeded_db)
    with pytest.raises(InsufficientStockError):
        update_stock_by_sku("LAP-001", -4, mode="adjust", db_path=seeded_db)
    assert get_product_by_sku("LAP-001", db_path=seeded_db)["quantity"] == 3

    with pytest.raises(NotFoundError):
        update_stock_by_sku("UNKNOWN-999", 10, db_path=seeded_db)

    with pytest.raises(ValidationError):
        get_product_by_sku("   ", db_path=seeded_db)


def test_add_product_with_variants_and_atomic_rollback(seeded_db: Path) -> None:
    """Adding a product associates categories, creates variants/inventory, and rolls back on error."""
    before_categories = {c["category_name"] for c in list_categories(seeded_db)}
    assert "Electronics" in before_categories

    created = add_product_with_variants(
        product_name="Wireless Mouse",
        category_name="electronics",  # Should reuse existing Electronics category
        variants=[
            {
                "sku": "mou-101",
                "price": 1799,
                "initial_quantity": 50,
            }
        ],
        db_path=seeded_db,
    )
    assert created["product"]["product_name"] == "Wireless Mouse"
    assert created["product"]["category_name"] == "Electronics"
    assert len(created["variants"]) == 1
    mouse = created["variants"][0]
    assert mouse["sku"] == "MOU-101"
    assert mouse["variant_name"] == "Standard"
    assert mouse["price"] == 1799.0
    assert mouse["quantity"] == 50
    assert mouse["stock_status"] == "available"

    # Category count did not duplicate Electronics
    after_categories = [c["category_name"] for c in list_categories(seeded_db)]
    assert after_categories.count("Electronics") == 1

    # Atomic rollback test: new category + valid variant + colliding existing SKU 'LAP-001'
    with pytest.raises(DuplicateSKUError):
        add_product_with_variants(
            product_name="Rollback Gadget",
            category_name="Brand New Category",
            variants=[
                {
                    "sku": "NEW-900",
                    "variant_name": "Base",
                    "price": 999,
                    "initial_quantity": 10,
                },
                {
                    "sku": "LAP-001",  # Collision triggers rollback
                    "variant_name": "Dup",
                    "price": 100,
                    "initial_quantity": 1,
                },
            ],
            db_path=seeded_db,
        )

    # Nothing from the failed transaction was persisted
    assert get_product_by_sku("NEW-900", db_path=seeded_db) is None
    assert "Brand New Category" not in {
        c["category_name"] for c in list_categories(seeded_db)
    }
    assert search_products(query="Rollback Gadget", db_path=seeded_db) == []

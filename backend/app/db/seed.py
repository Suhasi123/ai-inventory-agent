"""Idempotent realistic sample dataset for the inventory database."""

from pathlib import Path

from app.db.connection import db_session
from app.db.schema import init_db

SEED_CATALOG: list[dict] = [
    {
        "category_name": "Electronics",
        "products": [
            {
                "product_name": "ProBook 14 Laptop",
                "description": "14-inch aluminum ultrabook for everyday business and engineering work.",
                "variants": [
                    {
                        "sku": "LAP-001",
                        "variant_name": "16GB RAM / 512GB SSD",
                        "price": 54999.0,
                        "quantity": 12,
                        "reorder_level": 5,
                    },
                    {
                        "sku": "LAP-002",
                        "variant_name": "32GB RAM / 1TB SSD",
                        "price": 72999.0,
                        "quantity": 3,
                        "reorder_level": 5,
                    },
                ],
            },
            {
                "product_name": "Mechanical Keyboard",
                "description": "Compact 87-key hot-swappable mechanical keyboard with USB-C.",
                "variants": [
                    {
                        "sku": "KEY-101",
                        "variant_name": "Tactile Brown Switch",
                        "price": 3499.0,
                        "quantity": 18,
                        "reorder_level": 6,
                    },
                    {
                        "sku": "KEY-102",
                        "variant_name": "Linear Red Switch",
                        "price": 3499.0,
                        "quantity": 0,
                        "reorder_level": 6,
                    },
                ],
            },
            {
                "product_name": "27-inch 4K Monitor",
                "description": "UHD IPS display with USB-C power delivery and height-adjustable stand.",
                "variants": [
                    {
                        "sku": "MON-201",
                        "variant_name": "IPS Matte Black",
                        "price": 24999.0,
                        "quantity": 4,
                        "reorder_level": 5,
                    },
                ],
            },
            {
                "product_name": "USB-C Hub 7-in-1",
                "description": "Multiport adapter with 4K HDMI, SD card reader, and 100W PD pass-through.",
                "variants": [
                    {
                        "sku": "HUB-301",
                        "variant_name": "Space Gray",
                        "price": 2199.0,
                        "quantity": 25,
                        "reorder_level": 8,
                    },
                ],
            },
        ],
    },
    {
        "category_name": "Office Supplies",
        "products": [
            {
                "product_name": "Ergonomic Mesh Chair",
                "description": "Breathable lumbar-support office chair with adjustable armrests.",
                "variants": [
                    {
                        "sku": "CHR-101",
                        "variant_name": "Charcoal Black",
                        "price": 12499.0,
                        "quantity": 7,
                        "reorder_level": 4,
                    },
                ],
            },
            {
                "product_name": "A4 Copy Paper Ream",
                "description": "Bright white 80GSM multipurpose printer and copier paper.",
                "variants": [
                    {
                        "sku": "PAP-101",
                        "variant_name": "500 Sheets / 80GSM",
                        "price": 349.0,
                        "quantity": 2,
                        "reorder_level": 10,
                    },
                ],
            },
            {
                "product_name": "Whiteboard Markers Pack",
                "description": "Low-odor chisel-tip dry erase markers for glass and whiteboards.",
                "variants": [
                    {
                        "sku": "MRK-101",
                        "variant_name": "Assorted 4-Pack",
                        "price": 199.0,
                        "quantity": 0,
                        "reorder_level": 8,
                    },
                ],
            },
        ],
    },
    {
        "category_name": "Home & Kitchen",
        "products": [
            {
                "product_name": "Stainless Steel Kettle",
                "description": "Fast-boil cordless electric kettle with auto shut-off.",
                "variants": [
                    {
                        "sku": "KTL-101",
                        "variant_name": "1.5L Matte Silver",
                        "price": 1899.0,
                        "quantity": 14,
                        "reorder_level": 5,
                    },
                ],
            },
            {
                "product_name": "Insulated Travel Mug",
                "description": "Double-wall vacuum-sealed stainless mug with leak-proof lid.",
                "variants": [
                    {
                        "sku": "MUG-101",
                        "variant_name": "500ml Navy Blue",
                        "price": 899.0,
                        "quantity": 3,
                        "reorder_level": 5,
                    },
                ],
            },
        ],
    },
    {
        "category_name": "Apparel",
        "products": [
            {
                "product_name": "Classic Cotton Hoodie",
                "description": "Heavyweight brushed fleece pullover hoodie.",
                "variants": [
                    {
                        "sku": "HOD-101",
                        "variant_name": "Medium / Slate Gray",
                        "price": 1499.0,
                        "quantity": 20,
                        "reorder_level": 6,
                    },
                    {
                        "sku": "HOD-102",
                        "variant_name": "Large / Slate Gray",
                        "price": 1499.0,
                        "quantity": 0,
                        "reorder_level": 6,
                    },
                ],
            },
            {
                "product_name": "Canvas Everyday Backpack",
                "description": "Water-resistant canvas backpack with padded 15-inch laptop sleeve.",
                "variants": [
                    {
                        "sku": "BAG-101",
                        "variant_name": "22L Olive",
                        "price": 2299.0,
                        "quantity": 9,
                        "reorder_level": 4,
                    },
                ],
            },
        ],
    },
]


def seed_database(db_path: Path | str | None = None) -> bool:
    """Populate initial sample data only if the database is completely empty.

    Returns True if seed data was inserted, or False if existing data was preserved.
    """
    init_db(db_path)

    with db_session(db_path, write=True) as conn:
        cat_count = conn.execute("SELECT COUNT(*) FROM categories;").fetchone()[0]
        prod_count = conn.execute("SELECT COUNT(*) FROM products;").fetchone()[0]
        if cat_count > 0 or prod_count > 0:
            return False

        for category in SEED_CATALOG:
            cursor = conn.execute(
                "INSERT INTO categories (category_name) VALUES (?);",
                (category["category_name"],),
            )
            category_id = cursor.lastrowid

            for product in category["products"]:
                p_cursor = conn.execute(
                    """
                    INSERT INTO products (category_id, product_name, description)
                    VALUES (?, ?, ?);
                    """,
                    (category_id, product["product_name"], product["description"]),
                )
                product_id = p_cursor.lastrowid

                for variant in product["variants"]:
                    v_cursor = conn.execute(
                        """
                        INSERT INTO product_variants (product_id, sku, variant_name, price)
                        VALUES (?, ?, ?, ?);
                        """,
                        (
                            product_id,
                            variant["sku"].strip().upper(),
                            variant["variant_name"],
                            variant["price"],
                        ),
                    )
                    variant_id = v_cursor.lastrowid

                    conn.execute(
                        """
                        INSERT INTO inventory (variant_id, quantity, reorder_level)
                        VALUES (?, ?, ?);
                        """,
                        (variant_id, variant["quantity"], variant["reorder_level"]),
                    )

    return True


if __name__ == "__main__":
    inserted = seed_database()
    print("Seeded sample inventory data." if inserted else "Database already populated; skipped seeding.")

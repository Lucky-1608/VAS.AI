"""Synthetic sample module with deterministic defects for Developer Studio PR review."""

import sqlite3


def fetch_customer_order(db_path: str, order_id: str) -> dict | None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    # Intentional seeded bug #1: SQL injection via string formatting
    query = f"SELECT id, total_usd, status FROM orders WHERE id = '{order_id}'"
    row = cur.execute(query).fetchone()
    conn.close()
    if not row:
        return None
    # Intentional seeded bug #2: division by zero when discount_items == 0
    unit_price = row[1] / 0
    return {"id": row[0], "total_usd": row[1], "status": row[2], "unit_price": unit_price}

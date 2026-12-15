"""Today's shelf per retailer (table shelf_now -> Power BI's "Shelf" table).

    python -m pricewatch.shelf      # also run by `python -m pricewatch.refresh`

1. Reads each website product's pack size from its name (for price per kg / litre / piece),
   only for products not read before or whose name changed.
2. Rebuilds shelf_now from sql/shelf.sql.
"""
from __future__ import annotations

import re
import time

import psycopg2.extras

from . import db
from .link import parse_name

_MULTI = re.compile(r"(\d+)\s*[X×]\s*\d", re.I)      # "6 X 100ML", "12x500g": a multipack


def read_size(name: str) -> tuple[float | None, str | None]:
    """(pack size, unit) from a product name: grams, millilitres, or pieces.

    Weight / volume wins over a piece count. With several sizes ("1KG + 400G BANDED") the largest
    is used; a multipack ("6 X 100ML") is multiplied out. None when the name has no size.
    """
    sizes = parse_name(name)[1]
    for unit in ("g", "ml"):
        v = [val for kind, val in sizes if kind == unit and val > 0]
        if v:
            size = max(v)
            m = _MULTI.search(name or "")
            if m and 1 < int(m.group(1)) <= 48:
                size *= int(m.group(1))
            return size, unit
    v = [val for kind, val in sizes if kind == "pc" and val > 1]
    if v:
        return max(v), "pc"
    return None, None


def update_sizes(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT p.id, p.name FROM products p LEFT JOIN product_sizes z ON z.product_id = p.id
            WHERE p.last_seen > now() - interval '3 days' AND (z.product_id IS NULL OR z.name IS DISTINCT FROM p.name)""")
        rows = [(pid, name, *read_size(name)) for pid, name in cur.fetchall()]
        if rows:
            psycopg2.extras.execute_values(cur, """
                INSERT INTO product_sizes (product_id, name, pack_size, pack_unit) VALUES %s
                ON CONFLICT (product_id) DO UPDATE SET name = EXCLUDED.name, pack_size = EXCLUDED.pack_size,
                                                        pack_unit = EXCLUDED.pack_unit""", rows, page_size=1000)
    conn.commit()
    return len(rows)


def _columns(cur, rel: str) -> list:
    cur.execute("""SELECT array_agg(attname::text ORDER BY attnum) FROM pg_attribute
                   WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped""", (rel,))
    return cur.fetchone()[0]


STORED = [("promotions_now", "v_promotions_live"),   # promo episodes (read as v_promotions)
          ("pack_offers_now", "v_pack_offers_live")]  # pack deals from product names (read as v_pack_offers)


def refresh_stored(conn) -> None:
    """Stored copies of slow views, so Power BI's reads stay within Supabase's 3-second API limit."""
    for table, live in STORED:
        with conn.cursor() as cur:
            if _columns(cur, table) != _columns(cur, live):
                cur.execute(f"DROP TABLE {table} CASCADE")   # definition changed: recreate to match
                conn.commit()
                db.apply_schema(conn)
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = '15min'")
            cur.execute(f"DELETE FROM {table}")
            cur.execute(f"INSERT INTO {table} SELECT * FROM {live}")
        conn.commit()


def rebuild(conn) -> int:
    refresh_stored(conn)
    with conn.cursor() as cur:
        cur.execute("SET statement_timeout = '15min'")
        cur.execute((db.ROOT / "sql" / "shelf.sql").read_text(encoding="utf-8"))
        cur.execute("SELECT count(*) FROM shelf_now")
        n = cur.fetchone()[0]
    conn.commit()
    return n


def main() -> None:
    conn = db.connect()
    db.apply_schema(conn)
    t = time.time()
    sized = update_sizes(conn)
    n = rebuild(conn)
    conn.close()
    print(f"shelf refreshed in {time.time() - t:.0f}s: {n} products on the shelf ({sized} pack sizes read)")


if __name__ == "__main__":
    main()

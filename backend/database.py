"""SQLite persistence layer for Parkside products and their price history."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .scraper import ScrapedProduct

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "parkside.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    product_id      TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    brand           TEXT,
    brand_id        TEXT,
    category        TEXT,
    url             TEXT,
    image           TEXT,
    currency        TEXT,
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL,
    last_price      REAL,
    on_promotion    INTEGER DEFAULT 0,
    online_available INTEGER DEFAULT 1,
    rating_average  REAL,
    rating_count    INTEGER
);

CREATE TABLE IF NOT EXISTS price_history (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id       TEXT NOT NULL,
    price            REAL,
    old_price        REAL,
    discount_percent INTEGER,
    on_promotion     INTEGER DEFAULT 0,
    promo_end        TEXT,
    scraped_at       TEXT NOT NULL,
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE INDEX IF NOT EXISTS idx_history_product ON price_history(product_id);
CREATE INDEX IF NOT EXISTS idx_history_scraped ON price_history(scraped_at);

CREATE TABLE IF NOT EXISTS scrape_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    product_count INTEGER,
    promo_count   INTEGER,
    status        TEXT,
    message       TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA)


def _price_changed(conn: sqlite3.Connection, product_id: str, price: float | None,
                   on_promotion: bool) -> bool:
    """Only append a new history row if price or promo state actually changed."""
    row = conn.execute(
        "SELECT price, on_promotion FROM price_history "
        "WHERE product_id = ? ORDER BY scraped_at DESC, id DESC LIMIT 1",
        (product_id,),
    ).fetchone()
    if row is None:
        return True
    return row["price"] != price or bool(row["on_promotion"]) != on_promotion


def save_products(products: Iterable[ScrapedProduct]) -> dict[str, int]:
    """Upsert products and append price-history snapshots when something changed."""
    now = _now()
    inserted_history = 0
    total = 0
    promo = 0

    with get_connection() as conn:
        for p in products:
            total += 1
            if p.on_promotion:
                promo += 1

            existing = conn.execute(
                "SELECT product_id FROM products WHERE product_id = ?",
                (p.product_id,),
            ).fetchone()

            if existing is None:
                conn.execute(
                    """INSERT INTO products
                       (product_id, title, brand, brand_id, category, url, image,
                        currency, first_seen, last_seen, last_price, on_promotion,
                        online_available, rating_average, rating_count)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (p.product_id, p.title, p.brand, p.brand_id, p.category, p.url,
                     p.image, p.currency, now, now, p.price, int(p.on_promotion),
                     int(p.online_available), p.rating_average, p.rating_count),
                )
            else:
                conn.execute(
                    """UPDATE products SET
                        title=?, brand=?, brand_id=?, category=?, url=?, image=?,
                        currency=?, last_seen=?, last_price=?, on_promotion=?,
                        online_available=?, rating_average=?, rating_count=?
                       WHERE product_id=?""",
                    (p.title, p.brand, p.brand_id, p.category, p.url, p.image,
                     p.currency, now, p.price, int(p.on_promotion),
                     int(p.online_available), p.rating_average, p.rating_count,
                     p.product_id),
                )

            if _price_changed(conn, p.product_id, p.price, p.on_promotion):
                conn.execute(
                    """INSERT INTO price_history
                       (product_id, price, old_price, discount_percent,
                        on_promotion, promo_end, scraped_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (p.product_id, p.price, p.old_price, p.discount_percent,
                     int(p.on_promotion), p.promo_end, now),
                )
                inserted_history += 1

    return {"total": total, "promo": promo, "history_rows": inserted_history}


def record_run(started_at: str, finished_at: str | None, product_count: int,
               promo_count: int, status: str, message: str = "") -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO scrape_runs
               (started_at, finished_at, product_count, promo_count, status, message)
               VALUES (?,?,?,?,?,?)""",
            (started_at, finished_at, product_count, promo_count, status, message),
        )


def list_products(search: str | None = None, only_promo: bool = False,
                  sort: str = "title", page: int = 1,
                  page_size: int = 100) -> dict[str, Any]:
    base = "FROM products WHERE 1=1"
    params: list[Any] = []
    if search:
        base += " AND title LIKE ?"
        params.append(f"%{search}%")
    if only_promo:
        base += " AND on_promotion = 1"

    sort_map = {
        "title": "title ASC",
        "price-asc": "last_price ASC",
        "price-desc": "last_price DESC",
        "rating": "rating_average DESC",
        "newest": "first_seen DESC",
    }
    order = sort_map.get(sort, "title ASC")
    page = max(1, page)
    page_size = min(max(1, page_size), 100)

    with get_connection() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS c {base}", params).fetchone()["c"]
        total_pages = max(1, (total + page_size - 1) // page_size) if total else 1
        page = min(page, total_pages)
        offset = (page - 1) * page_size
        rows = conn.execute(
            f"SELECT * {base} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
        return {
            "items": [dict(r) for r in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }


def get_product(product_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM products WHERE product_id = ?", (product_id,)
        ).fetchone()
        if row is None:
            return None
        product = dict(row)
        history = conn.execute(
            """SELECT price, old_price, discount_percent, on_promotion,
                      promo_end, scraped_at
               FROM price_history WHERE product_id = ?
               ORDER BY scraped_at ASC, id ASC""",
            (product_id,),
        ).fetchall()
        product["history"] = [dict(h) for h in history]

        # Lowest/highest ever recorded
        agg = conn.execute(
            "SELECT MIN(price) AS min_p, MAX(price) AS max_p FROM price_history "
            "WHERE product_id = ? AND price IS NOT NULL",
            (product_id,),
        ).fetchone()
        product["min_price"] = agg["min_p"]
        product["max_price"] = agg["max_p"]
        return product


def get_stats() -> dict[str, Any]:
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        promo = conn.execute(
            "SELECT COUNT(*) AS c FROM products WHERE on_promotion = 1"
        ).fetchone()["c"]
        avg_price = conn.execute(
            "SELECT AVG(last_price) AS a FROM products WHERE last_price IS NOT NULL"
        ).fetchone()["a"]
        last_run = conn.execute(
            "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        history_points = conn.execute(
            "SELECT COUNT(*) AS c FROM price_history"
        ).fetchone()["c"]
        return {
            "total_products": total,
            "promo_products": promo,
            "avg_price": round(avg_price, 2) if avg_price else None,
            "history_points": history_points,
            "last_run": dict(last_run) if last_run else None,
        }

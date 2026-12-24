"""SQLite persistence layer for Parkside products and their price history."""

from __future__ import annotations

import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .scraper import ScrapedProduct

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "parkside.db"

PERFORMANCE_SQL = "brand_id = 'PARP' OR UPPER(brand) LIKE '%PERFORMANCE%'"

# save_products() stamps a whole scrape with one timestamp, so an older last_seen
# means the product was missing from the latest scrape: withdrawn from the shop.
IN_SHOP_SQL = "last_seen = (SELECT MAX(last_seen) FROM products)"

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
    last_old_price  REAL,
    last_discount_percent INTEGER,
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


def _fold(text: str | None) -> str:
    """Lower-case and strip diacritics, so "wkretarka" matches "Wkrętarka".

    Keep in sync with fold() in frontend/app.js.
    """
    decomposed = unicodedata.normalize("NFD", (text or "").lower())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.replace("ł", "l")  # "ł" has no decomposed form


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
        _migrate(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(products)")}
    if "last_old_price" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN last_old_price REAL")
    if "last_discount_percent" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN last_discount_percent INTEGER")
    conn.execute(
        """UPDATE products SET
             last_old_price = (
               SELECT old_price FROM price_history h
               WHERE h.product_id = products.product_id
               ORDER BY h.scraped_at DESC, h.id DESC LIMIT 1
             ),
             last_discount_percent = (
               SELECT discount_percent FROM price_history h
               WHERE h.product_id = products.product_id
               ORDER BY h.scraped_at DESC, h.id DESC LIMIT 1
             )
           WHERE on_promotion = 1
             AND (last_old_price IS NULL OR last_discount_percent IS NULL)"""
    )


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

            promo_old_price = p.old_price if p.on_promotion else None
            promo_discount = p.discount_percent if p.on_promotion else None

            if existing is None:
                conn.execute(
                    """INSERT INTO products
                       (product_id, title, brand, brand_id, category, url, image,
                        currency, first_seen, last_seen, last_price, on_promotion,
                        last_old_price, last_discount_percent,
                        online_available, rating_average, rating_count)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (p.product_id, p.title, p.brand, p.brand_id, p.category, p.url,
                     p.image, p.currency, now, now, p.price, int(p.on_promotion),
                     promo_old_price, promo_discount,
                     int(p.online_available), p.rating_average, p.rating_count),
                )
            else:
                conn.execute(
                    """UPDATE products SET
                        title=?, brand=?, brand_id=?, category=?, url=?, image=?,
                        currency=?, last_seen=?, last_price=?, on_promotion=?,
                        last_old_price=?, last_discount_percent=?,
                        online_available=?, rating_average=?, rating_count=?
                       WHERE product_id=?""",
                    (p.title, p.brand, p.brand_id, p.category, p.url, p.image,
                     p.currency, now, p.price, int(p.on_promotion),
                     promo_old_price, promo_discount,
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
            else:
                # Same price, but the promotion itself may have changed (e.g. been extended).
                conn.execute(
                    """UPDATE price_history
                       SET old_price=?, discount_percent=?, promo_end=?
                       WHERE id = (SELECT id FROM price_history WHERE product_id = ?
                                   ORDER BY scraped_at DESC, id DESC LIMIT 1)""",
                    (p.old_price, p.discount_percent, p.promo_end, p.product_id),
                )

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
                  only_performance: bool = False, only_online: bool = False,
                  sort: str = "title", page: int = 1, page_size: int = 100) -> dict[str, Any]:
    base = f"FROM products WHERE {IN_SHOP_SQL}"
    params: list[Any] = []
    for word in _fold(search).split():
        base += " AND instr(fold(title), ?) > 0"
        params.append(word)
    if only_promo:
        base += " AND on_promotion = 1"
    if only_performance:
        base += f" AND ({PERFORMANCE_SQL})"
    if only_online:
        base += " AND online_available = 1"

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
        conn.create_function("fold", 1, _fold)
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
        in_shop = f"SELECT COUNT(*) AS c FROM products WHERE {IN_SHOP_SQL}"
        total = conn.execute(in_shop).fetchone()["c"]
        promo = conn.execute(f"{in_shop} AND on_promotion = 1").fetchone()["c"]
        performance = conn.execute(f"{in_shop} AND ({PERFORMANCE_SQL})").fetchone()["c"]
        parkside = total - performance
        last_run = conn.execute(
            "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return {
            "total_products": total,
            "promo_products": promo,
            "parkside_products": parkside,
            "performance_products": performance,
            "last_run": dict(last_run) if last_run else None,
        }

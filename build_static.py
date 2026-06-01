"""Generate a fully static version of the site into ./public.

Reads the SQLite database produced by the scraper and writes:
    public/index.html   (frontend with relative asset paths + static-data flag)
    public/styles.css
    public/app.js
    public/data.json    (stats + all products with price history)

The resulting folder is self-contained and can be uploaded to any static / PHP
shared hosting (e.g. dhosting.pl) — no Python runtime needed to *serve* it.
The data is refreshed by re-running the scraper + this script from cron.

Kept Python 3.6.8-compatible (no PEP 563 future import / no 3.7+ syntax) so the
CRON build runs on legacy shared hosting with the standard library only.
"""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from backend import database

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
PUBLIC = ROOT / "public"


def build_data() -> Dict[str, Any]:
    """Collect everything the static frontend needs into one JSON-able dict."""
    database.init_db()
    stats = database.get_stats()
    products = []  # type: List[dict]
    page = 1
    while True:
        batch = database.list_products(page=page, page_size=100)
        products.extend(batch["items"])
        if page >= batch["total_pages"]:
            break
        page += 1

    full = []
    for prod in products:
        detail = database.get_product(prod["product_id"])
        if detail:
            full.append(detail)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stats": stats,
        "products": full,
    }


def build_index_html() -> str:
    """Rewrite index.html for static hosting (relative paths + data flag)."""
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    html = html.replace("/static/styles.css", "styles.css")
    html = html.replace('src="/static/app.js"', 'src="app.js"')
    # Inject the static-data flag right before app.js is loaded.
    flag = '  <script>window.STATIC_DATA_URL = "data.json";</script>\n  '
    html = html.replace('  <script src="app.js"></script>', flag + '<script src="app.js"></script>')
    return html


def main() -> None:
    PUBLIC.mkdir(exist_ok=True)

    data = build_data()
    (PUBLIC / "data.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    (PUBLIC / "index.html").write_text(build_index_html(), encoding="utf-8")
    shutil.copyfile(FRONTEND / "styles.css", PUBLIC / "styles.css")
    shutil.copyfile(FRONTEND / "app.js", PUBLIC / "app.js")

    size_kb = (PUBLIC / "data.json").stat().st_size / 1024
    print(
        f"Static site built in {PUBLIC} | "
        f"{data['stats']['total_products']} products, "
        f"{data['stats']['promo_products']} on promo, "
        f"data.json {size_kb:.0f} KB"
    )


if __name__ == "__main__":
    main()

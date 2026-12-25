"""Generate a fully static version of the site into ./public.

Reads the SQLite database produced by the scraper and writes:
    public/index.html   (frontend with relative asset paths + static-data flag)
    public/data.json    (stats + all products with price history)
    public/...          (the ASSETS below)

Set SITE_URL to the public address (e.g. https://example.com/parkside/) to add the
tags that need it: the canonical link and the image shown in link previews.

The resulting folder is self-contained and can be uploaded to any static / PHP
shared hosting (e.g. dhosting.pl) — no Python runtime needed to *serve* it.
The data is refreshed by re-running the scraper + this script from cron.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from backend import database

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
PUBLIC = ROOT / "public"
ASSETS = ("styles.css", "app.js", "icon.png", "og.png")


def build_data() -> dict:
    """Collect everything the static frontend needs into one JSON-able dict."""
    database.init_db()
    stats = database.get_stats()
    products: list[dict] = []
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


def site_url_tags() -> str:
    """Head tags that must contain the full public address of the site."""
    url = os.environ.get("SITE_URL", "").strip()
    if not url:
        return ""
    url = escape(url.rstrip("/") + "/")
    return f"""
  <link rel="canonical" href="{url}" />
  <meta property="og:url" content="{url}" />
  <meta property="og:image" content="{url}og.png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
"""


def build_index_html() -> str:
    """Rewrite index.html for static hosting (relative paths + data flag)."""
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    html = html.replace("</head>", site_url_tags() + "</head>")
    # Inject the static-data flag right before app.js is loaded.
    script = '  <script src="/static/app.js"></script>'
    flag = '  <script>window.STATIC_DATA_URL = "data.json";</script>\n'
    html = html.replace(script, flag + script)
    for name in ASSETS:
        # The hash keeps browsers from running a cached script on a newer page.
        digest = hashlib.sha256((FRONTEND / name).read_bytes()).hexdigest()[:8]
        html = html.replace(f'"/static/{name}"', f'"{name}?v={digest}"')
    return html


def main() -> None:
    PUBLIC.mkdir(exist_ok=True)

    data = build_data()
    (PUBLIC / "data.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    (PUBLIC / "index.html").write_text(build_index_html(), encoding="utf-8")
    for name in ASSETS:
        shutil.copyfile(FRONTEND / name, PUBLIC / name)

    size_kb = (PUBLIC / "data.json").stat().st_size / 1024
    print(
        f"Static site built in {PUBLIC} | "
        f"{data['stats']['total_products']} products, "
        f"{data['stats']['promo_products']} on promo, "
        f"data.json {size_kb:.0f} KB"
    )


if __name__ == "__main__":
    main()

"""Scraper for Parkside products from the lidl.pl online shop.

Uses Lidl's internal (undocumented) product search API, the same endpoint the
website itself calls to render its product grid:

    https://www.lidl.pl/q/api/search

The endpoint returns paginated JSON. We page through every result for the
"parkside" query and keep only items whose brand is PARKSIDE / PARKSIDE
PERFORMANCE.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, asdict
from typing import Any, Iterable

import httpx

logger = logging.getLogger("parkside.scraper")

SEARCH_URL = "https://www.lidl.pl/q/api/search"
PRODUCT_BASE_URL = "https://www.lidl.pl"

# Brand ids returned by the API for the Parkside family of brands.
PARKSIDE_BRAND_IDS = {"PARK", "PARP"}

DEFAULT_PARAMS = {
    "locale": "pl_PL",
    "assortment": "PL",
    "version": "2.1.0",
    "q": "parkside",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
    "Referer": "https://www.lidl.pl/q/search?q=parkside",
}

PAGE_SIZE = 48


@dataclass
class ScrapedProduct:
    product_id: str
    title: str
    brand: str
    brand_id: str
    category: str
    url: str
    image: str
    currency: str
    price: float | None
    old_price: float | None
    discount_percent: int | None
    on_promotion: bool
    promo_end: str | None
    rating_average: float | None
    rating_count: int | None
    online_available: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_item(item: dict[str, Any]) -> ScrapedProduct | None:
    """Convert a single API "item" into a ScrapedProduct, or None to skip."""
    gridbox = item.get("gridbox") or {}
    data = gridbox.get("data") or {}
    if not data:
        return None

    brand = data.get("brand") or {}
    brand_id = (brand.get("id") or "").upper()
    brand_name = brand.get("name") or ""

    # Keep only Parkside-family brands.
    is_parkside = brand_id in PARKSIDE_BRAND_IDS or "PARKSIDE" in brand_name.upper()
    if not is_parkside:
        return None

    price_info = data.get("price") or {}
    discount = price_info.get("discount") or {}
    old_price = price_info.get("oldPrice")
    discount_percent = discount.get("percentageDiscount")
    on_promotion = bool(discount.get("showDiscount")) or old_price is not None

    product_id = str(data.get("productId") or item.get("code") or "").strip()
    if not product_id:
        return None

    canonical = data.get("canonicalUrl") or data.get("canonicalPath") or ""
    url = f"{PRODUCT_BASE_URL}{canonical}" if canonical.startswith("/") else canonical

    ratings = data.get("ratings") or {}
    stock = data.get("stockAvailability") or {}

    return ScrapedProduct(
        product_id=product_id,
        title=(data.get("fullTitle") or data.get("title") or "").strip(),
        brand=brand_name,
        brand_id=brand_id,
        category=data.get("category") or "",
        url=url,
        image=data.get("image") or "",
        currency=price_info.get("currencyCode") or "PLN",
        price=price_info.get("price"),
        old_price=old_price,
        discount_percent=discount_percent,
        on_promotion=on_promotion,
        promo_end=price_info.get("endDate"),
        rating_average=ratings.get("average"),
        rating_count=ratings.get("count"),
        online_available=bool(stock.get("onlineAvailable", data.get("online", False))),
    )


def fetch_all_products(
    *,
    max_pages: int = 60,
    delay: float = 0.4,
    timeout: float = 30.0,
) -> list[ScrapedProduct]:
    """Fetch every Parkside product from lidl.pl, paginating through the API.

    Returns a de-duplicated list of ScrapedProduct (one entry per product id).
    """
    products: dict[str, ScrapedProduct] = {}

    with httpx.Client(headers=HEADERS, timeout=timeout, follow_redirects=True) as client:
        offset = 0
        fetched = 0
        num_found: int | None = None

        for page in range(max_pages):
            params = {
                **DEFAULT_PARAMS,
                "fetchsize": PAGE_SIZE,
                "offset": offset,
            }
            logger.info("Fetching page %s (offset=%s)", page + 1, offset)

            resp = client.get(SEARCH_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()

            if num_found is None:
                num_found = payload["numFound"]
                logger.info("API reports %s total results for query", num_found)

            items: Iterable[dict[str, Any]] = payload.get("items") or []
            items = list(items)
            if not items:
                break
            fetched += len(items)

            for item in items:
                parsed = _parse_item(item)
                if parsed is not None:
                    products[parsed.product_id] = parsed

            offset += PAGE_SIZE
            if num_found is not None and offset >= num_found:
                break

            time.sleep(delay)

    # The API holds back the odd item, but a whole missing page means a truncated
    # result, and every product on it would look withdrawn from the shop.
    if fetched < num_found - PAGE_SIZE // 2:
        raise RuntimeError(f"Incomplete scrape: got {fetched} of {num_found} results")

    result = list(products.values())
    logger.info("Scraped %s unique Parkside products", len(result))
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    items = fetch_all_products()
    on_promo = sum(1 for p in items if p.on_promotion)
    print(f"Total Parkside products: {len(items)} | on promotion: {on_promo}")
    for p in items[:5]:
        print(f" - {p.product_id} {p.title[:50]} {p.price} {p.currency} promo={p.on_promotion}")

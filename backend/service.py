"""Scrape orchestration: runs the scraper and persists results.

Kept Python 3.6.8-compatible so the CRON update path runs on legacy shared
hosting (no PEP 563 future import / no 3.7+ syntax).
"""

import logging
import threading
from datetime import datetime, timezone

from . import database
from .scraper import fetch_all_products

logger = logging.getLogger("parkside.service")

_lock = threading.Lock()
_running = False


def is_running() -> bool:
    return _running


def run_scrape() -> dict:
    """Run a full scrape + persist. Guarded so only one runs at a time."""
    global _running
    if not _lock.acquire(blocking=False):
        logger.warning("Scrape already in progress, skipping")
        return {"status": "skipped", "reason": "already_running"}

    _running = True
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        database.init_db()
        products = fetch_all_products()
        result = database.save_products(products)
        finished = datetime.now(timezone.utc).isoformat(timespec="seconds")
        database.record_run(
            started_at=started,
            finished_at=finished,
            product_count=result["total"],
            promo_count=result["promo"],
            status="success",
            message=f"{result['history_rows']} price snapshots recorded",
        )
        logger.info("Scrape finished: %s", result)
        return {"status": "success", **result}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Scrape failed")
        database.record_run(
            started_at=started,
            finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            product_count=0,
            promo_count=0,
            status="error",
            message=str(exc),
        )
        return {"status": "error", "message": str(exc)}
    finally:
        _running = False
        _lock.release()

"""FastAPI application: REST API + static frontend for the Parkside tracker."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import database, service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("parkside.main")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# How often the background job re-scrapes lidl.pl (hours).
SCRAPE_INTERVAL_HOURS = 12

scheduler = BackgroundScheduler(timezone="UTC")


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()

    # If the database is empty, kick off an initial scrape in the background so
    # the first launch isn't blocked on a network round-trip.
    stats = database.get_stats()
    if stats["total_products"] == 0:
        logger.info("Empty database detected, starting initial scrape in background")
        threading.Thread(target=service.run_scrape, daemon=True).start()

    scheduler.add_job(
        service.run_scrape,
        trigger=IntervalTrigger(hours=SCRAPE_INTERVAL_HOURS),
        id="periodic_scrape",
        replace_existing=True,
        max_instances=1,
    )
    scheduler.start()
    logger.info("Scheduler started (every %s h)", SCRAPE_INTERVAL_HOURS)
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Parkside Price Tracker", version="1.0.0", lifespan=lifespan)


@app.get("/api/stats")
def api_stats():
    return database.get_stats()


@app.get("/api/products")
def api_products(
    search: str | None = Query(None),
    only_promo: bool = Query(False),
    only_performance: bool = Query(False),
    only_online: bool = Query(False),
    sort: str = Query("title"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=100),
):
    return database.list_products(
        search=search,
        only_promo=only_promo,
        only_performance=only_performance,
        only_online=only_online,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@app.get("/api/products/{product_id}")
def api_product(product_id: str):
    product = database.get_product(product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@app.post("/api/refresh")
def api_refresh():
    """Trigger a scrape on demand (non-blocking)."""
    if service.is_running():
        return {"status": "running", "message": "Scrape already in progress"}
    threading.Thread(target=service.run_scrape, daemon=True).start()
    return {"status": "started", "message": "Scrape started in background"}


@app.get("/api/status")
def api_status():
    return {"running": service.is_running()}


# Serve the frontend. API routes are declared above so they take precedence.
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/")
    def index():
        return FileResponse(FRONTEND_DIR / "index.html")

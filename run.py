"""Convenience launcher for the Parkside tracker.

Usage:
    python run.py            # start the web server (http://127.0.0.1:8000)
    python run.py scrape     # run a one-off scrape and exit
"""

import sys


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "scrape":
        import logging
        from backend import service

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        result = service.run_scrape()
        print(result)
        # Fail loudly so CI / cron stops here instead of publishing stale or empty data.
        if result["status"] != "success" or not result["total"]:
            sys.exit(1)
        return

    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()

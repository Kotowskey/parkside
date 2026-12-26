#!/bin/bash
# Cron job for dhosting.pl (and other shared hosting with SSH + Python).
#
# It (1) scrapes the latest Parkside data from lidl.pl, (2) appends price-history
# snapshots to the SQLite DB, (3) regenerates the static site, and (4) publishes
# it to the web root.
#
# Add it in dPanel: "Usługi dodatkowe" -> "Zadania CRON" -> Dodaj -> Profil: BASH,
# wskaż ten plik, ustaw interwał (np. raz dziennie).
#
# Before first run:  chmod 755 deploy/update.sh
# -----------------------------------------------------------------------------

set -e

# --- EDIT THESE TWO PATHS to match your account ------------------------------
APP_DIR="$HOME/parkside"                                            # gdzie wgrałeś kod
# Podstrona: katalog wewnątrz public_html -> dostępna pod TWOJADOMENA.pl/parkside/
WEB_ROOT="$HOME/domains/TWOJADOMENA.pl/public_html/parkside"        # katalog podstrony
# -----------------------------------------------------------------------------

cd "$APP_DIR"

# Use the project virtualenv if present, otherwise the system python3.
if [ -x "$APP_DIR/.venv/bin/python" ]; then
    PYTHON="$APP_DIR/.venv/bin/python"
else
    PYTHON="$(command -v python3 || command -v python)"
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Scraping lidl.pl ..."
"$PYTHON" run.py scrape

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Building static site ..."
"$PYTHON" build_static.py

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Publishing to $WEB_ROOT ..."
mkdir -p "$WEB_ROOT"
cp -f public/index.html  "$WEB_ROOT/"
cp -f public/styles.css  "$WEB_ROOT/"
cp -f public/app.js      "$WEB_ROOT/"
cp -f public/icon.png    "$WEB_ROOT/"
cp -f public/og.png      "$WEB_ROOT/"
cp -f public/data.json   "$WEB_ROOT/"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Done."

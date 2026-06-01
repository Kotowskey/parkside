# Parkside Tracker

Strona, która zbiera informacje o **wszystkich produktach Parkside** dostępnych
w sklepie internetowym [lidl.pl](https://www.lidl.pl). Dla każdego produktu
pokazuje **historię ceny** oraz to, czy jest **aktualnie w promocji**.

![stack](https://img.shields.io/badge/Python-3.11%2B-blue) ![stack](https://img.shields.io/badge/FastAPI-0.115-009688)

## Jak to działa

Lidl nie udostępnia publicznego API, ale strona sklepu renderuje siatkę
produktów z wewnętrznego endpointu wyszukiwarki:

```
https://www.lidl.pl/q/api/search?q=parkside&assortment=PL&locale=pl_PL
```

Scraper przechodzi przez wszystkie strony wyników (paginacja po `offset`),
zostawia tylko produkty marki **PARKSIDE®** / **PARKSIDE PERFORMANCE®**
(`brand.id` = `PARK` / `PARP`) i zapisuje je do bazy SQLite.

- **Cena bieżąca + promocja** — z pola `price` (`price`, `oldPrice`,
  `discount.percentageDiscount`, `endDate`).
- **Historia cen** — przy każdym uruchomieniu scrapera nowy punkt jest
  dopisywany **tylko gdy cena lub status promocji się zmienił**. Historia
  buduje się więc z czasem, a wykres w aplikacji pokazuje jej przebieg.

## Architektura

```
backend/
  scraper.py     # pobieranie + parsowanie produktów Parkside z lidl.pl
  database.py    # SQLite: tabele products, price_history, scrape_runs
  service.py     # orkiestracja scrape + zapis (z blokadą współbieżności)
  main.py        # FastAPI: REST API + serwowanie frontendu + harmonogram
frontend/
  index.html     # interfejs
  styles.css     # styl (ciemny motyw, akcenty Parkside)
  app.js         # logika UI + wykresy historii cen (Chart.js)
data/
  parkside.db    # generowana baza (poza gitem)
public/          # wygenerowana wersja statyczna (build_static.py, poza gitem)
deploy/
  update.sh      # skrypt CRON dla dhosting.pl (scrape + build + publikacja)
build_static.py  # eksport bazy -> statyczny katalog public/
run.py           # launcher (serwer / scrape)
```

## Uruchomienie

```powershell
# 1. Zależności (jednorazowo)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. (opcjonalnie) pierwsze pobranie danych
.\.venv\Scripts\python.exe run.py scrape

# 3. Start serwera
.\.venv\Scripts\python.exe run.py
```

Następnie otwórz **http://127.0.0.1:8000**.

> Przy pierwszym starcie, jeśli baza jest pusta, scrape uruchomi się
> automatycznie w tle — interfejs sam się odświeży po zakończeniu.

## Funkcje interfejsu

- Siatka wszystkich produktów Parkside ze zdjęciami i cenami.
- **Badge „PROMOCJA"** + przekreślona stara cena i procent rabatu.
- Wyszukiwarka, sortowanie (cena / ocena / nazwa / najnowsze) i filtr
  „tylko promocje".
- Szczegóły produktu z **wykresem historii ceny**, ceną min/max oraz linkiem
  do strony produktu na lidl.pl.
- Pasek statystyk (liczba produktów, promocje, Parkside / Performance, ostatnia
  aktualizacja).
- Przycisk **„Odśwież dane"** uruchamiający scrape na żądanie.

## API

| Endpoint | Opis |
|----------|------|
| `GET /api/products` | Lista produktów (`?search=`, `?only_promo=true`, `?only_performance=true`, `?sort=`, `?page=`, `?page_size=` max 100) |
| `GET /api/products/{id}` | Szczegóły produktu + historia cen |
| `GET /api/stats` | Statystyki zbiorcze |
| `POST /api/refresh` | Uruchomienie scrape w tle |
| `GET /api/status` | Czy scrape trwa |

## Harmonogram

Wbudowany `APScheduler` ponawia scrape **co 12 godzin** (parametr
`SCRAPE_INTERVAL_HOURS` w `backend/main.py`), dzięki czemu historia cen rośnie
automatycznie, gdy serwer działa.

## Wdrożenie na hosting współdzielony (dhosting.pl)

Hosting współdzielony słabo nadaje się do serwowania długo działającego procesu
FastAPI/ASGI. Dlatego do publikacji generujemy **wersję statyczną** strony
(HTML + JS + jeden plik `data.json`) i odświeżamy dane przez **CRON**. Cała
logika (wyszukiwanie, sortowanie, filtr promocji, wykresy) działa w przeglądarce
— serwer Pythona jest potrzebny tylko do *aktualizacji* danych, nie do ich
wyświetlania.

```powershell
# Lokalnie / na serwerze – wygeneruj katalog public/
python build_static.py
```

Powstaje katalog `public/` z plikami: `index.html`, `styles.css`, `app.js`,
`data.json` — gotowy do wgrania do katalogu domeny.

### Kroki na dhosting.pl

1. **Wgraj kod** (np. przez SSH/git) do katalogu domowego, np. `~/parkside`.
2. **Zainstaluj zależności** (przez SSH):
   ```bash
   cd ~/parkside
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
3. **Pierwsze pobranie + build**:
   ```bash
   .venv/bin/python run.py scrape
   .venv/bin/python build_static.py
   cp public/* ~/domains/TWOJADOMENA.pl/public_html/
   ```
   Strona jest już dostępna pod Twoją domeną.
4. **Automatyczne odświeżanie (CRON)** — w `deploy/update.sh` ustaw `APP_DIR` i
   `WEB_ROOT`, nadaj uprawnienia i dodaj zadanie w dPanelu:
   ```bash
   chmod 755 deploy/update.sh
   ```
   W dPanelu: **Usługi dodatkowe → Zadania CRON → Dodaj**, profil **BASH**,
   wskaż `~/parkside/deploy/update.sh`, interwał np. raz dziennie. Skrypt sam
   pobierze świeże dane, dopisze historię cen i opublikuje nowe `data.json`.

> Baza `data/parkside.db` na serwerze przechowuje **całą historię cen** między
> uruchomieniami crona — to ona sprawia, że wykresy z czasem się wypełniają.
> Nie kasuj jej przy aktualizacjach kodu.

### Uwaga o Pythonie na dhosting

Ścieżka CRON (`run.py scrape` + `build_static.py`) jest celowo napisana tak, by
działała na **Pythonie 3.6.8** i korzystała **wyłącznie z biblioteki
standardowej** (`urllib` zamiast `httpx`). Dzięki temu na hostingu **nie musisz
nic instalować przez pip** — wystarczy systemowy `python3`:

```bash
cd ~/parkside
python3 run.py scrape
python3 build_static.py
```

Pakiety z `requirements.txt` (FastAPI, uvicorn, APScheduler) są potrzebne tylko
do lokalnego serwera deweloperskiego (`backend/main.py`, wymaga Pythona 3.8+) —
**nie** do aktualizacji danych przez CRON.

Jeśli mimo to chcesz użyć virtualenva, a `python3 -m venv` nie jest dostępne na
Twoim planie, użyj instalacji do katalogu użytkownika
(`pip install --user -r requirements.txt`). Do uruchamiania CRON-a wymagany jest
aktywny dostęp SSH (włączany w dPanelu).

## Uwagi

Projekt edukacyjny / niekomercyjny, niezwiązany z Lidl ani Parkside. Korzysta z
publicznie dostępnego endpointu wyszukiwarki lidl.pl wyłącznie do odczytu, z
rozsądnym opóźnieniem między żądaniami.

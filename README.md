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
run.py           # launcher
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
- Pasek statystyk (liczba produktów, promocje, średnia cena, ostatnia
  aktualizacja).
- Przycisk **„Odśwież dane"** uruchamiający scrape na żądanie.

## API

| Endpoint | Opis |
|----------|------|
| `GET /api/products` | Lista produktów (`?search=`, `?only_promo=true`, `?sort=`) |
| `GET /api/products/{id}` | Szczegóły produktu + historia cen |
| `GET /api/stats` | Statystyki zbiorcze |
| `POST /api/refresh` | Uruchomienie scrape w tle |
| `GET /api/status` | Czy scrape trwa |

## Harmonogram

Wbudowany `APScheduler` ponawia scrape **co 12 godzin** (parametr
`SCRAPE_INTERVAL_HOURS` w `backend/main.py`), dzięki czemu historia cen rośnie
automatycznie, gdy serwer działa.

## Uwagi

Projekt edukacyjny / niekomercyjny, niezwiązany z Lidl ani Parkside. Korzysta z
publicznie dostępnego endpointu wyszukiwarki lidl.pl wyłącznie do odczytu, z
rozsądnym opóźnieniem między żądaniami.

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
- **Produkty wycofane** — strona pokazuje tylko to, co zwróciło ostatnie
  pobranie. Produkt, który zniknął ze sklepu, znika z listy i statystyk, ale jego
  historia zostaje w bazie i wraca razem z nim. Niepełna odpowiedź API kończy
  scrape błędem, żeby nie ukryć produktów, które nadal są w sprzedaży.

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
  icon.png       # ikona strony
  og.png         # obrazek w podglądzie linku (Facebook, WhatsApp)
data/
  parkside.db    # generowana baza (poza gitem)
public/          # wygenerowana wersja statyczna (build_static.py, poza gitem)
.github/workflows/
  pages.yml        # publikacja na GitHub Pages (kotowskey.github.io/parkside/)
  update-site.yml  # publikacja na dhosting.pl przez FTP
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
- Wyszukiwarka (działa bez polskich znaków i przy dowolnej kolejności słów),
  sortowanie (cena / ocena / nazwa / najnowsze) i filtr „tylko promocje".
- Szczegóły produktu z **wykresem historii ceny**, ceną min/max oraz linkiem
  do strony produktu na lidl.pl.
- Pasek statystyk (liczba produktów, promocje, Parkside / Performance, ostatnia
  aktualizacja).
- Przycisk **„Odśwież dane"** uruchamiający scrape na żądanie.
- Obsługa z klawiatury (Tab, Enter, Esc) i przez czytniki ekranu.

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

## Wersja na GitHub Pages (kotowskey.github.io)

Adres: **https://kotowskey.github.io/parkside/**

Workflow `.github/workflows/pages.yml` co godzinę (oraz po każdym pushu do `main`)
pobiera dane z lidl.pl, buduje wersję statyczną (`build_static.py`) i publikuje ją na
GitHub Pages. Nie potrzebuje hostingu, FTP ani sekretów i działa niezależnie od
wdrożenia na dhosting opisanego niżej. GitHub często opóźnia lub pomija zaplanowane
uruchomienia, więc w praktyce dane odświeżają się zwykle co 5–8 godzin.

**Jednorazowa konfiguracja**

1. **Settings → Pages → Build and deployment → Source**: wybierz **GitHub Actions**.
2. Wypchnij kod na `main` albo uruchom workflow ręcznie: **Actions → Publish to GitHub
   Pages → Run workflow**.

**Historia cen** jest w bazie `parkside.db`, którą workflow przenosi między
uruchomieniami w Actions cache. GitHub usuwa cache po 7 dniach bez użycia, dlatego kopia
bazy jest też publikowana razem ze stroną (`/parkside/parkside.db`) i po dłuższej
przerwie workflow wczytuje ją stamtąd. Niczego nie trzeba commitować do gita.

Gdy scrape się nie uda, workflow kończy się błędem, a na stronie zostaje poprzednia
wersja.

> W publicznym repozytorium GitHub wyłącza harmonogram po 60 dniach bez aktywności.
> Wznowisz go w **Actions → Publish to GitHub Pages → Enable workflow**. Historia cen
> przy tym nie przepada.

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

Powstaje katalog `public/` z plikami: `index.html`, `styles.css`, `app.js`, `icon.png`,
`og.png`, `data.json` — gotowy do wgrania do katalogu domeny.

Obrazek w podglądzie linku wymaga pełnego adresu strony. Podaj go przed budowaniem
w zmiennej środowiskowej `SITE_URL`, np. `https://TWOJADOMENA.pl/parkside/`. Wersja na
GitHub Pages ustawia ją sama.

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

Jeśli `python3 -m venv` nie jest dostępne na Twoim planie, użyj instalacji do
katalogu użytkownika: `pip install --user -r requirements.txt`, a w
`deploy/update.sh` ustaw `PYTHON` na `python3`. Wymagany jest też aktywny dostęp
SSH (włączany w dPanelu).

### Automatyzacja (GitHub Actions) — bez laptopa i bez Pythona na hostingu

Gdy na dhostingu **nie da się** uruchomić scrapera, najprostsza automatyzacja to
**harmonogram w GitHub Actions**: raz dziennie (lub ręcznie z zakładki Actions)
uruchamia się `run.py scrape` i `build_static.py` na serwerach GitHub, a gotowe
pliki z `public/` trafiają na Twoją domenę przez **FTP**.

**Jednorazowa konfiguracja**

1. Wypchnij repozytorium na **GitHub** (publiczne lub prywatne — prywatne ma
   limit minut Actions na darmowym planie, ale na codzienny scrape zwykle wystarczy).
2. Wgraj **pierwszą** stronę ręcznie (jak teraz) albo uruchom workflow ręcznie po
   kroku 4.
3. **Zachowanie historii z laptopa** (opcjonalnie, jednorazowo): w PowerShell
   ```powershell
   [Convert]::ToBase64String([IO.File]::ReadAllBytes("data\parkside.db"))
   ```
   Skopiuj wynik do secret `PARKSIDE_DB_BASE64`, uruchom workflow, po udanym runie
   **usuń** ten secret. Kolejne dni: tylko cache `parkside-db`.
4. W repozytorium na GitHub: **Settings → Secrets and variables → Actions → New
   repository secret** — dodaj:

   | Secret | Przykład / opis |
   |--------|------------------|
   | `FTP_SERVER` | `ftp.twojadomena.pl` (z dPanelu / danych FTP) |
   | `FTP_USERNAME` | login FTP |
   | `FTP_PASSWORD` | hasło FTP |
   | `FTP_SERVER_DIR` | katalog na serwerze, np. `/public_html/` lub `/domains/twojadomena.pl/public_html/parkside/` — **musi kończyć się `/`** |

5. Workflow jest w `.github/workflows/update-site.yml`. Harmonogram: codziennie
   06:00 UTC. Ręczne uruchomienie: **Actions → Update site → Run workflow**.

**Historia cen w chmurze** — między uruchomieniami GitHub trzyma `data/parkside.db`
w **Actions cache** (klucz `parkside-db`). Nie commituj bazy do gita.

**FTP wisi / `0 bytes` przez 30+ s** — GitHub nie dociera do kanału danych FTP
(passive mode / firewall). Sprawdź w **dPanel → Konta FTP** (edycja konta):

1. **Dostęp z dowolnego IP** (nie tylko Twojego domu) — Actions ma inne adresy
   przy każdym uruchomieniu.
2. **Katalog konta FTP** — jeśli przy tworzeniu konta wskazałeś już folder strony
   (np. `public_html/parkside`), ustaw secret `FTP_SERVER_DIR` na **pusty** albo `/`,
   nie pełną ścieżkę `domains/...` (inaczej upload idzie w złe miejsce i może wisieć).
3. Host FTP dokładnie jak w panelu (`ftp.domena.pl`), bez `https://`.

Deploy idzie przez `deploy/publish.sh` (**lftp**: najpierw FTPS, potem zwykły FTP).

**SFTP przez SSH (najpewniejsze na dhostingu)** — jeśli masz włączone SSH w dPanelu:

1. **Settings → Secrets**: `SSH_HOST` (np. `s123.dhosting.pl`), `SSH_USERNAME`,
   `SSH_PRIVATE_KEY` (klucz prywatny), `SSH_TARGET_DIR` (np.
   `domains/twojadomena.pl/public_html/parkside`).
2. **Settings → Variables → Actions**: `USE_SFTP` = `true`.
3. Uruchom workflow ponownie — upload przez SCP, bez FTP.

Inne opcje (płatne / bardziej skomplikowane): mały VPS, Render/Railway cron,
GitLab CI — ten sam schemat: scrape w CI + upload FTP.

## Uwagi

Projekt edukacyjny / niekomercyjny, niezwiązany z Lidl ani Parkside. Korzysta z
publicznie dostępnego endpointu wyszukiwarki lidl.pl wyłącznie do odczytu, z
rozsądnym opóźnieniem między żądaniami.

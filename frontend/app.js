// The app runs in two modes:
//  - API mode (default): talks to the FastAPI backend (/api/...).
//  - Static mode: when window.STATIC_DATA_URL is set, it loads a single
//    pre-generated JSON file and does all filtering/sorting in the browser.
//    This is what gets deployed to plain shared hosting (e.g. dhosting.pl).
const STATIC_URL = window.STATIC_DATA_URL || null;
const IS_STATIC = !!STATIC_URL;

const PAGE_SIZE = 100;

// ---------- Amazon Associates ----------
// Produkty Parkside są ekskluzywne dla Lidla, więc nie ma ich na Amazon.
// Kierujemy więc do wyszukiwania podobnych narzędzi z naszym tagiem partnerskim.
const AMAZON_TAG = "loucas05-21";
const AMAZON_DOMAIN = "amazon.pl";

function amazonSearchUrl(title) {
  const cleaned = (title || "")
    .replace(/PARKSIDE\s+PERFORMANCE/gi, "")
    .replace(/PARKSIDE/gi, "")
    .replace(/[®™]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const params = new URLSearchParams({
    k: cleaned || "elektronarzędzia",
    tag: AMAZON_TAG,
  });
  return `https://www.${AMAZON_DOMAIN}/s?${params.toString()}`;
}

const state = {
  search: "",
  onlyPromo: false,
  onlyPerformance: false,
  onlyOnline: false,
  sort: "title",
  page: 1,
  total: 0,
  totalPages: 1,
  products: [],
};

let searchTimer = null;
let priceChart = null;
let staticData = null; // promise of { stats, products } in static mode

const $ = (sel) => document.querySelector(sel);

function fmtPrice(value, currency = "PLN") {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("pl-PL", {
    style: "currency",
    currency: currency || "PLN",
  }).format(value);
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("pl-PL", { dateStyle: "medium", timeStyle: "short" });
}

function fmtDateShort(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString("pl-PL", { day: "2-digit", month: "short", year: "2-digit" });
}

function fmtDayHour(ms) {
  return new Date(ms).toLocaleString("pl-PL", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

// ---------- Data access layer ----------

async function fetchJson(url, options) {
  const r = await fetch(url, options);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

// Keeps the promise, so the stats and the list share one download. A failed one
// is forgotten, so that it can be retried.
function loadStatic() {
  staticData ??= fetchJson(STATIC_URL, { cache: "no-cache" }).catch((e) => {
    staticData = null;
    throw e;
  });
  return staticData;
}

async function getStats() {
  if (IS_STATIC) {
    const data = await loadStatic();
    return data.stats;
  }
  return fetchJson("/api/stats");
}

function isPerformanceProduct(p) {
  return p.brand_id === "PARP" || (p.brand || "").toUpperCase().includes("PERFORMANCE");
}

// Lower-case and strip diacritics, so "wkretarka" finds "wkrętarka".
// Keep in sync with _fold() in backend/database.py.
function fold(text) {
  return (text || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/ł/g, "l"); // "ł" has no decomposed form
}

function applyFilters(products) {
  let out = products.slice();
  if (state.search) {
    const words = fold(state.search).split(/\s+/);
    out = out.filter((p) => {
      const title = fold(p.title);
      return words.every((w) => title.includes(w));
    });
  }
  if (state.onlyPromo) {
    out = out.filter((p) => p.on_promotion);
  }
  if (state.onlyPerformance) {
    out = out.filter(isPerformanceProduct);
  }
  if (state.onlyOnline) {
    out = out.filter((p) => p.online_available);
  }
  const cmp = {
    title: (a, b) => (a.title || "").localeCompare(b.title || "", "pl"),
    "price-asc": (a, b) => (a.last_price ?? Infinity) - (b.last_price ?? Infinity),
    "price-desc": (a, b) => (b.last_price ?? -Infinity) - (a.last_price ?? -Infinity),
    rating: (a, b) => (b.rating_average ?? -1) - (a.rating_average ?? -1),
    newest: (a, b) => (b.first_seen || "").localeCompare(a.first_seen || ""),
  };
  out.sort(cmp[state.sort] || cmp.title);
  return out;
}

function paginateProducts(products, page) {
  const total = products.length;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * PAGE_SIZE;
  return {
    items: products.slice(start, start + PAGE_SIZE),
    total,
    page: safePage,
    page_size: PAGE_SIZE,
    total_pages: totalPages,
  };
}

async function getProducts() {
  if (IS_STATIC) {
    const data = await loadStatic();
    return paginateProducts(applyFilters(data.products), state.page);
  }
  const params = new URLSearchParams();
  if (state.search) params.set("search", state.search);
  if (state.onlyPromo) params.set("only_promo", "true");
  if (state.onlyPerformance) params.set("only_performance", "true");
  if (state.onlyOnline) params.set("only_online", "true");
  params.set("sort", state.sort);
  params.set("page", String(state.page));
  params.set("page_size", String(PAGE_SIZE));
  return fetchJson("/api/products?" + params.toString());
}

async function getProduct(productId) {
  if (IS_STATIC) {
    const data = await loadStatic();
    return data.products.find((p) => String(p.product_id) === String(productId)) || null;
  }
  const r = await fetch(`/api/products/${productId}`);
  if (!r.ok) return null;
  return r.json();
}

// ---------- Rendering ----------

async function refreshStats() {
  try {
    const s = await getStats();
    $("#statTotal").textContent = s.total_products ?? "—";
    $("#statPromo").textContent = s.promo_products ?? "—";
    $("#statParkside").textContent = s.parkside_products ?? "—";
    $("#statPerformance").textContent = s.performance_products ?? "—";
    const updated = s.last_run && s.last_run.finished_at ? s.last_run.finished_at : s.generated_at;
    $("#statUpdated").textContent = updated ? fmtDate(updated) : "—";
  } catch (e) {
    console.error(e);
  }
}

async function refreshProducts() {
  let data;
  try {
    data = await getProducts();
  } catch (e) {
    console.error(e);
    showLoadError();
    return;
  }
  $("#loadError").classList.add("hidden");
  state.products = data.items;
  state.total = data.total;
  state.totalPages = data.total_pages;
  state.page = data.page;
  renderGrid();
  renderPagination();
}

function renderPagination() {
  const nav = $("#pagination");
  if (!nav) return;

  if (state.totalPages <= 1) {
    nav.classList.add("hidden");
    nav.innerHTML = "";
    return;
  }
  nav.classList.remove("hidden");

  const pages = buildPageNumbers(state.page, state.totalPages);
  nav.innerHTML = `
    <button type="button" class="page-btn" data-page="${state.page - 1}" ${
      state.page <= 1 ? "disabled" : ""
    }>← Poprzednia</button>
    <div class="page-numbers">${pages
      .map((p) =>
        p === "…"
          ? `<span class="page-ellipsis">…</span>`
          : `<button type="button" class="page-num${p === state.page ? " active" : ""}" data-page="${p}" aria-label="Strona ${p}"${p === state.page ? ' aria-current="page"' : ""}>${p}</button>`
      )
      .join("")}</div>
    <button type="button" class="page-btn" data-page="${state.page + 1}" ${
      state.page >= state.totalPages ? "disabled" : ""
    }>Następna →</button>`;

  nav.querySelectorAll("[data-page]").forEach((btn) => {
    btn.addEventListener("click", () => goToPage(Number(btn.dataset.page)));
  });
}

function buildPageNumbers(current, total) {
  if (total <= 7) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const pages = [1];
  if (current > 3) pages.push("…");
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  for (let p = start; p <= end; p++) pages.push(p);
  if (current < total - 2) pages.push("…");
  pages.push(total);
  return pages;
}

function goToPage(page) {
  if (page < 1 || page > state.totalPages || page === state.page) return;
  state.page = page;
  refreshProducts().then(() => {
    $(".controls")?.scrollIntoView({ behavior: "smooth", block: "start" });
    // The clicked button is gone, so let Tab continue from the new products.
    $("#grid").focus({ preventScroll: true });
  });
}

function resetFilters() {
  state.page = 1;
  refreshProducts();
}

function renderGrid() {
  const grid = $("#grid");
  const empty = $("#emptyState");
  const count = $("#resultCount");
  const from = state.total ? (state.page - 1) * PAGE_SIZE + 1 : 0;
  const to = Math.min(state.page * PAGE_SIZE, state.total);
  count.textContent =
    state.total > PAGE_SIZE
      ? `${from}–${to} z ${state.total} produktów`
      : `${state.total} produktów`;

  if (!state.products.length) {
    grid.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  grid.innerHTML = state.products
    .map((p) => {
      const promo = p.on_promotion;
      const unavail = !p.online_available;
      const rating = p.rating_average
        ? `<div class="card-rating">★ ${p.rating_average.toFixed(1)} <span class="dim">(${p.rating_count || 0})</span></div>`
        : "";
      const cat = (p.category || "").split("/").pop() || "";
      const img = p.image ? `<img src="${p.image}" alt="" loading="lazy" />` : "";
      const oldPriceHtml =
        promo && p.last_old_price
          ? `<span class="price-old">${fmtPrice(p.last_old_price, p.currency)}</span>`
          : "";
      return `
      <article class="card" data-id="${p.product_id}">
        <div class="card-img">${img}</div>
        ${promo ? `<span class="promo-badge">PROMOCJA</span>` : ""}
        ${unavail ? `<span class="unavail-badge">niedostępny online</span>` : ""}
        <div class="card-body">
          <div class="card-cat" title="${p.category || ""}">${cat}</div>
          <button type="button" class="card-title" aria-haspopup="dialog"><span>${p.title}</span></button>
          ${rating}
          <div class="card-price-row">
            ${oldPriceHtml}
            <span class="price-now ${promo ? "promo" : ""}">${fmtPrice(p.last_price, p.currency)}</span>
          </div>
          <a class="card-amazon" href="${amazonSearchUrl(p.title)}" target="_blank" rel="sponsored noopener" title="Szukaj podobnych produktów na Amazon">Podobne na Amazon →</a>
        </div>
      </article>`;
    })
    .join("");

  grid.querySelectorAll(".card").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest(".card-amazon")) return; // pozwól otworzyć link afiliacyjny
      openModal(el.dataset.id);
    });
  });
}

async function openModal(productId) {
  const modal = $("#modal");
  const body = $("#modalBody");
  body.innerHTML = `<p style="padding:40px;text-align:center;color:var(--text-dim)">Ładowanie…</p>`;
  modal.showModal();

  const p = await getProduct(productId).catch(() => null);
  if (!p) {
    body.innerHTML = `<p style="padding:40px;text-align:center">Nie udało się wczytać produktu.</p>`;
    return;
  }
  const history = p.history || [];
  const last = history[history.length - 1] || {};
  const promo = !!p.on_promotion;

  const oldPriceHtml = last.old_price
    ? `<span class="old">${fmtPrice(last.old_price, p.currency)}</span>`
    : "";
  const pctHtml = last.discount_percent
    ? `<span class="pct">-${last.discount_percent}%</span>`
    : "";
  const promoNote =
    promo && last.promo_end
      ? `<div class="promo-note">Promocja do: ${fmtDate(last.promo_end)}</div>`
      : promo
      ? `<div class="promo-note">Produkt aktualnie w promocji</div>`
      : "";

  body.innerHTML = `
    <div class="modal-head">
      <div class="modal-img">${p.image ? `<img src="${p.image}" alt="" />` : ""}</div>
      <div>
        <h2 class="modal-title">${p.title}</h2>
        <div class="modal-cat">${p.category || ""}</div>
        <div class="modal-price">
          <span class="now ${promo ? "promo" : ""}">${fmtPrice(p.last_price, p.currency)}</span>
          ${oldPriceHtml}
          ${pctHtml}
        </div>
        ${promoNote}
      </div>
    </div>

    <div class="chips">
      <div class="chip"><div class="k">Najniższa cena</div><div class="v min">${fmtPrice(p.min_price, p.currency)}</div></div>
      <div class="chip"><div class="k">Najwyższa cena</div><div class="v max">${fmtPrice(p.max_price, p.currency)}</div></div>
      <div class="chip"><div class="k">Marka</div><div class="v">${p.brand || "Parkside"}</div></div>
      <div class="chip"><div class="k">Śledzony od</div><div class="v" style="font-size:13px">${fmtDateShort(p.first_seen)}</div></div>
    </div>

    <div class="chart-wrap">
      <h3>Historia ceny</h3>
      <p class="chart-hint">${
        history.length > 1
          ? "Cena rejestrowana przy każdej zmianie."
          : "Historia zacznie się budować przy kolejnych aktualizacjach danych."
      }</p>
      <canvas id="priceChart" height="220" role="img" aria-label="Wykres historii ceny"></canvas>
    </div>

    <div class="modal-actions">
      <a class="modal-link" href="${p.url}" target="_blank" rel="noopener">Zobacz na lidl.pl →</a>
      <a class="modal-link amazon" href="${amazonSearchUrl(p.title)}" target="_blank" rel="sponsored noopener">Znajdź podobne na Amazon →</a>
    </div>
    <p class="affiliate-note">Link partnerski Amazon — jako Partner Amazon zarabiamy na kwalifikujących się zakupach.</p>
  `;

  renderChart(p);
}

function renderChart(p) {
  const ctx = document.getElementById("priceChart");
  if (!ctx) return;
  if (priceChart) priceChart.destroy();

  const points = (p.history || []).map((h) => ({
    x: Date.parse(h.scraped_at),
    y: h.price,
    promo: !!h.on_promotion,
  }));
  if (!points.length) return;
  // A row is only stored when the price changes, so carry the current one on until now.
  points.push({ ...points[points.length - 1], x: Date.now() });

  const from = points[0].x;
  const to = points[points.length - 1].x;
  const showHours = to - from < 4 * 24 * 3600 * 1000;

  priceChart = new Chart(ctx, {
    type: "line",
    data: {
      datasets: [
        {
          label: `Cena (${p.currency})`,
          data: points,
          borderColor: "#1ee0cf",
          backgroundColor: "rgba(30,224,207,.12)",
          borderWidth: 2,
          fill: true,
          stepped: true,
          clip: 6, // keep the first dot whole at the edge of the chart
          // Dots mark recorded changes, so none for the closing "now" point.
          pointRadius: points.map((_, i) =>
            points.length > 30 || i === points.length - 1 ? 0 : 4
          ),
          pointBackgroundColor: points.map((pt) => (pt.promo ? "#ff5c5c" : "#1ee0cf")),
          tension: 0,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => fmtDate(items[0].parsed.x),
            label: (c) =>
              fmtPrice(c.parsed.y, p.currency) + (c.raw.promo ? "  • promocja" : ""),
          },
        },
      },
      scales: {
        x: {
          // Real time axis, so the width of a step shows how long the price lasted.
          type: "linear",
          min: from,
          max: to,
          afterBuildTicks: (axis) => {
            // Evenly spaced dates from the first record to now, as many as fit.
            const steps = Math.min(4, Math.max(1, Math.floor(axis.width / 130)));
            axis.ticks = Array.from({ length: steps + 1 }, (_, i) => ({
              value: from + (i / steps) * (to - from),
            }));
          },
          grid: { color: "rgba(255,255,255,.05)" },
          ticks: {
            color: "#93a4b3",
            maxRotation: 0,
            autoSkip: false,
            align: "inner",
            callback: (v) => (showHours ? fmtDayHour(v) : fmtDateShort(v)),
          },
        },
        y: {
          grid: { color: "rgba(255,255,255,.05)" },
          ticks: { color: "#93a4b3", callback: (v) => v + " zł" },
        },
      },
    },
  });
}

function closeModal() {
  $("#modal").close();
}

async function triggerRefresh() {
  const btn = $("#refreshBtn");
  btn.disabled = true;
  btn.classList.add("spinning");
  showBanner("Pobieranie najnowszych danych z lidl.pl… To może potrwać ~30 sekund.");

  await fetch("/api/refresh", { method: "POST" });

  const poll = setInterval(async () => {
    const r = await fetch("/api/status");
    const s = await r.json();
    if (!s.running) {
      clearInterval(poll);
      btn.disabled = false;
      btn.classList.remove("spinning");
      hideBanner();
      await refreshStats();
      await refreshProducts();
    }
  }, 3000);
}

function showBanner(msg) {
  const b = $("#banner");
  b.textContent = msg;
  b.classList.remove("hidden");
}
function hideBanner() {
  $("#banner").classList.add("hidden");
}

function showSkeletons() {
  $("#grid").innerHTML = Array.from({ length: 10 })
    .map(() => `<div class="skeleton"></div>`)
    .join("");
}

function showLoadError() {
  $("#grid").innerHTML = "";
  $("#resultCount").textContent = "";
  $("#pagination").classList.add("hidden");
  $("#emptyState").classList.add("hidden");
  $("#loadError").classList.remove("hidden");
}

function load() {
  $("#loadError").classList.add("hidden");
  showSkeletons();
  refreshStats();
  refreshProducts();
}

function init() {
  $("#searchInput").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    state.search = e.target.value.trim();
    searchTimer = setTimeout(resetFilters, 250);
  });
  $("#promoOnly").addEventListener("change", (e) => {
    state.onlyPromo = e.target.checked;
    resetFilters();
  });
  $("#performanceOnly").addEventListener("change", (e) => {
    state.onlyPerformance = e.target.checked;
    resetFilters();
  });
  $("#onlineOnly").addEventListener("change", (e) => {
    state.onlyOnline = e.target.checked;
    resetFilters();
  });
  $("#sortSelect").addEventListener("change", (e) => {
    state.sort = e.target.value;
    resetFilters();
  });
  $("#modalClose").addEventListener("click", closeModal);
  $(".modal-backdrop").addEventListener("click", closeModal);
  // Fires for the Escape key too, which <dialog> handles itself.
  $("#modal").addEventListener("close", () => {
    priceChart?.destroy();
    priceChart = null;
  });

  const refreshBtn = $("#refreshBtn");
  if (IS_STATIC) {
    // No live backend to refresh against — hide the button.
    if (refreshBtn) refreshBtn.style.display = "none";
  } else {
    if (refreshBtn) refreshBtn.addEventListener("click", triggerRefresh);
  }

  $("#retryBtn").addEventListener("click", () => {
    load();
    $("#grid").focus({ preventScroll: true }); // the button has just disappeared
  });

  load();

  if (!IS_STATIC) {
    // First launch may still be populating the DB; keep polling briefly.
    const bootPoll = setInterval(async () => {
      const s = await getStats().catch(() => null);
      if (!s) return; // no answer, and the list already says so
      if (s.total_products > 0) {
        clearInterval(bootPoll);
        if (state.total) return; // already on screen
        hideBanner();
        refreshStats();
        refreshProducts();
      } else {
        showBanner("Trwa pierwsze pobieranie produktów Parkside z lidl.pl…");
      }
    }, 4000);
    setTimeout(() => clearInterval(bootPoll), 120000);
  }
}

init();

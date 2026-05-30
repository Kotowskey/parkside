const state = {
  search: "",
  onlyPromo: false,
  sort: "title",
  products: [],
};

let searchTimer = null;
let priceChart = null;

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

async function fetchStats() {
  try {
    const r = await fetch("/api/stats");
    const s = await r.json();
    $("#statTotal").textContent = s.total_products ?? "—";
    $("#statPromo").textContent = s.promo_products ?? "—";
    $("#statAvg").textContent = s.avg_price ? fmtPrice(s.avg_price) : "—";
    $("#statPoints").textContent = s.history_points ?? "—";
    $("#statUpdated").textContent =
      s.last_run && s.last_run.finished_at ? fmtDate(s.last_run.finished_at) : "—";
  } catch (e) {
    console.error(e);
  }
}

async function fetchProducts() {
  const params = new URLSearchParams();
  if (state.search) params.set("search", state.search);
  if (state.onlyPromo) params.set("only_promo", "true");
  params.set("sort", state.sort);

  const r = await fetch("/api/products?" + params.toString());
  state.products = await r.json();
  renderGrid();
}

function renderGrid() {
  const grid = $("#grid");
  const empty = $("#emptyState");
  const count = $("#resultCount");

  count.textContent = `${state.products.length} produktów`;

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
      const img = p.image
        ? `<img src="${p.image}" alt="" loading="lazy" />`
        : "";
      return `
      <article class="card" data-id="${p.product_id}">
        <div class="card-img">${img}</div>
        ${promo ? `<span class="promo-badge">PROMOCJA</span>` : ""}
        ${unavail ? `<span class="unavail-badge">niedostępny online</span>` : ""}
        <div class="card-body">
          <div class="card-cat" title="${p.category || ""}">${cat}</div>
          <div class="card-title">${p.title}</div>
          ${rating}
          <div class="card-price-row">
            <span class="price-now ${promo ? "promo" : ""}">${fmtPrice(p.last_price, p.currency)}</span>
          </div>
        </div>
      </article>`;
    })
    .join("");

  grid.querySelectorAll(".card").forEach((el) => {
    el.addEventListener("click", () => openModal(el.dataset.id));
  });
}

async function openModal(productId) {
  const modal = $("#modal");
  const body = $("#modalBody");
  body.innerHTML = `<p style="padding:40px;text-align:center;color:var(--text-dim)">Ładowanie…</p>`;
  modal.classList.remove("hidden");

  const r = await fetch(`/api/products/${productId}`);
  if (!r.ok) {
    body.innerHTML = `<p style="padding:40px;text-align:center">Nie znaleziono produktu.</p>`;
    return;
  }
  const p = await r.json();
  const last = p.history[p.history.length - 1] || {};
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
        <div class="modal-title">${p.title}</div>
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
        p.history.length > 1
          ? "Cena rejestrowana przy każdej zmianie."
          : "Historia zacznie się budować przy kolejnych aktualizacjach danych."
      }</p>
      <canvas id="priceChart" height="220"></canvas>
    </div>

    <a class="modal-link" href="${p.url}" target="_blank" rel="noopener">Zobacz na lidl.pl →</a>
  `;

  renderChart(p);
}

function renderChart(p) {
  const ctx = document.getElementById("priceChart");
  if (!ctx) return;
  if (priceChart) priceChart.destroy();

  // Build a step-style series. Duplicate the last point to "today" so a flat
  // line is visible even with a single data point.
  const points = p.history.map((h) => ({ x: h.scraped_at, y: h.price }));
  if (points.length === 1) {
    points.push({ x: new Date().toISOString(), y: points[0].y });
  }

  const labels = points.map((pt) => fmtDateShort(pt.x));
  const data = points.map((pt) => pt.y);
  const promoFlags = p.history.map((h) => !!h.on_promotion);

  priceChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: `Cena (${p.currency})`,
          data,
          borderColor: "#1ee0cf",
          backgroundColor: "rgba(30,224,207,.12)",
          borderWidth: 2,
          fill: true,
          stepped: true,
          pointRadius: data.length > 30 ? 0 : 4,
          pointBackgroundColor: points.map((pt, i) =>
            promoFlags[i] ? "#ff5c5c" : "#1ee0cf"
          ),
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
            label: (c) =>
              fmtPrice(c.parsed.y, p.currency) +
              (promoFlags[c.dataIndex] ? "  • promocja" : ""),
          },
        },
      },
      scales: {
        x: { grid: { color: "rgba(255,255,255,.05)" }, ticks: { color: "#93a4b3", maxRotation: 0, autoSkip: true } },
        y: {
          grid: { color: "rgba(255,255,255,.05)" },
          ticks: { color: "#93a4b3", callback: (v) => v + " zł" },
        },
      },
    },
  });
}

function closeModal() {
  $("#modal").classList.add("hidden");
  if (priceChart) {
    priceChart.destroy();
    priceChart = null;
  }
}

async function triggerRefresh() {
  const btn = $("#refreshBtn");
  btn.disabled = true;
  btn.classList.add("spinning");
  showBanner("Pobieranie najnowszych danych z lidl.pl… To może potrwać ~30 sekund.");

  await fetch("/api/refresh", { method: "POST" });

  // Poll status until the scrape finishes.
  const poll = setInterval(async () => {
    const r = await fetch("/api/status");
    const s = await r.json();
    if (!s.running) {
      clearInterval(poll);
      btn.disabled = false;
      btn.classList.remove("spinning");
      hideBanner();
      await fetchStats();
      await fetchProducts();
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

function init() {
  // Search (debounced)
  $("#searchInput").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    state.search = e.target.value.trim();
    searchTimer = setTimeout(fetchProducts, 250);
  });
  $("#promoOnly").addEventListener("change", (e) => {
    state.onlyPromo = e.target.checked;
    fetchProducts();
  });
  $("#sortSelect").addEventListener("change", (e) => {
    state.sort = e.target.value;
    fetchProducts();
  });
  $("#refreshBtn").addEventListener("click", triggerRefresh);
  $("#modalClose").addEventListener("click", closeModal);
  $(".modal-backdrop").addEventListener("click", closeModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });

  showSkeletons();
  fetchStats();
  fetchProducts();

  // If the DB is still being populated on first launch, keep polling.
  const bootPoll = setInterval(async () => {
    const r = await fetch("/api/stats");
    const s = await r.json();
    if (s.total_products > 0) {
      clearInterval(bootPoll);
      fetchStats();
      fetchProducts();
    } else {
      showBanner("Trwa pierwsze pobieranie produktów Parkside z lidl.pl…");
    }
  }, 4000);
  // Stop boot polling after 2 minutes regardless.
  setTimeout(() => clearInterval(bootPoll), 120000);
}

init();

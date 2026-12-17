/* TCGask PWA · cliente de la API REST de TCGask (sin dependencias ni compilación).
   Pantallas: Mis cartas · Búsqueda · Escanear (OCR) · Ajustes (llaves). */
"use strict";

const PROD_API = "https://tcgask.nodewaypoint.com/api/v1";
const MAX_UPLOAD = 5 * 1024 * 1024; // límite de la API
const PAGE = 24;
// Si el gateway sirve la app (/app), la API está en el mismo origen.
const DEFAULT_API = location.protocol.startsWith("http") && location.pathname.startsWith("/app")
  ? `${location.origin}/api/v1` : PROD_API;

/* ================= Estado y almacenamiento ================= */
const store = {
  get: (k, d) => { try { const v = localStorage.getItem(`tcgask.${k}`); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set: (k, v) => localStorage.setItem(`tcgask.${k}`, JSON.stringify(v)),
  del: (k) => localStorage.removeItem(`tcgask.${k}`),
};
const state = {
  base: store.get("base", DEFAULT_API),
  key: store.get("key", ""),
  lang: store.get("lang", "es"),
  autoAdd: store.get("autoAdd", false),
  collection: store.get("collection", []), // [{id,name,set,set_id,number,image,lang,qty,usd,eur,added,updated}]
  scans: store.get("scans", []),           // escaneos recientes (máx. 20)
  search: { params: null, page: 1, total: 0 },
  sets: { page: 1, items: [], total: 0 },
};
const saveCollection = () => store.set("collection", state.collection);
const saveScans = () => store.set("scans", state.scans.slice(0, 20));

/* ================= Utilidades ================= */
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, cur) => (v == null ? "—" : new Intl.NumberFormat("es-MX", { style: "currency", currency: cur, currencyDisplay: cur === "USD" ? "narrowSymbol" : "symbol" }).format(v));
const usd = (v) => (v == null ? "—" : `${fmt(v, "USD")} USD`);
const date = (v) => (v ? new Date(v).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" }) : "—");
const shortDate = (v) => (v ? new Date(v).toLocaleDateString("es-MX", { dateStyle: "medium" }) : "—");
// TCGdex da las URLs de imagen sin calidad ni extensión.
const cardImg = (url, q = "low") => (url ? `${url}/${q}.webp` : "");
const setImg = (url) => (url ? `${url}.png` : "");
const imgTag = (src, alt) => (src ? `<img loading="lazy" src="${esc(src)}" alt="${esc(alt || "")}">` : `<div class="noimg">Sin imagen</div>`);
const loadingHtml = (t) => `<div class="loading"><span class="ball-big"></span>${esc(t)}</div>`;
const CARD_ID = /^[a-z0-9.]+-[a-z0-9.]+$/i;

// Colores de tipo (TCGdex devuelve el nombre en el idioma pedido).
const TYPE_COLORS = {
  fire: "#F08030", fuego: "#F08030", water: "#6890F0", agua: "#6890F0", grass: "#78C850", planta: "#78C850",
  lightning: "#E6B800", rayo: "#E6B800", "eléctrico": "#E6B800", psychic: "#F85888", "psíquico": "#F85888",
  fighting: "#C03028", lucha: "#C03028", darkness: "#5A4A3E", oscuro: "#5A4A3E", oscuridad: "#5A4A3E",
  metal: "#8C8CA8", "metálico": "#8C8CA8", dragon: "#7038F8", "dragón": "#7038F8", fairy: "#EE99AC", hada: "#EE99AC",
  colorless: "#A8A878", incoloro: "#A8A878", normal: "#A8A878",
};
const typeColor = (t) => TYPE_COLORS[String(t || "").toLowerCase()] || "#8a90a6";

/* ================= Avisos ================= */
const toastEl = $("#toast");
function toast(html, kind = "", ms = 3500) {
  const sheet = $("#sheet");
  (sheet.open ? sheet : document.body).appendChild(toastEl); // visible sobre la hoja abierta
  toastEl.className = `toast show ${kind}`;
  toastEl.innerHTML = html;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => toastEl.classList.remove("show"), ms);
}

/* ================= Cliente de la API ================= */
class ApiError extends Error {
  constructor(status, code, message, retryAfter, requestId) { super(message); Object.assign(this, { status, code, retryAfter, requestId }); }
}

async function api(path, { method = "GET", query, body, form, auth = true } = {}) {
  const url = new URL(state.base.replace(/\/+$/, "") + path);
  for (const [k, v] of Object.entries(query || {})) if (v !== "" && v != null) url.searchParams.set(k, v);
  const headers = {};
  if (auth) {
    if (!state.key) throw new ApiError(401, "no_key", "Necesitas una llave para usar la API.");
    headers["X-API-Key"] = state.key;
  }
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, { method, headers, body: payload }); }
  catch {
    throw navigator.onLine === false
      ? new ApiError(0, "offline", "El dispositivo no tiene conexión a internet.")
      : new ApiError(0, "network", "No se pudo conectar con la API.");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const e = data?.error || {};
    throw new ApiError(res.status, e.code || "http_error", e.message || `Error HTTP ${res.status}`,
      res.headers.get("Retry-After"), res.headers.get("X-Request-ID"));
  }
  return data;
}

/* ================= Pantalla de error ================= */
// Mascota original (pokébola con cara) con una expresión por tipo de error.
function mascot(mood) {
  const eyes = {
    confused: `<circle cx="78" cy="104" r="9" fill="#1b1f2e"/><circle cx="122" cy="104" r="9" fill="#1b1f2e"/><circle cx="81" cy="101" r="3" fill="#fff"/><circle cx="125" cy="101" r="3" fill="#fff"/>`,
    dizzy: `<path d="M70 96l16 16M86 96l-16 16M114 96l16 16M130 96l-16 16" stroke="#1b1f2e" stroke-width="6" stroke-linecap="round"/>`,
    sleep: `<path d="M68 106q10 8 20 0M112 106q10 8 20 0" stroke="#1b1f2e" stroke-width="6" fill="none" stroke-linecap="round"/>`,
    sad: `<circle cx="78" cy="106" r="8" fill="#1b1f2e"/><circle cx="122" cy="106" r="8" fill="#1b1f2e"/><path d="M66 90l18 6M134 90l-18 6" stroke="#1b1f2e" stroke-width="5" stroke-linecap="round"/>`,
    lock: `<circle cx="78" cy="104" r="9" fill="#1b1f2e"/><circle cx="122" cy="104" r="9" fill="#1b1f2e"/>`,
  }[mood] || "";
  const mouth = { sleep: `<ellipse cx="100" cy="138" rx="7" ry="5" fill="#1b1f2e"/>`, sad: `<path d="M86 142q14-12 28 0" stroke="#1b1f2e" stroke-width="5" fill="none" stroke-linecap="round"/>` }[mood]
    || `<path d="M88 138q12 8 24 0" stroke="#1b1f2e" stroke-width="5" fill="none" stroke-linecap="round"/>`;
  const extra = {
    confused: `<text x="150" y="58" class="m-q">?</text><text x="28" y="74" class="m-q m-q2">?</text>`,
    dizzy: `<g class="m-stars"><text x="150" y="56" class="m-s">✦</text><text x="36" y="60" class="m-s">✦</text><text x="96" y="34" class="m-s">✦</text></g>`,
    sleep: `<text x="146" y="62" class="m-z">z</text><text x="162" y="42" class="m-z m-z2">Z</text>`,
    sad: `<path d="M140 96q6 10 0 16q-6-6 0-16z" fill="#5aa9ff"/>`,
    lock: `<g transform="translate(140 30)"><rect x="0" y="18" width="34" height="28" rx="6" fill="#FFCB05" stroke="#1b1f2e" stroke-width="4"/><path d="M7 18v-6a10 10 0 0 1 20 0v6" fill="none" stroke="#1b1f2e" stroke-width="4"/></g>`,
  }[mood] || "";
  return `<svg class="mascot" viewBox="0 0 200 200" aria-hidden="true">
    <ellipse cx="100" cy="186" rx="52" ry="8" fill="rgb(0 0 0 / .12)"/>
    <g class="m-body">
      <circle cx="100" cy="112" r="70" fill="#fff" stroke="#1b1f2e" stroke-width="6"/>
      <path d="M30 112a70 70 0 0 1 140 0z" fill="#E3350D" stroke="#1b1f2e" stroke-width="6" stroke-linejoin="round"/>
      <rect x="30" y="106" width="140" height="12" fill="#1b1f2e"/>
      <circle cx="100" cy="112" r="15" fill="#fff" stroke="#1b1f2e" stroke-width="6"/>
      <g transform="translate(0 38)">${eyes}</g>
      <g transform="translate(0 26)">${mouth}</g>
      <ellipse cx="58" cy="156" rx="9" ry="5" fill="#ffb3a7" opacity=".8"/><ellipse cx="142" cy="156" rx="9" ry="5" fill="#ffb3a7" opacity=".8"/>
    </g>${extra}</svg>`;
}

// Qué pasó, por código de error (título, descripción y expresión de la mascota).
const ERRORS = {
  offline: { title: "Sin internet", desc: "Tu dispositivo no tiene conexión. Revisa tu Wi-Fi o datos móviles y vuelve a intentar.", mood: "dizzy" },
  network: { title: "No pudimos llegar a la API", desc: "El servidor de TCGask no respondió. Puede estar apagado o la URL base en Ajustes es incorrecta.", mood: "dizzy" },
  no_key: { title: "Necesitas una llave", desc: "Para usar TCGask necesitas una llave de acceso. Regístrate gratis en Ajustes, solo toma un momento.", mood: "lock" },
  400: { title: "Solicitud inválida", desc: "Algún dato que enviamos no es válido. Revisa lo que escribiste e intenta de nuevo.", mood: "confused" },
  401: { title: "Llave no válida", desc: "Tu llave falta, expiró o fue revocada. Guarda otra llave o crea una nueva en Ajustes.", mood: "lock" },
  404: { title: "No encontrada", desc: "La carta o expansión que buscas no existe en TCGdex. Revisa el id o busca por nombre.", mood: "confused" },
  bad_file: { title: "Formato no soportado", desc: "Solo se pueden escanear imágenes JPEG, PNG o WebP. Elige otra foto.", mood: "confused" },
  413: { title: "Imagen muy pesada", desc: "La foto pasa de 5 MB. Toma la foto de nuevo o elige una más ligera.", mood: "sad" },
  422: { title: "No pudimos identificar la carta", desc: "El OCR no leyó la carta con suficiente confianza. Usa buena luz, evita reflejos y que se vean el nombre y el número.", mood: "confused" },
  429: { title: "Demasiadas solicitudes", desc: "Se superó el límite de 60 solicitudes por minuto de tu llave. Espera un momento y vuelve a intentar.", mood: "sleep" },
  500: { title: "Error interno", desc: "Algo falló dentro del servidor de TCGask. Intenta de nuevo en unos minutos.", mood: "sad" },
  502: { title: "TCGdex falló", desc: "La fuente de datos (TCGdex) respondió con error y no había datos de respaldo. Intenta más tarde.", mood: "sad" },
  503: { title: "Servicio no disponible", desc: "Uno de los servicios de TCGask está caído o en mantenimiento. Intenta de nuevo en unos minutos.", mood: "sleep" },
  504: { title: "Tiempo agotado", desc: "El servicio tardó demasiado en responder. Puede estar saturado; intenta de nuevo.", mood: "sleep" },
};
const DEFAULT_ERROR = { title: "Algo salió mal", desc: "Ocurrió un error inesperado. Intenta de nuevo.", mood: "confused" };

const errScreen = $("#errorScreen");
let errTimer = null;

/** Muestra la pantalla de error. `retry`: función para reintentar (opcional). */
function showError(err, retry) {
  if (!(err instanceof ApiError)) err = new ApiError(-1, "client_error", err?.message || String(err));
  const info = ERRORS[err.code] || ERRORS[err.status] || (err.status >= 500 ? ERRORS[500] : DEFAULT_ERROR);
  const needsKey = err.status === 401;
  if ($("#sheet").open) $("#sheet").close();
  clearInterval(errTimer);

  $("#errMascot").innerHTML = mascot(info.mood);
  $("#errCode").textContent = err.status > 0 ? err.status : "!";
  $("#errSlug").textContent = err.code;
  $("#errTitle").textContent = info.title;
  $("#errDesc").textContent = info.desc;
  // El mensaje del servidor solo se muestra si agrega algo a la descripción.
  const detail = err.message && !["network", "offline", "no_key"].includes(err.code) ? err.message : "";
  $("#errDetail").textContent = detail ? `Detalle: ${detail}` : "";
  $("#errDetail").hidden = !detail;
  $("#errReq").textContent = err.requestId ? `ID de solicitud: ${err.requestId}` : "";

  const primary = $("#errPrimary");
  primary.disabled = false;
  if (needsKey) { primary.textContent = "Ir a Ajustes"; primary.onclick = () => { hideError(); location.hash = "ajustes"; }; }
  else if (retry) { primary.textContent = "Reintentar"; primary.onclick = () => { hideError(); retry(); }; }
  else { primary.textContent = err.status === 422 || err.status === 413 ? "Tomar otra foto" : "Entendido"; primary.onclick = hideError; }
  $("#errSecondary").hidden = !(needsKey || retry);

  // 429: cuenta regresiva con Retry-After antes de permitir reintentar.
  const wait = err.status === 429 ? parseInt(err.retryAfter) || 0 : 0;
  if (wait > 0 && retry) {
    let left = wait;
    const label = () => { primary.textContent = left > 0 ? `Reintentar en ${left} s` : "Reintentar"; primary.disabled = left > 0; };
    label();
    errTimer = setInterval(() => { left--; label(); if (left <= 0) clearInterval(errTimer); }, 1000);
  }

  errScreen.className = `error-screen ${err.status >= 500 || err.status === 0 ? "server" : ""}`;
  errScreen.hidden = false;
  primary.focus();
}

function hideError() {
  clearInterval(errTimer);
  errScreen.hidden = true;
}
$("#errSecondary").addEventListener("click", hideError);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !errScreen.hidden) hideError(); });

// Precio principal de una carta: TCGplayer (mercado) en USD y Cardmarket (tendencia) en EUR.
function mainPrices(p) {
  const m = p?.markets || [];
  const t = m.find((x) => x.market === "tcgplayer" && x.market_price != null) || m.find((x) => x.market === "tcgplayer" && x.mid != null);
  const c = m.find((x) => x.market === "cardmarket" && (x.trend != null || x.avg != null));
  return { usd: t ? (t.market_price ?? t.mid) : null, usdVariant: t?.variant, eur: c ? (c.trend ?? c.avg) : null, eurVariant: c?.variant };
}

/* ================= Navegación ================= */
const VIEWS = ["cartas", "buscar", "escanear", "ajustes"];
function route() {
  const name = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "cartas";
  VIEWS.forEach((v) => $(`#view-${v}`).classList.toggle("hidden", v !== name));
  $$(".tabbar a").forEach((a) => a.classList.toggle("active", a.dataset.view === name));
  document.title = `${$(`#view-${name}`).dataset.title} · TCGask`;
  if (name === "escanear") startCamera(); else stopCamera();
  if (name === "ajustes") { renderSettings(); checkHealth(); if (state.key) loadKeys(); }
  if (name === "cartas") renderCollection();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);

/* ================= Detalle de carta (hoja inferior) ================= */
const sheet = $("#sheet");
$("#sheetClose").addEventListener("click", () => sheet.close());
sheet.addEventListener("click", (e) => { if (e.target === sheet) sheet.close(); });

async function openCard(id, lang = state.lang, extra = {}) {
  $("#sheetBody").innerHTML = loadingHtml("Cargando carta y precios…");
  if (!sheet.open) sheet.showModal();
  try {
    const [card, prices] = await Promise.all([
      extra.card || api(`/cards/${encodeURIComponent(id)}`, { query: { lang } }),
      extra.prices !== undefined ? extra.prices
        : api(`/cards/${encodeURIComponent(id)}/prices`).catch((e) => (e.status === 404 ? null : Promise.reject(e))),
    ]);
    // Mantener el precio de la colección al día cuando se abre una carta.
    const owned = state.collection.find((c) => c.id === card.id);
    if (owned && prices) { Object.assign(owned, priceFields(prices)); saveCollection(); renderCollection(); }
    renderDetail(card, prices, lang, extra.recognition);
  } catch (err) {
    sheet.close();
    showError(err, () => openCard(id, lang, extra));
  }
}

const priceFields = (p) => { const m = mainPrices(p); return { usd: m.usd, eur: m.eur, updated: new Date().toISOString() }; };

function renderDetail(c, prices, lang, rec) {
  const types = (c.types || []).map((t) => `<span class="chip type" style="background:${typeColor(t)}">${esc(t)}</span>`).join("");
  const chips = [c.category, c.rarity].filter(Boolean).map((x) => `<span class="chip">${esc(x)}</span>`).join("");
  const attacks = (c.attacks || []).map((a) => `
    <div class="attack">
      <div class="row-between">
        <span>${(a.cost || []).map((t) => `<i class="energy" style="background:${typeColor(t)}" title="${esc(t)}"></i>`).join("")} <b>${esc(a.name)}</b></span>
        <span class="dmg">${esc(a.damage || "")}</span>
      </div>
      ${a.effect ? `<p>${esc(a.effect)}</p>` : ""}
    </div>`).join("");
  const wr = (c.weakness || c.resistance || c.retreat_cost != null) ? `<div class="wr">
      <div><small>Debilidad</small>${c.weakness ? `${esc(c.weakness.type)} ${esc(c.weakness.value || "")}` : "—"}</div>
      <div><small>Resistencia</small>${c.resistance ? `${esc(c.resistance.type)} ${esc(c.resistance.value || "")}` : "—"}</div>
      <div><small>Retirada</small>${c.retreat_cost ?? "—"}</div></div>` : "";
  const recHtml = rec ? `<div class="scan-meta">Reconocida por foto · confianza ${Math.round(rec.confidence * 100)}%
      ${rec.number_verified ? " · número verificado ✓" : ""}
      <div class="conf-bar"><span style="width:${Math.round(rec.confidence * 100)}%"></span></div></div>` : "";
  const owned = state.collection.find((x) => x.id === c.id);

  $("#sheetBody").innerHTML = `
    <div class="detail-top">
      ${c.image ? `<img src="${esc(cardImg(c.image, "high"))}" alt="${esc(c.name)}">` : `<div class="noimg">Sin imagen</div>`}
      <div>
        <h2>${esc(c.name)}</h2>
        <div class="sub">${esc(c.set || c.set_id)} · ${esc(c.number || "")}<br><code>${esc(c.id)}</code></div>
        ${c.hp ? `<div class="hp">${esc(c.hp)} PS</div>` : ""}
        <div class="chips">${types}${chips}</div>
        ${c.stale ? `<p class="stale">Datos de respaldo: TCGdex no respondió.</p>` : ""}
      </div>
    </div>
    ${recHtml}
    <div class="section-t">Precios</div>
    ${renderPrices(prices)}
    ${attacks ? `<div class="section-t">Ataques</div>${attacks}` : ""}
    ${wr}
    ${c.illustrator ? `<p class="muted small" style="margin-top:12px">Ilustración: ${esc(c.illustrator)}</p>` : ""}
    <div class="col-actions">
      <div class="stepper" ${owned ? "" : "hidden"}>
        <button data-step="-1" aria-label="Quitar una">−</button><span id="ownedQty">${owned?.qty || 0}</span><button data-step="1" aria-label="Agregar una">+</button>
      </div>
      <button class="btn ${owned ? "" : "primary"}" id="addBtn">${owned ? "En tu colección ✓" : "+ Agregar a Mis cartas"}</button>
    </div>`;

  const addOrStep = (delta) => {
    addToCollection(c, prices, lang, delta);
    const now = state.collection.find((x) => x.id === c.id);
    $(".stepper", sheet).hidden = !now;
    $("#ownedQty").textContent = now?.qty || 0;
    $("#addBtn").className = `btn ${now ? "" : "primary"}`;
    $("#addBtn").textContent = now ? "En tu colección ✓" : "+ Agregar a Mis cartas";
  };
  $("#addBtn").addEventListener("click", () => { if (!state.collection.find((x) => x.id === c.id)) { addOrStep(1); toast("¡Carta agregada a Mis cartas!", "ok"); } else { sheet.close(); location.hash = "cartas"; } });
  $$("[data-step]", sheet).forEach((b) => b.addEventListener("click", () => addOrStep(+b.dataset.step)));
}

function renderPrices(p) {
  if (!p || !p.markets?.length) return `<p class="muted">${esc(p?.notice || "TCGdex no tiene precios para esta carta.")}</p>`;
  const m = mainPrices(p);
  const tcg = p.markets.filter((x) => x.market === "tcgplayer");
  const cm = p.markets.filter((x) => x.market === "cardmarket");
  return `<div class="prices-hero">
      <div class="price-card usd"><small>TCGplayer · ${esc(m.usdVariant || "mercado")}</small><strong>${fmt(m.usd, "USD")}</strong></div>
      <div class="price-card eur"><small>Cardmarket · ${esc(m.eurVariant || "tendencia")}</small><strong>${fmt(m.eur, "EUR")}</strong></div>
    </div>
    <details class="more"><summary>Ver todos los precios</summary>
      ${tcg.length ? `<table><tr><th>TCGplayer (USD)</th><th>Bajo</th><th>Medio</th><th>Alto</th><th>Mercado</th></tr>
        ${tcg.map((x) => `<tr><td>${esc(x.variant)}</td><td>${fmt(x.low, "USD")}</td><td>${fmt(x.mid, "USD")}</td><td>${fmt(x.high, "USD")}</td><td>${fmt(x.market_price, "USD")}</td></tr>`).join("")}</table>` : ""}
      ${cm.length ? `<table><tr><th>Cardmarket (EUR)</th><th>Bajo</th><th>Prom.</th><th>Tend.</th><th>7 d</th><th>30 d</th></tr>
        ${cm.map((x) => `<tr><td>${esc(x.variant)}</td><td>${fmt(x.low, "EUR")}</td><td>${fmt(x.avg, "EUR")}</td><td>${fmt(x.trend, "EUR")}</td><td>${fmt(x.avg7, "EUR")}</td><td>${fmt(x.avg30, "EUR")}</td></tr>`).join("")}</table>` : ""}
    </details>
    <p class="muted small">Actualizado: ${date(p.as_of)}${p.stale ? ` · <span class="stale">respaldo (TCGdex no respondió)</span>` : ""}</p>`;
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-card]");
  if (t) openCard(t.dataset.card, t.dataset.lang || state.lang);
});

/* ================= Mis cartas ================= */
function addToCollection(card, prices, lang, delta = 1) {
  let item = state.collection.find((x) => x.id === card.id);
  if (!item) {
    if (delta <= 0) return;
    item = { id: card.id, name: card.name, set: card.set, set_id: card.set_id, number: card.number, image: card.image, lang, qty: 0, added: new Date().toISOString() };
    state.collection.unshift(item);
  }
  item.qty += delta;
  if (prices) Object.assign(item, priceFields(prices));
  if (item.qty <= 0) state.collection = state.collection.filter((x) => x !== item);
  saveCollection();
  renderCollection();
}

function renderCollection() {
  const col = state.collection;
  const total = col.reduce((s, c) => s + (c.usd || 0) * c.qty, 0);
  const totalEur = col.reduce((s, c) => s + (c.eur || 0) * c.qty, 0);
  $("#colTotal").textContent = fmt(total, "USD");
  $("#colTotalEur").textContent = totalEur ? `≈ ${fmt(totalEur, "EUR")} en Cardmarket` : "Precios de TCGplayer";
  $("#colCount").textContent = col.reduce((s, c) => s + c.qty, 0);
  $("#colUnique").textContent = col.length;

  const q = $("#colFilter").value.trim().toLowerCase();
  const sort = $("#colSort").value;
  let items = col.filter((c) => !q || `${c.name} ${c.set} ${c.id} ${c.number}`.toLowerCase().includes(q));
  const by = {
    recent: (a, b) => (b.added || "").localeCompare(a.added || ""),
    value: (a, b) => (b.usd || 0) * b.qty - (a.usd || 0) * a.qty,
    name: (a, b) => (a.name || "").localeCompare(b.name || "", "es"),
    set: (a, b) => (a.set || "").localeCompare(b.set || "", "es") || (parseInt(a.number) || 0) - (parseInt(b.number) || 0),
  };
  items = [...items].sort(by[sort]);

  $("#colGrid").innerHTML = items.length ? items.map((c) => `
    <button class="tile" data-card="${esc(c.id)}" data-lang="${esc(c.lang || state.lang)}">
      ${imgTag(cardImg(c.image), c.name)}
      ${c.qty > 1 ? `<span class="qty">×${c.qty}</span>` : ""}
      <strong>${esc(c.name)}</strong>
      <small>${esc(c.set || c.set_id)} · ${esc(c.number || "")}</small>
      <span class="price">${c.usd != null ? fmt(c.usd, "USD") : "Sin precio"}</span>
    </button>`).join("")
    : col.length ? `<p class="empty">Ninguna carta coincide con «${esc(q)}».</p>`
    : `<div class="empty"><span class="ball-big"></span>Tu colección está vacía.<br>Escanea o busca cartas para agregarlas.
        <br><a class="btn red" href="#escanear">Escanear mi primera carta</a></div>`;
}
$("#colFilter").addEventListener("input", renderCollection);
$("#colSort").addEventListener("change", renderCollection);

// Actualiza los precios de toda la colección (en serie para respetar el límite de 60/min).
$("#refreshPrices").addEventListener("click", async () => {
  const btn = $("#refreshPrices");
  if (!state.collection.length || btn.classList.contains("spin")) return;
  if (!state.key) { showError(new ApiError(401, "no_key", "")); return; }
  btn.classList.add("spin");
  let ok = 0;
  for (const item of state.collection.slice(0, 50)) {
    try { Object.assign(item, priceFields(await api(`/cards/${encodeURIComponent(item.id)}/prices`))); ok++; }
    catch (e) { if (e.status === 429 || e.status === 401 || e.status === 0) { showError(e, () => $("#refreshPrices").click()); break; } }
  }
  saveCollection();
  renderCollection();
  btn.classList.remove("spin");
  if (ok) toast(`Precios actualizados (${ok}).`, "ok");
});

/* ================= Búsqueda ================= */
$$(".seg-btn").forEach((b) => b.addEventListener("click", () => {
  $$(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
  const sets = b.dataset.mode === "sets";
  $("#searchCards").classList.toggle("hidden", sets);
  $("#searchSets").classList.toggle("hidden", !sets);
  if (sets && !state.sets.items.length) loadSets(true);
}));

$("#toggleFilters").addEventListener("click", (e) => {
  const open = $("#filters").classList.toggle("hidden") === false;
  e.currentTarget.setAttribute("aria-expanded", open);
});
$("#pickSet").addEventListener("click", () => $('.seg-btn[data-mode="sets"]').click());

$("#searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const q = f.q.value.trim();
  const params = { set: f.set.value.trim(), number: f.number.value.trim(), lang: f.lang.value };
  // Un id de carta (p. ej. base1-4 o swsh3-136) abre la carta directamente.
  if (CARD_ID.test(q) && !params.set && /\d/.test(q.split("-").pop())) { openCard(q.toLowerCase(), params.lang); return; }
  if (q) params.name = q;
  if (!params.name && !params.set) { toast("Escribe un nombre (mínimo 2 letras), un id o una expansión.", "error"); return; }
  if (params.name && params.name.length < 2) { toast("El nombre debe tener al menos 2 letras.", "error"); return; }
  state.search = { params, page: 1, total: 0 };
  $("#searchGrid").innerHTML = "";
  runSearch();
  f.q.blur();
});

async function runSearch() {
  const { params, page } = state.search;
  const grid = $("#searchGrid");
  const more = $("#searchMore");
  more.classList.add("hidden");
  grid.insertAdjacentHTML("beforeend", loadingHtml("Buscando cartas…"));
  try {
    const data = await api("/cards", { query: { ...params, page, limit: PAGE } });
    $(".loading", grid)?.remove();
    state.search.total = data.total;
    $("#searchMeta").textContent = `${data.total} carta${data.total === 1 ? "" : "s"}`;
    if (!data.results.length && page === 1) grid.innerHTML = `<div class="empty"><span class="ball-big"></span>No se encontraron cartas.</div>`;
    grid.insertAdjacentHTML("beforeend", data.results.map((c) => `
      <button class="tile" data-card="${esc(c.id)}" data-lang="${esc(params.lang)}">
        ${imgTag(cardImg(c.image), c.name)}
        ${state.collection.some((x) => x.id === c.id) ? `<span class="qty">✓</span>` : ""}
        <strong>${esc(c.name || c.id)}</strong><small>${esc(c.set || c.set_id)} · ${esc(c.number || "")}</small>
      </button>`).join(""));
    more.classList.toggle("hidden", page * PAGE >= data.total);
  } catch (err) {
    $(".loading", grid)?.remove();
    showError(err, runSearch);
  }
}
$("#searchMore").addEventListener("click", () => { state.search.page++; runSearch(); });

// Expansiones
$("#setsLang").addEventListener("change", () => loadSets(true));
$("#setsFilter").addEventListener("input", renderSets);
$("#setsMore").addEventListener("click", () => { state.sets.page++; loadSets(false); });

async function loadSets(reset) {
  if (reset) state.sets = { page: 1, items: [], total: 0 };
  const grid = $("#setsGrid");
  if (reset) grid.innerHTML = loadingHtml("Cargando expansiones…");
  try {
    const data = await api("/sets", { query: { lang: $("#setsLang").value, page: state.sets.page, limit: 60 } });
    state.sets.items.push(...data.results);
    state.sets.total = data.total;
    renderSets();
  } catch (err) {
    grid.innerHTML = "";
    showError(err, () => loadSets(reset));
  }
}

function renderSets() {
  const q = $("#setsFilter").value.trim().toLowerCase();
  const items = state.sets.items.filter((s) => !q || `${s.name} ${s.id}`.toLowerCase().includes(q));
  $("#setsGrid").innerHTML = items.length ? items.map((s) => `
    <button class="tile" data-set="${esc(s.id)}">
      ${s.logo ? `<img loading="lazy" src="${esc(setImg(s.logo))}" alt="">` : `<div class="noimg">${esc(s.id)}</div>`}
      <strong>${esc(s.name)}</strong><small>${esc(s.id)} · ${esc(s.card_count ?? "?")} cartas</small>
    </button>`).join("") : `<p class="empty">Sin expansiones.</p>`;
  $("#setsMore").classList.toggle("hidden", state.sets.items.length >= state.sets.total);
}

document.addEventListener("click", (e) => {
  const s = e.target.closest("[data-set]");
  if (!s) return;
  const f = $("#searchForm");
  f.q.value = "";
  f.number.value = "";
  f.set.value = s.dataset.set;
  f.lang.value = $("#setsLang").value;
  $("#filters").classList.remove("hidden");
  $("#toggleFilters").setAttribute("aria-expanded", "true");
  $('.seg-btn[data-mode="cartas"]').click();
  f.requestSubmit();
});

/* ================= Escanear ================= */
const video = $("#video");
let stream = null;
let torchOn = false;

async function startCamera() {
  renderTray();
  updateScanLang();
  if (stream) return;
  $("#noCam").classList.add("hidden");
  if (!navigator.mediaDevices?.getUserMedia) {
    return noCamera(window.isSecureContext ? "Tu navegador no permite usar la cámara." : "La cámara solo funciona con HTTPS.");
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false,
    });
    if (location.hash !== "#escanear") return stopCamera(); // el usuario ya cambió de pantalla
    video.srcObject = stream;
    await video.play().catch(() => {});
    const caps = stream.getVideoTracks()[0].getCapabilities?.() || {};
    $("#torch").disabled = !caps.torch;
  } catch (err) {
    stream = null;
    noCamera(err.name === "NotAllowedError" ? "Permite el acceso a la cámara para escanear, o elige una foto." : "No se encontró una cámara. Puedes elegir una foto.");
  }
}

function stopCamera() {
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  torchOn = false;
  $("#torch").classList.remove("on");
}

function noCamera(text) {
  $("#noCamText").textContent = text;
  $("#noCam").classList.remove("hidden");
  $("#torch").disabled = true;
}
$("#noCamUpload").addEventListener("click", () => $("#scanFile").click());

$("#torch").addEventListener("click", async () => {
  const track = stream?.getVideoTracks()[0];
  if (!track) return;
  torchOn = !torchOn;
  try { await track.applyConstraints({ advanced: [{ torch: torchOn }] }); $("#torch").classList.toggle("on", torchOn); }
  catch { torchOn = false; toast("Tu dispositivo no permite usar la linterna.", "error"); }
});

function updateScanLang() { $("#scanLangText").textContent = state.lang === "es" ? "Cartas en español" : "Cartas en inglés"; }
$("#scanLangBtn").addEventListener("click", () => {
  state.lang = state.lang === "es" ? "en" : "es";
  store.set("lang", state.lang);
  updateScanLang();
  toast(state.lang === "es" ? "Escaneando cartas en español" : "Escaneando cartas en inglés");
});
$("#scanHelp").addEventListener("click", () => toast("Usa buena luz, evita reflejos y que se lean el nombre y el número de la carta. Una carta por foto.", "", 6000));

// Recorta la zona del marco (con margen) del video mostrado con object-fit: cover.
function captureFrame() {
  const vw = video.videoWidth, vh = video.videoHeight;
  const box = $("#viewfinder").getBoundingClientRect();
  const br = $("#brackets").getBoundingClientRect();
  const scale = Math.max(box.width / vw, box.height / vh);
  const offX = (vw * scale - box.width) / 2, offY = (vh * scale - box.height) / 2;
  const m = 0.12; // margen alrededor del marco
  let x = (br.left - box.left - br.width * m + offX) / scale;
  let y = (br.top - box.top - br.height * m + offY) / scale;
  let w = (br.width * (1 + 2 * m)) / scale, h = (br.height * (1 + 2 * m)) / scale;
  x = Math.max(0, x); y = Math.max(0, y); w = Math.min(vw - x, w); h = Math.min(vh - y, h);
  const k = Math.min(1, 1600 / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
  canvas.getContext("2d").drawImage(video, x, y, w, h, 0, 0, canvas.width, canvas.height);
  return new Promise((r) => canvas.toBlob((b) => r(new File([b], "carta.jpg", { type: "image/jpeg" })), "image/jpeg", 0.92));
}

// Las fotos de la galería pueden pasar de 5 MB: se reducen antes de enviarlas.
async function shrink(file) {
  if (file.size <= MAX_UPLOAD * 0.9) return file;
  const bmp = await createImageBitmap(file);
  let scale = Math.min(1, 2400 / Math.max(bmp.width, bmp.height));
  for (let q = 0.9; ; q -= 0.1, scale *= 0.85) {
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", q));
    if (blob.size <= MAX_UPLOAD * 0.9 || q < 0.5) return new File([blob], "foto.jpg", { type: "image/jpeg" });
  }
}

$("#shutter").addEventListener("click", async () => {
  if (!stream || !video.videoWidth) { $("#scanFile").click(); return; }
  scan(await captureFrame());
});
$("#scanFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  if (!/^image\/(jpeg|png|webp)$/.test(file.type)) { showError(new ApiError(415, "bad_file", `Archivo de tipo ${file.type || "desconocido"}.`)); return; }
  scan(await shrink(file));
});

async function scan(file) {
  if (!state.key) { showError(new ApiError(401, "no_key", "")); return; }
  const shutter = $("#shutter"), br = $("#brackets"), pill = $("#namePill"), frozen = $("#frozen");
  const thumb = URL.createObjectURL(file);
  frozen.src = thumb;
  frozen.classList.remove("hidden");
  shutter.disabled = true;
  br.className = "brackets busy";
  pill.className = "name-pill hidden";
  $("#scanHint").textContent = "Identificando carta…";
  const entry = { id: Date.now(), status: "pending", at: new Date().toISOString() };
  state.scans.unshift(entry);
  renderTray(thumb);

  try {
    const form = new FormData();
    form.append("image", file);
    form.append("lang", state.lang);
    const r = await api("/cards/scan", { method: "POST", form });
    const m = mainPrices(r.prices);
    Object.assign(entry, { status: "ok", card_id: r.card.id, name: r.card.name, number: r.card.number, image: r.card.image, usd: m.usd, lang: state.lang, confidence: r.recognition.confidence });
    br.className = "brackets ok";
    pill.textContent = `${r.card.name} · ${r.card.number || ""}`;
    pill.className = "name-pill";
    pill.onclick = () => openCard(r.card.id, entry.lang, { card: r.card, prices: r.prices, recognition: r.recognition });
    $("#scanHint").textContent = "¡Carta identificada! Toca el nombre para ver detalles";
    if (state.autoAdd) { addToCollection(r.card, r.prices, state.lang, 1); toast(`${esc(r.card.name)} agregada a Mis cartas`, "ok"); }
    else openCard(r.card.id, entry.lang, { card: r.card, prices: r.prices, recognition: r.recognition });
  } catch (err) {
    Object.assign(entry, { status: "failed", error: err.status === 422 ? "No identificada" : "Error" });
    br.className = "brackets fail";
    pill.textContent = err.status === 422 ? "No identificada. Toca el botón para intentar otra vez." : `Error ${err.status || ""}`.trim();
    pill.className = "name-pill bad";
    pill.onclick = () => showError(err);
    showError(err, err.status === 413 || err.status === 422 ? null : () => scan(file));
    $("#scanHint").textContent = "Coloca la carta dentro del marco y toca el botón";
  } finally {
    saveScans();
    renderTray();
    shutter.disabled = false;
    setTimeout(() => { if (stream) frozen.classList.add("hidden"); br.className = "brackets"; }, 1800);
  }
}

function renderTray(pendingThumb) {
  const tray = $("#tray");
  const list = state.scans.slice(0, 20);
  const total = list.filter((s) => s.status === "ok").reduce((a, s) => a + (s.usd || 0), 0);
  $("#scanTotal").textContent = `${fmt(total, "USD")} total`;
  if (!list.length) { tray.innerHTML = `<p class="tray-empty">Aún no has escaneado cartas.</p>`; return; }
  tray.innerHTML = list.map((s, i) => {
    if (s.status === "pending") return `<div class="scan-item pending">${pendingThumb && i === 0 ? `<img src="${pendingThumb}" alt="">` : `<span class="thumb"></span>`}<div><b>Identificando…</b><small>Un momento</small></div></div>`;
    if (s.status === "failed") return `<div class="scan-item failed"><span class="thumb"></span><div><b>${esc(s.error)}</b><small>Intenta otra foto</small></div></div>`;
    return `<button class="scan-item" data-card="${esc(s.card_id)}" data-lang="${esc(s.lang)}">
      ${s.image ? `<img src="${esc(cardImg(s.image))}" alt="">` : `<span class="thumb"></span>`}
      <div><b>${esc(s.name)}</b><small>${esc(s.number || "")} · <span class="ok">${s.usd != null ? fmt(s.usd, "USD") : "sin precio"}</span></small></div></button>`;
  }).join("");
}
$("#clearScans").addEventListener("click", () => { state.scans = state.scans.filter((s) => s.status === "pending"); saveScans(); renderTray(); });
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopCamera(); else if (location.hash === "#escanear") startCamera();
});

/* ================= Ajustes ================= */
const mask = (k) => (k ? `${k.slice(0, 8)}${"•".repeat(10)}${k.slice(-4)}` : "Sin llave");
let keyVisible = false;

function renderSettings() {
  $("#keyMasked").textContent = keyVisible ? state.key || "Sin llave" : mask(state.key);
  $("#toggleKey").textContent = keyVisible ? "Ocultar" : "Ver";
  $("#baseUrl").value = state.base;
  $("#autoAdd").checked = state.autoAdd;
  $("#defaultLang").value = state.lang;
  $("#docsLink").href = state.base.replace(/\/api\/v1\/?$/, "") + "/docs";
  $("#registerBox").classList.toggle("hidden", !!state.key);
}

function setKey(k) {
  state.key = (k || "").trim();
  state.key ? store.set("key", state.key) : store.del("key");
  if (state.key) toastEl.classList.remove("show");
  renderSettings();
}

$("#toggleKey").addEventListener("click", () => { keyVisible = !keyVisible; renderSettings(); });
$("#copyKey").addEventListener("click", async () => {
  if (!state.key) return;
  try { await navigator.clipboard.writeText(state.key); toast("Llave copiada.", "ok"); } catch { toast("No se pudo copiar.", "error"); }
});
$("#saveKey").addEventListener("click", async () => {
  const k = $("#apiKey").value.trim();
  if (!k) return;
  const prev = state.key;
  setKey(k);
  try { await loadKeys(true); $("#apiKey").value = ""; toast("Llave guardada.", "ok"); }
  catch (err) { setKey(prev); showError(err); }
});
$("#forgetKey").addEventListener("click", () => {
  if (!state.key) return;
  const b = $("#forgetKey");
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "Toca otra vez para confirmar"; setTimeout(() => { delete b.dataset.armed; b.textContent = "Olvidar llave en este dispositivo"; }, 3000); return; }
  delete b.dataset.armed;
  b.textContent = "Olvidar llave en este dispositivo";
  setKey("");
  $("#keysList").innerHTML = "";
  toast("Llave eliminada de este dispositivo.");
});

$("#registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const body = { name: f.name.value.trim() };
  if (f.email.value.trim()) body.email = f.email.value.trim();
  try {
    const r = await api("/clients", { method: "POST", body, auth: false });
    setKey(r.api_key);
    $("#registerBox").classList.remove("hidden");
    $("#registerResult").innerHTML = `<p class="muted">¡Listo, entrenador! Tu llave ya quedó guardada. ${esc(r.warning)}</p>
      <div class="secret">${esc(r.api_key)}</div><p class="muted small">Vence: ${shortDate(r.expires_at)}</p>`;
    f.reset();
    loadKeys();
  } catch (err) { showError(err); }
});

$("#refreshKeys").addEventListener("click", () => loadKeys());
$("#createKey").addEventListener("click", async () => {
  const name = $("#newKeyName").value.trim();
  try {
    const r = await api("/api-keys", { method: "POST", body: name ? { name } : {} });
    $("#newKeyResult").innerHTML = `<p class="muted small">Nueva llave «${esc(r.name || "sin nombre")}». ${esc(r.warning)}</p><div class="secret">${esc(r.api_key)}</div>`;
    $("#newKeyName").value = "";
    loadKeys();
  } catch (err) { showError(err); }
});

async function loadKeys(rethrow = false) {
  const box = $("#keysList");
  if (!state.key) { box.innerHTML = `<p class="muted small">Guarda o crea una llave para ver tus llaves.</p>`; return; }
  try {
    const { results } = await api("/api-keys");
    box.innerHTML = results.map((k) => {
      const mine = state.key.startsWith(k.prefix);
      return `<div class="key-row ${k.revoked ? "revoked" : ""}">
        <div><b>${esc(k.name || "Sin nombre")}</b>${mine ? `<span class="this">ESTE DISPOSITIVO</span>` : ""}
          <small><code>${esc(k.prefix)}…</code> · vence ${shortDate(k.expires_at)}</small>
          <small>${k.revoked ? "Revocada" : `Último uso: ${k.last_used_at ? date(k.last_used_at) : "nunca"}`}</small></div>
        ${k.revoked ? "" : `<button class="chip-btn" data-revoke="${esc(k.key_id)}">Revocar</button>`}
      </div>`;
    }).join("") || `<p class="muted small">No hay llaves.</p>`;
  } catch (err) {
    box.innerHTML = "";
    if (rethrow) throw err;
    showError(err);
  }
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-revoke]");
  if (!b) return;
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "¿Seguro?"; b.style.color = "var(--bad)"; return; }
  b.disabled = true;
  try {
    await api(`/api-keys/${encodeURIComponent(b.dataset.revoke)}`, { method: "DELETE" });
    toast("Llave revocada.");
    loadKeys();
  } catch (err) { b.disabled = false; showError(err); }
});

$("#autoAdd").addEventListener("change", (e) => { state.autoAdd = e.target.checked; store.set("autoAdd", state.autoAdd); });
$("#defaultLang").addEventListener("change", (e) => {
  state.lang = e.target.value;
  store.set("lang", state.lang);
  $("#searchForm").lang.value = state.lang;
  $("#setsLang").value = state.lang;
});
$("#saveBase").addEventListener("click", () => {
  const v = $("#baseUrl").value.trim() || DEFAULT_API;
  try { new URL(v); } catch { toast("La URL no es válida.", "error"); return; }
  state.base = v;
  store.set("base", v);
  renderSettings();
  checkHealth();
  toast("URL guardada.", "ok");
});

async function checkHealth() {
  const pill = $("#healthPill");
  try {
    const h = await api("/health", { auth: false });
    pill.textContent = h.status === "ok" ? "En línea" : "Degradada";
    pill.className = `status-pill ${h.status === "ok" ? "ok" : "warn"}`;
    $("#healthDetail").innerHTML = Object.entries(h.services || {}).map(([k, v]) => `<span class="${v === "ok" ? "" : "down"}">${esc(k)}</span>`).join("");
  } catch {
    pill.textContent = "Sin conexión";
    pill.className = "status-pill bad";
    $("#healthDetail").innerHTML = "";
  }
}

// Exportar / importar / borrar colección
$("#exportCol").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify({ app: "TCGask", exported: new Date().toISOString(), collection: state.collection }, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `tcgask-coleccion-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
});
$("#importCol").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    const list = Array.isArray(data) ? data : data.collection;
    if (!Array.isArray(list)) throw new Error();
    let n = 0;
    for (const it of list) {
      if (!it?.id || !CARD_ID.test(it.id)) continue;
      const qty = Math.max(1, parseInt(it.qty) || 1);
      const cur = state.collection.find((x) => x.id === it.id);
      if (cur) cur.qty += qty;
      else state.collection.push({ id: it.id, name: String(it.name || it.id), set: it.set, set_id: it.set_id, number: it.number, image: it.image, lang: it.lang, qty, usd: it.usd ?? null, eur: it.eur ?? null, added: it.added || new Date().toISOString() });
      n++;
    }
    saveCollection();
    renderCollection();
    toast(`Importadas ${n} cartas.`, "ok");
  } catch { toast("El archivo no es una colección válida.", "error"); }
});
$("#clearCol").addEventListener("click", () => {
  const b = $("#clearCol");
  if (!state.collection.length) return;
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "Toca otra vez para borrar todo"; setTimeout(() => { delete b.dataset.armed; b.textContent = "Borrar colección"; }, 3000); return; }
  delete b.dataset.armed;
  b.textContent = "Borrar colección";
  state.collection = [];
  saveCollection();
  renderCollection();
  toast("Colección borrada.");
});

// Instalación como app
let installEvt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvt = e; $("#installBox").hidden = false; });
$("#installBtn").addEventListener("click", async () => { if (!installEvt) return; installEvt.prompt(); await installEvt.userChoice; installEvt = null; $("#installBox").hidden = true; });
window.addEventListener("appinstalled", () => { $("#installBox").hidden = true; toast("¡TCGask instalada!", "ok"); });

// Si TCGdex no tiene la imagen, se muestra un recuadro en lugar del ícono roto.
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img.tagName !== "IMG" || img.id === "frozen" || !img.closest(".tile, .detail-top, .scan-item")) return;
  const inTray = !!img.closest(".scan-item");
  const ph = document.createElement(inTray ? "span" : "div");
  ph.className = inTray ? "thumb" : "noimg";
  if (!inTray) ph.textContent = "Sin imagen";
  img.replaceWith(ph);
}, true);

/* ================= Inicio ================= */
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
// Los escaneos que quedaron "pendientes" al cerrar la app ya no van a terminar.
state.scans = state.scans.filter((s) => s.status !== "pending");
$("#searchForm").lang.value = state.lang;
$("#setsLang").value = state.lang;
renderCollection();
route();
if (!state.key) setTimeout(() => toast(`¡Bienvenido! Consigue tu llave gratis en <a href="#ajustes">Ajustes</a>.`, "", 6000), 400);

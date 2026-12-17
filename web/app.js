/* TCGask · cliente web de la API REST (sin dependencias ni compilación). */
"use strict";

const PROD_API = "https://tcgask.nodewaypoint.com/api/v1";
const MAX_UPLOAD = 5 * 1024 * 1024; // límite de la API
const PAGE_SIZE = 24;

// Si la app la sirve el propio gateway (/app), se usa el mismo origen.
const DEFAULT_API = location.protocol.startsWith("http") && location.pathname.startsWith("/app")
  ? `${location.origin}/api/v1`
  : PROD_API;

const $ = (sel) => document.querySelector(sel);
const state = {
  base: localStorage.getItem("tcgask.base") || DEFAULT_API,
  key: localStorage.getItem("tcgask.key") || "",
  search: { params: null, page: 1 },
  sets: { page: 1, lang: "es", items: [] },
  scanFile: null,
};

/* ---------------- Utilidades ---------------- */
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v, cur) => (v == null ? "—" : new Intl.NumberFormat("es-MX", { style: "currency", currency: cur }).format(v));
const date = (v) => (v ? new Date(v).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" }) : "—");
// TCGdex entrega las URLs de imagen sin calidad ni extensión.
const cardImg = (url, quality = "low") => (url ? `${url}/${quality}.webp` : "");
const setImg = (url) => (url ? `${url}.png` : "");

class ApiError extends Error {
  constructor(status, code, message, retryAfter) {
    super(message);
    Object.assign(this, { status, code, retryAfter });
  }
}

const ERROR_HINTS = {
  401: "Revisa tu llave en la pestaña «Mi llave».",
  429: "Espera un momento antes de volver a intentar.",
  502: "TCGdex respondió con error. Intenta más tarde.",
  503: "El servicio no está disponible en este momento.",
  504: "El servicio tardó demasiado en responder.",
};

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
  try {
    res = await fetch(url, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, "network", "No se pudo conectar con la API. Revisa la URL base o tu conexión.");
  }
  const remaining = res.headers.get("X-RateLimit-Remaining");
  if (remaining != null) $("#keyStatus").title = `Solicitudes restantes este minuto: ${remaining}`;
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error || {};
    throw new ApiError(res.status, err.code || "http_error", err.message || `Error HTTP ${res.status}`, res.headers.get("Retry-After"));
  }
  return data;
}

function notify(msg, kind = "error") {
  const el = $("#notice");
  el.className = `notice ${kind}`;
  el.innerHTML = msg;
  clearTimeout(notify.t);
  if (kind !== "error") notify.t = setTimeout(() => el.classList.add("hidden"), 5000);
}
const clearNotice = () => $("#notice").classList.add("hidden");

function showError(err) {
  let msg = esc(err.message);
  if (err.status === 429 && err.retryAfter) msg += ` Intenta de nuevo en ${esc(err.retryAfter)} s.`;
  else if (ERROR_HINTS[err.status]) msg += ` ${ERROR_HINTS[err.status]}`;
  if (err.code === "no_key" || err.status === 401) msg += ` <a href="#" data-goto="cuenta">Ir a «Mi llave»</a>`;
  notify(msg);
}

const loading = (el, text = "Cargando…") => { el.innerHTML = `<p class="empty"><span class="spinner"></span>${esc(text)}</p>`; };

/* ---------------- Pestañas ---------------- */
function openTab(name) {
  clearNotice();
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${name}`));
  if (name === "expansiones" && !state.sets.items.length) loadSets();
  if (name === "cuenta" && state.key) loadKeys();
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => openTab(t.dataset.tab)));
document.addEventListener("click", (e) => {
  const go = e.target.closest("[data-goto]");
  if (go) { e.preventDefault(); clearNotice(); openTab(go.dataset.goto); }
});

/* ---------------- Estado de la API y llave ---------------- */
async function checkHealth() {
  const el = $("#health");
  try {
    const h = await api("/health", { auth: false });
    el.textContent = h.status === "ok" ? "API en línea" : "API degradada";
    el.className = `pill ${h.status === "ok" ? "pill-ok" : "pill-warn"}`;
    el.title = Object.entries(h.services || {}).map(([k, v]) => `${k}: ${v}`).join("\n");
  } catch {
    el.textContent = "API sin conexión";
    el.className = "pill pill-bad";
  }
}

function renderKeyStatus() {
  const el = $("#keyStatus");
  el.textContent = state.key ? `Llave ${state.key.slice(0, 8)}…` : "Sin llave";
  el.className = `pill ${state.key ? "pill-ok" : "pill-warn"}`;
  $("#baseUrl").value = state.base;
  $("#apiKey").value = state.key;
  $("#docsLink").href = state.base.replace(/\/api\/v1\/?$/, "") + "/docs";
}

function saveKey(key) {
  state.key = key.trim();
  if (state.key) localStorage.setItem("tcgask.key", state.key);
  else localStorage.removeItem("tcgask.key");
  renderKeyStatus();
}

/* ---------------- Tarjetas de carta ---------------- */
function cardTile(c) {
  const img = c.image
    ? `<img loading="lazy" src="${esc(cardImg(c.image))}" alt="${esc(c.name)}">`
    : `<div class="noimg">Sin imagen</div>`;
  return `<button class="card" data-card="${esc(c.id)}">${img}<strong>${esc(c.name || c.id)}</strong>
    <small>${esc(c.set || c.set_id)} · ${esc(c.number || "")}</small></button>`;
}

function pager(el, { page, limit, total }, onPage) {
  const pages = Math.max(1, Math.ceil(total / limit));
  if (pages <= 1) { el.innerHTML = ""; return; }
  el.innerHTML = `<button class="btn" ${page <= 1 ? "disabled" : ""} data-p="${page - 1}">← Anterior</button>
    <span>Página ${page} de ${pages}</span>
    <button class="btn" ${page >= pages ? "disabled" : ""} data-p="${page + 1}">Siguiente →</button>`;
  el.querySelectorAll("[data-p]").forEach((b) => b.addEventListener("click", () => { onPage(+b.dataset.p); window.scrollTo({ top: 0, behavior: "smooth" }); }));
}

document.addEventListener("click", (e) => {
  const tile = e.target.closest("[data-card]");
  if (tile) openCard(tile.dataset.card, tile.dataset.lang || currentLang());
});
const currentLang = () => $("#searchForm").lang.value;

/* ---------------- Búsqueda ---------------- */
$("#searchForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  const params = { name: f.name.value.trim(), set: f.set.value.trim(), number: f.number.value.trim(), lang: f.lang.value };
  if (!params.name && !params.set) { notify("Escribe un nombre (mínimo 2 letras) o el id de una expansión."); return; }
  state.search = { params, page: 1 };
  runSearch();
});

async function runSearch() {
  const { params, page } = state.search;
  const out = $("#searchResults");
  clearNotice();
  loading(out, "Buscando cartas…");
  $("#searchMeta").textContent = "";
  try {
    const data = await api("/cards", { query: { ...params, page, limit: PAGE_SIZE } });
    $("#searchMeta").textContent = `${data.total} carta${data.total === 1 ? "" : "s"} encontrada${data.total === 1 ? "" : "s"}`;
    out.innerHTML = data.results.length ? data.results.map(cardTile).join("") : `<p class="empty">No se encontraron cartas.</p>`;
    pager($("#searchPager"), data, (p) => { state.search.page = p; runSearch(); });
  } catch (err) {
    out.innerHTML = "";
    showError(err);
  }
}

/* ---------------- Detalle y precios ---------------- */
const dialog = $("#cardDialog");
$("#closeDialog").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });

async function openCard(id, lang = "es") {
  const box = $("#cardDetail");
  loading(box, "Cargando carta y precios…");
  dialog.showModal();
  try {
    const [card, prices] = await Promise.all([
      api(`/cards/${encodeURIComponent(id)}`, { query: { lang } }),
      api(`/cards/${encodeURIComponent(id)}/prices`).catch((err) => (err.status === 404 ? null : Promise.reject(err))),
    ]);
    box.innerHTML = renderCard(card, prices);
  } catch (err) {
    dialog.close();
    showError(err);
  }
}

function renderCard(c, prices) {
  const chips = [c.category, c.rarity, ...(c.types || []), c.hp ? `${c.hp} PS` : null].filter(Boolean)
    .map((x) => `<span class="chip">${esc(x)}</span>`).join("");
  const attacks = (c.attacks || []).map((a) => `<div class="attack"><b>${esc(a.name)}</b>
      <span>${esc((a.cost || []).join(" · "))}</span> <strong style="float:right">${esc(a.damage || "")}</strong>
      ${a.effect ? `<p>${esc(a.effect)}</p>` : ""}</div>`).join("");
  const wr = [
    c.weakness ? `Debilidad: ${esc(c.weakness.type)} ${esc(c.weakness.value || "")}` : "",
    c.resistance ? `Resistencia: ${esc(c.resistance.type)} ${esc(c.resistance.value || "")}` : "",
    c.retreat_cost != null ? `Retirada: ${esc(c.retreat_cost)}` : "",
  ].filter(Boolean).join(" · ");
  return `<div class="detail">
    <div>${c.image ? `<img src="${esc(cardImg(c.image, "high"))}" alt="${esc(c.name)}">` : `<div class="card"><div class="noimg">Sin imagen</div></div>`}</div>
    <div>
      <h2>${esc(c.name)}</h2>
      <div class="meta">${esc(c.set)} · ${esc(c.number)} · <code>${esc(c.id)}</code></div>
      <div class="chips">${chips}</div>
      ${c.stale ? `<p class="stale">Datos de respaldo: TCGdex no respondió.</p>` : ""}
      ${attacks ? `<h3>Ataques</h3>${attacks}` : ""}
      ${wr ? `<p class="meta">${wr}</p>` : ""}
      ${c.illustrator ? `<p class="meta">Ilustración: ${esc(c.illustrator)}</p>` : ""}
      <h3>Precios</h3>${renderPrices(prices)}
    </div></div>`;
}

function renderPrices(p) {
  if (!p || !p.markets?.length) return `<p class="meta">${esc(p?.notice || "TCGdex no tiene precios para esta carta.")}</p>`;
  const tcg = p.markets.filter((m) => m.market === "tcgplayer");
  const cm = p.markets.filter((m) => m.market === "cardmarket");
  const heroTcg = tcg.find((m) => m.market_price != null);
  const heroCm = cm.find((m) => m.trend != null || m.avg != null);
  let html = `<div class="price-hero">
    ${heroTcg ? `<div><small>TCGplayer · mercado (${esc(heroTcg.variant)})</small><strong>${money(heroTcg.market_price, "USD")}</strong></div>` : ""}
    ${heroCm ? `<div><small>Cardmarket · tendencia (${esc(heroCm.variant)})</small><strong>${money(heroCm.trend ?? heroCm.avg, "EUR")}</strong></div>` : ""}
  </div>`;
  if (tcg.length) {
    html += `<h3>TCGplayer (USD)</h3><table><tr><th>Variante</th><th>Bajo</th><th>Medio</th><th>Alto</th><th>Mercado</th></tr>
      ${tcg.map((m) => `<tr><td>${esc(m.variant)}</td><td>${money(m.low, "USD")}</td><td>${money(m.mid, "USD")}</td><td>${money(m.high, "USD")}</td><td>${money(m.market_price, "USD")}</td></tr>`).join("")}</table>`;
  }
  if (cm.length) {
    html += `<h3>Cardmarket (EUR)</h3><table><tr><th>Variante</th><th>Bajo</th><th>Promedio</th><th>Tendencia</th><th>Prom. 7 d</th><th>Prom. 30 d</th></tr>
      ${cm.map((m) => `<tr><td>${esc(m.variant)}</td><td>${money(m.low, "EUR")}</td><td>${money(m.avg, "EUR")}</td><td>${money(m.trend, "EUR")}</td><td>${money(m.avg7, "EUR")}</td><td>${money(m.avg30, "EUR")}</td></tr>`).join("")}</table>`;
  }
  html += `<p class="meta">Actualizado: ${date(p.as_of)} · fuente ${esc(p.source)}${p.stale ? ` · <span class="stale">respaldo (TCGdex no respondió)</span>` : ""}</p>`;
  return html;
}

/* ---------------- Escaneo por foto ---------------- */
const dz = $("#dropzone");
$("#scanFile").addEventListener("change", (e) => pickScanFile(e.target.files[0]));
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, () => dz.classList.remove("drag")));
dz.addEventListener("drop", (e) => { e.preventDefault(); pickScanFile(e.dataTransfer.files[0]); });

function pickScanFile(file) {
  if (!file) return;
  if (!/^image\/(jpeg|png|webp)$/.test(file.type)) { notify("Usa una imagen JPEG, PNG o WebP."); return; }
  state.scanFile = file;
  const img = $("#scanPreview");
  img.src = URL.createObjectURL(file);
  img.classList.remove("hidden");
  $("#dropText").classList.add("hidden");
  $("#scanBtn").disabled = false;
  $("#scanInfo").innerHTML = `<p class="hint">${esc(file.name)} · ${(file.size / 1048576).toFixed(1)} MB</p>`;
  $("#scanResult").innerHTML = "";
}

// Las fotos de celular pueden pasar de 5 MB: se reducen en el navegador antes de enviarlas.
async function shrinkIfNeeded(file) {
  if (file.size <= MAX_UPLOAD * 0.9) return file;
  const bmp = await createImageBitmap(file);
  let scale = Math.min(1, 3000 / Math.max(bmp.width, bmp.height));
  for (let q = 0.92; ; q -= 0.08, scale *= 0.85) {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", q));
    if (blob.size <= MAX_UPLOAD * 0.9 || q < 0.5) return new File([blob], "foto.jpg", { type: "image/jpeg" });
  }
}

$("#scanBtn").addEventListener("click", async () => {
  if (!state.scanFile) return;
  const btn = $("#scanBtn");
  const out = $("#scanResult");
  clearNotice();
  btn.disabled = true;
  loading(out, "Identificando la carta…");
  try {
    const file = await shrinkIfNeeded(state.scanFile);
    const form = new FormData();
    form.append("image", file);
    form.append("lang", $("#scanLang").value);
    const t0 = performance.now();
    const r = await api("/cards/scan", { method: "POST", form });
    const secs = ((performance.now() - t0) / 1000).toFixed(1);
    const conf = Math.round(r.recognition.confidence * 100);
    $("#scanInfo").innerHTML = `<div class="confidence">
        <div class="row between"><span>Confianza</span><strong>${conf}%</strong></div>
        <div class="bar"><span style="width:${conf}%"></span></div>
        <p class="hint">Leído: «${esc(r.recognition.detected_name || "—")}» · número ${esc(r.recognition.detected_number || "—")}
        ${r.recognition.number_verified ? "✓ verificado" : ""} · ${secs} s</p></div>
        ${r.notice ? `<p class="stale">${esc(r.notice)}</p>` : ""}`;
    out.innerHTML = renderCard(r.card, r.prices);
  } catch (err) {
    out.innerHTML = "";
    if (err.status === 422) notify(`${esc(err.message)} Consejos: buena luz, sin reflejos, la carta completa y sin tapar el nombre ni el número.`);
    else showError(err);
  } finally {
    btn.disabled = false;
  }
});

/* ---------------- Expansiones ---------------- */
$("#setsLang").addEventListener("change", (e) => { state.sets = { page: 1, lang: e.target.value, items: [] }; loadSets(); });
$("#setsFilter").addEventListener("input", renderSets);

async function loadSets() {
  const out = $("#setsResults");
  loading(out, "Cargando expansiones…");
  try {
    const data = await api("/sets", { query: { lang: state.sets.lang, page: state.sets.page, limit: 48 } });
    state.sets.items = data.results;
    renderSets();
    pager($("#setsPager"), data, (p) => { state.sets.page = p; loadSets(); });
  } catch (err) {
    out.innerHTML = "";
    showError(err);
  }
}

function renderSets() {
  const q = $("#setsFilter").value.trim().toLowerCase();
  const items = state.sets.items.filter((s) => !q || s.name.toLowerCase().includes(q) || s.id.toLowerCase().includes(q));
  $("#setsResults").innerHTML = items.length
    ? items.map((s) => `<button class="card" data-set="${esc(s.id)}">
        ${s.logo ? `<img loading="lazy" src="${esc(setImg(s.logo))}" alt="">` : `<div class="noimg" style="aspect-ratio:3/1.4">${esc(s.id)}</div>`}
        <strong>${esc(s.name)}</strong><small>${esc(s.id)} · ${esc(s.card_count ?? "?")} cartas</small></button>`).join("")
    : `<p class="empty">Sin expansiones.</p>`;
}

document.addEventListener("click", (e) => {
  const s = e.target.closest("[data-set]");
  if (!s) return;
  const f = $("#searchForm");
  f.name.value = "";
  f.number.value = "";
  f.set.value = s.dataset.set;
  f.lang.value = state.sets.lang;
  openTab("buscar");
  f.requestSubmit();
});

/* ---------------- Cuenta y llaves ---------------- */
$("#toggleKey").addEventListener("click", () => {
  const i = $("#apiKey");
  i.type = i.type === "password" ? "text" : "password";
  $("#toggleKey").textContent = i.type === "password" ? "Ver" : "Ocultar";
});

$("#saveConn").addEventListener("click", () => {
  const base = $("#baseUrl").value.trim() || DEFAULT_API;
  try { new URL(base); } catch { notify("La URL base no es válida."); return; }
  state.base = base;
  localStorage.setItem("tcgask.base", base);
  saveKey($("#apiKey").value);
  notify("Conexión guardada.", "ok");
  checkHealth();
  if (state.key) loadKeys();
});

$("#forgetKey").addEventListener("click", () => {
  saveKey("");
  $("#keysTable").innerHTML = "";
  notify("Llave eliminada de este navegador.", "info");
});

$("#registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const body = { name: f.name.value.trim() };
  if (f.email.value.trim()) body.email = f.email.value.trim();
  try {
    const r = await api("/clients", { method: "POST", body, auth: false });
    saveKey(r.api_key);
    clearNotice();
    $("#registerResult").innerHTML = `<p class="notice ok">¡Listo! Guardamos esta llave en tu navegador. ${esc(r.warning)}</p>
      <div class="secret">${esc(r.api_key)}</div><p class="hint">Vence: ${date(r.expires_at)}</p>`;
    f.reset();
    loadKeys();
  } catch (err) {
    showError(err);
  }
});

$("#refreshKeys").addEventListener("click", loadKeys);
$("#createKey").addEventListener("click", async () => {
  const name = $("#newKeyName").value.trim();
  try {
    const r = await api("/api-keys", { method: "POST", body: name ? { name } : {} });
    $("#newKeyResult").innerHTML = `<p class="hint">Nueva llave (${esc(r.name || "sin nombre")}). ${esc(r.warning)}</p><div class="secret">${esc(r.api_key)}</div>`;
    $("#newKeyName").value = "";
    loadKeys();
  } catch (err) {
    showError(err);
  }
});

async function loadKeys() {
  const out = $("#keysTable");
  if (!state.key) { out.innerHTML = `<p class="hint">Guarda o crea una llave para ver tus llaves.</p>`; return; }
  try {
    const { results } = await api("/api-keys");
    out.innerHTML = `<table><tr><th>Nombre</th><th>Prefijo</th><th>Creada</th><th>Vence</th><th>Último uso</th><th>Estado</th><th></th></tr>
      ${results.map((k) => `<tr><td>${esc(k.name || "—")}</td><td><code>${esc(k.prefix)}…</code></td><td>${date(k.created_at)}</td>
        <td>${date(k.expires_at)}</td><td>${date(k.last_used_at)}</td><td>${k.revoked ? "Revocada" : "Activa"}</td>
        <td>${k.revoked ? "" : `<button class="btn small danger" data-revoke="${esc(k.key_id)}">Revocar</button>`}</td></tr>`).join("")}</table>`;
  } catch (err) {
    out.innerHTML = "";
    showError(err);
  }
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-revoke]");
  if (!b) return;
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "¿Seguro?"; return; }
  b.disabled = true;
  try {
    await api(`/api-keys/${encodeURIComponent(b.dataset.revoke)}`, { method: "DELETE" });
    notify("Llave revocada. Si era la que usas aquí, guarda otra.", "info");
    loadKeys();
  } catch (err) {
    b.disabled = false;
    showError(err);
  }
});

// Si TCGdex no tiene la imagen, se muestra un recuadro en lugar del ícono roto.
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img.tagName !== "IMG" || img.id === "scanPreview") return;
  const ph = document.createElement("div");
  ph.className = "noimg";
  ph.textContent = "Sin imagen";
  img.replaceWith(ph);
}, true);

/* ---------------- Inicio ---------------- */
renderKeyStatus();
checkHealth();
if (!state.key) {
  notify(`Bienvenido. Para empezar consigue una llave gratis en <a href="#" data-goto="cuenta">«Mi llave»</a>.`, "info");
}

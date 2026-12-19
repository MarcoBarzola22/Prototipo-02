// Conciliador · pantalla de demo. Habla solo con la API del conciliador (mismo origen).
// shortcut: acceso con el token interno guardado en sessionStorage; para un cliente hace falta login con usuarios y roles.
"use strict";

const TOKEN_KEY = "gepi.token";
const OPERATOR_KEY = "gepi.operator";
const APPLIED = new Set(["AUTO_MATCHED", "MANUAL_MATCHED", "PARTIAL_MATCH"]);

const STATUS_TONE = {
  AUTO_MATCHED: "ok", MANUAL_MATCHED: "ok", PARTIAL_MATCH: "warn", MANUAL_REVIEW: "warn", OBSERVED: "warn",
  FLAGGED_SUSPICIOUS: "bad", PENDING_ACCREDITATION: "pend", DUPLICATE: "mute", REVERSED: "mute",
  RECEIVED: "mute", EXTRACTED: "mute", VALIDATED: "mute",
};
// Grupos del resumen, en orden de lectura. Los colores son los del estado que agrupan.
const GROUPS = [
  { label: "Imputados", statuses: ["AUTO_MATCHED", "MANUAL_MATCHED"], color: "#2F6B2F" },
  { label: "Imputados en parte", statuses: ["PARTIAL_MATCH"], color: "#C9A23A" },
  { label: "Esperando acreditación", statuses: ["PENDING_ACCREDITATION"], color: "#3B4F8A" },
  { label: "Para revisar", statuses: ["MANUAL_REVIEW", "OBSERVED"], color: "#87640E" },
  { label: "Frenados", statuses: ["FLAGGED_SUSPICIOUS", "DUPLICATE"], color: "#8A2A1C" },
  { label: "Revertidos", statuses: ["REVERSED"], color: "#55554F" },
  { label: "En proceso", statuses: ["RECEIVED", "EXTRACTED", "VALIDATED"], color: "#D6D6CF" },
];
const STEPS = ["Duplicados", "Integridad", "Exacto 1:1", "Tolerancia", "Retención o comisión", "1:N", "Pagador o manual"];
const STEP_SHORT = ["DUP", "INT", "1:1", "TOL", "RET", "1:N", "MAN"];
const RULES = {
  duplicate_of_verified_payment: [1, "Esta operación ya había entrado verificada por otra vía: el comprobante queda como aviso duplicado."],
  integrity_identifier: [2, "El CUIT o el CBU del pagador tiene el dígito verificador mal."],
  integrity_date: [2, "La fecha de la operación está fuera de rango."],
  exact_1_1: [3, "La referencia apunta a una factura y el monto coincide exacto."],
  rounding_tolerance: [4, "La diferencia con la factura entra en la tolerancia de redondeo ($ 0,99)."],
  withholding_or_fee: [5, "La diferencia la explica una retención con certificado o la comisión de la liquidación."],
  one_to_one_amount: [6, "Sin referencia: una sola factura abierta del cliente coincide exacto en monto."],
  one_to_many: [6, "Sin referencia: una sola combinación de facturas del cliente suma exacto el monto."],
  one_to_many_over_limit: [6, "El cliente tiene más de 15 facturas abiertas: el motor sugiere y decide una persona."],
  ambiguous_combination: [6, "Hay más de una combinación de facturas posible: decide una persona."],
  partial_reference: [6, "La referencia apunta a una factura, pero el monto no la cubre exacto."],
  no_match: [7, "El cliente está identificado, pero ninguna combinación de facturas suma el monto."],
  no_customer: [7, "No se pudo identificar al cliente: ni referencia, ni CUIT conocido, ni pagador autorizado."],
  ambiguous_reference: [7, "La referencia aparece en facturas de más de un cliente."],
  ambiguous_authorized_payer: [7, "El pagador está autorizado por más de un cliente."],
};
const REASONS = {
  tampering_signals: "Señales de alteración en el archivo",
  low_ocr_confidence: "El OCR leyó con baja confianza",
  missing_amount: "No se pudo leer el monto",
  invalid_identifier: "CUIT o CBU inválido en el comprobante",
  extraction_failed: "No se pudo leer el archivo",
  receipt_amount_mismatch: "El monto del comprobante no coincide con lo acreditado",
  operation_key_exists: "La operación ya estaba cargada",
};
const SCORE_PARTS = [["amount", "Monto", 45], ["strong_id", "Identificador", 25], ["payer_id", "CUIT pagador", 20], ["time_window", "Fecha", 10]];

const state = { view: "pagos", filter: null, selected: null, summary: null, messages: {} };
const $ = (sel, root = document) => root.querySelector(sel);

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// Montos: llegan como texto ("1234.5" o "-300.00") y se formatean sin pasar por float.
function money(amount, currency = "ARS") {
  if (amount === null || amount === undefined || amount === "") return "—";
  let text = String(amount);
  const negative = text.startsWith("-");
  if (negative) text = text.slice(1);
  const [intPart, decPart = ""] = text.split(".");
  const grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const cents = (decPart + "00").slice(0, 2);
  return `${negative ? "−" : ""}${currency === "USD" ? "US$" : "$"} ${grouped},${cents}`;
}

const dateFmt = new Intl.DateTimeFormat("es-AR", { dateStyle: "short", timeStyle: "medium", timeZone: "America/Argentina/Buenos_Aires" });
const timeFmt = new Intl.DateTimeFormat("es-AR", { timeStyle: "medium", timeZone: "America/Argentina/Buenos_Aires" });
const when = (iso, fmt = dateFmt) => (iso ? fmt.format(new Date(iso)) : "—");
const cuit = (v) => (v && v.length === 11 ? `${v.slice(0, 2)}-${v.slice(2, 10)}-${v.slice(10)}` : v || "—");
const chip = (status) => `<span class="st st-${STATUS_TONE[status] || "mute"}">${esc(status)}</span>`;
const origin = (o) => (o === "receipt_only" ? "Comprobante" : "Webhook verificado");

// --- API -------------------------------------------------------------------------------

async function api(path, options = {}) {
  const token = sessionStorage.getItem(TOKEN_KEY);
  const res = await fetch(path, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(options.headers || {}) },
  });
  let body = {};
  try { body = await res.json(); } catch { /* respuesta sin JSON */ }
  if (res.status === 401) { showGate("El token no es válido. Revisá INTERNAL_API_TOKEN en .env."); throw new Error("401"); }
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `La API respondió ${res.status}`);
  return body;
}

function toast(message, bad = false) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.toggle("bad", bad);
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 5200);
}

async function busy(button, task) {
  button.setAttribute("aria-busy", "true");
  const label = button.textContent;
  button.textContent = button.dataset.busy || "Procesando…";
  try { return await task(); } catch (err) { if (err.message !== "401") toast(err.message, true); }
  finally { button.removeAttribute("aria-busy"); button.textContent = label; }
}

// --- Ingreso ---------------------------------------------------------------------------

function showGate(error = "") {
  $("#gate").hidden = false;
  $("#gate-error").textContent = error;
  $("#token").focus();
}

$("#gate-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  sessionStorage.setItem(TOKEN_KEY, $("#token").value.trim());
  try {
    await api("/summary");
    $("#gate").hidden = true;
    $("#token").value = "";
    refresh();
  } catch (err) {
    if (err.message !== "401") $("#gate-error").textContent = err.message;
  }
});
$("#logout").addEventListener("click", () => { sessionStorage.removeItem(TOKEN_KEY); showGate(); });

const operatorInput = $("#operator");
operatorInput.value = localStorage.getItem(OPERATOR_KEY) || "Operador demo";
operatorInput.addEventListener("change", () => localStorage.setItem(OPERATOR_KEY, operatorInput.value.trim() || "Operador demo"));
const operator = () => operatorInput.value.trim() || "Operador demo";

// --- Recorrido (actos) -----------------------------------------------------------------

function countOf(statuses) {
  return (state.summary?.payments_by_status || []).filter((r) => statuses.includes(r.status)).reduce((n, r) => n + r.count, 0);
}

function renderActs() {
  const s = state.summary;
  const total = countOf(Object.keys(STATUS_TONE));
  const waiting = countOf(["RECEIVED", "EXTRACTED", "VALIDATED"]);
  const active = total === 0 ? 1 : waiting > 0 ? 2 : 3;
  document.querySelectorAll(".act").forEach((el) => el.classList.toggle("on", Number(el.dataset.act) === active));
  $('[data-act-note="1"]').textContent = s.demo_mode
    ? (total ? `${total} pagos cargados. Podés sumar otro escenario.` : "Webhooks firmados y comprobantes sintéticos.")
    : "Simulador apagado: activá DEMO_MODE=true en .env.";
  $("#scenario").disabled = !s.demo_mode;
  $('[data-act-note="2"]').textContent = waiting ? `${waiting} pagos esperan al motor.` : "7 reglas en orden fijo, sin IA.";
  $('[data-act-note="3"]').textContent = s.open_exceptions
    ? `${s.open_exceptions} excepciones esperan a una persona.` : "No hay excepciones abiertas.";
}

$("#scenario").dataset.busy = "Generando…";
$("#scenario").addEventListener("click", (e) => busy(e.currentTarget, async () => {
  const r = await api("/simulator/scenario", { method: "POST" });
  const n = Object.values(r.cases).filter(Boolean).length;
  toast(`Escenario ${r.run} cargado y conciliado: ${n} pagos, un comprobante alterado y un reenvío duplicado.`);
  state.filter = null;
  location.hash = "#/pagos";
  await refresh();
}));
$("#reconcile").dataset.busy = "Conciliando…";
$("#reconcile").addEventListener("click", (e) => busy(e.currentTarget, async () => {
  const r = await api("/reconcile/run?limit=500", { method: "POST" });
  toast(r.processed ? `El motor decidió ${r.processed} pagos.` : "No había pagos esperando al motor.");
  await refresh();
}));

// --- Vistas ----------------------------------------------------------------------------

async function refresh() {
  if (!sessionStorage.getItem(TOKEN_KEY)) return showGate();
  try {
    state.summary = await api("/summary");
    state.messages = state.summary.messages;
    renderActs();
    renderCounts();
    await renderView();
    // Al entrar, el expediente muestra el pago más reciente: la decisión es lo que hay que ver.
    const first = document.querySelector("tr[data-payment]");
    if (!state.selected && first) state.selected = Number(first.dataset.payment);
    if (state.selected) await renderFile(state.selected, false);
    else renderFileEmpty();
  } catch (err) {
    if (err.message !== "401") toast(err.message, true);
  }
}

function renderCounts() {
  const s = state.summary;
  const total = countOf(Object.keys(STATUS_TONE));
  const invoices = (s.open_invoices || []).reduce((n, r) => n + r.count, 0);
  $('[data-count="pagos"]').textContent = total || "";
  $('[data-count="excepciones"]').textContent = s.open_exceptions || "";
  $('[data-count="facturas"]').textContent = invoices || "";
}

function setView() {
  const [, view = "pagos", id] = location.hash.match(/^#\/(\w+)(?:\/(\d+))?/) || [];
  if (id) state.selected = Number(id);
  state.view = ["resumen", "pagos", "excepciones", "facturas"].includes(view) ? view : "pagos";
  document.querySelectorAll(".views a").forEach((a) => {
    if (a.dataset.view === state.view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
}

async function renderView() {
  const view = $("#view");
  if (state.view === "resumen") view.innerHTML = viewSummary();
  if (state.view === "pagos") view.innerHTML = await viewPayments();
  if (state.view === "excepciones") view.innerHTML = await viewExceptions();
  if (state.view === "facturas") view.innerHTML = await viewInvoices();
}

function viewSummary() {
  const rows = state.summary.payments_by_status;
  const total = countOf(Object.keys(STATUS_TONE));
  if (!total) return emptyState("Todavía no hay pagos", "Generá un escenario de demo para cargar facturas, webhooks y comprobantes sintéticos.");
  const groups = GROUPS.map((g) => {
    const mine = rows.filter((r) => g.statuses.includes(r.status));
    const count = mine.reduce((n, r) => n + r.count, 0);
    const totals = ["ARS", "USD"].map((c) => mine.filter((r) => r.currency === c))
      .filter((list) => list.length).map((list) => money(sumText(list.map((r) => r.amount)), list[0].currency));
    return { ...g, count, totals };
  }).filter((g) => g.count);
  const invoices = state.summary.open_invoices || [];
  return `
    <div class="view-head"><h1>Resumen</h1>
      <p class="view-sub">Qué decidió el motor con cada pago, agrupado por resultado. Tocá un grupo para ver los pagos.</p></div>
    <div class="mix" role="img" aria-label="${esc(groups.map((g) => `${g.label}: ${g.count}`).join(", "))}">
      ${groups.map((g) => `<span style="width:${(g.count / total) * 100}%;background:${g.color}"></span>`).join("")}
    </div>
    <div class="table-wrap"><table class="ledger">
      <thead><tr><th>Resultado</th><th class="num">Pagos</th><th class="num">Monto</th><th class="hide-sm">Qué le decimos al cliente</th></tr></thead>
      <tbody>${groups.map((g) => `
        <tr tabindex="0" data-filter="${esc(g.statuses.join(","))}">
          <td><span class="swatch" style="background:${g.color}"></span>${esc(g.label)}<span class="cell-sub">${g.statuses.map(chip).join(" ")}</span></td>
          <td class="num"><span class="n">${g.count}</span></td>
          <td class="num">${g.totals.join("<br>")}</td>
          <td class="hide-sm">${esc(state.messages[g.statuses[0]] || "")}</td>
        </tr>`).join("")}</tbody>
    </table></div>
    <dl class="side-facts">
      <div><dt>Excepciones abiertas</dt><dd>${state.summary.open_exceptions}</dd></div>
      <div><dt>Facturas con saldo</dt><dd>${invoices.map((r) => `${r.count} · ${money(r.open_amount, r.currency)}`).join("<br>") || "0"}</dd></div>
    </dl>`;
}

// Suma de montos en texto, en centavos enteros (BigInt): nunca float.
function sumText(values) {
  const cents = values.reduce((acc, v) => {
    const [i, d = ""] = String(v).replace("-", "").split(".");
    const c = BigInt(i) * 100n + BigInt((d + "00").slice(0, 2));
    return acc + (String(v).startsWith("-") ? -c : c);
  }, 0n);
  const abs = cents < 0n ? -cents : cents;
  return `${cents < 0n ? "-" : ""}${abs / 100n}.${String(abs % 100n).padStart(2, "0")}`;
}

async function viewPayments() {
  const query = state.filter ? `&status=${encodeURIComponent(state.filter.split(",")[0])}` : "";
  const extra = state.filter && state.filter.includes(",") ? state.filter.split(",").slice(1) : [];
  let items = (await api(`/payments?limit=200${query}`)).items;
  for (const status of extra) items = items.concat((await api(`/payments?limit=200&status=${status}`)).items);
  items.sort((a, b) => b.id - a.id);
  const more = capNote(items.length);
  items = items.slice(0, SHOWN);
  const filters = [["Todos", null], ["Imputados", "AUTO_MATCHED,MANUAL_MATCHED"], ["Parciales", "PARTIAL_MATCH"],
    ["Esperando acreditación", "PENDING_ACCREDITATION"], ["Para revisar", "MANUAL_REVIEW,OBSERVED"],
    ["Frenados", "FLAGGED_SUSPICIOUS,DUPLICATE"], ["Revertidos", "REVERSED"]];
  const body = items.length ? `
    <div class="table-wrap"><table>
      <thead><tr><th>Pago</th><th>Referencia</th><th>Estado</th><th class="num hide-sm">Score</th><th class="num">Monto</th></tr></thead>
      <tbody>${items.map((p) => `
        <tr tabindex="0" data-payment="${p.id}" aria-selected="${p.id === state.selected}">
          <td class="mono">${p.id}</td>
          <td class="nowrap">${esc(p.reference || "Sin referencia")}<span class="cell-sub">${origin(p.origin_type)} · ${esc(cuit(p.payer_cuit))}</span></td>
          <td>${chip(p.status)}<span class="cell-sub rule">${ruleBreaks(p.rule || "sin decisión")}</span></td>
          <td class="num hide-sm">${p.score === null || p.score === undefined ? "—" : esc(String(p.score).replace(/\.00$/, ""))}</td>
          <td class="num">${money(p.amount, p.currency)}</td>
        </tr>`).join("")}</tbody>
    </table></div>${more}`
    : emptyState(state.filter ? "No hay pagos con ese resultado" : "Todavía no hay pagos",
      state.filter ? "Probá con otro filtro o generá un escenario nuevo." : "Generá un escenario de demo para empezar.");
  return `
    <div class="view-head"><h1>Pagos</h1><p class="view-sub">Elegí un pago para ver por qué el motor decidió lo que decidió.</p></div>
    <ul class="filters" aria-label="Filtrar por resultado">${filters.map(([label, value]) =>
      `<li><button type="button" class="chip" data-set-filter="${esc(value ?? "")}" aria-pressed="${(state.filter || null) === value}">${esc(label)}</button></li>`).join("")}
    </ul>${body}`;
}

async function viewExceptions() {
  const all = (await api("/exceptions?limit=200")).items;
  const items = all.slice(0, SHOWN);
  const body = items.length ? `
    <div class="table-wrap"><table>
      <thead><tr><th>Motivo</th><th>Tipo</th><th class="hide-sm">Pago</th><th class="hide-sm">Fecha</th><th class="num">Monto</th></tr></thead>
      <tbody>${items.map((e) => `
        <tr tabindex="0" ${e.payment_id ? `data-payment="${e.payment_id}"` : `data-exception="${e.id}"`} aria-selected="${Boolean(e.payment_id) && e.payment_id === state.selected}">
          <td>${esc(reasonText(e.reason_code))}<span class="cell-sub">${esc(e.message || "")}</span></td>
          <td>${chip(e.status)}</td>
          <td class="hide-sm mono">${e.payment_id ?? `comprobante ${e.receipt_id ?? "—"}`}</td>
          <td class="hide-sm">${when(e.created_at)}</td>
          <td class="num">${e.amount ? money(e.amount, e.currency) : "—"}</td>
        </tr>`).join("")}</tbody>
    </table></div>${capNote(state.summary.open_exceptions)}`
    : emptyState("No hay excepciones abiertas", "Todo lo que llegó se resolvió solo o ya lo revisó una persona.");
  state.exceptions = Object.fromEntries(items.map((e) => [e.id, e]));
  return `<div class="view-head"><h1>Excepciones</h1>
    <p class="view-sub">Lo que el motor no cierra solo. Las que tienen propuesta se aprueban desde el expediente; nada se borra.</p></div>${body}`;
}

async function viewInvoices() {
  const items = (await api("/invoices?open=true&limit=200")).items;
  const body = items.length ? `
    <div class="table-wrap"><table>
      <thead><tr><th>Factura</th><th>Cliente</th><th class="hide-sm">Vence</th><th class="num">Monto</th><th class="num">Saldo</th></tr></thead>
      <tbody>${items.map((i) => `
        <tr><td class="mono">${esc(i.invoice_number)}<span class="cell-sub">${esc(i.reference || "Sin referencia")}</span></td>
          <td>${esc(i.customer_name)}<span class="cell-sub">${esc(cuit(i.customer_cuit))}</span></td>
          <td class="hide-sm">${esc(i.due_date || "—")}</td>
          <td class="num">${money(i.amount, i.currency)}</td><td class="num">${money(i.open_amount, i.currency)}</td></tr>`).join("")}</tbody>
    </table></div>`
    : emptyState("No hay facturas con saldo", "Las facturas se cargan con el escenario de demo o por POST /invoices/import.");
  return `<div class="view-head"><h1>Facturas abiertas</h1><p class="view-sub">Lo que el cliente todavía debe. El saldo baja solo con pagos imputados.</p></div>${body}`;
}

// Se muestran los más nuevos: en celular, una lista larga deja el expediente muy abajo.
const SHOWN = 50;
const capNote = (total) => (total > SHOWN ? `<p class="empty">Se muestran los ${SHOWN} más nuevos de ${total}. Usá los filtros para ver otros.</p>` : "");
const ruleBreaks = (rule) => esc(rule).replace(/([/_])/g, "$1<wbr>");
const emptyState = (title, text) => `<div class="empty"><strong>${esc(title)}</strong>${esc(text)}</div>`;
const reasonText = (code) => REASONS[code] || (RULES[code] ? RULES[code][1] : code);

// --- Expediente ------------------------------------------------------------------------

function renderFileEmpty() {
  $("#file").classList.remove("loaded");
  $("#file").innerHTML = `
    <div class="file-empty">
      <h2>Elegí un pago para abrir su expediente</h2>
      <p>Cada decisión del motor guarda la regla aplicada, el score y los datos usados. Acá se ve todo, sin caja negra.</p>
      <ol><li>Generá un escenario de demo.</li><li>Conciliá: el motor recorre 7 reglas en orden fijo.</li>
        <li>Abrí un pago y mirá en qué regla cortó y por qué.</li></ol>
    </div>`;
}

function renderExceptionFile(e) {
  state.selected = null;
  const detail = Object.entries(e.detail || {}).map(([k, v]) => `<dt>${esc(k)}</dt><dd class="mono">${esc(Array.isArray(v) ? v.join(", ") : v)}</dd>`).join("");
  $("#file").classList.remove("loaded");
  $("#file").innerHTML = `
    <h2>${esc(reasonText(e.reason_code))}</h2>
    <div class="file-id"><span class="mono">Comprobante ${esc(e.receipt_id ?? "—")}</span>${chip(e.status)}</div>
    <p>${esc(e.message || "")} No generó un pago: queda frenado hasta que lo revise una persona.</p>
    ${detail ? `<h3>Datos del control</h3><dl class="facts">${detail}</dl>` : ""}`;
}

async function renderFile(paymentId, focus = true) {
  const file = $("#file");
  let data;
  try { data = await api(`/payments/${paymentId}`); } catch (err) { if (err.message !== "401") toast(err.message, true); return; }
  state.selected = paymentId;
  document.querySelectorAll("tr[data-payment]").forEach((tr) => tr.setAttribute("aria-selected", String(Number(tr.dataset.payment) === paymentId)));
  const p = data.payment;
  const recs = data.reconciliations;
  const decision = [...recs].reverse().find((r) => r.status !== "REVERSED" && r.rule !== "manual_approval") || null;
  const latest = recs[recs.length - 1] || null;
  const reversedIds = new Set(recs.filter((r) => r.reverses_id).map((r) => r.reverses_id));
  const ev = decision?.evidence || {};
  const ruleKey = decision ? decision.rule.replace(/^authorized_payer\//, "") : null;
  const [step, why] = RULES[ruleKey] || [null, null];
  const viaPayer = decision?.rule.startsWith("authorized_payer/");

  const cascade = step ? `
    <h3>Dónde cortó la cascada</h3>
    <ol class="cascade" aria-label="Reglas del motor, cortó en la ${step}: ${esc(STEPS[step - 1])}">
      ${STEPS.map((name, i) => `<li class="${i + 1 < step ? "pass" : i + 1 === step ? "cut" : "later"}" style="--i:${i}" title="${esc(name)}"><b>${i + 1}</b>${STEP_SHORT[i]}</li>`).join("")}
    </ol>
    <p class="why">${esc(why)}${viaPayer ? " El cliente se identificó por un pagador autorizado (regla 7)." : ""}</p>` : "";

  const breakdown = ev.score_breakdown;
  const score = breakdown ? `
    <h3>Score ${esc(String(decision.score).replace(/\.00$/, ""))} de 100</h3>
    <div class="score" role="img" aria-label="${esc(SCORE_PARTS.map(([k, l, w]) => `${l} ${breakdown[k] ? w : 0} de ${w}`).join(", "))}">
      ${SCORE_PARTS.map(([k, label, w]) => `<span class="${breakdown[k] ? `on-${k}` : "off"}" style="width:${w}%">${breakdown[k] ? w : 0}</span>`).join("")}
      <i class="threshold" title="Umbral 70"></i>
    </div>
    <ul class="score-legend">${SCORE_PARTS.map(([k, label, w]) =>
      `<li class="${breakdown[k] ? "" : "miss"}"><i class="${breakdown[k] ? `on-${k}` : "off"}"></i>${esc(label)} ${breakdown[k] ? w : 0}/${w}</li>`).join("")}</ul>
    <p class="score-note">Se imputa solo desde 70. Debajo, o si el monto no cierra, decide una persona.</p>` : "";

  const gate = p.origin_type === "receipt_only" && p.status !== "DUPLICATE" ? `
    <div class="gatebox"><strong>Este pago todavía no se acreditó.</strong>
      Un comprobante es un aviso, no un cobro: no mueve saldos hasta que llega la acreditación verificada.
      ${ev.status_if_accredited ? `Cuando se acredite, el motor lo cierra como ${esc(ev.status_if_accredited)}.` : ""}</div>` : "";
  const linked = p.accreditation_payment_id ? `
    <div class="gatebox"><strong>Acreditado por el pago ${esc(p.accreditation_payment_id)}.</strong>
      Se imputó lo acreditado; este comprobante queda como aviso. <a href="#/pagos" data-open="${esc(p.accreditation_payment_id)}">Ver el pago acreditado</a></div>` : "";
  const flags = ev.errors ? `<div class="alertbox"><strong>${esc(ev.errors.join(" · "))}</strong></div>` : "";

  const applied = latest && APPLIED.has(latest.status) && !reversedIds.has(latest.id);
  const proposal = (latest?.evidence?.proposal) || {};
  const allocs = proposal.allocations || [];
  const imputation = allocs.length ? `
    <h3>${applied ? "Imputación" : "Propuesta del motor"}</h3>
    <table class="alloc"><thead><tr><th>Factura</th><th class="num">Aplicado</th><th class="num">Cierra sin cobro</th></tr></thead>
      <tbody>${allocs.map((a) => `<tr><td class="mono">${esc(a.invoice_number)}</td><td class="num">${money(a.applied, p.currency)}</td>
        <td class="num">${a.closed_extra && a.closed_extra !== "0.00" ? money(a.closed_extra, p.currency) : "—"}</td></tr>`).join("")}</tbody></table>
    ${proposal.credit && proposal.credit !== "0.00" && proposal.credit !== "0" ? `<p class="score-note">Saldo a favor del cliente: <span class="mono">${money(proposal.credit, p.currency)}</span></p>` : ""}` : "";

  const canApprove = p.status === "MANUAL_REVIEW" && p.origin_type === "api_verified" && allocs.length && latest;
  const actions = canApprove || applied ? `
    <h3>Decisión de una persona</h3>
    <form class="actions" id="decide" data-rec="${latest.id}">
      ${applied ? `<label for="reason">Motivo de la reversión</label><input id="reason" name="reason" required maxlength="500" placeholder="Por ejemplo: se imputó a la factura equivocada">` : ""}
      <div class="row">
        ${canApprove ? `<button class="btn primary" type="submit" data-action="approve">Aprobar propuesta</button>` : ""}
        ${applied ? `<button class="btn danger" type="submit" data-action="reverse">Revertir imputación</button>` : ""}
      </div>
      <p class="score-note">Firma como <strong>${esc(operator())}</strong>. ${applied ? "Revertir no borra: agrega un asiento compensatorio." : ""}</p>
    </form>` : p.status === "MANUAL_REVIEW" && p.origin_type !== "api_verified"
      ? `<h3>Decisión de una persona</h3><p>Este pago todavía no se acreditó: no se puede aprobar hasta que llegue la acreditación.</p>` : "";

  const facts = `
    <dl class="facts">
      <dt>Origen</dt><dd>${origin(p.origin_type)}</dd>
      <dt>Referencia</dt><dd>${esc(p.reference || "Sin referencia")}</dd>
      <dt>Pagador</dt><dd class="mono">${esc(cuit(p.payer_cuit))}</dd>
      ${ev.customer_cuit ? `<dt>Cliente</dt><dd class="mono">${esc(cuit(ev.customer_cuit))}</dd>` : ""}
      ${p.coelsa_id ? `<dt>COELSA ID</dt><dd class="mono">${esc(p.coelsa_id)}</dd>` : ""}
      ${p.fee_amount && p.fee_amount !== "0.00" ? `<dt>Comisión</dt><dd class="mono">${money(p.fee_amount, p.currency)}</dd>` : ""}
      <dt>Operación</dt><dd>${when(p.operation_at)}</dd>
      ${decision ? `<dt>Regla</dt><dd class="mono">${esc(decision.rule)}</dd>` : ""}
    </dl>`;

  const trail = data.audit_log.filter((a) => a.to_status).map((a) => `
    <li><time datetime="${esc(a.created_at)}">${when(a.created_at, timeFmt)}</time>${a.from_status ? `${esc(a.from_status)} → ` : ""}<span class="to">${esc(a.to_status)}</span>
      <span class="cell-sub">${esc(a.actor)}${a.data?.reason ? ` · ${esc(a.data.reason)}` : a.data?.rule ? ` · ${esc(a.data.rule)}` : ""}</span></li>`).join("");

  file.classList.remove("loaded");
  file.innerHTML = `
    <h2>${esc(data.message || p.status)}</h2>
    <div class="file-id"><span class="file-amount">${money(p.amount, p.currency)}</span><span>${chip(p.status)} <span class="mono">#${p.id}</span></span></div>
    ${gate}${linked}${flags}
    ${cascade}${score}${imputation}${actions}
    <h3>Datos usados</h3>${facts}
    <h3>Rastro de auditoría</h3><ol class="trail">${trail}</ol>`;
  void file.offsetWidth; // reinicia la animación de la cascada
  file.classList.add("loaded");
  if (focus && window.matchMedia("(max-width: 1080px)").matches) file.scrollIntoView({ behavior: "smooth", block: "start" });
}

// --- Eventos ---------------------------------------------------------------------------

function activate(row) {
  if (row.dataset.payment) renderFile(Number(row.dataset.payment));
  else if (row.dataset.exception) renderExceptionFile(state.exceptions[row.dataset.exception]);
  else if (row.dataset.filter) { state.filter = row.dataset.filter; location.hash = "#/pagos"; }
}

document.addEventListener("click", (event) => {
  const open = event.target.closest("[data-open]");
  if (open) { event.preventDefault(); renderFile(Number(open.dataset.open)); return; }
  const filter = event.target.closest("[data-set-filter]");
  if (filter) { state.filter = filter.dataset.setFilter || null; renderView(); return; }
  const row = event.target.closest("tr[tabindex]");
  if (row) activate(row);
});
document.addEventListener("keydown", (event) => {
  const row = event.target.closest?.("tr[tabindex]");
  if (row && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); activate(row); }
});

document.addEventListener("submit", (event) => {
  if (event.target.id !== "decide") return;
  event.preventDefault();
  const form = event.target;
  const button = event.submitter;
  const rec = form.dataset.rec;
  if (button.dataset.action === "reverse") {
    const reason = form.reason.value.trim();
    if (!reason) { form.reason.focus(); return; }
    busy(button, async () => {
      await api(`/reconciliations/${rec}/reverse`, { method: "POST", body: JSON.stringify({ actor: operator(), reason }) });
      toast("Imputación revertida con un asiento compensatorio. El saldo de la factura volvió.");
      await refresh();
    });
  } else {
    busy(button, async () => {
      await api(`/reconciliations/${rec}/approve`, { method: "POST", body: JSON.stringify({ actor: operator() }) });
      toast("Propuesta aprobada: el pago quedó imputado a mano.");
      await refresh();
    });
  }
});
// El submit con Enter dentro del motivo apunta a la reversión.
document.addEventListener("keydown", (event) => {
  if (event.target.id === "reason" && event.key === "Enter") {
    event.preventDefault();
    $('#decide [data-action="reverse"]')?.click();
  }
});

// Enlace de presentador: #token=<...> entra sin tipear. El fragmento no viaja al servidor y se borra del historial.
const linkToken = location.hash.match(/token=([^&]+)/);
if (linkToken) {
  sessionStorage.setItem(TOKEN_KEY, decodeURIComponent(linkToken[1]));
  history.replaceState(null, "", `${location.pathname}${location.hash.replace(/[#&]?token=[^&]+/, "") || "#/pagos"}`);
}

window.addEventListener("hashchange", () => { setView(); renderView(); });
setView();
renderFileEmpty();
refresh();

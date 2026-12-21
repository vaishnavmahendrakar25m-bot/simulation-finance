"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const ui = {
  meta: null, state: null, expiry: null, chain: null,
  symbol: null, sel: null, side: "BUY", type: "MKT",
  chartInst: null, chartBars: [], chartInstLoaded: false,
  tab: "positions", eodShown: false, fmtTime: null, tz: null,
};

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || r.statusText);
  return j;
}

// ------------------------------------------------------------ formatting
const nf = (d) => new Intl.NumberFormat(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const f2 = nf(2), f0 = nf(0);
function num(v, d = 2) { return v === null || v === undefined || Number.isNaN(v) ? "—" : nf(d).format(v); }
function money(v) {
  if (v === null || v === undefined) return "—";
  const c = ui.state?.market?.currency === "INR" ? "₹" : "$";
  return (v < 0 ? "-" : "") + c + f2.format(Math.abs(v));
}
function signed(v) { return `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${money(v)}</span>`; }
function compact(v) {
  if (v === null || v === undefined) return "—";
  if (v >= 1e7 && ui.state?.market?.code === "IN") return (v / 1e7).toFixed(2) + "Cr";
  if (v >= 1e5 && ui.state?.market?.code === "IN") return (v / 1e5).toFixed(2) + "L";
  if (v >= 1e6) return (v / 1e6).toFixed(2) + "M";
  if (v >= 1e4) return (v / 1e3).toFixed(1) + "K";
  return f0.format(v);
}
function tfmt(epoch, seconds = true) {
  if (!ui.fmtTime || ui.fmtTimeSec !== seconds) {
    ui.fmtTime = new Intl.DateTimeFormat("en-GB", { timeZone: ui.tz || undefined, hour: "2-digit", minute: "2-digit", second: seconds ? "2-digit" : undefined, hour12: false });
    ui.fmtTimeSec = seconds;
  }
  return ui.fmtTime.format(new Date(epoch * 1000));
}
const tzShort = (tz) => (tz === "Asia/Kolkata" ? "IST" : tz === "America/New_York" ? "ET" : tz);
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

// ------------------------------------------------------------ setup flow
async function loadMeta() {
  ui.meta = await api("/api/meta");
  const sel = $("#suProvider");
  sel.innerHTML = ui.meta.providers.map((p) => `<option value="${p.key}">${esc(p.title)}</option>`).join("");
  const st = ui.meta.settings;
  $("#stUpHas").textContent = st.upstox_access_token ? "(saved ✓)" : "(not set)";
  $("#stPgHas").textContent = st.polygon_api_key ? "(saved ✓)" : "(not set)";
  $("#stGwHas").textContent = st.groww_access_token ? "(saved ✓)" : "(not set)";
  $("#stGwKeyHas").textContent = st.groww_api_key ? "(saved ✓)" : "(not set)";
  $("#stGwSecHas").textContent = st.groww_api_secret ? "(saved ✓)" : "(not set)";
  if (st.polygon_calls_per_minute) $("#stPgRate").value = st.polygon_calls_per_minute;
  const bal = ui.meta.account?.cash;
  $("#suBal").textContent = bal != null ? `(${f2.format(bal)})` : "(none yet)";
  $("#suContinue").disabled = bal == null;
  const last = JSON.parse(localStorage.getItem("tm_setup") || "{}");
  if (last.provider) sel.value = last.provider;
  if (last.symbol) $("#suSymbol").value = last.symbol;
  if (last.capital) $("#suCapital").value = last.capital;
  if (last.demo_market) $("#suDemoMarket").value = last.demo_market;
  onProviderChange();
}

function setupMarket() {
  const p = $("#suProvider").value;
  if (p === "demo") return $("#suDemoMarket").value;
  return ui.meta.providers.find((x) => x.key === p)?.market || "US";
}

function onProviderChange() {
  const p = $("#suProvider").value;
  $("#suDemoWrap").classList.toggle("hidden", p !== "demo");
  const mk = setupMarket();
  $("#suDate").value = ui.meta.default_dates[mk];
  const v = $("#suSymbol").value.toUpperCase();
  const looksIndian = /NIFTY|RELIANCE|HDFCBANK|INFY|TCS|SBIN/.test(v);
  if (mk === "IN" && !looksIndian) $("#suSymbol").value = "NIFTY, RELIANCE, HDFCBANK";
  if (mk === "US" && looksIndian) $("#suSymbol").value = "SPY, AAPL, TSLA";
}

async function startSession() {
  const body = {
    provider: $("#suProvider").value,
    symbol: $("#suSymbol").value.trim(),
    date: $("#suDate").value || null,
    capital: parseFloat($("#suCapital").value),
    continue_balance: $("#suContinue").checked,
    demo_market: $("#suDemoMarket").value,
    overrides: { slippage_pct: parseFloat($("#suSlip").value), participation: parseFloat($("#suPart").value), lot_size: parseFloat($("#suLot").value) || null },
  };
  // If the user kept the default date, let the server step back over holidays automatically.
  if (body.date === ui.meta.default_dates[setupMarket()]) body.date = null;
  localStorage.setItem("tm_setup", JSON.stringify({ provider: body.provider, symbol: body.symbol, capital: body.capital, demo_market: body.demo_market }));
  $("#suMsg").className = "tk-msg"; $("#suMsg").textContent = "Starting…";
  try {
    await api("/api/start", body);
    ui.symbol = null; ui.sel = null; ui.chartInst = null; ui.chartBars = []; ui.expiry = null; ui.chain = null; ui.eodShown = false;
    $("#setup").classList.add("hidden");
  } catch (e) {
    $("#suMsg").className = "tk-msg err"; $("#suMsg").textContent = e.message;
  }
}

// ------------------------------------------------------------ polling
async function pollState() {
  try {
    const s = await api("/api/state");
    ui.state = s;
    renderState(s);
  } catch (e) { /* server restarting */ }
  setTimeout(pollState, 500);
}

function renderState(s) {
  if (s.status === "none") { if (!ui.setupOpened) { ui.setupOpened = true; $("#setup").classList.remove("hidden"); } return; }
  if (!ui.initDone) { ui.initDone = true; $("#setup").classList.add("hidden"); }
  const badge = $("#dataBadge");
  badge.textContent = s.real_data ? "REAL DATA" : "DEMO · SYNTHETIC";
  badge.className = "badge " + (s.real_data ? "real" : "demo");
  $("#hdrSymbol").textContent = s.symbols ? s.symbols.map((x) => x.symbol).join(", ") : s.symbol;
  $("#hdrDate").textContent = s.date ? new Date(s.date + "T12:00:00").toDateString() : "";
  const msgs = [...(s.warnings || [])];
  if (s.status === "loading") msgs.unshift("Loading… " + (s.loading_msg || ""));
  if (s.status === "error") msgs.unshift("⚠ " + s.error);
  const banner = $("#banner");
  banner.classList.toggle("hidden", msgs.length === 0);
  banner.textContent = msgs.join("  ·  ");
  if (s.status === "error") { $("#setup").classList.remove("hidden"); $("#suMsg").className = "tk-msg err"; $("#suMsg").textContent = s.error; }
  if (s.status !== "ready") return;

  ui.tz = s.clock.tz;
  $("#clock").textContent = `${tfmt(s.clock.sim)} ${tzShort(s.clock.tz)}`;
  const btn = $("#btnPlay");
  btn.textContent = s.clock.finished ? "Closed" : s.clock.running ? "⏸ Pause" : "▶ Play";
  btn.disabled = s.clock.finished;
  if (document.activeElement !== $("#speed")) $("#speed").value = String(s.clock.speed);

  if (!ui.symbol || !s.symbols.some((x) => x.symbol === ui.symbol)) selectSymbol(s.symbols[0].symbol);
  renderWatch(s);
  const u = curSym() || {};

  // option expiries of the selected symbol
  const exps = u.expiries || [];
  const exSel = $("#expiry");
  const key = u.symbol + "|" + exps.join(",");
  if (exSel.dataset.key !== key) {
    exSel.dataset.key = key;
    exSel.innerHTML = exps.map((e) => `<option value="${e}">${e}${e === s.date ? " (expires today)" : ""}</option>`).join("");
    if (!ui.expiry || !exps.includes(ui.expiry)) ui.expiry = exps[0] || null;
    if (ui.expiry) exSel.value = ui.expiry;
  }
  exSel.classList.toggle("hidden", !exps.length);
  $("#chainTitle").textContent = `Options · ${u.symbol || ""}`;
  const msg = { idle: "Loading option contracts…", loading: "Loading option contracts…", none: u.opt_msg || "No options for this symbol — trade the stock itself.", error: u.opt_msg }[u.opt_status];
  $("#chainMsg").classList.toggle("hidden", !msg);
  $("#chainMsg").textContent = msg || "";
  $("#chainWrap").classList.toggle("hidden", !!msg);
  $("#loadInfo").textContent = s.loaded.done < s.loaded.total ? `loaded ${s.loaded.done}/${s.loaded.total} contracts${s.loading_msg ? " · " + s.loading_msg : ""}` : "";

  const chg = u.chg;
  $("#undStats").innerHTML = u.status !== "ready" ? `<span>${esc(u.symbol || "")} ${u.status === "error" ? "— " + esc(u.error) : "loading…"}</span>` :
    `<span>${esc(u.symbol)} <b>${num(u.ltp)}</b> <span class="${chg > 0 ? "up" : chg < 0 ? "down" : ""}">${chg == null ? "" : (chg >= 0 ? "+" : "") + num(chg) + " (" + num(u.chg_pct) + "%) since open"}</span></span>
    <span>Open <b>${num(u.open)}</b></span><span>High <b>${num(u.high)}</b></span><span>Low <b>${num(u.low)}</b></span><span>Volume so far <b>${compact(u.volume)}</b></span>
    ${u.tradable ? "" : `<span class="muted">Index — not tradable itself; trade its options</span>`}`;

  const a = s.account;
  $("#acct").innerHTML = `
    <tr><td>Equity</td><td><b>${money(a.equity)}</b></td></tr>
    <tr><td>Day P&L</td><td>${signed(a.day_pnl)}</td></tr>
    <tr><td>Unrealized / Realized</td><td>${signed(a.unrealized)} / ${signed(a.realized)}</td></tr>
    <tr><td>Cash</td><td>${money(a.cash)}</td></tr>
    <tr><td>Margin blocked</td><td>${money(a.margin)}</td></tr>
    <tr><td>Buying power</td><td>${money(a.buying_power)}</td></tr>
    <tr><td>Fees paid</td><td>${money(a.fees)}</td></tr>
    <tr><td>Started with</td><td class="muted">${money(a.start)}</td></tr>`;

  renderBook(s);
  renderTicketEstimate();
  if (s.settled && !ui.eodShown) showEod(s.summary);
}

async function pollChain() {
  const s = ui.state;
  const u = curSym();
  if (s && s.status === "ready" && u && u.status === "ready") {
    try {
      if (u.opt_status === "idle") await api("/api/options?symbol=" + encodeURIComponent(u.symbol));
      if (ui.expiry && u.opt_status === "ready") {
        const sym = u.symbol, exp = ui.expiry;
        const ch = await api(`/api/chain?symbol=${encodeURIComponent(sym)}&expiry=${encodeURIComponent(exp)}`);
        if (sym === ui.symbol && exp === ui.expiry) { ui.chain = ch; renderChain(); }
      }
    } catch (e) { }
  }
  setTimeout(pollChain, 1000);
}

async function pollBars() {
  const s = ui.state;
  if (s && s.status === "ready" && ui.chartInst) {
    try {
      const inst = ui.chartInst;
      const since = ui.chartBars.length ? ui.chartBars[ui.chartBars.length - 1].t + 60 : 0;
      const r = await api(`/api/bars?inst=${encodeURIComponent(inst)}&since=${since}`);
      if (inst === ui.chartInst) {
        ui.chartInstLoaded = r.loaded;
        if (r.bars.length) ui.chartBars = ui.chartBars.concat(r.bars);
        drawChart();
      }
    } catch (e) { }
  }
  setTimeout(pollBars, 1000);
}

// ------------------------------------------------------------ watchlist
function curSym() { return ui.state?.symbols?.find((x) => x.symbol === ui.symbol) || null; }

function selectSymbol(sym, focusTicket) {
  const changed = ui.symbol !== sym;
  ui.symbol = sym;
  if (changed) { ui.expiry = null; ui.chain = null; $("#chain tbody").innerHTML = ""; $("#chain tbody").dataset.expiry = ""; $("#expiry").dataset.key = ""; }
  if (changed || focusTicket) {
    ui.sel = "EQ:" + sym;
    setChart("EQ:" + sym);
    renderTicket();
  }
  if (ui.state) renderWatch(ui.state);
}

function renderWatch(s) {
  const pos = new Set((s.positions || []).filter((p) => p.qty).map((p) => p.inst.startsWith("EQ:") ? p.inst.slice(3) : null));
  $("#watch").innerHTML = s.symbols.map((u) => {
    const cls = u.chg > 0 ? "up" : u.chg < 0 ? "down" : "";
    const right = u.status === "ready"
      ? `<div>${num(u.ltp)}</div><div class="sub ${cls}">${u.chg_pct == null ? "" : (u.chg_pct >= 0 ? "+" : "") + num(u.chg_pct) + "%"}</div>`
      : `<div class="sub">${u.status === "error" ? `<span class="down" title="${esc(u.error)}">error</span>` : "loading…"}</div>`;
    const tags = [u.tradable ? "" : "index", pos.has(u.symbol) ? "holding" : ""].filter(Boolean).join(" · ");
    return `<tr class="${u.symbol === ui.symbol ? "sel" : ""}" data-sym="${esc(u.symbol)}">
      <td><div class="sym">${esc(u.symbol)} ${u.symbol !== s.symbol ? `<button class="x small" data-unwatch="${esc(u.symbol)}" title="Remove">✕</button>` : ""}</div><div class="sub">${tags || "&nbsp;"}</div></td>
      <td>${right}</td></tr>`;
  }).join("");
}

// ------------------------------------------------------------ chain
function cellHtml(c, side, spot, strike) {
  if (!c) return "<td></td>".repeat(6);
  const itm = spot != null && (side === "call" ? strike < spot : strike > spot);
  const cls = itm ? "itm" : "";
  const sel = ui.sel === c.id ? " sel" : "";
  const ltp = !c.loaded ? (c.error ? `<span title="${esc(c.error)}">err</span>` : `<span class="muted">…</span>`) : (c.ltp == null ? `<span class="muted" title="No trade yet today">—</span>` : num(c.ltp));
  const bs = `<td class="${cls}"><span class="bs"><button class="b" data-buy="${esc(c.id)}">B</button><button class="s" data-sell="${esc(c.id)}">S</button></span></td>`;
  const ltpTd = `<td class="ltp ${cls}${sel}" data-pick="${esc(c.id)}" title="${c.last_t ? "last trade " + tfmt(c.last_t, false) : ""}">${ltp}</td>`;
  const delta = `<td class="${cls}">${c.delta == null ? "—" : num(c.delta, 2)}</td>`;
  const iv = `<td class="${cls}">${c.iv == null ? "—" : num(c.iv * 100, 1)}</td>`;
  const vol = `<td class="${cls}">${c.loaded ? compact(c.vol) : ""}</td>`;
  const oi = `<td class="${cls}">${c.oi == null ? "" : compact(c.oi)}</td>`;
  return side === "call" ? oi + vol + iv + delta + ltpTd + bs : bs + ltpTd + delta + iv + vol + oi;
}

function renderChain() {
  const ch = ui.chain;
  if (!ch) return;
  $("#chainSpot").textContent = ch.spot != null ? `spot ${num(ch.spot)} · ${(ch.t_years * 365).toFixed(2)} days to expiry` : "";
  let atm = null, best = Infinity;
  for (const r of ch.rows) { const d = Math.abs(r.strike - (ch.spot || 0)); if (d < best) { best = d; atm = r.strike; } }
  const html = ch.rows.map((r) => `<tr class="${r.strike === atm ? "atm" : ""}">${cellHtml(r.call, "call", ch.spot, r.strike)}<td class="strike">${num(r.strike, r.strike % 1 ? 1 : 0)}</td>${cellHtml(r.put, "put", ch.spot, r.strike)}</tr>`).join("");
  const tb = $("#chain tbody");
  const wrap = $(".chain-wrap");
  const first = tb.dataset.expiry !== ch.symbol + ch.expiry;
  tb.innerHTML = html;
  if (first) {
    tb.dataset.expiry = ch.symbol + ch.expiry;
    const row = tb.querySelector("tr.atm");
    if (row) wrap.scrollTop = row.offsetTop - wrap.clientHeight / 2;
  }
}

function findContract(id) {
  if (!ui.chain) return null;
  for (const r of ui.chain.rows) { if (r.call?.id === id) return r.call; if (r.put?.id === id) return r.put; }
  return null;
}

function pick(id, side) {
  ui.sel = id;
  if (side) setSide(side);
  setChart(id);
  renderTicket();
  renderChain();
}

function setChart(inst) {
  if (ui.chartInst !== inst) { ui.chartInst = inst; ui.chartBars = []; ui.chartInstLoaded = false; drawChart(); }
}

// ------------------------------------------------------------ ticket
function selInfo() {
  if (!ui.sel) return { id: null, label: "", mult: 1, ltp: null, tradable: false };
  if (ui.sel.startsWith("EQ:")) {
    const u = ui.state?.symbols?.find((x) => x.inst === ui.sel);
    return { id: ui.sel, stock: true, label: u ? `${u.symbol} · ${u.tradable ? "stock" : "index"}` : ui.sel.slice(3), mult: 1, ltp: u?.ltp, tradable: !!u?.tradable };
  }
  const c = findContract(ui.sel);
  if (c) return { id: c.id, label: c.label, mult: c.mult, ltp: c.ltp, tradable: true };
  const p = ui.state?.positions?.find((x) => x.inst === ui.sel);
  if (p) return { id: p.inst, label: p.label, mult: p.mult, ltp: p.mark, tradable: true };
  return { id: ui.sel, label: ui.sel, mult: 1, ltp: null, tradable: true };
}

function setSide(side) { ui.side = side; $$("#tkSide button").forEach((b) => b.classList.toggle("active", b.dataset.side === side)); renderTicketEstimate(); }
function setType(t) { ui.type = t; $$("#tkType button").forEach((b) => b.classList.toggle("active", b.dataset.type === t)); $("#tkLimitWrap").classList.toggle("hidden", t !== "LMT"); renderTicketEstimate(); }

function renderTicket() {
  const i = selInfo();
  $("#tkInst").textContent = i.label || "Pick a contract from the chain";
  const isIn = ui.state?.market?.code === "IN";
  $("#tkUnit").textContent = i.stock ? "(shares)" : isIn ? `(lots · 1 lot = ${i.mult})` : `(contracts · ×${i.mult})`;
  if (i.ltp != null) $("#tkLimit").value = i.ltp;
  $("#tkLimit").step = ui.state?.market?.tick || 0.01;
  renderTicketEstimate();
}

function renderTicketEstimate() {
  const i = selInfo();
  const q = parseInt($("#tkQty").value || "0", 10);
  const px = ui.type === "LMT" ? parseFloat($("#tkLimit").value) : i.ltp;
  const el = $("#tkEst");
  if (!i.id) { el.textContent = ""; return; }
  if (i.stock && i.tradable === false) { el.innerHTML = `<span class="down">An index can't be bought directly — use its options.</span>`; return; }
  if (px == null || Number.isNaN(px)) { el.textContent = "No trade printed yet for this instrument at this time."; return; }
  const slip = ui.state?.broker?.slippage_pct;
  el.innerHTML = (i.stock ? `≈ ${money(q * px)} (${q} share${q === 1 ? "" : "s"} × ${num(px)})` : `≈ ${money(q * px * i.mult)} premium (${q} × ${num(px)} × ${i.mult})`) +
    (i.stock && ui.side === "SELL" && !(ui.state?.positions || []).some((p) => p.inst === i.id && p.qty > 0) ? `<br><span class="muted">Selling without holding = short sale (intraday; 50% margin).</span>` : "") +
    (ui.type === "MKT" ? `<br>Market orders fill at the next real minute's open ${slip != null ? "± " + slip + "% slippage" : ""}.` : `<br>Fills only if a later real minute trades through your limit.`);
}

async function submitOrder() {
  const msg = $("#tkMsg");
  const i = selInfo();
  if (!i.id) { msg.className = "tk-msg err"; msg.textContent = "Pick a stock in the watchlist or an option in the chain."; return; }
  const body = { inst: i.id, side: ui.side, qty: parseInt($("#tkQty").value, 10), type: ui.type, limit: ui.type === "LMT" ? parseFloat($("#tkLimit").value) : null };
  try {
    const r = await api("/api/order", body);
    msg.className = "tk-msg " + (r.status === "REJECTED" ? "err" : "ok");
    msg.textContent = r.status === "REJECTED" ? "Rejected: " + r.note : `Order #${r.id} ${r.status.toLowerCase()}` + (r.status === "OPEN" ? " — waiting for the next real trade" : "");
    if (r.status !== "REJECTED") { ui.tab = "orders"; renderTabs(); }
  } catch (e) { msg.className = "tk-msg err"; msg.textContent = e.message; }
}

// ------------------------------------------------------------ positions / orders
function renderTabs() { $$("#bookTabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === ui.tab)); if (ui.state) renderBook(ui.state); }

function renderBook(s) {
  const el = $("#book");
  const empty = (t) => `<div class="empty">${t}</div>`;
  if (ui.tab === "positions") {
    const rows = s.positions.filter((p) => p.qty !== 0 || p.realized !== 0);
    el.innerHTML = rows.length ? `<table><tr><th>Instrument</th><th>Qty</th><th>Avg</th><th>LTP</th><th>Unrealized</th><th>Realized</th><th></th></tr>` +
      rows.map((p) => `<tr><td><a href="#" data-pick="${esc(p.inst)}">${esc(p.label)}</a></td><td class="${p.qty > 0 ? "up" : p.qty < 0 ? "down" : ""}">${p.qty}</td><td>${num(p.avg)}</td><td>${num(p.mark)}</td><td>${signed(p.unrealized)}</td><td>${signed(p.realized)}</td>
        <td>${p.qty ? `<button class="small" data-exit="${esc(p.inst)}" data-qty="${p.qty}">Exit (mkt)</button>` : ""}</td></tr>`).join("") + "</table>"
      : empty("No positions yet. Pick a strike in the chain and place an order.");
  } else if (ui.tab === "orders") {
    el.innerHTML = s.orders.length ? `<table><tr><th>Instrument</th><th>#</th><th>Time</th><th>Side</th><th>Type</th><th>Qty</th><th>Filled</th><th>Avg fill</th><th>Status</th><th></th></tr>` +
      s.orders.map((o) => `<tr><td>${esc(o.label)}</td><td>${o.id}</td><td>${tfmt(o.created)}</td><td class="${o.side === "BUY" ? "up" : "down"}">${o.side}</td><td>${o.type}${o.limit ? " @ " + num(o.limit) : ""}</td><td>${o.qty}</td><td>${o.filled}</td><td>${o.filled ? num(o.avg_fill) : "—"}</td>
        <td title="${esc(o.note)}">${o.status}${o.note ? " ⓘ" : ""}</td><td>${["OPEN", "PARTIAL"].includes(o.status) ? `<button class="small" data-cancel="${o.id}">Cancel</button>` : ""}</td></tr>`).join("") + "</table>"
      : empty("No orders yet.");
  } else if (ui.tab === "fills") {
    el.innerHTML = s.fills.length ? `<table><tr><th>Instrument</th><th>Time</th><th>Side</th><th>Qty</th><th>Price</th><th>Fees</th><th>Order</th></tr>` +
      s.fills.map((f) => `<tr><td>${esc(f.label)}</td><td>${tfmt(f.t)}</td><td class="${f.side === "BUY" ? "up" : "down"}">${f.side}</td><td>${f.qty}</td><td>${num(f.price)}</td><td>${money(f.fees)}</td><td>${f.order_id || "settlement"}</td></tr>`).join("") + "</table>"
      : empty("No trades yet.");
  } else {
    const h = (ui.meta?.account?.history || []).slice().reverse();
    el.innerHTML = h.length ? `<table><tr><th>Day replayed</th><th>Symbol</th><th>Source</th><th>Start</th><th>End</th><th>P&L</th><th>Fees</th><th>Trades</th></tr>` +
      h.map((d) => `<tr><td>${d.date}</td><td>${esc(d.symbol)}</td><td>${d.real_data ? "real" : "demo"}</td><td>${f2.format(d.start_cash)}</td><td>${f2.format(d.end_cash)}</td><td class="${d.pnl > 0 ? "up" : d.pnl < 0 ? "down" : ""}">${f2.format(d.pnl)}</td><td>${f2.format(d.fees)}</td><td>${d.trades}</td></tr>`).join("") + "</table>"
      : empty("Finished practice days will appear here.");
  }
}

function showEod(sm) {
  ui.eodShown = true;
  if (!sm) return;
  const cur = sm.currency === "INR" ? "₹" : "$";
  $("#eodBody").innerHTML = `<p class="muted">Replay of ${sm.date} (${esc(sm.symbol)}) finished. Open positions were closed at the last price; contracts expiring today were settled at intrinsic value against the closing spot.</p>
    <div class="eod-big ${sm.pnl >= 0 ? "up" : "down"}">${sm.pnl >= 0 ? "+" : "-"}${cur}${f2.format(Math.abs(sm.pnl))}</div>
    <p>Start ${cur}${f2.format(sm.start_cash)} → End ${cur}${f2.format(sm.end_cash)} · ${sm.trades} trade${sm.trades === 1 ? "" : "s"} · fees ${cur}${f2.format(sm.fees)}</p>`;
  $("#eod").classList.remove("hidden");
  loadMeta();
}

// ------------------------------------------------------------ chart
function drawChart() {
  const cv = $("#chart");
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const bars = ui.chartBars;
  const ci = ui.chartInst || "";
  const label = ci.startsWith("EQ:") ? ci.slice(3) : (findContract(ci)?.label || ui.state?.positions?.find((p) => p.inst === ci)?.label || ci);
  $("#chartTitle").textContent = label;
  $("#chartSub").textContent = bars.length ? `1-minute bars · ${bars.length} so far` : (ui.chartInstLoaded ? "no trades yet" : "loading…");
  $("#chartUnd").classList.toggle("hidden", ci.startsWith("EQ:"));
  if (!bars.length || !ui.state?.clock) return;
  const padL = 8, padR = 64, padT = 10, volH = 50, axisH = 18;
  const priceH = H - padT - volH - axisH - 6;
  const { start, end } = ui.state.clock;
  const n = Math.max(1, (end - start) / 60);
  const bw = (W - padL - padR) / n;
  const x = (t) => padL + ((t - start) / 60) * bw;
  let lo = Infinity, hi = -Infinity, vmax = 0;
  for (const b of bars) { lo = Math.min(lo, b.l); hi = Math.max(hi, b.h); vmax = Math.max(vmax, b.v); }
  if (hi === lo) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * 0.06; hi += pad; lo -= pad;
  const y = (p) => padT + (hi - p) / (hi - lo) * priceH;
  // grid + price axis
  g.strokeStyle = "#2a323d"; g.fillStyle = "#8b949e"; g.font = "11px sans-serif"; g.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const p = lo + (hi - lo) * i / 4, yy = Math.round(y(p)) + 0.5;
    g.beginPath(); g.moveTo(padL, yy); g.lineTo(W - padR, yy); g.stroke();
    g.fillText(num(p), W - padR + 6, yy + 4);
  }
  // time axis: hourly ticks
  for (let t = Math.ceil(start / 1800) * 1800; t <= end; t += 1800) {
    const xx = Math.round(x(t)) + 0.5;
    g.beginPath(); g.moveTo(xx, padT); g.lineTo(xx, H - axisH); g.stroke();
    g.fillText(tfmt(t, false), xx - 14, H - 4);
  }
  // volume
  const vy0 = H - axisH;
  for (const b of bars) {
    const h = vmax ? (b.v / vmax) * volH : 0;
    g.fillStyle = b.c >= b.o ? "rgba(38,162,105,.45)" : "rgba(229,72,77,.45)";
    g.fillRect(x(b.t), vy0 - h, Math.max(1, bw - 1), h);
  }
  // candles
  for (const b of bars) {
    const up = b.c >= b.o;
    g.strokeStyle = g.fillStyle = up ? "#26a269" : "#e5484d";
    const cx = x(b.t) + bw / 2;
    g.beginPath(); g.moveTo(Math.round(cx) + 0.5, y(b.h)); g.lineTo(Math.round(cx) + 0.5, y(b.l)); g.stroke();
    const top = y(Math.max(b.o, b.c)), bot = y(Math.min(b.o, b.c));
    g.fillRect(x(b.t) + bw * 0.15, top, Math.max(1, bw * 0.7), Math.max(1, bot - top));
  }
  // last price + now line
  const last = bars[bars.length - 1];
  g.strokeStyle = "#4c8dff"; g.setLineDash([3, 3]);
  g.beginPath(); g.moveTo(padL, y(last.c)); g.lineTo(W - padR, y(last.c)); g.stroke(); g.setLineDash([]);
  g.fillStyle = "#4c8dff"; g.fillRect(W - padR + 2, y(last.c) - 8, padR - 4, 16);
  g.fillStyle = "#fff"; g.fillText(num(last.c), W - padR + 6, y(last.c) + 4);
  const nowX = x(ui.state.clock.sim);
  g.strokeStyle = "rgba(255,255,255,.25)"; g.beginPath(); g.moveTo(nowX, padT); g.lineTo(nowX, H - axisH); g.stroke();
}

// ------------------------------------------------------------ events
function bind() {
  $("#suProvider").addEventListener("change", onProviderChange);
  $("#suDemoMarket").addEventListener("change", onProviderChange);
  $("#suStart").addEventListener("click", startSession);
  $("#btnNew").addEventListener("click", () => { loadMeta(); $("#suMsg").textContent = ""; $("#setup").classList.remove("hidden"); });
  $("#btnSettings").addEventListener("click", () => $("#settings").classList.remove("hidden"));
  $("#suKeys").addEventListener("click", () => $("#settings").classList.remove("hidden"));
  $("#stCancel").addEventListener("click", () => $("#settings").classList.add("hidden"));
  $("#stSave").addEventListener("click", async () => {
    await api("/api/settings", { values: { groww_access_token: $("#stGwToken").value, groww_api_key: $("#stGwKey").value, groww_api_secret: $("#stGwSecret").value, upstox_access_token: $("#stUpToken").value, polygon_api_key: $("#stPgKey").value, polygon_calls_per_minute: parseFloat($("#stPgRate").value) || 5 } });
    ["#stUpToken", "#stPgKey", "#stGwToken", "#stGwKey", "#stGwSecret"].forEach((id) => { $(id).value = ""; });
    await loadMeta();
    $("#settings").classList.add("hidden");
  });
  $("#btnPlay").addEventListener("click", () => api("/api/clock", { action: ui.state?.clock?.running ? "pause" : "play" }));
  $("#speed").addEventListener("change", (e) => api("/api/clock", { action: "speed", value: parseFloat(e.target.value) }));
  $$("[data-adv]").forEach((b) => b.addEventListener("click", () => api("/api/clock", { action: "advance", value: parseFloat(b.dataset.adv) })));
  $("#btnClose").addEventListener("click", () => { if (confirm("Jump to the closing bell? Open positions will be closed and the day settled.")) api("/api/clock", { action: "close" }); });
  $("#expiry").addEventListener("change", (e) => { ui.expiry = e.target.value; ui.chain = null; $("#chain tbody").dataset.expiry = ""; pollChainOnce(); });
  $("#chartUnd").addEventListener("click", () => selectSymbol(ui.symbol, true));
  $("#watchForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sym = $("#watchInput").value.trim().toUpperCase();
    if (!sym) return;
    try {
      await api("/api/watch", { symbol: sym });
      $("#watchInput").value = ""; $("#watchMsg").textContent = "";
      selectSymbol(sym, true);
    } catch (err) { $("#watchMsg").textContent = err.message; }
  });
  $$("#tkSide button").forEach((b) => b.addEventListener("click", () => setSide(b.dataset.side)));
  $$("#tkType button").forEach((b) => b.addEventListener("click", () => setType(b.dataset.type)));
  $("#tkQty").addEventListener("input", renderTicketEstimate);
  $("#tkLimit").addEventListener("input", renderTicketEstimate);
  $("#tkSubmit").addEventListener("click", submitOrder);
  $$("#bookTabs button").forEach((b) => b.addEventListener("click", () => { ui.tab = b.dataset.tab; renderTabs(); }));
  $("#eodNew").addEventListener("click", () => { $("#eod").classList.add("hidden"); $("#setup").classList.remove("hidden"); });
  $("#eodStay").addEventListener("click", () => $("#eod").classList.add("hidden"));
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-pick],[data-buy],[data-sell],[data-cancel],[data-exit],[data-sym],[data-unwatch]");
    if (!t) return;
    e.preventDefault();
    if (t.dataset.unwatch) {
      e.stopPropagation();
      try { await api("/api/unwatch", { symbol: t.dataset.unwatch }); } catch (err) { $("#watchMsg").textContent = err.message; }
    } else if (t.dataset.sym) selectSymbol(t.dataset.sym, true);
    else if (t.dataset.pick) pick(t.dataset.pick);
    else if (t.dataset.buy) pick(t.dataset.buy, "BUY");
    else if (t.dataset.sell) pick(t.dataset.sell, "SELL");
    else if (t.dataset.cancel) api("/api/cancel", { id: parseInt(t.dataset.cancel, 10) });
    else if (t.dataset.exit) {
      const q = parseInt(t.dataset.qty, 10);
      try {
        const r = await api("/api/order", { inst: t.dataset.exit, side: q > 0 ? "SELL" : "BUY", qty: Math.abs(q), type: "MKT" });
        if (r.status === "REJECTED") alert(r.note);
      } catch (err) { alert(err.message); }
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) {
      e.preventDefault(); $("#btnPlay").click();
    }
  });
  window.addEventListener("resize", drawChart);
}

async function pollChainOnce() {
  try { ui.chain = await api("/api/chain?expiry=" + encodeURIComponent(ui.expiry)); renderChain(); } catch (e) { }
}

bind();
loadMeta().then(() => { pollState(); pollChain(); pollBars(); });

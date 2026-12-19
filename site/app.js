/* Market Dashboard front end. Reads data.json (refreshed by GitHub Actions) and live BTC from Coinbase. */
(() => {
  "use strict";

  const COLORS = { line: "#6aa9ff", ma: "#8b94a3", grid: "#232933", a: "#6aa9ff", b: "#e0b84f", c: "#2fbf71", d: "#ef5d5d", e: "#b48cff" };
  const LEVEL_COLOR = { cheap: "#2fbf71", cheapish: "#8fd18b", fair: "#e0b84f", pricey: "#f09a5b", expensive: "#ef5d5d" };
  const SIGNAL_ORDER = ["sp500", "aex", "spacex", "gold", "bitcoin"];
  const charts = {};
  let DATA = null;
  let range = 365;

  // ---------- helpers ----------
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, d = 2) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const pct = (v, d = 1) => (v == null || isNaN(v) ? "–" : (v > 0 ? "+" : "") + num(v, d) + "%");
  const cls = (v) => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "");
  const decimalsFor = (v) => (Math.abs(v) >= 1000 ? 0 : 2);
  const arrow = (dir) => ({ up: "▲", down: "▼", flat: "▶" }[dir] || "");

  function fmtPrice(a, v = a.price) {
    if (v == null) return "–";
    const d = decimalsFor(v);
    if (a.unit === "USD" || a.unit === "USD/oz") return "$" + num(v, d);
    if (a.unit === "%") return num(v, 2) + "%";
    return num(v, d);
  }

  function dayChange(a) {
    if (a.price == null || !a.previousClose) return null;
    return (a.price / a.previousClose - 1) * 100;
  }

  function sliceByRange(series, days) {
    if (!days || !series.length) return series;
    const last = new Date(series[series.length - 1][0]);
    const from = new Date(last.getTime() - days * 864e5).toISOString().slice(0, 10);
    return series.filter((p) => p[0] >= from);
  }

  function movingAverage(series, n) {
    const out = [];
    let sum = 0;
    for (let i = 0; i < series.length; i++) {
      sum += series[i][1];
      if (i >= n) sum -= series[i - n][1];
      out.push([series[i][0], i >= n - 1 ? sum / n : null]);
    }
    return out;
  }

  function baseOptions(extra = {}) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: extra.legend ?? false, labels: { color: "#c9ced6", boxWidth: 12, font: { size: 11 } } },
        tooltip: { callbacks: extra.tooltip || {} },
      },
      scales: {
        x: { ticks: { color: "#8b94a3", maxTicksLimit: 6, maxRotation: 0, autoSkip: true }, grid: { display: false } },
        y: { ticks: { color: "#8b94a3", callback: extra.yFmt }, grid: { color: COLORS.grid }, ...(extra.y || {}) },
      },
      elements: { point: { radius: 0, hoverRadius: 3 }, line: { borderWidth: 1.6, tension: 0.1 } },
    };
  }

  function drawChart(id, labels, datasets, opts) {
    if (charts[id]) charts[id].destroy();
    charts[id] = new Chart($(id), { type: "line", data: { labels, datasets }, options: baseOptions(opts) });
  }

  // ---------- sections ----------
  function renderHeader() {
    const t = new Date(DATA.generated);
    const ago = Math.round((Date.now() - t) / 60000);
    $("updated").textContent =
      `Data updated ${t.toLocaleString("nl-NL", { dateStyle: "medium", timeStyle: "short" })} (${ago < 1 ? "just now" : ago + " min ago"}) · stock prices ~15 min delayed`;
    const errs = DATA.errors || [];
    $("errors").textContent = errs.length ? `Some sources failed on the last refresh; older values are shown for: ${errs.map((e) => e.split(":")[0]).join(", ")}` : "";
  }

  function renderSignals() {
    const wrap = $("signals");
    wrap.innerHTML = "";
    for (const key of SIGNAL_ORDER) {
      const a = DATA.assets[key];
      if (!a) continue;
      const s = a.signal || { level: "fair", label: "No signal", reasons: [] };
      const st = a.stats || {};
      const ch = dayChange(a);
      const el = document.createElement("div");
      el.className = `card sig lvl-${s.level}`;
      el.innerHTML = `
        <div class="top"><span class="name">${esc(a.name)}</span><span class="pill lvl-${s.level}">${esc(s.label)}</span></div>
        <div class="price">${fmtPrice(a)} <span class="small ${cls(ch)}">${pct(ch, 2)}</span>${a.stale ? ' <span class="stale">(old data)</span>' : ""}</div>
        <div class="meta"><span>vs 200d: <b class="${cls(st.vsMa200)}">${pct(st.vsMa200, 0)}</b></span><span>from 1y high: <b>${pct(st.fromHigh, 0)}</b></span><span>RSI: <b>${st.rsi14 == null ? "–" : num(st.rsi14, 0)}</b></span></div>
        <div class="meta"><span>1M ${pct(st.chg1m, 1)}</span><span>YTD ${pct(st.chgYtd, 1)}</span><span>1Y ${pct(st.chg1y, 1)}</span></div>
        <ul>${s.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>`;
      el.addEventListener("click", () => el.classList.toggle("open"));
      wrap.appendChild(el);
    }
  }

  function renderFearGreed() {
    const f = DATA.fearGreed;
    const svg = $("fng-gauge");
    if (!f) { $("fng-value").textContent = "–"; return; }
    const v = f.value;
    const color = v <= 25 ? LEVEL_COLOR.cheap : v <= 45 ? LEVEL_COLOR.cheapish : v < 55 ? LEVEL_COLOR.fair : v < 75 ? LEVEL_COLOR.pricey : LEVEL_COLOR.expensive;
    // semicircle gauge: five coloured bands + needle
    const cx = 100, cy = 105, r = 85;
    const pt = (val, rad) => {
      const ang = Math.PI * (1 - val / 100);
      return [cx + rad * Math.cos(ang), cy - rad * Math.sin(ang)];
    };
    const bands = [[0, 25, "cheap"], [25, 45, "cheapish"], [45, 55, "fair"], [55, 75, "pricey"], [75, 100, "expensive"]];
    let html = "";
    for (const [a, b, l] of bands) {
      const [x1, y1] = pt(a, r), [x2, y2] = pt(b, r);
      html += `<path d="M${x1},${y1} A${r},${r} 0 0 1 ${x2},${y2}" stroke="${LEVEL_COLOR[l]}" stroke-width="16" fill="none" opacity=".85"/>`;
    }
    const [nx, ny] = pt(v, r - 22);
    html += `<line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}" stroke="#e6e9ee" stroke-width="3" stroke-linecap="round"/><circle cx="${cx}" cy="${cy}" r="5" fill="#e6e9ee"/>`;
    html += `<text x="12" y="118" fill="#8b94a3" font-size="9">Fear</text><text x="168" y="118" fill="#8b94a3" font-size="9">Greed</text>`;
    svg.innerHTML = html;
    $("fng-value").textContent = v;
    $("fng-value").style.color = color;
    $("fng-label").textContent = f.label;
    const next = f.nextUpdateSeconds ? ` · next update in ~${Math.round(f.nextUpdateSeconds / 3600)}h` : "";
    $("fng-updated").textContent = `Index for ${f.updated}${next}. Updates once a day.`;
    const s = f.series || [];
    drawChart("chart-fng", s.map((p) => p[0]), [{
      data: s.map((p) => p[1]), borderColor: COLORS.b, fill: false,
      segment: { borderColor: (ctx) => { const y = ctx.p1.parsed.y; return y <= 25 ? LEVEL_COLOR.cheap : y >= 75 ? LEVEL_COLOR.expensive : COLORS.b; } },
    }], { y: { min: 0, max: 100 } });
  }

  function tile(label, value, sub, subCls = "") {
    return `<div class="tile"><div class="k">${esc(label)}</div><div class="v">${value}</div><div class="d ${subCls}">${sub}</div></div>`;
  }

  function renderOverview() {
    const parts = [];
    for (const key of ["sp500", "aex", "vix"]) {
      const a = DATA.assets[key];
      if (!a) continue;
      const ch = dayChange(a);
      let sub = `${pct(ch, 2)} today`;
      if (key === "vix") {
        const v = a.price;
        sub = v < 15 ? "Calm" : v < 25 ? "Normal" : v < 35 ? "Nervous" : "Panic";
      }
      parts.push(tile(a.name, fmtPrice(a), sub, key === "vix" ? "" : cls(ch)));
    }
    $("overview").innerHTML = parts.join("");
  }

  function renderAssetCharts() {
    for (const key of ["spacex", "gold", "sp500", "aex"]) {
      const a = DATA.assets[key];
      const id = "chart-" + key;
      if (!a || !a.series) continue;
      const ma = a.ma200 ? a.series.map((p, i) => [p[0], a.ma200[i]]) : movingAverage(a.series, 200);
      const s = sliceByRange(a.series, range);
      const m = ma.slice(ma.length - s.length);
      const first = s.length ? s[0][1] : null;
      const chg = first ? (s[s.length - 1][1] / first - 1) * 100 : null;
      $("t-" + key).innerHTML = `${fmtPrice(a)} <span class="${cls(chg)}">${pct(chg, 1)}</span>`;
      const up = chg == null || chg >= 0;
      drawChart(id, s.map((p) => p[0]), [
        { label: a.name, data: s.map((p) => p[1]), borderColor: up ? COLORS.c : COLORS.d, backgroundColor: (up ? "rgba(47,191,113," : "rgba(239,93,93,") + "0.08)", fill: true },
        { label: "200-day average", data: m.map((p) => p[1]), borderColor: COLORS.ma, borderDash: [5, 4], borderWidth: 1.2, fill: false },
      ], { yFmt: (v) => fmtPrice(a, v) });
    }
  }

  function rateTile(label, r, note = "") {
    if (!r || r.last == null) return tile(label, "–", "no data");
    const dir = r.direction;
    const c = dir === "up" ? "down" : dir === "down" ? "up" : ""; // rising rates shown red, falling green
    const sub = `${arrow(dir)} ${r.change3m == null ? "" : (r.change3m > 0 ? "+" : "") + num(r.change3m, 2) + " pt in 3m"}<br><span class="muted">${esc(r.date)}${note}${r.stale ? " · old data" : ""}</span>`;
    return tile(label, num(r.last, 2) + "%", sub, c);
  }

  function mergeSeries(defs, days) {
    // Combine series with different dates (daily and monthly) onto one date axis.
    const cut = days ? new Date(Date.now() - days * 864e5).toISOString().slice(0, 10) : "";
    const norm = (d) => (d.length === 7 ? d + "-15" : d);
    const dates = new Set();
    const maps = defs.map((d) => {
      const m = new Map();
      for (const [dt, v] of d.series || []) { const k = norm(dt); if (k >= cut) { m.set(k, v); dates.add(k); } }
      return m;
    });
    const labels = [...dates].sort();
    const datasets = defs.map((d, i) => ({
      label: d.label, data: labels.map((l) => (maps[i].has(l) ? maps[i].get(l) : null)),
      borderColor: d.color, spanGaps: true, stepped: d.stepped || false, fill: false, borderDash: d.dash || [],
    }));
    return { labels, datasets };
  }

  function renderRates() {
    const R = DATA.rates || {};
    const fedRange = R.fedUpper && R.fedLower ? `${num(R.fedLower.last, 2)}–${num(R.fedUpper.last, 2)}%` : "–";
    const fedTile = R.fedUpper
      ? tile("Fed funds target", fedRange, `${arrow(R.fedUpper.direction)} ${R.fedUpper.change3m ? (R.fedUpper.change3m > 0 ? "+" : "") + num(R.fedUpper.change3m, 2) + " pt in 3m" : "unchanged in 3m"}`, R.fedUpper.direction === "up" ? "down" : R.fedUpper.direction === "down" ? "up" : "")
      : tile("Fed funds target", "–", "no data");
    const next = DATA.nextFomc ? new Date(DATA.nextFomc + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–";
    $("rates-us").innerHTML = fedTile + rateTile("US 10y Treasury", R.us10y) + tile("Next Fed decision", next, "FOMC meeting");
    $("rates-nl").innerHTML =
      rateTile("NL mortgage, >10y fixed", R.nlMortgage10yPlus) +
      rateTile("NL mortgage, average", R.nlMortgageTotal) +
      rateTile("ECB deposit rate", R.ecbDeposit) +
      rateTile("NL 10y bond", R.nl10y) +
      rateTile("Euro 10y yield (daily)", R.euro10yDaily);

    const days = range && range < 365 ? 365 : range; // rates move slowly: show at least a year
    let m = mergeSeries([
      { label: "Fed funds (upper)", series: R.fedUpper && R.fedUpper.series, color: COLORS.a, stepped: true },
      { label: "Fed funds (effective)", series: R.fedEffective && R.fedEffective.series, color: COLORS.e, dash: [3, 3] },
      { label: "US 10y", series: R.us10y && R.us10y.series, color: COLORS.b },
    ], days);
    drawChart("chart-rates-us", m.labels, m.datasets, { legend: true, yFmt: (v) => v + "%" });
    m = mergeSeries([
      { label: "NL mortgage >10y", series: R.nlMortgage10yPlus && R.nlMortgage10yPlus.series, color: COLORS.d },
      { label: "NL mortgage avg", series: R.nlMortgageTotal && R.nlMortgageTotal.series, color: COLORS.e },
      { label: "ECB deposit", series: R.ecbDeposit && R.ecbDeposit.series, color: COLORS.a, stepped: true },
      { label: "Euro 10y (daily)", series: R.euro10yDaily && R.euro10yDaily.series, color: COLORS.b },
    ], days);
    drawChart("chart-rates-nl", m.labels, m.datasets, { legend: true, yFmt: (v) => v + "%" });
  }

  function renderAll() {
    renderHeader();
    renderSignals();
    renderFearGreed();
    renderOverview();
    renderAssetCharts();
    renderRates();
  }

  // ---------- data loading ----------
  async function loadData() {
    try {
      const r = await fetch("data.json?t=" + Date.now(), { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      DATA = await r.json();
      renderAll();
    } catch (e) {
      $("updated").textContent = "Could not load data (" + e.message + "). Retrying…";
    }
  }

  async function loadBtcLive() {
    try {
      const [usd, eur] = await Promise.all(
        ["BTC-USD", "BTC-EUR"].map((p) => fetch(`https://api.coinbase.com/v2/prices/${p}/spot`).then((r) => r.json()))
      );
      const u = Number(usd.data.amount), e = Number(eur.data.amount);
      $("btc-live-price").textContent = "$" + num(u, 0) + " · €" + num(e, 0);
    } catch (_) {
      $("btc-live-price").textContent = "offline";
    }
  }

  document.querySelectorAll("#ranges button").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelectorAll("#ranges button").forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      range = Number(b.dataset.r);
      if (DATA) { renderAssetCharts(); renderRates(); }
    })
  );

  loadData();
  loadBtcLive();
  setInterval(loadData, 5 * 60 * 1000);
  setInterval(loadBtcLive, 30 * 1000);
})();

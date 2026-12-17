const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
let API = (params.get("api") || localStorage.getItem("goldmind_api") || "").trim().replace(/\/$/, "");
let interval = "1h";
let chart, candleSeries, hasChartData = false;
let refreshTimer;

function setConnection(text, ok = false) {
  $("connection").textContent = text;
  $("connection").style.color = ok ? "var(--green)" : "var(--red)";
}
function showChartMessage(message) {
  const el = $("chartMessage");
  if (el) { el.textContent = message; el.style.display = "grid"; }
}
function hideChartMessage() {
  const el = $("chartMessage");
  if (el) el.style.display = "none";
}
function initChart() {
  if (!window.LightweightCharts) {
    $("feedStatus").textContent = "Chart library failed to load. Check your connection or CDN access.";
    showChartMessage("Chart library unavailable");
    return;
  }
  const host = $("chart");
  chart = LightweightCharts.createChart(host, {
    layout: { background: { color: "transparent" }, textColor: "#82909d" },
    grid: { vertLines: { color: "#1c2731" }, horzLines: { color: "#1c2731" } },
    rightPriceScale: { borderColor: "#293541" },
    timeScale: { borderColor: "#293541", timeVisible: true, secondsVisible: false },
    crosshair: { mode: 1 },
    width: Math.max(host.clientWidth, 320),
    height: 330
  });
  candleSeries = chart.addCandlestickSeries({
    upColor: "#42bd91", downColor: "#e46f6f",
    borderUpColor: "#42bd91", borderDownColor: "#e46f6f",
    wickUpColor: "#42bd91", wickDownColor: "#e46f6f"
  });
  new ResizeObserver(() => {
    if (chart) chart.applyOptions({ width: Math.max(host.clientWidth, 320) });
  }).observe(host);
}
async function get(path) {
  if (!API) throw new Error("Backend URL is not configured. Click ⚙ and enter your deployed Render API URL.");
  let response;
  try {
    response = await fetch(API + path, { cache: "no-store" });
  } catch (e) {
    throw new Error("Cannot reach the backend. Check the Render URL, service status and CORS settings.");
  }
  const body = await response.text();
  let data;
  try { data = JSON.parse(body); }
  catch { throw new Error("Backend returned a non-JSON response. Check that the URL points to the GoldMind API service."); }
  if (!response.ok) throw new Error(data.detail || ("Backend request failed: HTTP " + response.status));
  return data;
}
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}
function direction(id, obj) {
  const el = $(id);
  el.textContent = obj?.bias || "—";
  el.style.color = obj?.bias === "BUY" ? "var(--green)" : obj?.bias === "SELL" ? "var(--red)" : "var(--gold)";
}
function validateCandles(data) {
  if (!data || !Array.isArray(data.candles) || data.candles.length < 2) {
    throw new Error("The data provider returned fewer than two candles. Check the symbol and market-data plan.");
  }
  const candles = data.candles.map(c => ({
    time: Number(c.time), open: Number(c.open), high: Number(c.high),
    low: Number(c.low), close: Number(c.close), volume: Number(c.volume || 0)
  }));
  for (const c of candles) {
    if (!Number.isFinite(c.time) || ![c.open, c.high, c.low, c.close].every(Number.isFinite) ||
        c.high < Math.max(c.open, c.close, c.low) || c.low > Math.min(c.open, c.close, c.high)) {
      throw new Error("Invalid OHLC candle received. Chart update rejected to avoid displaying incorrect data.");
    }
  }
  candles.sort((a, b) => a.time - b.time);
  return candles.filter((c, i) => i === 0 || c.time > candles[i - 1].time);
}
async function loadCandles() {
  try {
    const data = await get(`/api/candles?interval=${interval}&outputsize=250`);
    const candles = validateCandles(data);
    if (!candleSeries) throw new Error("Chart is unavailable. Reload the page and check whether the chart library is blocked.");
    candleSeries.setData(candles);
    if (!hasChartData) chart.timeScale().fitContent();
    hasChartData = true;
    hideChartMessage();
    const last = candles[candles.length - 1];
    $("lastPrice").textContent = last.close.toFixed(2);
    $("priceTime").textContent = "Last candle: " + new Date(last.time * 1000).toLocaleString();
    $("feedStatus").textContent = `${data.symbol || "XAU/USD"} · ${data.source || "Market feed"} · ${candles.length} candles · fetched ${new Date((data.retrieved_at || Date.now()/1000) * 1000).toLocaleTimeString()}`;
    setConnection("● DATA CONNECTED", true);
  } catch (error) {
    setConnection("● FEED ERROR");
    $("feedStatus").textContent = error.message;
    $("priceTime").textContent = "No verified market price";
    $("lastPrice").textContent = "—";
    if (!hasChartData) showChartMessage(error.message);
  }
}
async function loadAnalysis() {
  try {
    const data = await get("/api/analysis");
    const frames = data.timeframes || {};
    direction("m1h", frames["1h"]); direction("m30m", frames["30m"]);
    direction("m15m", frames["15m"]); direction("m5m", frames["5m"]);
    const primary = frames["1h"];
    if (!primary) throw new Error("The backend did not return 1H analysis.");
    $("overallBias").textContent = primary.bias;
    $("overallBias").style.color = primary.bias === "BUY" ? "var(--green)" : primary.bias === "SELL" ? "var(--red)" : "var(--gold)";
    $("confidence").textContent = `Heuristic strength · ${primary.confidence}% (not a probability)`;
    $("reasons").innerHTML = (primary.reasons || []).map(x => `<li>${escapeHtml(x)}</li>`).join("");
    const signals = primary.signals || {};
    $("signalGrid").innerHTML = [
      ["BSL SWEEP", signals.bsl_sweep_candidate], ["SSL SWEEP", signals.ssl_sweep_candidate],
      ["BULLISH BOS", signals.bos_up_candidate], ["BEARISH BOS", signals.bos_down_candidate]
    ].map(([label, active]) => `<div><span>${label}</span><b style="color:${active ? "var(--gold)" : "var(--muted)"}">${active ? "CANDIDATE" : "NOT DETECTED"}</b></div>`).join("");
    const levels = primary.levels || {};
    $("levels").innerHTML = [["Recent swing high", levels.recent_high], ["Recent swing low", levels.recent_low]]
      .map(([label, value]) => `<div><span>${label}</span><b>${value ?? "—"}</b></div>`).join("");
    const indicators = primary.indicators || {};
    [["ema20", "ema20"], ["ema50", "ema50"], ["rsi", "rsi14"], ["atr", "atr14"]]
      .forEach(([id, key]) => $(id).textContent = indicators[key] ?? "—");
  } catch (error) {
    $("reasons").innerHTML = `<li>${escapeHtml(error.message)}</li>`;
  }
}
async function loadStrategy() {
  try {
    const data = await get("/api/strategy");
    const assessment = data.assessment;
    $("strategyDecision").textContent = assessment.decision;
    $("strategyDecision").style.color = assessment.decision === "BUY" ? "var(--green)" : assessment.decision === "SELL" ? "var(--red)" : "var(--gold)";
    $("strategyScore").textContent = `Confluence score: ${assessment.confluence_score} · not a probability`;
    const lines = [...(assessment.explanation || []),
      `FVG: ${assessment.strategy_candidates.fair_value_gap ? JSON.stringify(assessment.strategy_candidates.fair_value_gap) : "Not detected"}`,
      `Order block: ${assessment.strategy_candidates.order_block ? JSON.stringify(assessment.strategy_candidates.order_block) : "Not detected"}`,
      assessment.risk_note || ""];
    $("strategyDetails").innerHTML = "<ul>" + lines.map(x => `<li>${escapeHtml(x)}</li>`).join("") + "</ul>";
  } catch (error) { $("strategyDetails").textContent = error.message; }
}
async function runBacktest() {
  const button = $("runBacktest");
  button.disabled = true; button.textContent = "Testing…";
  $("backtestNote").textContent = "Downloading historical candles and evaluating signals…";
  try {
    const data = await get("/api/backtest?interval=1h&outputsize=500");
    if (!data.sample_size) $("backtestSummary").textContent = data.message || "No qualifying trades.";
    else {
      $("backtestSummary").innerHTML = [["Sample size", data.sample_size], ["Win rate", data.win_rate_pct + "%"],
        ["Average R", data.average_r], ["Max drawdown", data.max_drawdown_r + "R"]]
        .map(([key, value]) => `<div><span>${key}</span><b>${value}</b></div>`).join("");
      $("backtestNote").textContent = "Average MAE: " + data.average_mae_r + "R. " + data.limitations.join(" ");
    }
  } catch (error) { $("backtestNote").textContent = error.message; }
  finally { button.disabled = false; button.textContent = "Run 1H test"; }
}
async function refresh() {
  if (!API) {
    setConnection("● BACKEND NOT SET");
    $("feedStatus").textContent = "Backend URL not configured.";
    $("priceTime").textContent = "Connect your deployed API";
    showChartMessage("Connect GoldMind AI to its live-data backend in ⚙ Settings.");
    $("reasons").innerHTML = "<li>Backend URL is not configured. No market data is being displayed.</li>";
    return;
  }
  await Promise.all([loadCandles(), loadAnalysis()]);
}
document.querySelectorAll("[data-interval]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-interval]").forEach(item => item.classList.remove("active"));
  button.classList.add("active"); interval = button.dataset.interval; loadCandles();
}));
$("settingsBtn").onclick = () => { $("apiBase").value = API; $("settingsModal").classList.add("show"); };
$("closeSettings").onclick = () => $("settingsModal").classList.remove("show");
$("saveSettings").onclick = async () => {
  const value = $("apiBase").value.trim().replace(/\/$/, "");
  if (!/^https?:\/\//i.test(value)) { $("settingsError").textContent = "Enter the full backend URL, including https://"; return; }
  $("settingsError").textContent = "Checking backend connection…";
  const old = API; API = value;
  try {
    await get("/health");
    localStorage.setItem("goldmind_api", API);
    $("settingsModal").classList.remove("show");
    $("settingsError").textContent = "";
    refresh(); loadStrategy();
  } catch (error) {
    API = old;
    $("settingsError").textContent = error.message;
  }
};
$("calcRisk").onclick = () => {
  const entry = Number($("entry").value), stop = Number($("stop").value), target = Number($("target").value);
  if (!entry || !stop || !target || entry === stop) { $("riskResult").textContent = "Enter valid entry, stop and target prices."; return; }
  const risk = Math.abs(entry - stop), reward = Math.abs(target - entry), rr = reward / risk;
  const valid = (target > entry && stop < entry) || (target < entry && stop > entry);
  $("riskResult").textContent = `Risk distance: $${risk.toFixed(2)} · Reward distance: $${reward.toFixed(2)} · R:R ${rr.toFixed(2)}:1 · ${valid ? "Levels directionally consistent" : "Check whether stop and target are on the intended sides."}`;
};
$("runBacktest").onclick = runBacktest;
initChart();
refresh();
if (!API) $("settingsModal").classList.add("show");
else loadStrategy();
setInterval(refresh, 60000);
setInterval(loadStrategy, 180000);

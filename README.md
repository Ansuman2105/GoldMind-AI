# GoldMind AI — XAUUSD Market Analyst

A gold-only market analysis workspace for XAU/USD. It combines multi-timeframe candles, market-structure signals, liquidity-sweep heuristics, and risk calculations. It is an analysis aid, not an automated trading system or financial advice.

## Current features
- Responsive gold-only dashboard and candlestick chart.
- Multi-timeframe views: 1h, 30m, 15m and 5m.
- Twelve Data market feed adapter (API key required on backend).
- EMA trend, RSI, ATR, swing levels, BOS candidates and BSL/SSL sweep heuristics.
- BUY / SELL / WAIT bias with visible rule-based reasons.
- Entry/stop/target risk-reward calculator.
- Clear provider errors rather than fabricated candles.

## Cloud deployment (no local setup required)

### 1. Frontend — GitHub Pages
A GitHub Actions workflow is included at `.github/workflows/deploy-pages.yml`. In this repository open **Settings → Pages**, set **Build and deployment → Source** to **GitHub Actions**, then open **Actions → Deploy GoldMind AI to GitHub Pages → Run workflow** (or push a commit to `main`). The site URL will be:

`https://ansuman2105.github.io/GoldMind-AI/`

### 2. Backend — Render
GitHub Pages only serves static files; it cannot run the Python FastAPI backend. To enable live market data, create a Web Service in Render and connect this GitHub repository:
- Root Directory: `backend`
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Environment variables: `TWELVEDATA_API_KEY` (your Twelve Data key), `TWELVEDATA_SYMBOL=XAU/USD`, `ALLOWED_ORIGINS=https://ansuman2105.github.io`

After Render gives you the service URL, open the deployed Pages site, click the gear icon and enter that backend URL. The backend health endpoint should return `status: ok`; `/api/candles` should return real provider candles.

Alternatively, use the included `render.yaml` as a Blueprint, then set the secret API key and update the frontend origin as above. Do not commit API keys.

## Data and limitations
Twelve Data plan limits, symbol availability and market hours affect freshness. XAU/USD spot support may require a paid provider plan. `GC=F` is a futures contract and is not identical to spot gold. News integration is currently an explicit unconfigured placeholder; no headlines are fabricated. BSL/SSL and BOS are heuristic candidates, not verified institutional order-flow data. The current engine is rule-based, not an LLM-powered analyst.

## API
- `GET /health`
- `GET /api/candles?interval=1h&outputsize=200`
- `GET /api/analysis`
- `GET /api/news`

## Disclaimer
For education and research only. Market data may be delayed or unavailable. Signals are heuristic, can be wrong, and do not account for your full financial situation. Always independently verify levels and manage risk.
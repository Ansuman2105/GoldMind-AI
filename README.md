# GoldMind AI — XAUUSD Market Analyst

A gold-only market analysis workspace for XAU/USD. It combines multi-timeframe candles, market-structure signals, liquidity-sweep heuristics, news-calendar context, and risk calculations. It is an analysis aid, not an automated trading system or financial advice.

## What is included
- Live/historical XAU/USD candles through Twelve Data (API key required); data status is shown in the UI.
- Multi-timeframe views: 1h, 30m, 15m and 5m.
- EMA trend, RSI, ATR, swing structure, BOS/CHoCH heuristics, and BSL/SSL sweep candidates.
- BUY / SELL / WAIT bias with transparent rule-based reasons (not a guaranteed prediction).
- Entry/stop/target risk calculator and economic-news panel hook.
- TradingView chart link/embed as a visual fallback.

## Architecture
- `backend/`: FastAPI service; Twelve Data REST adapter, indicators and analysis.
- `frontend/`: responsive browser UI using Lightweight Charts.

## Run locally
1. Python 3.11+
2. `cd backend && python -m venv .venv`
3. Activate the environment, then `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set `TWELVEDATA_API_KEY`.
5. `uvicorn app.main:app --reload --port 8000`
6. Serve `frontend/` with any static server (for example `python -m http.server 5173` from that folder).
7. Open `http://localhost:5173`; set API base to `http://localhost:8000` in Settings if needed.

## Data and limitations
Twelve Data plan limits, symbol availability and market-hours affect freshness. The app never fabricates live prices: missing keys, provider errors and stale responses are surfaced as status. XAU/USD is the spot pair; provider support may require a paid plan. For comparison, `GC=F` is a futures contract and is not identical to spot gold. News integration is intentionally provider-neutral; add a licensed calendar provider before relying on event risk.

## API
- `GET /health`
- `GET /api/candles?interval=1h&outputsize=200`
- `GET /api/analysis`
- `GET /api/news` (returns clearly labelled unconfigured status)

## Deploy
Deploy the backend as a Python web service and the `frontend/` directory as a static site. Set `TWELVEDATA_API_KEY` as a secret environment variable on the backend. Set `ALLOWED_ORIGINS` to your deployed frontend origin(s). Set the frontend `API_BASE` in `frontend/app.js` to the backend URL. Never commit API keys.

## Disclaimer
For education and research only. Market data may be delayed or unavailable. Signals are heuristic, can be wrong, and do not account for your full financial situation. Always independently verify levels and manage risk.
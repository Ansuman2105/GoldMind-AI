from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any
import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic_settings import BaseSettings, SettingsConfigDict
from .strategies import build_strategy_assessment

class Settings(BaseSettings):
    twelvedata_api_key: str = ""
    twelvedata_symbol: str = "XAU/USD"
    allowed_origins: str = "http://localhost:5173"
    cache_seconds: int = 25
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
app = FastAPI(title="GoldMind AI API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.allowed_origins.split(",")], allow_credentials=False, allow_methods=["GET"], allow_headers=["*"])
_cache: dict[str, tuple[float, Any]] = {}
INTERVALS = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1day": "1day"}

async def provider(interval: str, outputsize: int = 200) -> dict:
    """Fetch and normalise XAU/USD OHLC candles from Twelve Data.

    Only successful, validated responses are cached. Provider errors are translated
    into actionable API errors without exposing the API key.
    """
    if not settings.twelvedata_api_key:
        raise HTTPException(
            status_code=503,
            detail="Market data API key is not configured. Add TWELVEDATA_API_KEY to the backend environment.",
        )

    key = f"{interval}:{outputsize}"
    now = time.time()
    cached = _cache.get(key)
    if cached and now - cached[0] < max(5, settings.cache_seconds):
        return cached[1]

    params = {
        "symbol": settings.twelvedata_symbol,
        "interval": INTERVALS[interval],
        "outputsize": outputsize,
        "apikey": settings.twelvedata_api_key,
        "timezone": "UTC",
        "format": "JSON",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
            response = await client.get("https://api.twelvedata.com/time_series", params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Twelve Data timed out. Retry shortly; no fallback or synthetic prices are displayed.")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Twelve Data returned HTTP {exc.response.status_code}. Check provider availability and API plan.")
    except (httpx.RequestError, ValueError):
        raise HTTPException(status_code=502, detail="Could not retrieve valid JSON from Twelve Data. Check provider availability.")

    if not isinstance(data, dict) or "values" not in data:
        code = data.get("code") if isinstance(data, dict) else None
        message = data.get("message", "No candle data returned") if isinstance(data, dict) else "Unexpected provider response"
        code_text = f" ({code})" if code else ""
        raise HTTPException(status_code=502, detail=f"Twelve Data error{code_text}: {message}")

    candles_by_time: dict[int, dict] = {}
    for row in data.get("values", []):
        try:
            raw_stamp = str(row["datetime"]).replace("Z", "+00:00")
            stamp = datetime.fromisoformat(raw_stamp)
            stamp = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)
            candle = {
                "time": int(stamp.timestamp()),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row.get("volume") or 0),
            }
            prices = (candle["open"], candle["high"], candle["low"], candle["close"])
            if not all(__import__("math").isfinite(value) and value > 0 for value in prices):
                continue
            if candle["high"] < max(prices) or candle["low"] > min(prices):
                continue
            if candle["volume"] < 0:
                candle["volume"] = 0
            candles_by_time[candle["time"]] = candle
        except (ValueError, KeyError, TypeError, OverflowError):
            continue

    candles = [candles_by_time[t] for t in sorted(candles_by_time)]
    if len(candles) < 2:
        raise HTTPException(
            status_code=502,
            detail=f"Twelve Data returned fewer than two valid XAU/USD candles for {interval}. Verify symbol access, API credits and historical-data entitlement.",
        )

    result = {
        "symbol": settings.twelvedata_symbol,
        "interval": interval,
        "candles": candles,
        "source": "Twelve Data",
        "retrieved_at": int(now),
        "count": len(candles),
        "last_candle_time": candles[-1]["time"],
        "last_price": candles[-1]["close"],
        "price_type": "last_completed_or_current_provider_candle_close",
        "timezone": "UTC",
    }
    _cache[key] = (now, result)
    return result

def ema(values: list[float], period: int) -> float | None:
    if len(values) < period: return None
    alpha = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]: result = alpha * value + (1-alpha) * result
    return result

def rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) <= period: return None
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = sum(max(x, 0) for x in changes[:period]) / period
    losses = sum(max(-x, 0) for x in changes[:period]) / period
    for change in changes[period:]:
        gains = (gains*(period-1)+max(change,0))/period
        losses = (losses*(period-1)+max(-change,0))/period
    return 100.0 if losses == 0 else 100 - 100/(1+gains/losses)

def analyze(candles: list[dict]) -> dict:
    if len(candles) < 30: return {"bias":"WAIT", "confidence":0, "reasons":["Not enough candles for a stable analysis."], "indicators":{}, "levels":{}}
    closes=[x["close"] for x in candles]; highs=[x["high"] for x in candles]; lows=[x["low"] for x in candles]
    e20, e50, rv = ema(closes,20), ema(closes,50), rsi(closes)
    last=candles[-1]; recent_high=max(highs[-21:-1]); recent_low=min(lows[-21:-1])
    prev_high=max(highs[-11:-1]); prev_low=min(lows[-11:-1])
    # Sweep candidate: wick trades beyond prior range, then candle closes back inside.
    bsl=last["high"] > recent_high and last["close"] < recent_high
    ssl=last["low"] < recent_low and last["close"] > recent_low
    bull=e20 is not None and e50 is not None and e20>e50 and last["close"]>e20
    bear=e20 is not None and e50 is not None and e20<e50 and last["close"]<e20
    bos_up=last["close"] > prev_high; bos_down=last["close"] < prev_low
    score=(2 if bull else -2 if bear else 0)+(1 if ssl else -1 if bsl else 0)+(1 if bos_up else -1 if bos_down else 0)+(1 if rv and rv>52 else -1 if rv and rv<48 else 0)
    bias="BUY" if score>=2 else "SELL" if score<=-2 else "WAIT"
    reasons=[f"EMA20 {e20:.2f} vs EMA50 {e50:.2f}: {'bullish' if bull else 'bearish' if bear else 'mixed'} trend.",f"RSI(14): {rv:.1f}." ]
    if ssl: reasons.append("Potential sell-side liquidity sweep: low pierced the recent range and close reclaimed it.")
    if bsl: reasons.append("Potential buy-side liquidity sweep: high pierced the recent range and close returned below it.")
    if bos_up: reasons.append("Bullish short-term structure break candidate (close above recent swing highs).")
    if bos_down: reasons.append("Bearish short-term structure break candidate (close below recent swing lows).")
    if not (ssl or bsl or bos_up or bos_down): reasons.append("No clear sweep or short-term structure break on the latest candle.")
    tr=[max(c["high"]-c["low"],abs(c["high"]-candles[i-1]["close"]),abs(c["low"]-candles[i-1]["close"])) for i,c in enumerate(candles[1:],1)]
    atr=sum(tr[-14:])/min(14,len(tr)) if tr else None
    return {"bias":bias,"confidence":min(85,35+abs(score)*12),"reasons":reasons,"indicators":{"ema20":round(e20,2),"ema50":round(e50,2),"rsi14":round(rv,1) if rv is not None else None,"atr14":round(atr,2) if atr is not None else None},"levels":{"recent_high":round(recent_high,2),"recent_low":round(recent_low,2),"previous_swing_high":round(prev_high,2),"previous_swing_low":round(prev_low,2)},"signals":{"bsl_sweep_candidate":bsl,"ssl_sweep_candidate":ssl,"bos_up_candidate":bos_up,"bos_down_candidate":bos_down},"note":"Rule-based educational heuristic; not an AI prediction or trade instruction."}

@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "GoldMind AI API",
        "data_provider": "Twelve Data",
        "configured": bool(settings.twelvedata_api_key),
        "symbol": settings.twelvedata_symbol,
        "supported_intervals": list(INTERVALS.keys()),
        "market_data_connected": False,
        "market_data_note": "Use /api/candles to verify the upstream provider connection. Health checks only the API process and configuration."
    }

@app.get("/api/candles")
async def candles(interval: str = Query("1h"), outputsize: int = Query(200, ge=50, le=500)):
    if interval not in INTERVALS: raise HTTPException(status_code=400, detail=f"Unsupported interval. Choose: {', '.join(INTERVALS)}")
    return await provider(interval, outputsize)

@app.get("/api/analysis")
async def analysis():
    frames={}
    for interval in ("1h","30m","15m","5m"):
        data=await provider(interval,150)
        frames[interval]=analyze(data["candles"])
    return {"symbol":settings.twelvedata_symbol,"timeframes":frames,"generated_at":int(time.time())}

@app.get("/api/news")
def news(): return {"status":"not_configured","items":[],"message":"Connect a licensed economic-calendar provider to enable event headlines. No news is being inferred or fabricated."}


@app.get("/api/strategy")
async def strategy():
    frames = {}
    for interval in ("1h", "30m", "15m", "5m"):
        data = await provider(interval, 150)
        frames[interval] = analyze(data["candles"])
    assessment = build_strategy_assessment(frames, (await provider("1h", 150))["candles"])
    return {"symbol": settings.twelvedata_symbol, "assessment": assessment, "generated_at": int(time.time())}


@app.get("/api/backtest")
async def backtest(interval: str = Query("1h"), outputsize: int = Query(500, ge=150, le=500)):
    """Walk-forward baseline test of the existing BUY/SELL heuristic; not an ML training result."""
    if interval not in INTERVALS:
        raise HTTPException(status_code=400, detail=f"Unsupported interval. Choose: {', '.join(INTERVALS)}")
    data = await provider(interval, outputsize)
    candles = data["candles"]
    trades = []
    warmup = 60
    horizon = 12
    for i in range(warmup, len(candles) - horizon - 1):
        setup = analyze(candles[:i])
        side = setup["bias"]
        if side not in ("BUY", "SELL"):
            continue
        atr = (setup.get("indicators") or {}).get("atr14")
        if not atr or atr <= 0:
            continue
        entry_bar = candles[i]
        entry = entry_bar["open"]
        risk = max(atr * 1.2, entry * 0.0005)
        stop = entry - risk if side == "BUY" else entry + risk
        target = entry + 2 * risk if side == "BUY" else entry - 2 * risk
        exit_price, outcome, mae = candles[min(i + horizon, len(candles)-1)]["close"], "TIME_EXIT", 0.0
        for bar in candles[i:min(i + horizon, len(candles))]:
            adverse = max(0.0, entry - bar["low"]) if side == "BUY" else max(0.0, bar["high"] - entry)
            mae = max(mae, adverse)
            stop_hit = bar["low"] <= stop if side == "BUY" else bar["high"] >= stop
            target_hit = bar["high"] >= target if side == "BUY" else bar["low"] <= target
            # Conservative same-bar assumption: if both levels touched, count the stop first.
            if stop_hit:
                exit_price, outcome = stop, "LOSS"
                break
            if target_hit:
                exit_price, outcome = target, "WIN"
                break
        pnl = (exit_price - entry) if side == "BUY" else (entry - exit_price)
        session_hour = __import__("datetime").datetime.fromtimestamp(entry_bar["time"], __import__("datetime").timezone.utc).hour
        session = "ASIA" if session_hour < 7 else "LONDON" if session_hour < 13 else "NEW_YORK" if session_hour < 21 else "OTHER"
        trades.append({"side": side, "entry_time": entry_bar["time"], "session": session, "outcome": outcome, "r_multiple": round(pnl / risk, 3), "mae_r": round(mae / risk, 3)})
    if not trades:
        return {"symbol": settings.twelvedata_symbol, "interval": interval, "sample_size": 0, "message": "No qualifying signals in this sample.", "limitations": ["Historical data availability depends on provider plan."]}
    wins = [t for t in trades if t["r_multiple"] > 0]
    avg_r = sum(t["r_multiple"] for t in trades) / len(trades)
    equity, peak, max_dd = 0.0, 0.0, 0.0
    for trade in trades:
        equity += trade["r_multiple"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    by_session = {}
    for session in ("ASIA", "LONDON", "NEW_YORK", "OTHER"):
        group = [t for t in trades if t["session"] == session]
        if group:
            by_session[session] = {"trades": len(group), "win_rate_pct": round(100 * sum(t["r_multiple"] > 0 for t in group) / len(group), 1), "average_r": round(sum(t["r_multiple"] for t in group) / len(group), 3)}
    return {
        "symbol": settings.twelvedata_symbol, "interval": interval, "sample_size": len(trades),
        "win_rate_pct": round(100 * len(wins) / len(trades), 1), "average_r": round(avg_r, 3),
        "max_drawdown_r": round(max_dd, 3), "average_mae_r": round(sum(t["mae_r"] for t in trades) / len(trades), 3),
        "sessions": by_session, "trades": trades,
        "methodology": {"entry": "Next candle open after a BUY/SELL bias", "stop": "1.2 x ATR(14)", "target": "2R", "max_holding_bars": horizon, "same_bar_stop_target": "Stop counted first", "signal": "Existing rule-based analyze() output"},
        "limitations": ["Research baseline only; not an ML model or a profitability claim.", "Spread, slippage, commission, swaps and execution latency are excluded.", "Signals are evaluated walk-forward, but parameters are not optimized.", "OHLC cannot reveal the exact intrabar path; conservative stop-first handling is used when both levels are touched.", "A provider's available history limits the sample size."]
    }

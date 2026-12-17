from __future__ import annotations

import time
from typing import Any
import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    if not settings.twelvedata_api_key:
        raise HTTPException(status_code=503, detail="Market data API key is not configured. Add TWELVEDATA_API_KEY to backend environment.")
    key = f"{interval}:{outputsize}"
    now = time.time()
    if key in _cache and now - _cache[key][0] < settings.cache_seconds:
        return _cache[key][1]
    params = {"symbol": settings.twelvedata_symbol, "interval": INTERVALS[interval], "outputsize": outputsize, "apikey": settings.twelvedata_api_key, "timezone": "UTC", "format": "JSON"}
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://api.twelvedata.com/time_series", params=params)
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Market data provider HTTP {response.status_code}")
    data = response.json()
    if "values" not in data:
        message = data.get("message", "No candle data returned")
        raise HTTPException(status_code=502, detail=f"Market data provider: {message}")
    candles = []
    for row in reversed(data["values"]):
        try:
            candles.append({"time": int(__import__("datetime").datetime.fromisoformat(row["datetime"].replace("Z", "+00:00")).replace(tzinfo=__import__("datetime").timezone.utc).timestamp()), "open": float(row["open"]), "high": float(row["high"]), "low": float(row["low"]), "close": float(row["close"]), "volume": float(row.get("volume") or 0)})
        except (ValueError, KeyError):
            continue
    result = {"symbol": settings.twelvedata_symbol, "interval": interval, "candles": candles, "source": "Twelve Data", "retrieved_at": int(now), "count": len(candles)}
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
def health(): return {"status":"ok","service":"GoldMind AI API","data_provider":"Twelve Data","configured":bool(settings.twelvedata_api_key)}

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

from __future__ import annotations

from typing import Any


def detect_price_action(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect transparent candle-pattern candidates; these are not order-flow facts."""
    if len(candles) < 5:
        return {"fvg": None, "order_block": None, "displacement": False}
    a, b, c = candles[-3], candles[-2], candles[-1]
    bullish_fvg = c["low"] > a["high"]
    bearish_fvg = c["high"] < a["low"]
    fvg = None
    if bullish_fvg:
        fvg = {"type": "bullish", "low": round(a["high"], 2), "high": round(c["low"], 2)}
    elif bearish_fvg:
        fvg = {"type": "bearish", "low": round(c["high"], 2), "high": round(a["low"], 2)}
    ranges = [x["high"] - x["low"] for x in candles[-21:-1]]
    avg_range = sum(ranges) / len(ranges) if ranges else 0
    displacement = (c["high"] - c["low"]) > avg_range * 1.5 if avg_range else False
    # Candidate last opposite candle before a large directional candle.
    order_block = None
    if displacement and c["close"] > c["open"] and b["close"] < b["open"]:
        order_block = {"type": "bullish_candidate", "low": round(b["low"], 2), "high": round(b["high"], 2)}
    elif displacement and c["close"] < c["open"] and b["close"] > b["open"]:
        order_block = {"type": "bearish_candidate", "low": round(b["low"], 2), "high": round(b["high"], 2)}
    return {"fvg": fvg, "order_block": order_block, "displacement": displacement}


def build_strategy_assessment(frames: dict[str, dict], candles: list[dict]) -> dict[str, Any]:
    """Confluence score is a rule score, not a calibrated probability."""
    primary = frames.get("1h", {})
    signals = primary.get("signals", {})
    indicators = primary.get("indicators", {})
    directions = [frames.get(tf, {}).get("bias", "WAIT") for tf in ("1h", "30m", "15m", "5m")]
    bull = sum(x == "BUY" for x in directions)
    bear = sum(x == "SELL" for x in directions)
    pa = detect_price_action(candles)
    score = (bull - bear) * 2
    score += 2 if signals.get("ssl_sweep_candidate") else 0
    score -= 2 if signals.get("bsl_sweep_candidate") else 0
    score += 1 if signals.get("bos_up_candidate") else 0
    score -= 1 if signals.get("bos_down_candidate") else 0
    fvg = pa.get("fvg")
    if fvg and fvg["type"] == "bullish":
        score += 1
    elif fvg and fvg["type"] == "bearish":
        score -= 1
    decision = "BUY" if score >= 5 and bull >= 2 else "SELL" if score <= -5 and bear >= 2 else "WAIT"
    return {
        "decision": decision,
        "confluence_score": score,
        "score_is_probability": False,
        "timeframe_alignment": {"1h": directions[0], "30m": directions[1], "15m": directions[2], "5m": directions[3]},
        "strategy_candidates": {
            "liquidity_reversal": bool(signals.get("ssl_sweep_candidate") or signals.get("bsl_sweep_candidate")),
            "market_structure_break": bool(signals.get("bos_up_candidate") or signals.get("bos_down_candidate")),
            "fair_value_gap": fvg,
            "order_block": pa.get("order_block"),
            "displacement": pa.get("displacement", False),
        },
        "indicators": indicators,
        "explanation": [
            f"Timeframe alignment: {bull}/4 bullish and {bear}/4 bearish.",
            "A sweep candidate is a candle-wick heuristic, not proof of institutional orders.",
            "Confluence score combines rules and must be validated by out-of-sample backtesting.",
        ],
        "risk_note": "No trade should be taken from this score alone. Wait for a defined entry, invalidation and acceptable spread."
    }

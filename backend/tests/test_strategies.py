from app.strategies import build_strategy_assessment, detect_price_action


def test_price_action_returns_empty_candidates_with_short_history():
    assert detect_price_action([]) == {"fvg": None, "order_block": None, "displacement": False}


def test_assessment_requires_multi_timeframe_confluence():
    frames = {tf: {"bias": "BUY", "signals": {"ssl_sweep_candidate": True, "bos_up_candidate": True}, "indicators": {}} for tf in ("1h", "30m", "15m", "5m")}
    result = build_strategy_assessment(frames, [])
    assert result["decision"] == "BUY"
    assert result["score_is_probability"] is False
    assert result["timeframe_alignment"]["1h"] == "BUY"


def test_mixed_timeframes_do_not_force_signal():
    frames = {tf: {"bias": bias, "signals": {}, "indicators": {}} for tf, bias in {"1h": "BUY", "30m": "SELL", "15m": "WAIT", "5m": "WAIT"}.items()}
    result = build_strategy_assessment(frames, [])
    assert result["decision"] == "WAIT"

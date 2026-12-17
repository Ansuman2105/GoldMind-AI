from app.main import analyze


def test_analyze_returns_wait_when_insufficient_data():
    result = analyze([])
    assert result["bias"] == "WAIT"
    assert result["confidence"] == 0


def test_analyze_returns_expected_structure_for_candles():
    candles = []
    price = 2000.0
    for i in range(80):
        price += 0.4
        candles.append({"time": 1700000000 + i * 3600, "open": price - 0.2, "high": price + 0.5, "low": price - 0.5, "close": price, "volume": 1})
    result = analyze(candles)
    assert result["bias"] in {"BUY", "SELL", "WAIT"}
    assert "indicators" in result
    assert "signals" in result

import pytest

from data_engine.decision_analysis import analyze_trade_decision


def candles(count=220):
    rows = []
    for i in range(count):
        close = 100.0 + (i % 10) * 0.1 + (i // 10) * 0.02
        rows.append({
            "open_time": i * 3_600_000, "open": close - 0.05,
            "high": close + 0.3, "low": close - 0.3,
            "close": close, "volume": 100 + i % 4,
        })
    return rows


def test_decision_gate_reports_no_order_and_reasons():
    result = analyze_trade_decision(candles(), 210, "LONG", horizon=5, min_samples=1000)
    assert result["status"] == "REJECT_OR_INSUFFICIENT_EVIDENCE"
    assert result["order_placed"] is False
    assert "INSUFFICIENT_HISTORICAL_SAMPLES" in result["reasons"]


def test_decision_gate_accepts_only_valid_side():
    with pytest.raises(ValueError, match="LONG or SHORT"):
        analyze_trade_decision(candles(), 210, "CALL")


def test_index_validation():
    with pytest.raises(ValueError, match="signal_index"):
        analyze_trade_decision(candles(), 999, "SHORT")

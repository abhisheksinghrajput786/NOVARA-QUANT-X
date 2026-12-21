import pytest

from data_engine.decision_analysis import analyze_both_sides, analyze_trade_decision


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
    assert result["cost_and_expectancy"]["estimated_round_trip_cost_pct"] == pytest.approx(0.14)


def test_decision_gate_accepts_only_valid_side():
    with pytest.raises(ValueError, match="LONG or SHORT"):
        analyze_trade_decision(candles(), 210, "CALL")


def test_index_validation():
    with pytest.raises(ValueError, match="signal_index"):
        analyze_trade_decision(candles(), 999, "SHORT")


def test_both_sides_use_same_assumptions_and_never_place_orders():
    result = analyze_both_sides(candles(), 210, horizon=5, min_samples=1)
    assert set(("LONG", "SHORT")).issubset(result)
    assert result["LONG"]["probability"]["sample_stride_candles"] == 5
    assert result["SHORT"]["cost_and_expectancy"]["fee_bps_per_side"] == 5.0
    assert result["comparison_is_order"] is False
    assert result["LONG"]["order_placed"] is False

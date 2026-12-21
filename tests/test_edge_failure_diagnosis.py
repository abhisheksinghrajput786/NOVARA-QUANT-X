import pytest

from data_engine.edge_failure_diagnosis import run_edge_failure_diagnosis


def make_candles(count=1200):
    rows = []
    price = 100.0
    for i in range(count):
        previous = price
        price *= 1.001 if (i // 15) % 2 == 0 else 0.999
        rows.append({
            "open_time": i * 3_600_000, "open": previous,
            "high": max(previous, price) * 1.003,
            "low": min(previous, price) * 0.997,
            "close": price, "volume": 100 + (i % 9) * 12,
        })
    return rows


def test_diagnosis_reports_both_sides_and_cost_sensitivity():
    report = run_edge_failure_diagnosis(
        make_candles(), horizon=6, start_index=120,
        fee_bps=1, slippage_bps=0.5,
    )
    assert report["evaluation"] == "edge_failure_diagnosis"
    assert report["forecast"] is False
    assert report["order_placed"] is False
    assert report["signals_tested_per_side"] > 0
    for side in ("LONG", "SHORT"):
        result = report[side]
        assert result["signals_tested"] == report["signals_tested_per_side"]
        assert len(result["cost_sensitivity"]) == 5
        assert len(result["feature_bucket_breakdown"]) == 4
        assert "regime_breakdown" in result
        assert result["resolved_outcomes"] + result["unresolved_timeouts"] == result["signals_tested"]


def test_diagnosis_rejects_invalid_parameters():
    with pytest.raises(ValueError, match="target_pct and stop_pct"):
        run_edge_failure_diagnosis(make_candles(), target_pct=0)
    with pytest.raises(ValueError, match="not enough candles"):
        run_edge_failure_diagnosis(make_candles(100), start_index=90, horizon=24)
    with pytest.raises(ValueError, match="non-negative"):
        run_edge_failure_diagnosis(make_candles(), fee_bps=-1)

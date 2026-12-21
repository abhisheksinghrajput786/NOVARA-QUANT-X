import pytest

from sma_long_only_break_even_costs import _bisect_zero, find_break_even_costs


def make_rising_candles(count=72):
    rows = []
    for i in range(count):
        price = 100.0 + i
        rows.append({
            "open_time": i * 3_600_000,
            "open": price,
            "high": price + 1,
            "low": price - 1,
            "close": price,
            "volume": 100.0,
        })
    return rows


def test_bisection_finds_zero_crossing():
    result = _bisect_zero(lambda x: 10.0 - x, low=0.0, high=20.0, iterations=40)
    assert result["status"] == "BREAK_EVEN_FOUND"
    assert result["cost_bps"] == pytest.approx(10.0, abs=1e-8)
    assert result["net_pnl"] == pytest.approx(0.0, abs=1e-8)


def test_bisection_reports_when_no_crossing_exists():
    result = _bisect_zero(lambda x: 5.0 + x, low=0.0, high=20.0)
    assert result["status"] == "NO_CROSSING_IN_SEARCH_RANGE"
    assert result["cost_bps"] is None


def test_break_even_analysis_returns_three_fixed_cost_definitions():
    rows = find_break_even_costs(
        make_rising_candles(), warmup_candles=52, test_candles=10,
        max_cost_bps=20.0, iterations=8,
    )
    assert [row["scenario"] for row in rows] == [
        "combined_5_to_2_fee_slippage_scale",
        "fee_only_at_2bps_slippage",
        "slippage_only_at_5bps_fee",
    ]
    for row in rows:
        assert row["status"] in {"BREAK_EVEN_FOUND", "NO_CROSSING_IN_SEARCH_RANGE"}
        assert row["net_pnl_at_zero_axis"] > 0
        assert row["net_pnl_at_max_search_axis"] < row["net_pnl_at_zero_axis"]


def test_break_even_analysis_rejects_invalid_search_settings():
    with pytest.raises(ValueError, match="max_cost_bps must be positive"):
        find_break_even_costs(
            make_rising_candles(), warmup_candles=52, test_candles=10,
            max_cost_bps=0,
        )

import pytest

from sma_long_only_cost_sensitivity import run_cost_sensitivity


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


def test_cost_sensitivity_keeps_rules_fixed_and_reconciles_accounting():
    rows = run_cost_sensitivity(
        make_rising_candles(),
        warmup_candles=52,
        test_candles=10,
        scenarios=((0.0, 0.0), (5.0, 2.0)),
    )
    assert len(rows) == 2
    assert rows[0]["folds"] == rows[1]["folds"] == 2
    for row in rows:
        assert row["total_net_pnl"] == pytest.approx(
            row["total_gross_pnl_after_slippage"] - row["total_fees"]
        )
        assert row["reconciliation_error"] == pytest.approx(0.0, abs=1e-8)
        assert row["total_initial_equity"] == 2000.0
        assert row["aggregate_return_pct_on_sum_initial_equity"] == pytest.approx(
            row["total_net_pnl"] / 2000.0 * 100
        )
    assert rows[1]["total_fees"] > rows[0]["total_fees"]
    assert rows[1]["total_net_pnl"] < rows[0]["total_net_pnl"]


def test_cost_sensitivity_rejects_empty_scenarios():
    with pytest.raises(ValueError, match="at least one cost scenario"):
        run_cost_sensitivity(
            make_rising_candles(), warmup_candles=52, test_candles=10,
            scenarios=(),
        )

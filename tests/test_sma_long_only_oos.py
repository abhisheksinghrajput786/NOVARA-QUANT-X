import pytest

from sma_long_only_oos import run_fixed_sma_long_only_oos
from data_engine.strategy_research import evaluate_targets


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


def test_evaluator_reconciles_gross_pnl_fees_and_net_pnl():
    candles = make_rising_candles(60)
    targets = [None] * 49 + [1] * 11
    result = evaluate_targets(
        candles, targets, start_index=49, end_index=60,
        initial_equity=1000.0, fee_bps=5.0, slippage_bps=2.0,
    )
    assert result["trades"] == 1
    assert result["total_fees"] == pytest.approx(
        result["trade_details"][0]["entry_fee"] + result["trade_details"][0]["exit_fee"]
    )
    assert result["net_pnl"] == pytest.approx(
        result["total_gross_pnl"] - result["total_fees"]
    )
    assert result["final_equity"] - result["initial_equity"] == pytest.approx(result["net_pnl"])
    assert result["gross_profit"] >= 0
    assert result["gross_loss"] == 0


def test_oos_fold_exports_detailed_accounting_fields():
    rows = run_fixed_sma_long_only_oos(
        make_rising_candles(), warmup_candles=52, test_candles=10,
    )
    assert len(rows) == 2
    required = {
        "test_net_pnl", "test_gross_pnl", "test_gross_profit",
        "test_gross_loss", "test_total_fees",
    }
    assert required.issubset(rows[0])
    for row in rows:
        assert row["test_net_pnl"] == pytest.approx(
            row["test_gross_pnl"] - row["test_total_fees"]
        )

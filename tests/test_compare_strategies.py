import csv
import pytest
from compare_strategies import FIELDS, build_comparison, write_comparison

def make_candles(count=140):
    rows = []
    for i in range(count):
        close = 100 + i * 0.15 + (5 if (i // 12) % 2 else -5)
        rows.append({"open_time": i * 3600000, "open": close, "high": close + 1,
                     "low": close - 1, "close": close, "volume": 100})
    return rows

def test_comparison_has_one_row_per_strategy_and_common_assumptions():
    rows = build_comparison(make_candles(), symbol="btcusdt", fee_bps=5, slippage_bps=2)
    assert len(rows) == 3
    assert {row["strategy"] for row in rows} == {"sma", "ema", "rsi"}
    assert all(row["symbol"] == "BTCUSDT" for row in rows)
    assert all(row["fee_bps"] == 5 and row["slippage_bps"] == 2 for row in rows)
    assert all(row["candles_out_of_sample"] == 42 for row in rows)
    values = [row["out_of_sample_return_pct"] for row in rows]
    assert values == sorted(values, reverse=True)

def test_comparison_csv_contains_three_strategy_rows(tmp_path):
    rows = build_comparison(make_candles())
    path = write_comparison(rows, tmp_path / "comparison.csv")
    with path.open(newline="", encoding="utf-8") as handle:
        saved = list(csv.DictReader(handle))
    assert len(saved) == 3
    assert set(saved[0]) == set(FIELDS)

def test_comparison_rejects_short_history():
    with pytest.raises(ValueError, match="at least"):
        build_comparison(make_candles(60))

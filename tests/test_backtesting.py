import csv

import pytest

from data_engine.backtesting import load_candles_csv, run_sma_backtest, write_backtest_outputs


def candles_from_closes(closes, opens=None):
    opens = opens or closes
    rows = []
    for index, (open_price, close_price) in enumerate(zip(opens, closes)):
        rows.append({
            "open_time": index * 3_600_000,
            "open": float(open_price),
            "high": float(max(open_price, close_price)) + 0.1,
            "low": float(min(open_price, close_price)) - 0.1,
            "close": float(close_price),
            "volume": 10.0,
        })
    return rows


def test_sma_backtest_enters_on_next_candle_open_not_signal_close():
    rows = candles_from_closes([1, 1, 2, 10, 11], [1, 1, 2, 10, 11])
    result = run_sma_backtest(
        rows, fast_period=1, slow_period=2, initial_equity=1000,
        fee_bps=0, slippage_bps=0,
    )
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["entry_open_time"] == rows[3]["open_time"]
    assert trade["entry_price"] == 10
    assert trade["exit_price"] == 11
    assert result["final_equity"] == pytest.approx(1100)


def test_fees_and_slippage_reduce_final_equity():
    rows = candles_from_closes([1, 1, 2, 10, 11])
    free = run_sma_backtest(rows, fast_period=1, slow_period=2, fee_bps=0, slippage_bps=0)
    friction = run_sma_backtest(rows, fast_period=1, slow_period=2, fee_bps=10, slippage_bps=10)
    assert friction["final_equity"] < free["final_equity"]


def test_long_only_does_not_open_short_positions():
    rows = candles_from_closes([5, 5, 4, 3, 2, 1])
    result = run_sma_backtest(
        rows, fast_period=1, slow_period=2, fee_bps=0, slippage_bps=0,
        allow_short=False,
    )
    assert all(trade["side"] == "LONG" for trade in result["trades"])


def test_backtest_rejects_insufficient_candles():
    with pytest.raises(ValueError, match="at least"):
        run_sma_backtest(candles_from_closes([1, 2, 3]), fast_period=1, slow_period=3)


def test_load_candles_rejects_duplicate_or_unsorted_timestamps(tmp_path):
    path = tmp_path / "bad.csv"
    fields = ["open_time", "open", "high", "low", "close", "volume"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(dict(open_time=1, open=1, high=2, low=0.5, close=1.5, volume=1))
        writer.writerow(dict(open_time=1, open=1, high=2, low=0.5, close=1.5, volume=1))
    with pytest.raises(ValueError, match="strictly increasing"):
        load_candles_csv(path)


def test_backtest_outputs_write_summary_and_trades(tmp_path):
    result = run_sma_backtest(
        candles_from_closes([1, 1, 2, 10, 11]), fast_period=1, slow_period=2,
        fee_bps=0, slippage_bps=0,
    )
    summary, trades = write_backtest_outputs(result, tmp_path, "BTCUSDT")
    assert summary.exists() and trades.exists()
    with summary.open(encoding="utf-8") as handle:
        assert next(csv.DictReader(handle))["trade_count"] == "1"
    with trades.open(encoding="utf-8") as handle:
        assert next(csv.DictReader(handle))["side"] == "LONG"



def test_load_candles_rejects_hourly_gaps_by_default(tmp_path):
    path = tmp_path / "gap.csv"
    fields = ["open_time", "open", "high", "low", "close", "volume"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(dict(open_time=0, open=1, high=2, low=0.5, close=1.5, volume=1))
        writer.writerow(dict(open_time=7_200_000, open=1.5, high=2, low=1, close=1.7, volume=1))
    with pytest.raises(ValueError, match="1 missing hourly candles"):
        load_candles_csv(path)


def test_load_candles_allows_gaps_only_when_explicitly_requested(tmp_path):
    path = tmp_path / "gap_allowed.csv"
    fields = ["open_time", "open", "high", "low", "close", "volume"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(dict(open_time=0, open=1, high=2, low=0.5, close=1.5, volume=1))
        writer.writerow(dict(open_time=7_200_000, open=1.5, high=2, low=1, close=1.7, volume=1))
    rows = load_candles_csv(path, allow_gaps=True)
    from data_engine.backtesting import find_candle_gaps
    assert len(rows) == 2
    assert find_candle_gaps(rows)[0]["missing_candles"] == 1


def test_load_candles_rejects_non_hour_aligned_timestamp_delta(tmp_path):
    path = tmp_path / "misaligned.csv"
    fields = ["open_time", "open", "high", "low", "close", "volume"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(dict(open_time=0, open=1, high=2, low=0.5, close=1.5, volume=1))
        writer.writerow(dict(open_time=5_400_000, open=1.5, high=2, low=1, close=1.7, volume=1))
    with pytest.raises(ValueError, match="not on a continuous"):
        load_candles_csv(path)

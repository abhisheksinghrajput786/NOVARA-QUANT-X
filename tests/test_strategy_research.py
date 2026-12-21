import pytest

from data_engine.strategy_research import build_targets, ema, rsi, run_research, sma


def make_candles(count=140):
    rows = []
    for i in range(count):
        close = 100 + i * 0.15 + (5 if (i // 12) % 2 else -5)
        rows.append({"open_time": i * 3600000, "open": close, "high": close + 1,
                     "low": close - 1, "close": close, "volume": 100})
    return rows


def test_sma_and_ema_have_expected_warmup_and_values():
    assert sma([1, 2, 3], 2) == [None, 1.5, 2.5]
    values = ema([1, 2, 3, 4], 2)
    assert values[:1] == [None]
    assert values[1] == pytest.approx(1.5)
    assert values[2] == pytest.approx(2.5)


def test_rsi_is_bounded_and_handles_monotonic_gain():
    values = rsi(list(range(20)), 14)
    assert values[13] is None
    assert values[14] == 100
    assert all(value is None or 0 <= value <= 100 for value in values)


def test_fixed_strategies_produce_targets():
    closes = [100 + i for i in range(80)]
    assert build_targets(closes, "sma")[-1] == 1
    assert build_targets(closes, "ema")[-1] == 1
    assert build_targets(closes, "rsi")[-1] == -1 or build_targets(closes, "rsi")[-1] == 0


def test_research_reports_all_strategies_and_both_segments():
    rows = run_research(make_candles(), fee_bps=5, slippage_bps=2)
    assert len(rows) == 6
    assert {row["strategy"] for row in rows} == {"sma", "ema", "rsi"}
    assert {row["segment"] for row in rows} == {"in_sample", "out_of_sample"}
    assert all("return_pct" in row and "max_drawdown_pct" in row for row in rows)


def test_research_rejects_short_dataset():
    with pytest.raises(ValueError, match="at least"):
        run_research(make_candles(60))

def test_in_sample_and_out_of_sample_use_disjoint_candle_windows():
    candles = make_candles(140)
    rows = run_research(candles, split_ratio=0.7)
    in_sample = next(row for row in rows if row["strategy"] == "ema" and row["segment"] == "in_sample")
    out_sample = next(row for row in rows if row["strategy"] == "ema" and row["segment"] == "out_of_sample")
    split = int(len(candles) * 0.7)
    assert in_sample["candles"] == split - 1
    assert out_sample["candles"] == len(candles) - split

def test_research_segments_have_expected_candle_counts():
    rows = run_research(make_candles(140), split_ratio=0.7)
    in_sample = next(row for row in rows if row["strategy"] == "ema" and row["segment"] == "in_sample")
    out_sample = next(row for row in rows if row["strategy"] == "ema" and row["segment"] == "out_of_sample")
    assert in_sample["candles"] == 97
    assert out_sample["candles"] == 42

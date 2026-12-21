import pytest

from data_engine.strategy_adapters import evaluate_strategy_candidate


def candles(closes, step=60_000, spread=0.1):
    return [{
        "open_time": i * step, "open": value, "high": value + spread,
        "low": value - spread, "close": value, "volume": 100.0,
    } for i, value in enumerate(closes)]


@pytest.mark.parametrize("strategy", [
    "trend", "momentum", "mean_reversion", "grid_range", "scalping",
])
def test_each_adapter_returns_research_only_candidate(strategy):
    data = candles([100 + i * 0.1 for i in range(30)])
    result = evaluate_strategy_candidate(
        data, strategy, timeframe="1m", lookback=20
    )
    assert result["strategy"] == strategy
    assert result["side"] in {"LONG", "SHORT", "NO_TRADE"}
    assert result["live_execution"] is False
    assert result["status"] == "research_candidate_only"


def test_scalping_rejects_slow_timeframe():
    with pytest.raises(ValueError, match="scalping adapter supports"):
        evaluate_strategy_candidate(
            candles([100 + i for i in range(30)], step=3_600_000),
            "scalping", timeframe="1h",
        )


def test_rejects_gap_in_strategy_window():
    data = candles([100 + i for i in range(25)])
    data[-1]["open_time"] += 60_000
    with pytest.raises(ValueError, match="missing or misaligned"):
        evaluate_strategy_candidate(data, "trend", timeframe="1m")


def test_rejects_unknown_strategy_and_short_history():
    with pytest.raises(ValueError, match="unknown strategy"):
        evaluate_strategy_candidate(candles([100] * 30), "martingale")
    with pytest.raises(ValueError, match="at least"):
        evaluate_strategy_candidate(candles([100] * 10), "trend")


def test_candidate_uses_last_completed_bar_timestamp():
    data = candles([100 + i for i in range(30)])
    result = evaluate_strategy_candidate(data, "trend", timeframe="1m")
    assert result["signal_open_time"] == data[-1]["open_time"]

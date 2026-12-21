import pytest

from data_engine.market_regime import (
    build_regime_series,
    classify_market_regime,
)


def rows(closes, spread=0.2):
    result = []
    for i, close in enumerate(closes):
        result.append({
            "open_time": i * 60_000,
            "open": close,
            "high": close + spread,
            "low": close - spread,
            "close": close,
        })
    return result


def test_classifies_directional_low_volatility_as_trend_up():
    data = rows([100 + i for i in range(21)], spread=0.1)
    result = classify_market_regime(data, lookback=20)
    assert result["regime"] == "trend_up"
    assert result["efficiency_ratio"] == pytest.approx(1.0)


def test_classifies_sideways_choppy_market_as_range():
    data = rows([100, 101, 99, 101, 99, 101, 99, 101, 99, 101,
                 99, 101, 99, 101, 99, 101, 99, 101, 99, 101, 100],
                spread=0.1)
    result = classify_market_regime(data, lookback=20)
    assert result["regime"] == "range"


def test_high_volatility_takes_priority_over_trend():
    data = rows([100 + i * 2 for i in range(21)], spread=3)
    result = classify_market_regime(
        data, lookback=20, high_volatility_atr_pct=0.01
    )
    assert result["regime"] == "high_volatility"


def test_series_has_one_observation_per_completed_window():
    result = build_regime_series(rows([100 + i for i in range(25)]), lookback=5)
    assert len(result) == 20
    assert result[0]["last_open_time"] == 5 * 60_000


def test_rejects_short_history_and_bad_parameters():
    with pytest.raises(ValueError, match="at least 6 candles"):
        classify_market_regime(rows([100] * 5), lookback=5)
    with pytest.raises(ValueError, match="between 0 and 1"):
        classify_market_regime(rows([100 + i for i in range(6)]),
                               lookback=5, trend_efficiency_threshold=1.2)


def test_rejects_duplicate_timestamp_and_invalid_ohlc():
    data = rows([100 + i for i in range(6)])
    data[1]["open_time"] = data[0]["open_time"]
    with pytest.raises(ValueError, match="strictly increasing"):
        classify_market_regime(data, lookback=5)
    data = rows([100 + i for i in range(6)])
    data[2]["high"] = 1
    with pytest.raises(ValueError, match="invalid OHLC range"):
        classify_market_regime(data, lookback=5)

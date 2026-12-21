import pytest

from data_engine.market_regimes import classify_market_regimes, regime_strategy_report


def make_candles(count=260, rising=True):
    rows = []
    price = 100.0
    for i in range(count):
        if rising:
            price *= 1.002
        else:
            price *= 0.998
        rows.append({
            "open_time": i * 3600000, "open": price * 0.999,
            "high": price * 1.003, "low": price * 0.997,
            "close": price, "volume": 100.0,
        })
    return rows


def test_regime_classifier_returns_one_label_per_candle():
    candles = make_candles()
    labels = classify_market_regimes(candles)
    assert len(labels) == len(candles)
    assert all("_" in label for label in labels)
    assert labels[0] == "UNKNOWN_UNKNOWN_VOL"


def test_strong_rising_market_is_classified_bullish_after_warmup():
    labels = classify_market_regimes(make_candles())
    assert any(label.startswith("BULL_") for label in labels[-30:])


def test_strong_falling_market_is_classified_bearish_after_warmup():
    labels = classify_market_regimes(make_candles(rising=False))
    assert any(label.startswith("BEAR_") for label in labels[-30:])


def test_regime_classifier_rejects_invalid_settings():
    with pytest.raises(ValueError):
        classify_market_regimes(make_candles(), volatility_history=5)


def test_regime_strategy_report_has_three_strategies_and_cost_fields():
    rows = regime_strategy_report(make_candles(), symbol="BTCUSDT")
    assert {row["strategy"] for row in rows} == {"sma", "ema", "rsi"}
    assert all(row["symbol"] == "BTCUSDT" for row in rows)
    assert all("compounded_return_pct" in row and "max_drawdown_pct" in row for row in rows)
    assert all(row["intervals"] > 0 for row in rows)


def test_regime_report_rejects_short_data():
    with pytest.raises(ValueError, match="not enough candles"):
        regime_strategy_report(make_candles(80))

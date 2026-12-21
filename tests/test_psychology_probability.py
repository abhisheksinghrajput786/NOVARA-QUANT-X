import pytest

from data_engine.market_psychology import build_psychology_features
from data_engine.probability_engine import estimate_tp_before_sl_probability, monte_carlo_trade_bootstrap


def sample_candles(count=160):
    rows = []
    for i in range(count):
        close = 100 + (i % 12) * 0.15 + (i // 12) * 0.03
        rows.append({
            "open_time": i * 3_600_000,
            "open": close - 0.1,
            "high": close + 0.35,
            "low": close - 0.35,
            "close": close,
            "volume": 100 + (i % 5) * 10,
        })
    return rows


def test_psychology_features_are_bounded_and_aligned():
    rows = sample_candles()
    features = build_psychology_features(rows)
    assert len(features) == len(rows)
    assert all(-1 <= x["psychology_score_proxy"] <= 1 for x in features)
    assert all(x["psychology_label_proxy"] in {"bullish_pressure", "bearish_pressure", "mixed"} for x in features)


def test_probability_uses_only_prior_completed_examples():
    rows = sample_candles(160)
    result = estimate_tp_before_sl_probability(rows, 150, "LONG", horizon=5, min_samples=1)
    assert result["strictly_prior_training_examples"] is True
    assert result["resolved_samples"] >= 0
    if result["probability_tp_before_sl"] is not None:
        assert 0 <= result["probability_tp_before_sl"] <= 1


def test_probability_rejects_invalid_side():
    with pytest.raises(ValueError, match="LONG or SHORT"):
        estimate_tp_before_sl_probability(sample_candles(), 100, "CALL")


def test_monte_carlo_is_reproducible_and_not_forecast():
    a = monte_carlo_trade_bootstrap([1.0, -0.5, 0.3], simulations=100, seed=4)
    b = monte_carlo_trade_bootstrap([1.0, -0.5, 0.3], simulations=100, seed=4)
    assert a == b
    assert a["forecast"] is False
    assert 0 <= a["probability_of_loss"] <= 1

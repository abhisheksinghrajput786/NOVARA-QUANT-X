import pytest

from data_engine.advanced_strategies import build_advanced_targets, build_all_targets


def candles(count=180):
    rows = []
    for i in range(count):
        close = 100 + i * 0.08 + (2 if (i // 8) % 2 else -2)
        rows.append({
            "open_time": i * 3_600_000, "open": close - 0.2,
            "high": close + 1, "low": close - 1, "close": close,
            "volume": 100 + (i % 7) * 15,
        })
    return rows


def test_advanced_candidates_return_aligned_targets():
    data = candles()
    result = build_advanced_targets(data)
    assert set(result) == {
        "vwap_ema_volume", "volume_breakout_20", "bollinger_rsi_reversion"
    }
    assert all(len(values) == len(data) for values in result.values())
    assert all(value in (None, -1, 0, 1) for values in result.values() for value in values)


def test_all_candidates_include_baselines():
    result = build_all_targets(candles())
    assert set(result) == {
        "sma", "ema", "rsi", "vwap_ema_volume",
        "volume_breakout_20", "bollinger_rsi_reversion"
    }


def test_empty_input_rejected():
    with pytest.raises(ValueError, match="empty"):
        build_advanced_targets([])

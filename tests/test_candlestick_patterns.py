import pytest

from data_engine.candlestick_patterns import detect_candlestick_patterns


def c(o, h, low, close):
    return {"open": o, "high": h, "low": low, "close": close}


def test_detects_doji():
    result = detect_candlestick_patterns([c(10, 12, 8, 10.1)])
    assert "doji" in result[0]


def test_detects_hammer_and_shooting_star():
    result = detect_candlestick_patterns([
        c(10, 10.5, 7, 10.4),
        c(10, 13, 9.95, 10.1),
    ])
    assert "hammer" in result[0]
    assert "shooting_star" in result[1]


def test_detects_bullish_and_bearish_engulfing():
    result = detect_candlestick_patterns([
        c(12, 12.5, 9.5, 10),
        c(9.5, 12.5, 9, 12),
        c(12.5, 13, 9, 9.4),
    ])
    assert "bullish_engulfing" in result[1]
    assert "bearish_engulfing" in result[2]


def test_detects_inside_and_outside_bars():
    result = detect_candlestick_patterns([
        c(10, 12, 8, 11),
        c(10, 11.5, 8.5, 10.5),
        c(10, 13, 7, 12),
    ])
    assert "inside_bar" in result[1]
    assert "outside_bar" in result[2]


def test_empty_input_returns_empty_list():
    assert detect_candlestick_patterns([]) == []


def test_rejects_invalid_ohlc():
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        detect_candlestick_patterns([c(10, 9, 8, 10.5)])


def test_rejects_invalid_thresholds():
    with pytest.raises(ValueError, match="doji_body_ratio"):
        detect_candlestick_patterns([c(10, 11, 9, 10)], doji_body_ratio=1.0)

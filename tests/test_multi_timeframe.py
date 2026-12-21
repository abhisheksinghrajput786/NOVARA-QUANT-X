import pytest

from data_engine.multi_timeframe import (
    TIMEFRAME_MS,
    aggregate_candles,
    align_timeframes,
    validate_candles,
)


def candle(open_time, o=10, h=12, low=9, close=11, volume=2):
    return {
        "open_time": open_time, "open": o, "high": h, "low": low,
        "close": close, "volume": volume,
    }


def test_supported_timeframes_cover_one_minute_to_one_day():
    assert TIMEFRAME_MS["1m"] == 60_000
    assert TIMEFRAME_MS["1d"] == 86_400_000


def test_rejects_unsupported_timeframe():
    with pytest.raises(ValueError, match="unsupported timeframe"):
        validate_candles([], "2d")


def test_validates_contiguous_minute_candles():
    rows = [candle(0), candle(60_000)]
    report = validate_candles(rows, "1m")
    assert report["candle_count"] == 2
    assert report["missing_candles"] == 0


def test_reports_gaps_or_rejects_when_contiguity_required():
    rows = [candle(0), candle(120_000)]
    report = validate_candles(rows, "1m", require_contiguous=False)
    assert report["missing_candles"] == 1
    with pytest.raises(ValueError, match="1 missing 1m candles"):
        validate_candles(rows, "1m")


def test_rejects_unaligned_and_duplicate_timestamps():
    with pytest.raises(ValueError, match="UTC-aligned"):
        validate_candles([candle(1)], "1m")
    with pytest.raises(ValueError, match="strictly increasing"):
        validate_candles([candle(0), candle(0)], "1m")


def test_rejects_incomplete_latest_candle():
    with pytest.raises(ValueError, match="incomplete 1m candle"):
        validate_candles([candle(0)], "1m", now_ms=59_999)
    assert validate_candles([candle(0)], "1m", now_ms=60_000)["candle_count"] == 1


def test_rejects_invalid_ohlcv():
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        validate_candles([candle(0, h=8)], "1m")


def test_aggregates_only_complete_target_buckets():
    rows = [
        candle(0, o=10, h=12, low=9, close=11, volume=2),
        candle(60_000, o=11, h=14, low=10, close=13, volume=3),
        candle(120_000, o=13, h=15, low=12, close=14, volume=4),
        candle(180_000, o=14, h=16, low=13, close=15, volume=5),
    ]
    result = aggregate_candles(rows, "1m", "2m")
    assert result == [
        {"open_time": 0, "open": 10.0, "high": 14.0, "low": 9.0, "close": 13.0, "volume": 5.0},
        {"open_time": 120_000, "open": 13.0, "high": 16.0, "low": 12.0, "close": 15.0, "volume": 9.0},
    ]


def test_incomplete_bucket_is_omitted_when_a_source_candle_is_missing():
    rows = [candle(0), candle(120_000)]
    assert aggregate_candles(rows, "1m", "2m") == []


def test_align_timeframes_returns_independent_reports():
    reports = align_timeframes({"1m": [candle(0)], "2m": [candle(0)]})
    assert reports["1m"]["interval_ms"] == 60_000
    assert reports["2m"]["interval_ms"] == 120_000

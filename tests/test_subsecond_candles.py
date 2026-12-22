import pytest

from data_engine.subsecond_candles import (
    build_subsecond_candles,
    validate_subsecond_candles,
)


def trade(timestamp, price, quantity=1, buyer_maker=False, trade_id=None):
    row = {
        "timestamp_us": timestamp,
        "price": price,
        "quantity": quantity,
        "is_buyer_maker": buyer_maker,
    }
    if trade_id is not None:
        row["trade_id"] = trade_id
    return row


def test_builds_100ms_ohlcv_from_real_trade_records():
    result = build_subsecond_candles([
        trade(10_000, 100, 2, False, 1),
        trade(30_000, 102, 1, True, 2),
        trade(110_000, 99, 3, True, 3),
    ], "100ms")
    assert result[0]["open"] == 100
    assert result[0]["high"] == 102
    assert result[0]["low"] == 100
    assert result[0]["close"] == 102
    assert result[0]["volume"] == 3
    assert result[0]["taker_buy_volume"] == 2
    assert result[0]["taker_sell_volume"] == 1
    assert result[1]["open_time_us"] == 100_000


def test_supports_one_millisecond_and_half_second_intervals():
    assert len(build_subsecond_candles([
        trade(1, 100), trade(999, 101), trade(1_000, 102)
    ], "1ms")) == 2
    assert len(build_subsecond_candles([
        trade(1, 100), trade(500_000, 101)
    ], "500ms")) == 2


def test_supports_one_two_and_five_second_bars():
    for interval, width in (("1s", 1_000_000), ("2s", 2_000_000), ("5s", 5_000_000)):
        rows = build_subsecond_candles([
            trade(1, 100), trade(width + 1, 101)
        ], interval)
        assert len(rows) == 2
        assert rows[1]["open_time_us"] == width
        assert rows[0]["interval"] == interval


def test_empty_buckets_are_not_synthesized_and_gaps_are_reported():
    rows = build_subsecond_candles([
        trade(0, 100), trade(300_000, 101)
    ], "100ms")
    report = validate_subsecond_candles(rows, "100ms")
    assert report["missing_buckets"] == 2
    assert report["synthetic_candles_created"] == 0


def test_segment_labels_reset_after_missing_buckets():
    rows = build_subsecond_candles([
        trade(0, 100), trade(100_000, 101), trade(300_000, 102),
        trade(400_000, 103), trade(500_000, 104),
    ], "100ms")
    assert [row["continuous_segment_id"] for row in rows] == [0, 0, 1, 1, 1]
    assert [row["segment_index"] for row in rows] == [0, 1, 0, 1, 2]
    report = validate_subsecond_candles(rows, "100ms")
    assert report["continuous_segment_count"] == 2
    assert report["longest_segment_candles"] == 3
    assert report["median_segment_candles"] == 2.5
    assert report["segments_10plus"] == 0


def test_gap_free_sample_is_one_continuous_segment():
    rows = build_subsecond_candles([
        trade(0, 100), trade(5_000_000, 101), trade(10_000_000, 102)
    ], "5s")
    report = validate_subsecond_candles(rows, "5s")
    assert report["continuous_segment_count"] == 1
    assert report["longest_segment_candles"] == 3
    assert report["median_segment_candles"] == 3


def test_empty_candle_report_has_zero_segment_statistics():
    report = validate_subsecond_candles([], "1s")
    assert report["continuous_segment_count"] == 0
    assert report["longest_segment_candles"] == 0


def test_all_supported_intervals():
    for interval in ("1ms", "10ms", "50ms", "100ms", "250ms", "500ms", "1s", "2s", "5s"):
        assert build_subsecond_candles([trade(0, 100)], interval)[0]["interval"] == interval


def test_rejects_out_of_order_trades_and_duplicate_ids():
    with pytest.raises(ValueError, match="non-decreasing"):
        build_subsecond_candles([trade(10, 100), trade(9, 101)], "10ms")
    with pytest.raises(ValueError, match="duplicate trade_id"):
        build_subsecond_candles([
            trade(10, 100, trade_id=7), trade(11, 101, trade_id=7)
        ], "10ms")


def test_rejects_invalid_trade_values_and_timestamp():
    with pytest.raises(ValueError, match="positive"):
        build_subsecond_candles([trade(0, 0)], "1ms")
    with pytest.raises(ValueError, match="timestamp_us"):
        build_subsecond_candles([trade(0.5, 100)], "1ms")


def test_rejects_bad_interval_and_invalid_candle_alignment():
    with pytest.raises(ValueError, match="unsupported"):
        build_subsecond_candles([], "5ms")
    with pytest.raises(ValueError, match="not aligned"):
        validate_subsecond_candles([{
            "open_time_us": 1, "open": 100, "high": 101, "low": 99,
            "close": 100, "volume": 1,
        }], "10ms")

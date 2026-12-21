from datetime import datetime, timezone

import pytest

from download_research_universe import completed_month_range, parse_csv_list


def test_completed_month_range_excludes_current_month():
    start, end = completed_month_range(
        datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc), 6
    )
    assert start == datetime(2026, 6, 1, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_completed_month_range_crosses_year_boundary():
    start, end = completed_month_range(
        datetime(2027, 2, 12, tzinfo=timezone.utc), 4
    )
    assert start == datetime(2026, 10, 1, tzinfo=timezone.utc)
    assert end == datetime(2027, 2, 1, tzinfo=timezone.utc)


def test_completed_month_range_requires_aware_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        completed_month_range(datetime(2026, 12, 21), 6)


def test_completed_month_range_limits_months():
    with pytest.raises(ValueError, match="between 1 and 60"):
        completed_month_range(datetime(2026, 12, 21, tzinfo=timezone.utc), 0)


def test_parse_csv_list_normalizes_and_deduplicates():
    assert parse_csv_list(
        "btcusdt, ETHUSDT,btcusdt", pattern=r"[A-Z0-9]{5,30}", label="symbols"
    ) == ["BTCUSDT", "ETHUSDT"]


def test_parse_csv_list_rejects_invalid_symbols():
    with pytest.raises(ValueError, match="invalid symbols"):
        parse_csv_list("BTC-USDT", pattern=r"[A-Z0-9]{5,30}", label="symbols")


def test_parse_csv_list_rejects_empty_list():
    with pytest.raises(ValueError, match="at least one"):
        parse_csv_list(" , ", pattern=r"[A-Z0-9]+", label="intervals")

def test_parse_csv_list_preserves_case_for_intervals():
    assert parse_csv_list(
        "1h,4h,1M", pattern=r"[0-9]+[mhdwM]", label="intervals", uppercase=False
    ) == ["1h", "4h", "1M"]

import pytest

from download_um_aggtrades import normalize_aggregate_trade, parse_time_ms


def sample(**updates):
    row = {
        "a": 123,
        "p": "67250.50",
        "q": "0.004",
        "f": 900,
        "l": 902,
        "T": 1760000000123,
        "m": True,
    }
    row.update(updates)
    return row


def test_normalize_um_aggregate_trade_keeps_timestamp_units_explicit():
    result = normalize_aggregate_trade(sample())
    assert result["aggregate_trade_id"] == 123
    assert result["price"] == "67250.50"
    assert result["quantity"] == "0.004"
    assert result["timestamp_ms"] == 1760000000123
    assert result["timestamp_us"] == 1760000000123000
    assert result["is_buyer_maker"] == "true"


@pytest.mark.parametrize(
    "updates",
    [
        {"a": -1},
        {"f": 903, "l": 902},
        {"T": -1},
        {"p": "0"},
        {"q": "-0.1"},
        {"m": "true"},
        {"p": "not-a-price"},
    ],
)
def test_normalize_rejects_invalid_aggregate_trade(updates):
    with pytest.raises(ValueError):
        normalize_aggregate_trade(sample(**updates))


def test_parse_time_ms_accepts_unix_milliseconds():
    assert parse_time_ms("1760000000123") == 1760000000123


def test_parse_time_ms_normalizes_timezone_to_utc():
    assert parse_time_ms("2026-12-20T10:00:00+05:30") == parse_time_ms("2026-12-20T04:30:00Z")


@pytest.mark.parametrize("value", ["", "not-a-date", "2026-12-20T10:00:00", "-1"])
def test_parse_time_ms_rejects_invalid_or_timezone_naive_values(value):
    with pytest.raises(ValueError):
        parse_time_ms(value)


def test_normalize_preserves_long_decimal_quantity_without_float_rounding():
    result = normalize_aggregate_trade(sample(q="0.008999999999999999"))
    assert result["quantity"] == "0.008999999999999999"


@pytest.mark.parametrize("updates", [{"p": "NaN"}, {"q": "Infinity"}])
def test_normalize_rejects_non_finite_decimal_values(updates):
    with pytest.raises(ValueError):
        normalize_aggregate_trade(sample(**updates))

import pytest

from data_engine.historical_data import download_klines, normalize_kline, save_klines_csv


def sample_kline(open_time):
    return [
        open_time, "100.0", "110.0", "90.0", "105.0", "12.5",
        open_time + 59_999, "1300.0", 42, "6.0", "630.0", "0",
    ]


class FakeClient:
    def __init__(self, batches):
        self.batches = list(batches)
        self.calls = []

    def _get(self, endpoint):
        self.calls.append(endpoint)
        return self.batches.pop(0)


def test_normalize_kline():
    row = normalize_kline(sample_kline(1_700_000_000_000))
    assert row["open_time"] == 1_700_000_000_000
    assert row["close"] == "105.0"
    assert row["trade_count"] == 42
    assert row["open_time_utc"].endswith("+00:00")


def test_download_paginates_and_sorts():
    client = FakeClient([
        [sample_kline(1000), sample_kline(2000)],
        [sample_kline(3000)],
    ])
    rows = download_klines(client, "BTCUSDT", "1m", 1000, 5000,
                           page_limit=2, pause_seconds=0)
    assert [row["open_time"] for row in rows] == [1000, 2000, 3000]
    assert len(client.calls) == 2


def test_download_rejects_invalid_inputs():
    client = FakeClient([])
    with pytest.raises(ValueError):
        download_klines(client, "btc/usdt", "1m", 0, 1000)
    with pytest.raises(ValueError):
        download_klines(client, "BTCUSDT", "2m", 0, 1000)


def test_save_merges_without_duplicate_timestamps(tmp_path):
    first = normalize_kline(sample_kline(1000))
    second = normalize_kline(sample_kline(2000))
    path = save_klines_csv([first, second], "BTCUSDT", "1m", str(tmp_path))
    updated = dict(first)
    updated["close"] = "106.0"
    save_klines_csv([updated], "BTCUSDT", "1m", str(tmp_path))

    import csv
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert rows[0]["close"] == "106.0"

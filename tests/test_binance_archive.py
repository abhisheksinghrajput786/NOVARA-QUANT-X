import io
import zipfile
from datetime import datetime, timezone

import pytest

from data_engine import binance_archive


def _zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "BTCUSDT-1h-2026-12.csv",
            "open_time,open,high,low,close,volume,close_time,quote_volume,trade_count,taker_buy_base_volume,taker_buy_quote_volume,ignore\n"
            "1798761600000,1,2,0.5,1.5,10,1798765199999,15,4,5,7.5,0\n",
        )
    return buffer.getvalue()


class _Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return self.data


def test_download_month_parses_official_archive(monkeypatch):
    monkeypatch.setattr(
        binance_archive.urllib.request,
        "urlopen",
        lambda request, timeout: _Response(_zip_bytes()),
    )
    rows = binance_archive.download_month("BTCUSDT", "1h", 2026, 12)
    assert len(rows) == 1
    assert rows[0]["open"] == "1"
    assert rows[0]["quote_volume"] == "15"


def test_download_month_404_returns_empty(monkeypatch):
    import urllib.error

    def missing(*args, **kwargs):
        raise urllib.error.HTTPError("url", 404, "missing", {}, None)

    monkeypatch.setattr(binance_archive.urllib.request, "urlopen", missing)
    assert binance_archive.download_month("BTCUSDT", "1h", 2026, 12) == []


def test_download_month_rejects_bad_month():
    with pytest.raises(ValueError):
        binance_archive.download_month("BTCUSDT", "1h", 2026, 13)


def test_archive_history_requires_aware_dates():
    with pytest.raises(ValueError):
        binance_archive.download_archive_history(
            "BTCUSDT", "1h", datetime(2026, 1, 1),
            datetime(2026, 2, 1, tzinfo=timezone.utc),
        )


def test_download_month_rejects_unsupported_interval():
    with pytest.raises(ValueError, match="Unsupported interval"):
        binance_archive.download_month("BTCUSDT", "2x", 2026, 12)

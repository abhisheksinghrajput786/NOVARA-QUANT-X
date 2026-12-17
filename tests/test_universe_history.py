import json
from datetime import datetime, timezone

import pytest

from data_engine.universe_history import write_daily_universe_snapshot


def test_writes_utc_dated_snapshot(tmp_path):
    timestamp = datetime(2026, 12, 17, 0, 5, tzinfo=timezone.utc)
    rows = [{"symbol": "BTCUSDT", "quote_volume": 123.0}]
    path = write_daily_universe_snapshot(rows, str(tmp_path), timestamp)

    assert path.name == "2026-12-17.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["snapshot_date_utc"] == "2026-12-17"
    assert payload["symbols"] == rows
    assert payload["ranking_metric"] == "quote_volume"


def test_same_day_run_updates_single_file(tmp_path):
    first = datetime(2026, 12, 17, 0, 5, tzinfo=timezone.utc)
    second = datetime(2026, 12, 17, 1, 5, tzinfo=timezone.utc)
    write_daily_universe_snapshot([{"symbol": "BTCUSDT"}], str(tmp_path), first)
    path = write_daily_universe_snapshot([{"symbol": "ETHUSDT"}], str(tmp_path), second)

    assert len(list(tmp_path.glob("*.json"))) == 1
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["symbols"][0]["symbol"] == "ETHUSDT"


def test_rejects_naive_datetime(tmp_path):
    with pytest.raises(ValueError):
        write_daily_universe_snapshot([], str(tmp_path), datetime(2026, 12, 17))

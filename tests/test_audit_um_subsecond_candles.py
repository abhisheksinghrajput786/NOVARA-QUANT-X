import csv

from audit_um_subsecond_candles import audit_candle_file
from build_um_subsecond_candles import build_files


def _write_vision(path):
    rows = [
        {"agg_trade_id": 1, "price": "100", "quantity": "0.1",
         "first_trade_id": 10, "last_trade_id": 10,
         "transact_time": 1000, "is_buyer_maker": "false"},
        {"agg_trade_id": 2, "price": "101", "quantity": "0.2",
         "first_trade_id": 11, "last_trade_id": 11,
         "transact_time": 1050, "is_buyer_maker": "true"},
        {"agg_trade_id": 3, "price": "99", "quantity": "0.3",
         "first_trade_id": 12, "last_trade_id": 12,
         "transact_time": 1100, "is_buyer_maker": "false"},
    ]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_integrity_audit_passes_for_rebuilt_bars(tmp_path):
    source = tmp_path / "vision.csv"
    _write_vision(source)
    candle_dir = tmp_path / "candles"
    build_files(str(source), str(candle_dir), ("1s",), 1000, 1200)

    result = audit_candle_file(
        str(source),
        str(candle_dir / "BTCUSDT_UM_aggTrades_1s.csv"),
        "1s", 1000, 1200,
    )
    assert result["status"] == "PASS"
    assert result["source_aggregate_trade_records"] == 3
    assert result["saved_candles"] == 1
    assert result["base_volume_matches"] is True
    assert result["quote_volume_matches"] is True
    assert result["trade_record_count_matches"] is True


def test_integrity_audit_detects_tampered_candle(tmp_path):
    source = tmp_path / "vision.csv"
    _write_vision(source)
    candle_dir = tmp_path / "candles"
    build_files(str(source), str(candle_dir), ("1s",), 1000, 1200)
    candle_path = candle_dir / "BTCUSDT_UM_aggTrades_1s.csv"

    with open(candle_path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
        fields = list(rows[0])
    rows[0]["close"] = "999"
    with open(candle_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    result = audit_candle_file(str(source), str(candle_path), "1s", 1000, 1200)
    assert result["status"] == "FAIL"
    assert any(item["field"] == "close" for item in result["ohlcv_and_metadata_field_mismatches"])

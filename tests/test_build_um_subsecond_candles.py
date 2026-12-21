import csv
import json

from build_um_subsecond_candles import build_files, load_aggregate_trades


def write_input(path):
    rows = [
        {"aggregate_trade_id": 1, "price": "100", "quantity": "0.1",
         "first_trade_id": 10, "last_trade_id": 10, "timestamp_ms": 1000,
         "timestamp_us": 1000000, "is_buyer_maker": "false"},
        {"aggregate_trade_id": 2, "price": "101", "quantity": "0.2",
         "first_trade_id": 11, "last_trade_id": 11, "timestamp_ms": 1050,
         "timestamp_us": 1050000, "is_buyer_maker": "true"},
        {"aggregate_trade_id": 3, "price": "99", "quantity": "0.3",
         "first_trade_id": 12, "last_trade_id": 12, "timestamp_ms": 1250,
         "timestamp_us": 1250000, "is_buyer_maker": "false"},
    ]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_load_aggregate_trades_preserves_ms_to_us_conversion(tmp_path):
    path = tmp_path / "trades.csv"
    write_input(path)
    trades = load_aggregate_trades(path)
    assert trades[1]["timestamp_us"] == 1050000
    assert trades[1]["is_buyer_maker"] is True


def test_build_files_writes_audited_bars_without_synthetic_buckets(tmp_path):
    source = tmp_path / "trades.csv"
    write_input(source)
    out = tmp_path / "out"
    result = build_files(str(source), str(out), ("100ms", "250ms"))
    assert result["input_trade_records"] == 3
    assert result["synthetic_candles_created"] == 0
    assert result["interval_results"][0]["candle_count"] == 3
    assert result["interval_results"][1]["candle_count"] == 2
    metadata = json.loads((out / "BTCUSDT_UM_aggTrades_candle_metadata.json").read_text())
    assert "not true 1ms" in metadata["derived_bar_limitations"]

#!/usr/bin/env python3
"""Build explicitly-limited short-interval research bars from UM aggTrades CSV.

Accepts normalized downloader CSV and Binance Vision daily aggTrades CSV.
Optional millisecond bounds select a half-open UTC window [start, end).
Binance aggTrades are compressed and timestamped to milliseconds; no missing
buckets are synthesized and output is research-only.
"""
from __future__ import annotations

import argparse
import csv
import json
import os

from data_engine.subsecond_candles import build_subsecond_candles, validate_subsecond_candles

DEFAULT_INTERVALS = ("100ms", "250ms", "500ms")


def _parse_bool(value):
    normalized = str(value).strip().lower()
    if normalized not in {"true", "false"}:
        raise ValueError("invalid is_buyer_maker")
    return normalized == "true"


def load_aggregate_trades(path, start_time_ms=None, end_time_ms=None):
    if (start_time_ms is None) != (end_time_ms is None):
        raise ValueError("start_time_ms and end_time_ms must be supplied together")
    if start_time_ms is not None and (start_time_ms < 0 or end_time_ms <= start_time_ms):
        raise ValueError("invalid half-open timestamp window")
    trades = []
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        normalized = {
            "aggregate_trade_id", "price", "quantity", "timestamp_ms",
            "timestamp_us", "is_buyer_maker",
        }
        vision = {
            "agg_trade_id", "price", "quantity", "transact_time",
            "is_buyer_maker",
        }
        if normalized.issubset(fields):
            source_format = "normalized"
        elif vision.issubset(fields):
            source_format = "binance_vision_um_daily"
        else:
            raise ValueError(
                "input CSV must match normalized downloader or Binance Vision "
                f"aggTrades schema; found columns: {sorted(fields)}"
            )

        for line, row in enumerate(reader, start=2):
            try:
                if source_format == "normalized":
                    timestamp_ms = int(row["timestamp_ms"])
                    timestamp_us = int(row["timestamp_us"])
                    if timestamp_us != timestamp_ms * 1000:
                        raise ValueError("timestamp unit mismatch")
                    trade_id = int(row["aggregate_trade_id"])
                else:
                    timestamp_ms = int(row["transact_time"])
                    timestamp_us = timestamp_ms * 1000
                    trade_id = int(row["agg_trade_id"])
                if timestamp_ms < 0 or trade_id < 0:
                    raise ValueError("negative timestamp or aggregate trade ID")
                if start_time_ms is not None and not (start_time_ms <= timestamp_ms < end_time_ms):
                    continue
                trades.append({
                    "trade_id": trade_id,
                    "timestamp_us": timestamp_us,
                    "price": row["price"],
                    "quantity": row["quantity"],
                    "is_buyer_maker": _parse_bool(row["is_buyer_maker"]),
                })
            except (TypeError, ValueError, KeyError, OverflowError) as exc:
                raise ValueError(f"invalid input row at line {line}: {exc}") from exc
    if not trades:
        raise ValueError("input CSV contains no aggregate trades in the requested window")
    return trades


def build_files(input_path, out_dir, intervals, start_time_ms=None, end_time_ms=None):
    trades = load_aggregate_trades(input_path, start_time_ms, end_time_ms)
    os.makedirs(out_dir, exist_ok=True)
    outputs = []
    for interval in intervals:
        candles = build_subsecond_candles(trades, interval)
        audit = validate_subsecond_candles(candles, interval)
        csv_path = os.path.join(out_dir, f"BTCUSDT_UM_aggTrades_{interval}.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(candles[0].keys()))
            writer.writeheader()
            writer.writerows(candles)
        outputs.append({"interval": interval, "csv": csv_path, **audit})
    metadata = {
        "source": os.path.basename(input_path),
        "market": "BINANCE_USD_M_FUTURES",
        "source_data_type": "compressed_aggregate_trades",
        "input_trade_records": len(trades),
        "selected_window_start_ms_inclusive": start_time_ms,
        "selected_window_end_ms_exclusive": end_time_ms,
        "source_timestamp_precision": "1 millisecond",
        "source_aggregation": "Binance aggTrades may combine same-price/same-taking-side fills within 100ms",
        "derived_bar_limitations": (
            "Exploratory bars only; not raw individual trades, not true 1ms "
            "market data, and not evidence of executable sub-second fills."
        ),
        "segment_handling": (
            "Observed bars include continuous_segment_id and segment_index. "
            "A new segment starts after every missing bucket; downstream "
            "indicators, features, signals and trades must reset at boundaries."
        ),
        "synthetic_candles_created": 0,
        "interval_results": outputs,
    }
    metadata_path = os.path.join(out_dir, "BTCUSDT_UM_aggTrades_candle_metadata.json")
    with open(metadata_path, "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)
        handle.write("\n")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/trades/BTCUSDT_um_aggTrades.csv")
    parser.add_argument("--out-dir", default="data/trades/candles")
    parser.add_argument("--intervals", default=",".join(DEFAULT_INTERVALS))
    parser.add_argument("--start-time-ms", type=int, help="inclusive Unix timestamp in milliseconds")
    parser.add_argument("--end-time-ms", type=int, help="exclusive Unix timestamp in milliseconds")
    args = parser.parse_args()
    intervals = tuple(x.strip() for x in args.intervals.split(",") if x.strip())
    if not intervals or len(set(intervals)) != len(intervals):
        raise ValueError("provide unique comma-separated intervals")
    print(json.dumps(build_files(
        args.input, args.out_dir, intervals, args.start_time_ms, args.end_time_ms
    ), indent=2))


if __name__ == "__main__":
    main()

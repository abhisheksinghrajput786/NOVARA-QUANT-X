#!/usr/bin/env python3
"""Download public Binance USD-M Futures BTCUSDT aggregate trades.

This is historical research data only. Binance aggTrades are compressed trades:
fills at the same price and taking side within a short aggregation window may
be combined. Timestamps from this REST endpoint are milliseconds; timestamp_us
is therefore millisecond precision expressed in microseconds, NOT true
microsecond exchange-time precision. No account key or trading permission.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_URL = "https://fapi.binance.com/fapi/v1/aggTrades"
FIELDS = (
    "aggregate_trade_id", "price", "quantity", "first_trade_id",
    "last_trade_id", "timestamp_ms", "timestamp_us", "is_buyer_maker",
)
MAX_WINDOW_MS = 7 * 24 * 60 * 60 * 1000


def normalize_aggregate_trade(row):
    """Convert Binance UM aggTrade response fields to a stable CSV record."""
    try:
        trade_id = int(row["a"])
        price = float(row["p"])
        quantity = float(row["q"])
        first_id = int(row["f"])
        last_id = int(row["l"])
        timestamp_ms = int(row["T"])
        buyer_maker = row["m"]
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("malformed Binance aggTrade record") from exc
    if trade_id < 0 or first_id < 0 or last_id < first_id or timestamp_ms < 0:
        raise ValueError("invalid trade identifiers or timestamp")
    if price <= 0 or quantity <= 0:
        raise ValueError("price and quantity must be positive")
    if not isinstance(buyer_maker, bool):
        raise ValueError("isBuyerMaker must be boolean")
    return {
        "aggregate_trade_id": trade_id,
        "price": format(price, ".16g"),
        "quantity": format(quantity, ".16g"),
        "first_trade_id": first_id,
        "last_trade_id": last_id,
        "timestamp_ms": timestamp_ms,
        "timestamp_us": timestamp_ms * 1000,
        "is_buyer_maker": str(buyer_maker).lower(),
    }


def fetch_page(params, timeout=30):
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "NOVARA-QUANT-X/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"Binance aggTrades API error: {payload}")
    return payload


def download(symbol, days, max_records, out_dir):
    if not symbol or not symbol.isalnum():
        raise ValueError("invalid symbol")
    if not 1 <= days <= 7:
        raise ValueError("--days must be between 1 and 7 (Binance time-query limit)")
    if max_records < 1:
        raise ValueError("--max-records must be positive")

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    start_ms = now_ms - days * 86_400_000
    end_ms = now_ms
    os.makedirs(out_dir, exist_ok=True)
    destination = os.path.join(out_dir, f"{symbol}_um_aggTrades.csv")
    if os.path.exists(destination):
        raise FileExistsError(f"{destination} exists; move it or choose another output directory")
    temp_path = destination + ".part"
    count = 0
    previous_id = None
    cursor_params = {"symbol": symbol, "startTime": start_ms, "endTime": end_ms, "limit": 1000}

    try:
        with open(temp_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            while count < max_records:
                rows = fetch_page(cursor_params)
                if not rows:
                    break
                for raw in rows:
                    record = normalize_aggregate_trade(raw)
                    trade_id = record["aggregate_trade_id"]
                    if previous_id is not None and trade_id <= previous_id:
                        raise RuntimeError("Binance returned duplicate or out-of-order aggregate trade IDs")
                    if record["timestamp_ms"] > end_ms:
                        continue
                    writer.writerow(record)
                    previous_id = trade_id
                    count += 1
                    if count >= max_records:
                        break
                if count >= max_records or len(rows) < 1000:
                    break
                cursor_params = {
                    "symbol": symbol, "fromId": previous_id + 1,
                    "endTime": end_ms, "limit": 1000,
                }
                time.sleep(0.15)
        if count == 0:
            raise RuntimeError("Binance returned no aggregate trades for the requested window")
        os.replace(temp_path, destination)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise

    metadata = {
        "symbol": symbol,
        "market": "BINANCE_USD_M_FUTURES",
        "source_endpoint": "/fapi/v1/aggTrades",
        "trade_data_type": "compressed_aggregate_trades",
        "window_start_ms": start_ms,
        "window_end_ms": end_ms,
        "record_count": count,
        "timestamp_source_unit": "milliseconds",
        "timestamp_us_derivation": "timestamp_ms * 1000",
        "timestamp_precision": "1 millisecond; not true microsecond precision",
        "subsecond_limitations": (
            "aggTrades compress same-price/same-taking-side fills; unsuitable as "
            "raw individual-trade or sub-millisecond execution data"
        ),
        "synthetic_records_created": 0,
        "live_trading": False,
    }
    with open(destination + ".metadata.json", "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)
        handle.write("\n")
    print(json.dumps({"status": "complete", "csv": destination, **metadata}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--max-records", type=int, default=10000)
    parser.add_argument("--out-dir", default="data/trades")
    args = parser.parse_args()
    download(args.symbol.upper(), args.days, args.max_records, args.out_dir)


if __name__ == "__main__":
    main()

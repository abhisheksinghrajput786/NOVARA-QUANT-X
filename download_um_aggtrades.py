#!/usr/bin/env python3
"""Download public Binance USD-M Futures aggregate trades for a chosen UTC window.

This is historical research data only. Binance aggTrades are compressed trades:
fills at the same price and taking side within a short aggregation window may
be combined. REST timestamps are milliseconds; timestamp_us is only the
millisecond timestamp multiplied by 1000, NOT true microsecond precision.
No account key or trading permission is used.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

BASE_URL = "https://fapi.binance.com/fapi/v1/aggTrades"
FIELDS = (
    "aggregate_trade_id", "price", "quantity", "first_trade_id",
    "last_trade_id", "timestamp_ms", "timestamp_us", "is_buyer_maker",
)
MAX_WINDOW_MS = 7 * 24 * 60 * 60 * 1000


def parse_time_ms(value, label="time"):
    """Parse Unix milliseconds or an ISO-8601 timestamp with an explicit timezone."""
    raw = str(value).strip()
    if not raw:
        raise ValueError(f"{label} must not be empty")
    if raw.isdigit():
        result = int(raw)
    else:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{label} must be Unix milliseconds or ISO-8601 with timezone") from exc
        if parsed.tzinfo is None:
            raise ValueError(f"{label} ISO-8601 value must include a timezone, such as Z")
        result = int(parsed.astimezone(timezone.utc).timestamp() * 1000)
    if result < 0:
        raise ValueError(f"{label} must be non-negative")
    return result


def normalize_aggregate_trade(row):
    """Convert Binance UM aggTrade response fields to a stable CSV record."""
    try:
        trade_id = int(row["a"])
        price_text = str(row["p"])
        quantity_text = str(row["q"])
        price = Decimal(price_text)
        quantity = Decimal(quantity_text)
        first_id = int(row["f"])
        last_id = int(row["l"])
        timestamp_ms = int(row["T"])
        buyer_maker = row["m"]
    except (KeyError, TypeError, ValueError, OverflowError, InvalidOperation) as exc:
        raise ValueError("malformed Binance aggTrade record") from exc
    if trade_id < 0 or first_id < 0 or last_id < first_id or timestamp_ms < 0:
        raise ValueError("invalid trade identifiers or timestamp")
    if not price.is_finite() or not quantity.is_finite():
        raise ValueError("price and quantity must be finite")
    if price <= 0 or quantity <= 0:
        raise ValueError("price and quantity must be positive")
    if not isinstance(buyer_maker, bool):
        raise ValueError("isBuyerMaker must be boolean")
    return {
        "aggregate_trade_id": trade_id,
        # Preserve Binance's original decimal strings; never round-trip via float.
        "price": price_text,
        "quantity": quantity_text,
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


def download(symbol, days, max_records, out_dir, start_time=None, end_time=None):
    if not symbol or not symbol.isalnum():
        raise ValueError("invalid symbol")
    if max_records < 1:
        raise ValueError("--max-records must be positive")

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    if (start_time is None) != (end_time is None):
        raise ValueError("--start-time and --end-time must be supplied together")
    if start_time is not None:
        start_ms = parse_time_ms(start_time, "--start-time")
        end_ms = parse_time_ms(end_time, "--end-time")
        if end_ms <= start_ms:
            raise ValueError("--end-time must be later than --start-time")
        if end_ms > now_ms:
            raise ValueError("--end-time cannot be in the future")
        if end_ms - start_ms > MAX_WINDOW_MS:
            raise ValueError("UTC time window cannot exceed 7 days")
        window_mode = "explicit_utc_window"
    else:
        if not 1 <= days <= 7:
            raise ValueError("--days must be between 1 and 7")
        start_ms = now_ms - days * 86_400_000
        end_ms = now_ms
        window_mode = "rolling_days"

    os.makedirs(out_dir, exist_ok=True)
    destination = os.path.join(out_dir, f"{symbol}_um_aggTrades.csv")
    if os.path.exists(destination):
        raise FileExistsError(f"{destination} exists; choose a new --out-dir or move the existing file")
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
                    timestamp_ms = record["timestamp_ms"]
                    if timestamp_ms < start_ms:
                        continue
                    if timestamp_ms > end_ms:
                        continue
                    writer.writerow(record)
                    previous_id = trade_id
                    count += 1
                    if count >= max_records:
                        break
                if count >= max_records or len(rows) < 1000:
                    break
                if previous_id is None:
                    raise RuntimeError("could not establish aggregate-trade pagination cursor")
                cursor_params = {
                    "symbol": symbol, "fromId": previous_id + 1,
                    "endTime": end_ms, "limit": 1000,
                }
                time.sleep(0.15)
        if count == 0:
            raise RuntimeError("Binance returned no aggregate trades for the requested UTC window")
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
        "window_mode": window_mode,
        "window_start_ms": start_ms,
        "window_start_utc": datetime.fromtimestamp(start_ms / 1000, timezone.utc).isoformat(),
        "window_end_ms": end_ms,
        "window_end_utc": datetime.fromtimestamp(end_ms / 1000, timezone.utc).isoformat(),
        "record_count": count,
        "max_records_cap": max_records,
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
    parser.add_argument("--days", type=int, default=1, help="rolling window in days (1-7); ignored with explicit UTC window")
    parser.add_argument("--start-time", help="UTC window start: ISO-8601 with timezone or Unix milliseconds")
    parser.add_argument("--end-time", help="UTC window end: ISO-8601 with timezone or Unix milliseconds")
    parser.add_argument("--max-records", type=int, default=10000)
    parser.add_argument("--out-dir", default="data/trades")
    args = parser.parse_args()
    download(args.symbol.upper(), args.days, args.max_records, args.out_dir, args.start_time, args.end_time)


if __name__ == "__main__":
    main()

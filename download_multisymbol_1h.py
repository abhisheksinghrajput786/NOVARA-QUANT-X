#!/usr/bin/env python3
"""Download Binance Spot 1h klines into NOVARA's normalized CSV schema.

Public market data only. No API key, account access, or trading actions.
"""
import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_URL = "https://api.binance.com/api/v3/klines"
SYMBOLS = ("ETHUSDT", "BNBUSDT", "SOLUSDT")
START_MS = 1577836800000  # 2020-01-01 00:00:00 UTC
HEADER = (
    "open_time", "open_time_utc", "open", "high", "low", "close",
    "volume", "close_time", "close_time_utc", "quote_volume",
    "trade_count", "taker_buy_base_volume", "taker_buy_quote_volume",
)

def iso_ms(value):
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()

def fetch_page(symbol, start_ms, end_ms):
    params = urllib.parse.urlencode({
        "symbol": symbol, "interval": "1h", "startTime": start_ms,
        "endTime": end_ms, "limit": 1000,
    })
    url = BASE_URL + "?" + params
    request = urllib.request.Request(url, headers={"User-Agent": "NOVARA-QUANT-X/1.0"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, list):
                raise RuntimeError(f"Binance API response for {symbol}: {payload}")
            return payload
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == 4:
                raise
            wait = 2 ** attempt
            print(f"{symbol}: request retry {attempt + 1}/4 in {wait}s ({exc})", flush=True)
            time.sleep(wait)

def download_symbol(symbol, out_dir, force=False):
    destination = os.path.join(out_dir, f"{symbol}_1h.csv")
    if os.path.exists(destination) and not force:
        print(f"{symbol}: already exists; skipping (use --force to replace)", flush=True)
        return

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    # Exclude the currently forming hourly candle.
    end_ms = (now_ms // 3_600_000) * 3_600_000 - 1
    cursor = START_MS
    count = 0
    previous_open = None
    temp_path = destination + ".part"

    try:
        with open(temp_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADER)
            while cursor <= end_ms:
                rows = fetch_page(symbol, cursor, end_ms)
                if not rows:
                    break
                for row in rows:
                    if len(row) < 12:
                        raise RuntimeError(f"{symbol}: malformed kline row: {row}")
                    open_ms = int(row[0])
                    close_ms = int(row[6])
                    if previous_open is not None and open_ms <= previous_open:
                        raise RuntimeError(f"{symbol}: duplicate/out-of-order candle at {open_ms}")
                    if open_ms > end_ms:
                        continue
                    writer.writerow((
                        open_ms, iso_ms(open_ms), row[1], row[2], row[3], row[4],
                        row[5], close_ms, iso_ms(close_ms), row[7], row[8], row[9], row[10],
                    ))
                    previous_open = open_ms
                    count += 1
                next_cursor = int(rows[-1][0]) + 3_600_000
                if next_cursor <= cursor:
                    raise RuntimeError(f"{symbol}: pagination did not advance")
                cursor = next_cursor
                print(f"{symbol}: downloaded {count:,} candles", flush=True)
                time.sleep(0.15)
        if count == 0:
            raise RuntimeError(f"{symbol}: Binance returned no candles")
        os.replace(temp_path, destination)
        print(f"{symbol}: COMPLETE — {count:,} rows -> {destination}", flush=True)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="replace existing symbol CSVs")
    args = parser.parse_args()
    out_dir = os.path.join("data", "historical")
    os.makedirs(out_dir, exist_ok=True)
    for symbol in SYMBOLS:
        download_symbol(symbol, out_dir, args.force)
    print("Finished. Run dataset_quality_audit before using these files in research.")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Recover only missing Binance Spot 1h candles; never synthesize market data.

Creates a timestamped backup before changing any CSV. Missing intervals for
which Binance returns no candle remain missing and are reported as unavailable.
Public endpoint only; no API key and no trading actions.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://api.binance.com/api/v3/klines"
STEP_MS = 3_600_000
SYMBOLS = ("ETHUSDT", "BNBUSDT", "SOLUSDT")
HEADER = [
    "open_time", "open_time_utc", "open", "high", "low", "close",
    "volume", "close_time", "close_time_utc", "quote_volume",
    "trade_count", "taker_buy_base_volume", "taker_buy_quote_volume",
]


def iso_ms(value: int) -> str:
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


def fetch_gap(symbol: str, start_ms: int, end_ms: int) -> list:
    params = urllib.parse.urlencode({
        "symbol": symbol, "interval": "1h",
        "startTime": start_ms, "endTime": end_ms, "limit": 1000,
    })
    request = urllib.request.Request(
        BASE_URL + "?" + params,
        headers={"User-Agent": "NOVARA-QUANT-X-gap-recovery/1.0"},
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, list):
                raise RuntimeError(f"Unexpected Binance response for {symbol}: {payload}")
            return payload
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == 4:
                raise
            delay = 2 ** attempt
            print(f"{symbol}: retry {attempt + 1}/4 in {delay}s: {exc}", flush=True)
            time.sleep(delay)
    return []


def row_from_kline(kline: list) -> dict:
    if len(kline) < 12:
        raise ValueError(f"Malformed Binance kline: {kline}")
    opened = int(kline[0])
    closed = int(kline[6])
    return {
        "open_time": str(opened),
        "open_time_utc": iso_ms(opened),
        "open": str(kline[1]),
        "high": str(kline[2]),
        "low": str(kline[3]),
        "close": str(kline[4]),
        "volume": str(kline[5]),
        "close_time": str(closed),
        "close_time_utc": iso_ms(closed),
        "quote_volume": str(kline[7]),
        "trade_count": str(kline[8]),
        "taker_buy_base_volume": str(kline[9]),
        "taker_buy_quote_volume": str(kline[10]),
    }


def recover_symbol(symbol: str, path: Path, force_backup: bool) -> dict:
    if not path.is_file():
        return {"symbol": symbol, "status": "MISSING_FILE"}
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != HEADER:
            raise ValueError(f"{path}: unexpected CSV header")
        original_rows = list(reader)

    by_time = {}
    for row in original_rows:
        stamp = int(row["open_time"])
        if stamp in by_time:
            raise ValueError(f"{path}: duplicate timestamp {stamp}; refusing to modify")
        by_time[stamp] = row
    if not by_time:
        raise ValueError(f"{path}: no candle rows")

    stamps = sorted(by_time)
    missing = []
    for left, right in zip(stamps, stamps[1:]):
        if right - left > STEP_MS:
            missing.extend(range(left + STEP_MS, right, STEP_MS))

    if not missing:
        return {"symbol": symbol, "status": "NO_GAPS", "rows": len(original_rows),
                "recovered": 0, "unavailable": 0}

    recovered = {}
    # Request one contiguous gap at a time, then accept only exact expected opens.
    gap_groups = []
    group = [missing[0]]
    for stamp in missing[1:]:
        if stamp == group[-1] + STEP_MS:
            group.append(stamp)
        else:
            gap_groups.append(group)
            group = [stamp]
    gap_groups.append(group)

    for group in gap_groups:
        payload = fetch_gap(symbol, group[0], group[-1])
        expected = set(group)
        for raw in payload:
            row = row_from_kline(raw)
            stamp = int(row["open_time"])
            if stamp in expected and stamp not in by_time:
                recovered[stamp] = row
        time.sleep(0.15)

    unavailable = sorted(set(missing) - set(recovered))
    if recovered:
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = path.with_name(path.name + f".pre_gap_recovery_{now}.bak")
        if backup.exists() and not force_backup:
            raise FileExistsError(f"Backup already exists: {backup}")
        shutil.copy2(path, backup)
        merged = dict(by_time)
        merged.update(recovered)
        temp = path.with_name(path.name + ".recovery.part")
        try:
            with temp.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=HEADER)
                writer.writeheader()
                for stamp in sorted(merged):
                    writer.writerow(merged[stamp])
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()
    else:
        backup = None

    return {
        "symbol": symbol,
        "status": "RECOVERED" if recovered else "NO_ARCHIVE_CANDLES_RETURNED",
        "original_rows": len(original_rows),
        "recovered": len(recovered),
        "unavailable": len(unavailable),
        "recovered_open_times_utc": [iso_ms(x) for x in sorted(recovered)],
        "unavailable_open_times_utc": [iso_ms(x) for x in unavailable],
        "backup": str(backup) if backup else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default=",".join(SYMBOLS))
    parser.add_argument("--data-dir", default="data/historical")
    parser.add_argument("--force-backup", action="store_true",
                        help="allow a same-second backup filename collision")
    args = parser.parse_args()
    symbols = [item.strip().upper() for item in args.symbols.split(",") if item.strip()]
    if not symbols or any(symbol not in SYMBOLS for symbol in symbols):
        parser.error("symbols must be selected from ETHUSDT, BNBUSDT, SOLUSDT")
    reports = []
    for symbol in symbols:
        path = Path(args.data_dir) / f"{symbol}_1h.csv"
        report = recover_symbol(symbol, path, args.force_backup)
        reports.append(report)
        print(json.dumps(report, indent=2))
    print(json.dumps({
        "evaluation": "binance_public_spot_1h_missing_candle_recovery",
        "synthetic_candles_created": 0,
        "reports": reports,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

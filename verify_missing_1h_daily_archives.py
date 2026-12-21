#!/usr/bin/env python3
"""Read-only verification of missing Binance Spot 1h candles using daily ZIP archives.

This script does not modify source CSVs and does not synthesize candles.
It checks exact missing open_time values against official Binance Vision daily
Spot kline archives, then writes a JSON evidence report.
"""
import csv
import datetime as dt
import glob
import io
import json
import os
import time
import urllib.error
import urllib.request
import zipfile

ROOT = "data/historical"
OUT = "data/reports/daily_archive_gap_verification.json"
SYMBOLS = ("ETHUSDT", "BNBUSDT", "SOLUSDT")
STEP = 3_600_000
BASE = "https://data.binance.vision/data/spot/daily/klines"

def utc_date(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date()

def get_missing(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        times = [int(r["open_time"]) for r in rows]
    present = set(times)
    if not times:
        return []
    missing = []
    for a, b in zip(sorted(present), sorted(present)[1:]):
        if b - a > STEP:
            missing.extend(range(a + STEP, b, STEP))
    return missing

def fetch_daily(symbol, day):
    date_s = day.isoformat()
    filename = f"{symbol}-1h-{date_s}.zip"
    url = f"{BASE}/{symbol}/1h/{filename}"
    req = urllib.request.Request(url, headers={"User-Agent": "NOVARA-QUANT-X/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            payload = response.read()
    except urllib.error.HTTPError as e:
        return {"status": f"HTTP_{e.code}", "url": url, "candles": {}}
    except Exception as e:
        return {"status": "FETCH_ERROR", "error": str(e), "url": url, "candles": {}}
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            bad = zf.testzip()
            if bad:
                return {"status": "BAD_ZIP", "bad_member": bad, "url": url, "candles": {}}
            names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not names:
                return {"status": "NO_CSV_IN_ZIP", "url": url, "candles": {}}
            raw = zf.read(names[0]).decode("utf-8-sig")
        candles = {}
        for row in csv.reader(io.StringIO(raw)):
            if not row:
                continue
            try:
                ts = int(row[0])
            except (ValueError, IndexError):
                continue
            if len(row) >= 11:
                candles[ts] = row
        return {"status": "OK", "url": url, "candles": candles}
    except Exception as e:
        return {"status": "PARSE_ERROR", "error": str(e), "url": url, "candles": {}}

def main():
    reports = []
    for symbol in SYMBOLS:
        path = os.path.join(ROOT, f"{symbol}_1h.csv")
        if not os.path.exists(path):
            reports.append({"symbol": symbol, "status": "CSV_NOT_FOUND"})
            continue
        missing = get_missing(path)
        by_day = {}
        for ts in missing:
            by_day.setdefault(utc_date(ts), []).append(ts)
        found, unavailable, archive_statuses = [], [], []
        for day, timestamps in sorted(by_day.items()):
            result = fetch_daily(symbol, day)
            archive_statuses.append({"date": day.isoformat(), "status": result["status"], "url": result["url"]})
            for ts in timestamps:
                row = result["candles"].get(ts)
                if row:
                    found.append({
                        "open_time": ts,
                        "open_time_utc": dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc).isoformat(),
                        "archive_row": row,
                        "archive_url": result["url"]
                    })
                else:
                    unavailable.append({
                        "open_time": ts,
                        "open_time_utc": dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc).isoformat(),
                        "archive_status": result["status"],
                        "archive_url": result["url"]
                    })
            time.sleep(0.15)
        reports.append({
            "symbol": symbol,
            "status": "VERIFIED_IN_DAILY_ARCHIVE" if found and not unavailable else (
                "PARTIAL_DAILY_ARCHIVE_MATCH" if found else "NO_DAILY_ARCHIVE_MATCH"
            ),
            "missing_total": len(missing),
            "found_in_daily_archive": len(found),
            "not_found_in_daily_archive": len(unavailable),
            "daily_archive_files": archive_statuses,
            "verified_candles": found,
            "unavailable_timestamps": unavailable
        })
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    report = {
        "evaluation": "read_only_binance_vision_daily_archive_gap_verification",
        "source": "https://data.binance.vision/data/spot/daily/klines/",
        "source_csvs_modified": False,
        "synthetic_candles_created": 0,
        "reports": reports
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    print(f"\nREPORT_SAVED={OUT}")

if __name__ == "__main__":
    main()

"""Download Binance USD-M Futures historical klines from Binance's public archive.

The archive is suitable for historical research, not real-time market discovery.
"""
from __future__ import annotations

import csv
import io
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from data_engine.historical_data import VALID_INTERVALS, normalize_kline, save_klines_csv

ARCHIVE_BASE = "https://data.binance.vision/data/futures/um"


def download_month(symbol: str, interval: str, year: int, month: int) -> list[dict]:
    """Download and parse one monthly USD-M Futures kline ZIP."""
    if not symbol.isalnum() or symbol.upper() != symbol:
        raise ValueError("symbol must be uppercase alphanumeric")
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    if year < 2019:
        raise ValueError("year is outside supported archive range")
    filename = f"{symbol}-{interval}-{year}-{month:02d}.zip"
    url = f"{ARCHIVE_BASE}/monthly/klines/{symbol}/{interval}/{filename}"
    request = urllib.request.Request(url, headers={"User-Agent": "NOVARA-QUANT-X/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            archive_bytes = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return []
        raise RuntimeError(f"Binance archive download failed ({exc.code}): {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"Binance archive request failed: {exc}") from exc

    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if not csv_names:
                raise RuntimeError("Archive ZIP contains no CSV file")
            rows = []
            with archive.open(csv_names[0]) as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8")
                for raw_row in csv.reader(text):
                    if not raw_row or raw_row[0].strip().lower() in {"open_time", "open time", "opentime"}:
                        continue
                    rows.append(normalize_kline(raw_row))
            return rows
    except (zipfile.BadZipFile, ValueError, IndexError) as exc:
        raise RuntimeError(f"Invalid Binance archive file: {filename}") from exc


def download_archive_history(
    symbol: str,
    interval: str,
    start: datetime,
    end: datetime,
    directory: str = "data/historical",
) -> Path:
    """Download monthly archive files overlapping [start, end), then merge to CSV."""
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("start and end must be timezone-aware and end must be later")
    rows_by_time = {}
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        for row in download_month(symbol, interval, year, month):
            if int(start.timestamp() * 1000) <= row["open_time"] < int(end.timestamp() * 1000):
                rows_by_time[row["open_time"]] = row
        month += 1
        if month == 13:
            year, month = year + 1, 1
    rows = [rows_by_time[key] for key in sorted(rows_by_time)]
    return save_klines_csv(rows, symbol, interval, directory)

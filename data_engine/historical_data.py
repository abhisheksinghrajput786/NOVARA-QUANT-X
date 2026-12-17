"""Download and persist historical Binance USD-M Futures klines.

Data is saved locally as CSV and is intentionally not committed to Git.
"""
from __future__ import annotations

import csv
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_INTERVALS = {
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M",
}
KLINE_COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_volume", "trade_count",
    "taker_buy_base_volume", "taker_buy_quote_volume", "ignore",
]
CSV_FIELDS = [
    "open_time", "open_time_utc", "open", "high", "low", "close",
    "volume", "close_time", "close_time_utc", "quote_volume",
    "trade_count", "taker_buy_base_volume", "taker_buy_quote_volume",
]


def _utc_text(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).isoformat()


def normalize_kline(row: list[Any]) -> dict[str, Any]:
    """Convert Binance's positional kline response into named CSV fields."""
    if len(row) < 12:
        raise ValueError("Malformed Binance kline row: expected 12 fields")
    open_ms = int(row[0])
    close_ms = int(row[6])
    return {
        "open_time": open_ms,
        "open_time_utc": _utc_text(open_ms),
        "open": str(row[1]),
        "high": str(row[2]),
        "low": str(row[3]),
        "close": str(row[4]),
        "volume": str(row[5]),
        "close_time": close_ms,
        "close_time_utc": _utc_text(close_ms),
        "quote_volume": str(row[7]),
        "trade_count": int(row[8]),
        "taker_buy_base_volume": str(row[9]),
        "taker_buy_quote_volume": str(row[10]),
    }


def download_klines(
    client: Any,
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    page_limit: int = 1500,
    pause_seconds: float = 0.15,
) -> list[dict[str, Any]]:
    """Fetch a bounded date range, paging forward without duplicate candles."""
    if not re.fullmatch(r"[A-Z0-9]{5,30}", symbol):
        raise ValueError("symbol must be an uppercase Binance symbol, e.g. BTCUSDT")
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("end_time_ms must be greater than start_time_ms")
    if not 1 <= page_limit <= 1500:
        raise ValueError("page_limit must be between 1 and 1500")

    rows_by_open_time: dict[int, dict[str, Any]] = {}
    cursor = start_time_ms
    while cursor < end_time_ms:
        query = (
            f"/fapi/v1/klines?symbol={symbol}&interval={interval}"
            f"&startTime={cursor}&endTime={end_time_ms}&limit={page_limit}"
        )
        batch = client._get(query)
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected Binance klines response")
        if not batch:
            break

        for raw in batch:
            candle = normalize_kline(raw)
            if start_time_ms <= candle["open_time"] <= end_time_ms:
                rows_by_open_time[candle["open_time"]] = candle

        last_open_time = int(batch[-1][0])
        next_cursor = last_open_time + 1
        if next_cursor <= cursor:
            raise RuntimeError("Binance pagination did not advance")
        cursor = next_cursor
        if len(batch) < page_limit:
            break
        if pause_seconds > 0:
            time.sleep(pause_seconds)

    return [rows_by_open_time[key] for key in sorted(rows_by_open_time)]


def save_klines_csv(
    rows: list[dict[str, Any]],
    symbol: str,
    interval: str,
    directory: str = "data/historical",
) -> Path:
    """Merge by candle open time, keeping the local CSV sorted and duplicate-free."""
    if not re.fullmatch(r"[A-Z0-9]{5,30}", symbol):
        raise ValueError("Invalid symbol")
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")

    target_dir = Path(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{symbol}_{interval}.csv"

    merged: dict[int, dict[str, Any]] = {}
    if path.exists():
        with path.open("r", newline="", encoding="utf-8") as handle:
            for old in csv.DictReader(handle):
                if old.get("open_time"):
                    merged[int(old["open_time"])] = old
    for row in rows:
        merged[int(row["open_time"])] = row

    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(merged[key] for key in sorted(merged))
    return path

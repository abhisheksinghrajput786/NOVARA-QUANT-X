"""Batch-download completed-month Binance Futures archive data for research symbols."""
from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from data_engine.binance_archive import download_archive_history
from data_engine.historical_data import VALID_INTERVALS

DEFAULT_SYMBOLS = ("BTCUSDT", "ETHUSDT")


def parse_csv_list(\n    value: str, *, pattern: str, label: str, uppercase: bool = True\n) -> list[str]:
    """Parse, validate, and de-duplicate a comma-separated CLI list."""
    items = [\n        item.strip().upper() if uppercase else item.strip()\n        for item in value.split(",") if item.strip()\n    ]
    if not items:
        raise ValueError(f"at least one {label} is required")
    invalid = [item for item in items if not re.fullmatch(pattern, item)]
    if invalid:
        raise ValueError(f"invalid {label}: {', '.join(invalid)}")
    return list(dict.fromkeys(items))


def completed_month_range(now: datetime, months: int) -> tuple[datetime, datetime]:
    """Return [start, end) covering N complete UTC calendar months, excluding current month."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not 1 <= months <= 60:
        raise ValueError("months must be between 1 and 60")
    end = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    month_index = end.year * 12 + end.month - 1 - months
    start_year, start_month_zero = divmod(month_index, 12)
    start = datetime(start_year, start_month_zero + 1, 1, tzinfo=timezone.utc)
    return start, end


def count_rows_in_range(path: Path, start: datetime, end: datetime) -> int:
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return sum(
            1 for row in csv.DictReader(handle)
            if start_ms <= int(row["open_time"]) < end_ms
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Batch-download completed-month Binance USD-M Futures archive candles."
    )
    parser.add_argument(
        "--symbols", default=",".join(DEFAULT_SYMBOLS),
        help="Comma-separated symbols; default: BTCUSDT,ETHUSDT",
    )
    parser.add_argument(
        "--intervals", default="1h",
        help="Comma-separated intervals; default: 1h",
    )
    parser.add_argument(
        "--months", type=int, default=6,
        help="Number of completed UTC calendar months (1-60); default: 6",
    )
    parser.add_argument("--directory", default="data/historical")
    args = parser.parse_args()

    try:
        symbols = parse_csv_list(args.symbols, pattern=r"[A-Z0-9]{5,30}", label="symbols")
        intervals = parse_csv_list(\n            args.intervals, pattern=r"[0-9]+[mhdwM]", label="intervals", uppercase=False\n        )
        unsupported = [item for item in intervals if item not in VALID_INTERVALS]
        if unsupported:
            raise ValueError(f"unsupported intervals: {', '.join(unsupported)}")
        start, end = completed_month_range(datetime.now(timezone.utc), args.months)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"UTC range: [{start.isoformat()}, {end.isoformat()})")
    print(f"Symbols: {', '.join(symbols)}")
    print(f"Intervals: {', '.join(intervals)}")
    print("Only completed calendar months are requested; current month is excluded.")

    failures = []
    total_rows = 0
    for symbol in symbols:
        for interval in intervals:
            try:
                path = download_archive_history(
                    symbol, interval, start, end, directory=args.directory
                )
                count = count_rows_in_range(path, start, end)
                total_rows += count
                print(f"OK {symbol} {interval}: {count} candles -> {path}")
            except Exception as exc:  # keep processing other requested markets
                failures.append((symbol, interval, str(exc)))
                print(f"ERROR {symbol} {interval}: {exc}")

    print(f"Total candles in requested range: {total_rows}")
    if failures:
        print(f"Failed market/interval pairs: {len(failures)}")
        for symbol, interval, reason in failures:
            print(f" - {symbol} {interval}: {reason}")
        raise SystemExit(1)
    if total_rows == 0:
        raise SystemExit("No candles were returned; check archive availability and symbols.")
    print("Done. Data is historical research data, not a live market feed.")


if __name__ == "__main__":
    main()

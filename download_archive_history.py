"""CLI to download historical USD-M Futures candles from Binance's public archive."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from data_engine.binance_archive import download_archive_history
from data_engine.historical_data import VALID_INTERVALS


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Binance USD-M Futures archive candles")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="1h")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    if args.interval not in VALID_INTERVALS:
        parser.error(f"unsupported interval: {args.interval}")
    if not 1 <= args.days <= 3650:
        parser.error("--days must be between 1 and 3650")

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)
    path = download_archive_history(args.symbol.upper(), args.interval, start, end)
    print(f"Archive candles merged into: {path}")
    print("Source: Binance official public USD-M Futures archive.")
    print("Archive files may be delayed; this is historical research data, not live data.")


if __name__ == "__main__":
    main()

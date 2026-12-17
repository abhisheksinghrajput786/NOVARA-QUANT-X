"""CLI for downloading public Binance USD-M Futures historical candles."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from data_engine.binance_public import BinancePublicClient
from data_engine.historical_data import download_klines, save_klines_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Binance Futures historical klines")
    parser.add_argument("--symbol", default="BTCUSDT", help="contract symbol (default: BTCUSDT)")
    parser.add_argument("--interval", default="1h", help="candle interval (default: 1h)")
    parser.add_argument("--days", type=int, default=30, help="lookback days (default: 30)")
    args = parser.parse_args()

    if args.days < 1 or args.days > 3650:
        parser.error("--days must be between 1 and 3650")

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)
    client = BinancePublicClient()
    rows = download_klines(
        client=client,
        symbol=args.symbol.upper(),
        interval=args.interval,
        start_time_ms=int(start.timestamp() * 1000),
        end_time_ms=int(end.timestamp() * 1000),
    )
    path = save_klines_csv(rows, args.symbol.upper(), args.interval)
    print(f"Downloaded {len(rows)} candles for {args.symbol.upper()} ({args.interval}).")
    print(f"CSV saved locally: {path}")
    print("Source: Binance public USD-M Futures API. No API key or live orders used.")


if __name__ == "__main__":
    main()

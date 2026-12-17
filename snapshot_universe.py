"""Create today's UTC point-in-time Binance Futures universe snapshot."""
from __future__ import annotations

import argparse

from config.settings import TOP_UNIVERSE_SIZE
from data_engine.binance_public import BinancePublicClient
from data_engine.universe_history import write_daily_universe_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description="Save today's Top USDT perpetual universe")
    parser.add_argument("--limit", type=int, default=TOP_UNIVERSE_SIZE)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be a positive integer")

    client = BinancePublicClient()
    rows = client.select_top_symbols(limit=args.limit)
    if not rows:
        raise RuntimeError("Binance returned no eligible symbols; refusing to write an empty snapshot")

    path = write_daily_universe_snapshot(rows)
    print(f"Saved {len(rows)} symbols to {path}")
    for rank, row in enumerate(rows, start=1):
        print(f"{rank:02d}. {row['symbol']} | 24h quote volume: {row['quote_volume']}")


if __name__ == "__main__":
    main()

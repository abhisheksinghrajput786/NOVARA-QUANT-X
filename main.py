"""NOVARA QUANT X command-line entry point."""
from __future__ import annotations

import argparse
import json

from data_engine.binance_public import BinancePublicClient


def main() -> None:
    parser = argparse.ArgumentParser(description="NOVARA QUANT X public market scanner")
    parser.add_argument("--limit", type=int, default=10, help="number of symbols to display")
    parser.add_argument("--no-save", action="store_true", help="do not save a local snapshot")
    args = parser.parse_args()

    client = BinancePublicClient()
    symbols = client.select_top_symbols(limit=args.limit)
    print(json.dumps(symbols, indent=2))
    if not args.no_save:
        path = client.save_snapshot(symbols)
        print(f"Snapshot saved: {path}")


if __name__ == "__main__":
    main()

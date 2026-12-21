"""Fetch one public USD-M Futures snapshot and print order-flow diagnostics."""
from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from data_engine.backtesting import load_candles_csv
from data_engine.order_flow import analyze_order_flow


BASE = "https://fapi.binance.com"


def get_json(path: str, params: dict[str, Any], timeout: int = 15) -> Any:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{BASE}{path}?{query}",
        headers={"User-Agent": "NOVARA-QUANT-X/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 451:
            raise RuntimeError(
                "Binance returned HTTP 451. This network/region restriction is not bypassed."
            ) from exc
        raise RuntimeError(f"Binance public endpoint returned HTTP {exc.code}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--input", required=True, help="Local historical OHLCV CSV for candle context")
    parser.add_argument("--trades-limit", type=int, default=500)
    parser.add_argument("--depth-limit", type=int, default=100, choices=(5, 10, 20, 50, 100, 500, 1000))
    parser.add_argument("--oi-period", default="5m", choices=("5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"))
    args = parser.parse_args()

    if not 1 <= args.trades_limit <= 1000:
        parser.error("--trades-limit must be between 1 and 1000")
    symbol = args.symbol.upper()
    book = get_json("/fapi/v1/depth", {"symbol": symbol, "limit": args.depth_limit})
    trades = get_json("/fapi/v1/trades", {"symbol": symbol, "limit": args.trades_limit})
    oi = get_json("/futures/data/openInterestHist", {"symbol": symbol, "period": args.oi_period, "limit": 30})
    funding = get_json("/fapi/v1/fundingRate", {"symbol": symbol, "limit": 10})
    candles = load_candles_csv(args.input)
    report = analyze_order_flow(
        book, trades, candles[-1:],
        open_interest_history=oi,
        funding_history=funding,
    )
    report["symbol"] = symbol
    report["data_sources"] = {
        "order_book": "/fapi/v1/depth",
        "recent_executed_trades": "/fapi/v1/trades",
        "open_interest_history": "/futures/data/openInterestHist",
        "funding_history": "/fapi/v1/fundingRate",
        "candle_context_file": args.input,
        "note": "One-time snapshot, not a continuous synchronized order-book feed.",
    }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

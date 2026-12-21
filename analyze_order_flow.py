"""Fetch a synchronized-enough public USD-M Futures snapshot for order-flow diagnostics."""
from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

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


def parse_klines(raw: list[list[Any]]) -> list[dict[str, Any]]:
    return [{
        "open_time": int(row[0]),
        "open": float(row[1]),
        "high": float(row[2]),
        "low": float(row[3]),
        "close": float(row[4]),
        "volume": float(row[5]),
        "close_time": int(row[6]),
        "quote_volume": float(row[7]),
        "number_of_trades": int(row[8]),
        "taker_buy_base_volume": float(row[9]),
        "taker_buy_quote_volume": float(row[10]),
    } for row in raw]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="1m", choices=("1m", "3m", "5m", "15m", "30m", "1h", "4h"))
    parser.add_argument("--trades-limit", type=int, default=500)
    parser.add_argument("--depth-limit", type=int, default=100, choices=(5, 10, 20, 50, 100, 500, 1000))
    parser.add_argument("--klines-limit", type=int, default=30)
    parser.add_argument("--oi-period", default="5m", choices=("5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"))
    args = parser.parse_args()

    if not 1 <= args.trades_limit <= 1000:
        parser.error("--trades-limit must be between 1 and 1000")
    if not 3 <= args.klines_limit <= 1500:
        parser.error("--klines-limit must be between 3 and 1500")
    symbol = args.symbol.upper()
    book = get_json("/fapi/v1/depth", {"symbol": symbol, "limit": args.depth_limit})
    trades = get_json("/fapi/v1/trades", {"symbol": symbol, "limit": args.trades_limit})
    raw_klines = get_json("/fapi/v1/klines", {
        "symbol": symbol, "interval": args.interval, "limit": args.klines_limit,
    })
    oi = get_json("/futures/data/openInterestHist", {
        "symbol": symbol, "period": args.oi_period, "limit": 30,
    })
    funding = get_json("/fapi/v1/fundingRate", {"symbol": symbol, "limit": 10})
    candles = parse_klines(raw_klines)
    # Exclude the latest potentially-forming candle from completed-candle context.
    completed = candles[:-1]
    report = analyze_order_flow(
        book, trades, completed,
        open_interest_history=oi,
        funding_history=funding,
    )
    report["symbol"] = symbol
    report["data_sources"] = {
        "order_book": "/fapi/v1/depth",
        "recent_executed_trades": "/fapi/v1/trades",
        "completed_candles": f"/fapi/v1/klines ({args.interval})",
        "open_interest_history": "/futures/data/openInterestHist",
        "funding_history": "/fapi/v1/fundingRate",
        "note": "REST snapshot; requests are not perfectly synchronized. Latest forming candle excluded.",
    }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Compact same-market SMA/EMA/RSI comparison with chronological OOS metrics."""
from __future__ import annotations
import argparse
import csv
from pathlib import Path
from typing import Any
from data_engine.backtesting import load_candles_csv
from data_engine.strategy_research import run_research

STRATEGIES = ("sma", "ema", "rsi")
FIELDS = [
    "symbol", "strategy", "in_sample_return_pct", "out_of_sample_return_pct",
    "out_of_sample_max_drawdown_pct", "out_of_sample_trades",
    "out_of_sample_win_rate_pct", "out_of_sample_profit_factor",
    "in_sample_trades", "candles_in_sample", "candles_out_of_sample",
    "initial_equity", "fee_bps", "slippage_bps",
]

def build_comparison(candles: list[dict[str, Any]], *, symbol: str = "UNKNOWN",
                     split_ratio: float = 0.7, initial_equity: float = 1000.0,
                     fee_bps: float = 5.0, slippage_bps: float = 2.0) -> list[dict[str, Any]]:
    """Build one row per baseline; all strategies share data and cost assumptions."""
    research = run_research(candles, split_ratio=split_ratio, initial_equity=initial_equity,
                            fee_bps=fee_bps, slippage_bps=slippage_bps)
    by_key = {(row["strategy"], row["segment"]): row for row in research}
    rows = []
    for strategy in STRATEGIES:
        ins, oos = by_key[(strategy, "in_sample")], by_key[(strategy, "out_of_sample")]
        rows.append({
            "symbol": symbol.upper(), "strategy": strategy,
            "in_sample_return_pct": ins["return_pct"],
            "out_of_sample_return_pct": oos["return_pct"],
            "out_of_sample_max_drawdown_pct": oos["max_drawdown_pct"],
            "out_of_sample_trades": oos["trades"],
            "out_of_sample_win_rate_pct": oos["win_rate_pct"],
            "out_of_sample_profit_factor": oos["profit_factor"],
            "in_sample_trades": ins["trades"],
            "candles_in_sample": ins["candles"],
            "candles_out_of_sample": oos["candles"],
            "initial_equity": initial_equity, "fee_bps": fee_bps,
            "slippage_bps": slippage_bps,
        })
    # Descriptive ordering only; this is not a live strategy selector.
    return sorted(rows, key=lambda row: row["out_of_sample_return_pct"], reverse=True)

def write_comparison(rows: list[dict[str, Any]], path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return destination

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV path")
    parser.add_argument("--symbol", help="Display label; defaults to filename prefix")
    parser.add_argument("--split", type=float, default=0.7)
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--output", help="CSV path; default data/research/SYMBOL_strategy_comparison.csv")
    args = parser.parse_args()
    source = Path(args.input)
    symbol = (args.symbol or source.stem.split("_")[0]).upper()
    try:
        candles = load_candles_csv(source)
        rows = build_comparison(candles, symbol=symbol, split_ratio=args.split,
                                initial_equity=args.initial_equity, fee_bps=args.fee_bps,
                                slippage_bps=args.slippage_bps)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    output = args.output or f"data/research/{symbol}_strategy_comparison.csv"
    saved = write_comparison(rows, output)
    print(f"{symbol}: {len(candles)} historical candles; identical cost assumptions")
    print("Sorted by out-of-sample return (descriptive only; not a trading recommendation).")
    print("STRATEGY  IS_RETURN%  OOS_RETURN%  OOS_DD%  OOS_TRADES  OOS_WIN%  OOS_PF")
    for row in rows:
        pf = row["out_of_sample_profit_factor"]
        pf_text = "inf" if pf == float("inf") else f"{pf:.3f}"
        print(f"{row['strategy'].upper():8} {row['in_sample_return_pct']:10.3f} "
              f"{row['out_of_sample_return_pct']:12.3f} "
              f"{row['out_of_sample_max_drawdown_pct']:8.3f} "
              f"{row['out_of_sample_trades']:11d} "
              f"{row['out_of_sample_win_rate_pct']:9.2f} {pf_text:>8}")
    print(f"CSV saved: {saved}")
    print("Limitations: no Futures funding, liquidation, market impact, or intrabar execution model.")

if __name__ == "__main__":
    main()

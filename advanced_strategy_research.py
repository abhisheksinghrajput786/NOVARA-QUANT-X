"""Compare baseline and advanced OHLCV strategies on chronological IS/OOS data."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from data_engine.advanced_strategies import build_all_targets
from data_engine.backtesting import load_candles_csv
from data_engine.strategy_research import evaluate_targets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--symbol", default="UNKNOWN")
    parser.add_argument("--split", type=float, default=0.7)
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not 0.5 <= args.split <= 0.9:
        parser.error("--split must be between 0.5 and 0.9")
    candles = load_candles_csv(args.input)
    split = int(len(candles) * args.split)
    if split < 70 or len(candles) - split < 10:
        parser.error("need at least 70 in-sample and 10 out-of-sample candles")
    targets = build_all_targets(candles)
    rows = []
    for name, values in targets.items():
        for segment, start, end in (("in_sample", 0, split), ("out_of_sample", split - 1, len(candles))):
            result = evaluate_targets(
                candles, values, start_index=start, end_index=end,
                initial_equity=args.initial_equity, fee_bps=args.fee_bps,
                slippage_bps=args.slippage_bps,
            )
            rows.append({
                "symbol": args.symbol, "strategy": name, "segment": segment,
                "candles": end - start - 1,
                **{k: result[k] for k in (
                    "initial_equity", "final_equity", "return_pct",
                    "max_drawdown_pct", "trades", "win_rate_pct", "profit_factor"
                )},
            })
    destination = Path(args.output or f"data/research/{args.symbol}_advanced_comparison.csv")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{args.symbol}: {len(candles)} candles; {len(targets)} strategies")
    print("STRATEGY                       IS_RETURN%  OOS_RETURN%  OOS_DD%  OOS_TRADES  OOS_WIN%  OOS_PF")
    indexed = {(r["strategy"], r["segment"]): r for r in rows}
    for name in targets:
        ins, oos = indexed[(name, "in_sample")], indexed[(name, "out_of_sample")]
        print(f"{name:30s} {ins['return_pct']:10.3f} {oos['return_pct']:12.3f} "
              f"{oos['max_drawdown_pct']:9.3f} {oos['trades']:11d} "
              f"{oos['win_rate_pct']:9.2f} {oos['profit_factor']:8.3f}")
    print(f"CSV saved: {destination}")
    print("Research only: next-open fills, 1x notional; funding, liquidation, order-book depth,")
    print("true footprint delta, market impact and intrabar execution are not modeled.")


if __name__ == "__main__":
    main()

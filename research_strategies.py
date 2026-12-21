"""Run fixed-baseline research and a cross-market robustness summary."""
import argparse
import csv
import math
from pathlib import Path
from statistics import median

from data_engine.backtesting import load_candles_csv
from data_engine.strategy_research import run_research


def write_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, help="CSV paths, comma-separated")
    parser.add_argument("--symbols", help="Optional comma-separated labels matching inputs")
    parser.add_argument("--split", type=float, default=0.7, help="Chronological in-sample fraction")
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--output-dir", default="data/research")
    args = parser.parse_args()

    inputs = [item.strip() for item in args.inputs.split(",") if item.strip()]
    symbols = ([item.strip().upper() for item in args.symbols.split(",")]
               if args.symbols else [Path(item).stem.split("_")[0].upper() for item in inputs])
    if not inputs or len(inputs) != len(symbols) or len(set(symbols)) != len(symbols):
        parser.error("provide inputs and matching unique symbol labels")

    output_dir = Path(args.output_dir)
    all_rows: list[dict] = []
    failures = 0
    for input_path, symbol in zip(inputs, symbols):
        try:
            candles = load_candles_csv(input_path)
            results = run_research(
                candles, split_ratio=args.split, initial_equity=args.initial_equity,
                fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
            )
            for row in results:
                all_rows.append({"symbol": symbol, **row})
            print(f"{symbol}: {len(candles)} candles, {len(results)} result rows")
        except Exception as exc:
            failures += 1
            print(f"{symbol}: ERROR: {exc}")

    if all_rows:
        fields = ["symbol", "strategy", "segment", "candles", "initial_equity",
                  "final_equity", "return_pct", "max_drawdown_pct", "trades",
                  "win_rate_pct", "profit_factor"]
        write_rows(output_dir / "ALL_MARKETS_strategy_research.csv", fields, all_rows)

        summary = []
        for strategy in ("sma", "ema", "rsi"):
            rows = [row for row in all_rows
                    if row["strategy"] == strategy and row["segment"] == "out_of_sample"]
            if not rows:
                continue
            returns = [float(row["return_pct"]) for row in rows]
            drawdowns = [float(row["max_drawdown_pct"]) for row in rows]
            summary.append({
                "strategy": strategy,
                "symbols_tested": len(rows),
                "positive_symbol_share_pct": sum(value > 0 for value in returns) / len(returns) * 100,
                "median_oos_return_pct": median(returns),
                "median_oos_max_drawdown_pct": median(drawdowns),
                "median_oos_trades": median([int(row["trades"]) for row in rows]),
                "total_oos_trades": sum(int(row["trades"]) for row in rows),
                "fee_bps": args.fee_bps,
                "slippage_bps": args.slippage_bps,
            })
        summary.sort(key=lambda row: (
            row["positive_symbol_share_pct"], row["median_oos_return_pct"],
            -row["median_oos_max_drawdown_pct"],
        ), reverse=True)
        summary_fields = ["strategy", "symbols_tested", "positive_symbol_share_pct",
                          "median_oos_return_pct", "median_oos_max_drawdown_pct",
                          "median_oos_trades", "total_oos_trades", "fee_bps", "slippage_bps"]
        write_rows(output_dir / "ROBUSTNESS_summary.csv", summary_fields, summary)
        print("Cross-market robustness summary (descriptive, not a trading recommendation):")
        for row in summary:
            print(f"  {row['strategy']}: positive markets={row['positive_symbol_share_pct']:.1f}% "
                  f"median OOS return={row['median_oos_return_pct']:.3f}% "
                  f"median DD={row['median_oos_max_drawdown_pct']:.3f}% "
                  f"symbols={row['symbols_tested']}")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

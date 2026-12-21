"""Run fixed-baseline strategy research on saved candle CSV files."""
import argparse
from pathlib import Path

from data_engine.strategy_research import research_csv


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
    if len(inputs) != len(symbols):
        parser.error("--symbols count must match --inputs count")
    failures = 0
    for input_path, symbol in zip(inputs, symbols):
        output = Path(args.output_dir) / f"{symbol}_strategy_research.csv"
        try:
            rows = research_csv(
                input_path, symbol, output, split_ratio=args.split,
                initial_equity=args.initial_equity, fee_bps=args.fee_bps,
                slippage_bps=args.slippage_bps,
            )
            print(f"{symbol}: wrote {len(rows)} strategy/segment rows to {output}")
            for row in rows:
                print(f"  {row['strategy']:>3} {row['segment']:<15} "
                      f"return={row['return_pct']:.3f}% maxDD={row['max_drawdown_pct']:.3f}% "
                      f"trades={row['trades']}")
        except Exception as exc:
            failures += 1
            print(f"{symbol}: ERROR: {exc}")
    if failures or not inputs:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

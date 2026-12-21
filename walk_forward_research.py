"""Run expanding-window walk-forward research on saved OHLCV CSV files."""
import argparse
import csv
from pathlib import Path

from data_engine.backtesting import load_candles_csv
from data_engine.walk_forward import run_walk_forward


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, help="Comma-separated candle CSV paths")
    parser.add_argument("--symbols", help="Comma-separated symbol labels")
    parser.add_argument("--train-candles", type=int, default=120)
    parser.add_argument("--test-candles", type=int, default=48)
    parser.add_argument("--step-candles", type=int)
    parser.add_argument("--min-train-trades", type=int, default=2)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--output-dir", default="data/walk_forward")
    args = parser.parse_args()
    inputs = [value.strip() for value in args.inputs.split(",") if value.strip()]
    symbols = ([value.strip().upper() for value in args.symbols.split(",")]
               if args.symbols else [Path(value).stem.split("_")[0].upper() for value in inputs])
    if not inputs or len(inputs) != len(symbols) or len(set(symbols)) != len(symbols):
        parser.error("inputs and unique symbol labels must have matching lengths")

    rows = []
    errors = 0
    for path, symbol in zip(inputs, symbols):
        try:
            candles = load_candles_csv(path)
            results = run_walk_forward(
                candles, train_candles=args.train_candles,
                test_candles=args.test_candles, step_candles=args.step_candles,
                min_train_trades=args.min_train_trades,
                fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
            )
            rows.extend({"symbol": symbol, **row} for row in results)
            print(f"{symbol}: {len(candles)} candles, {len(results)} OOS folds")
        except Exception as exc:
            errors += 1
            print(f"{symbol}: ERROR: {exc}")
    if rows:
        output = Path(args.output_dir)
        output.mkdir(parents=True, exist_ok=True)
        destination = output / "WALK_FORWARD_OOS.csv"
        fields = ["symbol", "fold", "train_start_index", "train_end_index_exclusive",
                  "test_start_index", "test_end_index_exclusive", "selected_strategy",
                  "selection_reason", "training_score", "test_candles", "test_return_pct",
                  "test_max_drawdown_pct", "test_trades", "test_win_rate_pct"]
        with destination.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        print(f"Walk-forward OOS report: {destination}")
        print("Fold results are sequential simulations, not a profitability guarantee.")
    if errors or not rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Run a continuous stitched walk-forward OOS portfolio simulation."""
import argparse
import csv
from pathlib import Path

from data_engine.backtesting import load_candles_csv
from data_engine.stitched_walk_forward import run_stitched_walk_forward


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--symbol", default="UNKNOWN")
    parser.add_argument("--train-candles", type=int, default=720)
    parser.add_argument("--test-candles", type=int, default=168)
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--min-train-trades", type=int, default=2)
    parser.add_argument("--output-dir", default="data/walk_forward")
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    result = run_stitched_walk_forward(
        candles, train_candles=args.train_candles, test_candles=args.test_candles,
        initial_equity=args.initial_equity, fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps, min_train_trades=args.min_train_trades,
    )
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    prefix = args.symbol.upper()
    summary_path = out / f"{prefix}_STITCHED_SUMMARY.csv"
    folds_path = out / f"{prefix}_STITCHED_FOLDS.csv"
    equity_path = out / f"{prefix}_STITCHED_EQUITY.csv"
    trade_path = out / f"{prefix}_STITCHED_TRADES.csv"
    summary = {"symbol": prefix, **result["summary"]}
    write_csv(summary_path, [summary], list(summary))
    fold_rows = [{"symbol": prefix, **row} for row in result["folds"]]
    write_csv(folds_path, fold_rows, list(fold_rows[0]) if fold_rows else ["symbol", "fold"])
    equity_rows = [{"symbol": prefix, **row} for row in result["equity_curve"]]
    write_csv(equity_path, equity_rows, list(equity_rows[0]) if equity_rows else ["symbol", "index", "open_time", "equity", "event"])
    trade_rows = [{"symbol": prefix, **row} for row in result["trades"]]
    write_csv(trade_path, trade_rows, list(trade_rows[0]) if trade_rows else ["symbol", "exit_open_time", "side", "quantity", "entry_price", "exit_price", "gross_pnl", "entry_fee", "exit_fee", "net_pnl"])

    print(f"{prefix}: {len(candles)} candles; {result['summary']['folds']} contiguous OOS folds")
    for key, value in result["summary"].items():
        print(f"{key}: {value}")
    print(f"Summary: {summary_path}")
    print(f"Folds: {folds_path}")
    print(f"Equity curve: {equity_path}")
    print(f"Trades: {trade_path}")
    selections = {}
    for row in result["folds"]:
        name = row["selected_strategy"]
        selections[name] = selections.get(name, 0) + 1
    print(f"Strategy selections: {selections}")
    print("Each fold records training return, drawdown, trades and score for all six candidates.")
    print("Research only: selects from six candidates using prior training data; one portfolio carries across OOS folds.")
    print("Funding, liquidation, market impact and intrabar execution are not modeled; no live orders.")


if __name__ == "__main__":
    main()

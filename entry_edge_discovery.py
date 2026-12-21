"""Run chronological entry-filter discovery on historical OHLCV data."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.entry_edge_discovery import run_entry_edge_discovery


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--train-lookback", type=int, default=20000)
    parser.add_argument("--test-size", type=int, default=5000)
    parser.add_argument("--target", type=float, default=0.01)
    parser.add_argument("--stop", type=float, default=0.005)
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--min-train-trades", type=int, default=40)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    args = parser.parse_args()
    candles = load_candles_csv(args.input)
    report = run_entry_edge_discovery(
        candles, train_lookback=args.train_lookback, test_size=args.test_size,
        target_pct=args.target, stop_pct=args.stop, horizon=args.horizon,
        min_train_trades=args.min_train_trades, fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps,
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

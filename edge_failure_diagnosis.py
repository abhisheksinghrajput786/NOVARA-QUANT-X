"""Run descriptive entry-edge failure diagnosis on historical OHLCV data."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.edge_failure_diagnosis import run_edge_failure_diagnosis


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--target", type=float, default=0.01)
    parser.add_argument("--stop", type=float, default=0.005)
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--start-index", type=int, default=120)
    parser.add_argument("--max-samples", type=int, default=0,
                        help="Use only the most recent N signals; 0 means all")
    args = parser.parse_args()
    candles = load_candles_csv(args.input)
    report = run_edge_failure_diagnosis(
        candles, target_pct=args.target, stop_pct=args.stop, horizon=args.horizon,
        fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
        start_index=args.start_index, max_samples=args.max_samples,
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

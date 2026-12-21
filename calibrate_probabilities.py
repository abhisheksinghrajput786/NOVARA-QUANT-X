"""Run chronological probability calibration on a historical OHLCV CSV."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.probability_calibration import run_probability_walk_forward_calibration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--start-index", type=int, default=None, help="First test signal index; default is selected from history size")
    parser.add_argument("--lookback", type=int, default=8000)
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--target-pct", type=float, default=0.01)
    parser.add_argument("--stop-pct", type=float, default=0.005)
    parser.add_argument("--min-samples", type=int, default=100)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--include-records", action="store_true", help="Include each evaluated signal in JSON output")
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    result = run_probability_walk_forward_calibration(
        candles, start_index=args.start_index, lookback=args.lookback,
        horizon=args.horizon, target_pct=args.target_pct, stop_pct=args.stop_pct,
        min_samples=args.min_samples, fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
    )
    if not args.include_records:
        for side in ("LONG", "SHORT"):
            result[side].pop("records", None)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

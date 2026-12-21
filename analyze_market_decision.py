"""Print research-only psychology and TP-before-SL probability diagnostics."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.decision_analysis import analyze_both_sides, analyze_trade_decision


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--side", required=True, choices=("LONG", "SHORT", "BOTH"))
    parser.add_argument("--index", type=int, default=-1, help="Signal candle index; default latest candle")
    parser.add_argument("--target-pct", type=float, default=0.01)
    parser.add_argument("--stop-pct", type=float, default=0.005)
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--lookback", type=int, default=2000)
    parser.add_argument("--min-samples", type=int, default=100)
    parser.add_argument("--min-probability-lower-bound", type=float, default=0.50)
    parser.add_argument("--fee-bps", type=float, default=5.0, help="Estimated fee per side in basis points")
    parser.add_argument("--slippage-bps", type=float, default=2.0, help="Estimated adverse slippage per side in basis points")
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    index = args.index if args.index >= 0 else len(candles) + args.index
    options = dict(
        target_pct=args.target_pct, stop_pct=args.stop_pct,
        horizon=args.horizon, lookback=args.lookback, min_samples=args.min_samples,
        min_probability_lower_bound=args.min_probability_lower_bound,
        fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
    )
    result = (
        analyze_both_sides(candles, index, **options)
        if args.side == "BOTH"
        else analyze_trade_decision(candles, index, args.side, **options)
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

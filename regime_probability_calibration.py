"""Run regime-conditioned chronological probability calibration."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.regime_probability_calibration import run_regime_probability_calibration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--start-index", type=int, default=None)
    parser.add_argument("--lookback", type=int, default=8000)
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--target-pct", type=float, default=0.01)
    parser.add_argument("--stop-pct", type=float, default=0.005)
    parser.add_argument("--min-samples", type=int, default=100)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--ema-period", type=int, default=50)
    parser.add_argument("--slope-lookback", type=int, default=10)
    parser.add_argument("--trend-threshold-pct", type=float, default=0.5)
    parser.add_argument("--volatility-period", type=int, default=20)
    parser.add_argument("--volatility-history", type=int, default=100)
    args = parser.parse_args()
    candles = load_candles_csv(args.input)
    report = run_regime_probability_calibration(
        candles, start_index=args.start_index, lookback=args.lookback,
        horizon=args.horizon, target_pct=args.target_pct, stop_pct=args.stop_pct,
        min_samples=args.min_samples, fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps, ema_period=args.ema_period,
        slope_lookback=args.slope_lookback,
        trend_threshold_pct=args.trend_threshold_pct,
        volatility_period=args.volatility_period,
        volatility_history=args.volatility_history,
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

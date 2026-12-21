"""Create market-regime labels and strategy-by-regime research CSVs."""
import argparse
import csv
from pathlib import Path

from data_engine.backtesting import load_candles_csv
from data_engine.market_regimes import regime_strategy_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, help="CSV paths, comma-separated")
    parser.add_argument("--symbols", help="Optional comma-separated labels matching inputs")
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--ema-period", type=int, default=50)
    parser.add_argument("--slope-lookback", type=int, default=10)
    parser.add_argument("--trend-threshold-pct", type=float, default=0.5)
    parser.add_argument("--volatility-period", type=int, default=20)
    parser.add_argument("--volatility-history", type=int, default=100)
    parser.add_argument("--output-dir", default="data/regime_research")
    args = parser.parse_args()

    inputs = [item.strip() for item in args.inputs.split(",") if item.strip()]
    symbols = ([item.strip().upper() for item in args.symbols.split(",")]
               if args.symbols else [Path(item).stem.split("_")[0].upper() for item in inputs])
    if not inputs or len(inputs) != len(symbols) or len(set(symbols)) != len(symbols):
        parser.error("provide inputs and matching unique symbol labels")

    all_rows = []
    failures = 0
    for path, symbol in zip(inputs, symbols):
        try:
            candles = load_candles_csv(path)
            rows = regime_strategy_report(
                candles, symbol=symbol, fee_bps=args.fee_bps,
                slippage_bps=args.slippage_bps, ema_period=args.ema_period,
                slope_lookback=args.slope_lookback,
                trend_threshold_pct=args.trend_threshold_pct,
                volatility_period=args.volatility_period,
                volatility_history=args.volatility_history,
            )
            all_rows.extend(rows)
            print(f"{symbol}: {len(candles)} candles, {len(rows)} strategy/regime rows")
        except Exception as exc:
            failures += 1
            print(f"{symbol}: ERROR: {exc}")

    if all_rows:
        output = Path(args.output_dir)
        output.mkdir(parents=True, exist_ok=True)
        report = output / "STRATEGY_BY_MARKET_REGIME.csv"
        fields = ["symbol", "strategy", "regime", "intervals", "positive_interval_pct",
                  "compounded_return_pct", "max_drawdown_pct", "fee_bps", "slippage_bps"]
        with report.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(all_rows)
        print(f"Regime-conditioned report: {report}")
        print("Descriptive diagnostics only; no automatic strategy switching.")
    if failures or not all_rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

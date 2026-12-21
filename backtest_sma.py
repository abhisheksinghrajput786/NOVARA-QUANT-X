"""CLI for the research-only SMA crossover backtester."""
from __future__ import annotations

import argparse
import math

from data_engine.backtesting import load_candles_csv, run_sma_backtest, write_backtest_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest SMA crossover on saved OHLCV candles")
    parser.add_argument("--input", required=True, help="Path to SYMBOL_INTERVAL.csv")
    parser.add_argument("--symbol", default="BTCUSDT", help="Output filename symbol")
    parser.add_argument("--fast", type=int, default=20)
    parser.add_argument("--slow", type=int, default=50)
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0, help="Fee per side in basis points")
    parser.add_argument("--slippage-bps", type=float, default=2.0, help="Adverse slippage per side in basis points")
    parser.add_argument("--long-only", action="store_true", help="Disable short entries")
    parser.add_argument("--output-dir", default="data/backtests")
    args = parser.parse_args()

    if args.fast < 1 or args.slow <= args.fast:
        parser.error("--fast and --slow must satisfy 1 <= fast < slow")
    if args.initial_equity <= 0:
        parser.error("--initial-equity must be positive")
    if not 0 <= args.fee_bps < 10000 or not 0 <= args.slippage_bps < 10000:
        parser.error("fee and slippage bps must be between 0 and 10000")

    candles = load_candles_csv(args.input)
    result = run_sma_backtest(
        candles,
        fast_period=args.fast,
        slow_period=args.slow,
        initial_equity=args.initial_equity,
        fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps,
        allow_short=not args.long_only,
    )
    summary_path, trades_path = write_backtest_outputs(result, args.output_dir, args.symbol.upper())

    print("NOVARA QUANT X — HISTORICAL BACKTEST (research only)")
    print(f"Candles: {result['candles']}")
    print(f"Strategy: SMA {args.fast}/{args.slow} | {'long-only' if args.long_only else 'long/short'}")
    print(f"Initial equity: {result['initial_equity']:.2f}")
    print(f"Final equity: {result['final_equity']:.2f}")
    print(f"Net profit: {result['net_profit']:.2f}")
    print(f"Total return: {result['total_return_pct']:.2f}%")
    print(f"Maximum drawdown: {result['max_drawdown_pct']:.2f}%")
    print(f"Trades: {result['trade_count']}")
    print(f"Win rate: {result['win_rate_pct']:.2f}%")
    pf = result["profit_factor"]
    print(f"Profit factor: {'infinite' if math.isinf(pf) else f'{pf:.3f}'}")
    print(f"Summary: {summary_path}")
    print(f"Trades: {trades_path}")
    print("Not included: funding, liquidation, market impact beyond fixed slippage, and intra-candle stops.")
    print("No live orders are placed. Past performance does not predict future results.")


if __name__ == "__main__":
    main()

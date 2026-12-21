"""Run an offline historical paper-trading replay; no exchange connection."""
import argparse

from data_engine.backtesting import load_candles_csv
from data_engine.paper_trading import run_paper_simulation, write_paper_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--symbol", default="MARKET")
    parser.add_argument("--strategy", choices=("sma", "ema", "rsi"), default="sma")
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--stop-distance-pct", type=float, default=1.0,
                        help="Sizing assumption only; no stop order is simulated")
    parser.add_argument("--risk-per-trade-pct", type=float, default=0.5)
    parser.add_argument("--max-daily-loss-pct", type=float, default=2.0)
    parser.add_argument("--max-drawdown-pct", type=float, default=10.0)
    parser.add_argument("--max-consecutive-losses", type=int, default=3)
    parser.add_argument("--max-notional-multiple", type=float, default=1.0)
    parser.add_argument("--output-dir", default="data/paper_trading")
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    result = run_paper_simulation(
        candles, strategy=args.strategy, initial_equity=args.initial_equity,
        fee_bps=args.fee_bps, slippage_bps=args.slippage_bps,
        stop_distance_pct=args.stop_distance_pct,
        risk_per_trade_pct=args.risk_per_trade_pct,
        max_daily_loss_pct=args.max_daily_loss_pct,
        max_drawdown_pct=args.max_drawdown_pct,
        max_consecutive_losses=args.max_consecutive_losses,
        max_notional_multiple=args.max_notional_multiple,
    )
    summary, trades, equity = write_paper_outputs(result, args.output_dir, args.symbol.upper())
    print(f"{args.symbol.upper()} {args.strategy.upper()} historical paper replay")
    print(f"Equity: {result['initial_equity']:.2f} -> {result['final_equity']:.2f}")
    print(f"Return: {result['return_pct']:.4f}% | Max drawdown: {result['max_drawdown_pct']:.4f}%")
    print(f"Trades: {result['trade_count']} | Blocked entries: {result['blocked_entries']}")
    print("Funding included: NO | Stop orders simulated: NO | Live orders: NEVER")
    print(f"Reports: {summary}, {trades}, {equity}")


if __name__ == "__main__":
    main()

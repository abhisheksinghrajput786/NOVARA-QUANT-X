"""Chronological fixed-rule OOS test for SMA 20/50 long-only.

No parameter optimization is performed. Each non-overlapping test fold is
simulated independently, starting flat and liquidating at its final close.
Research only; no orders are placed.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

from data_engine.backtesting import load_candles_csv
from data_engine.strategy_research import evaluate_targets, sma


def run_fixed_sma_long_only_oos(
    candles: list[dict[str, Any]], *, warmup_candles: int = 20_000,
    test_candles: int = 5_000, fee_bps: float = 5.0,
    slippage_bps: float = 2.0, initial_equity: float = 1_000.0,
) -> list[dict[str, Any]]:
    """Evaluate fixed SMA(20/50) long-only on consecutive unseen test blocks."""
    if warmup_candles < 52 or test_candles < 2:
        raise ValueError("warmup_candles must be >= 52 and test_candles >= 2")
    if not 0 <= fee_bps < 10_000 or not 0 <= slippage_bps < 10_000:
        raise ValueError("fee_bps and slippage_bps must be in [0, 10000)")
    if len(candles) < warmup_candles + 2:
        raise ValueError("not enough candles for warmup and OOS evaluation")

    closes = [float(row["close"]) for row in candles]
    fast, slow = sma(closes, 20), sma(closes, 50)
    # Long when SMA20 > SMA50; otherwise flat. No short exposure.
    targets = [
        None if a is None or b is None else (1 if a > b else 0)
        for a, b in zip(fast, slow)
    ]

    rows: list[dict[str, Any]] = []
    fold, start = 0, warmup_candles
    while start < len(candles):
        end = min(start + test_candles, len(candles))
        if end - start < 2:
            break
        result = evaluate_targets(
            candles, targets, start_index=start - 1, end_index=end,
            initial_equity=initial_equity, fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )
        fold += 1
        rows.append({
            "fold": fold,
            "test_start_index": start,
            "test_end_index_exclusive": end,
            "test_start_utc_ms": candles[start]["open_time"],
            "test_end_utc_ms": candles[end - 1]["open_time"],
            "test_candles": end - start,
            "test_return_pct": result["return_pct"],
            "test_max_drawdown_pct": result["max_drawdown_pct"],
            "test_trades": result["trades"],
            "test_win_rate_pct": result["win_rate_pct"],
            "test_profit_factor": result["profit_factor"],
            "test_final_equity": result["final_equity"],
            "test_net_pnl": result["net_pnl"],
            "test_gross_pnl": result["total_gross_pnl"],
            "test_gross_profit": result["gross_profit"],
            "test_gross_loss": result["gross_loss"],
            "test_total_fees": result["total_fees"],
        })
        start = end
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Continuous 1h OHLCV CSV")
    parser.add_argument("--warmup-candles", type=int, default=20_000)
    parser.add_argument("--test-candles", type=int, default=5_000)
    parser.add_argument("--fee-bps", type=float, default=5.0, help="Fee per side")
    parser.add_argument("--slippage-bps", type=float, default=2.0, help="Slippage per side")
    parser.add_argument("--initial-equity", type=float, default=1_000.0)
    parser.add_argument("--output", default="data/backtests/sma_long_only_oos.csv")
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    rows = run_fixed_sma_long_only_oos(
        candles, warmup_candles=args.warmup_candles,
        test_candles=args.test_candles, fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps, initial_equity=args.initial_equity,
    )
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    positive = sum(row["test_return_pct"] > 0 for row in rows)
    print("NOVARA QUANT X — FIXED SMA 20/50 LONG-ONLY OOS (research only)")
    print(f"Candles: {len(candles)} | warmup: {args.warmup_candles}")
    print(f"Non-overlapping OOS folds: {len(rows)} | positive folds: {positive}")
    for row in rows:
        print(
            f"Fold {row['fold']}: candles={row['test_candles']} "
            f"return={row['test_return_pct']:.3f}% "
            f"maxDD={row['test_max_drawdown_pct']:.3f}% "
            f"trades={row['test_trades']} PF={row['test_profit_factor']:.3f} "
            f"netPnL={row['test_net_pnl']:.2f} fees={row['test_total_fees']:.2f}"
        )
    print(f"Report: {destination}")
    print("Each fold starts flat and is liquidated at its final close; fold returns are not compounded.")
    print("Fixed rules; no optimization. Historical research only, not a profitability guarantee.")


if __name__ == "__main__":
    main()

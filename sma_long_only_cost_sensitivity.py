"""Fixed SMA 20/50 long-only transaction-cost sensitivity (research only).

Runs the same unchanged strategy and chronological OOS folds at several
predeclared fee/slippage assumptions. No parameter optimization or orders.
Each fold is an independent account; aggregate return is net PnL divided by
the sum of each fold's initial equity, not a compounded portfolio return.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from data_engine.backtesting import load_candles_csv
from sma_long_only_oos import run_fixed_sma_long_only_oos


# Fee and slippage are basis points PER SIDE. The 5/2 row is the prior baseline.
COST_SCENARIOS = (
    (0.0, 0.0),
    (2.5, 1.0),
    (5.0, 2.0),
    (7.5, 3.0),
    (10.0, 5.0),
)


def run_cost_sensitivity(
    candles: list[dict], *, warmup_candles: int = 20_000,
    test_candles: int = 5_000, initial_equity: float = 1_000.0,
    scenarios: tuple[tuple[float, float], ...] = COST_SCENARIOS,
) -> list[dict]:
    """Return one reconciled aggregate row per fee/slippage scenario."""
    if not scenarios:
        raise ValueError("at least one cost scenario is required")
    output = []
    for fee_bps, slippage_bps in scenarios:
        folds = run_fixed_sma_long_only_oos(
            candles, warmup_candles=warmup_candles,
            test_candles=test_candles, fee_bps=fee_bps,
            slippage_bps=slippage_bps, initial_equity=initial_equity,
        )
        total_gross = sum(float(row["test_gross_pnl"]) for row in folds)
        total_fees = sum(float(row["test_total_fees"]) for row in folds)
        total_net = sum(float(row["test_net_pnl"]) for row in folds)
        total_initial = initial_equity * len(folds)
        output.append({
            "fee_bps_per_side": fee_bps,
            "slippage_bps_per_side": slippage_bps,
            "folds": len(folds),
            "positive_folds": sum(float(row["test_net_pnl"]) > 0 for row in folds),
            "trades": sum(int(row["test_trades"]) for row in folds),
            "total_initial_equity": total_initial,
            "total_gross_pnl_after_slippage": total_gross,
            "total_fees": total_fees,
            "total_net_pnl": total_net,
            "aggregate_return_pct_on_sum_initial_equity": (
                total_net / total_initial * 100 if total_initial else 0.0
            ),
            "reconciliation_error": total_gross - total_fees - total_net,
        })
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Continuous 1h OHLCV CSV")
    parser.add_argument("--warmup-candles", type=int, default=20_000)
    parser.add_argument("--test-candles", type=int, default=5_000)
    parser.add_argument("--initial-equity", type=float, default=1_000.0)
    parser.add_argument(
        "--output", default="data/backtests/sma_long_only_cost_sensitivity.csv"
    )
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    rows = run_cost_sensitivity(
        candles, warmup_candles=args.warmup_candles,
        test_candles=args.test_candles, initial_equity=args.initial_equity,
    )
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print("NOVARA QUANT X — SMA 20/50 LONG-ONLY COST SENSITIVITY (research only)")
    print(f"Candles: {len(candles)} | OOS folds per scenario: {rows[0]['folds']}")
    print("Fee/slippage are per-side basis points; strategy rules are unchanged.")
    for row in rows:
        print(
            f"fee={row['fee_bps_per_side']:g}bps slip={row['slippage_bps_per_side']:g}bps "
            f"netPnL={row['total_net_pnl']:.2f} fees={row['total_fees']:.2f} "
            f"positiveFolds={row['positive_folds']}/{row['folds']} "
            f"trades={row['trades']} aggregateReturn="
            f"{row['aggregate_return_pct_on_sum_initial_equity']:.3f}% "
            f"reconciliationError={row['reconciliation_error']:.8f}"
        )
    print(f"Report: {destination}")
    print("Each fold starts with separate initial equity; aggregate return is not compounded.")
    print("Sensitivity analysis only; no parameter optimization and no live orders.")


if __name__ == "__main__":
    main()

"""Break-even transaction-cost estimates for fixed SMA 20/50 long-only OOS.

The strategy and folds remain unchanged. Finds cost levels where summed
independent-fold net PnL crosses zero using bisection. This is a diagnostic,
not an optimized strategy or a prediction of executable costs.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Callable

from data_engine.backtesting import load_candles_csv
from sma_long_only_oos import run_fixed_sma_long_only_oos


def _total_net(
    candles: list[dict], fee_bps: float, slippage_bps: float, *,
    warmup_candles: int, test_candles: int, initial_equity: float,
) -> float:
    folds = run_fixed_sma_long_only_oos(
        candles, warmup_candles=warmup_candles, test_candles=test_candles,
        fee_bps=fee_bps, slippage_bps=slippage_bps,
        initial_equity=initial_equity,
    )
    return sum(float(row["test_net_pnl"]) for row in folds)


def _bisect_zero(fn: Callable[[float], float], *, low: float = 0.0,
                 high: float = 100.0, iterations: int = 45) -> dict:
    low_value, high_value = fn(low), fn(high)
    if low_value == 0:
        return {"status": "BREAK_EVEN_AT_ZERO", "cost_bps": low, "net_pnl": low_value}
    if low_value * high_value > 0:
        return {
            "status": "NO_CROSSING_IN_SEARCH_RANGE",
            "cost_bps": None,
            "net_pnl_at_low": low_value,
            "net_pnl_at_high": high_value,
            "search_low_bps": low,
            "search_high_bps": high,
        }
    for _ in range(iterations):
        mid = (low + high) / 2
        mid_value = fn(mid)
        if abs(mid_value) < 1e-9:
            low = high = mid
            low_value = high_value = mid_value
            break
        if low_value * mid_value > 0:
            low, low_value = mid, mid_value
        else:
            high, high_value = mid, mid_value
    root = (low + high) / 2
    return {
        "status": "BREAK_EVEN_FOUND",
        "cost_bps": root,
        "net_pnl": fn(root),
        "search_low_bps": 0.0,
        "search_high_bps": 100.0,
    }


def find_break_even_costs(
    candles: list[dict], *, warmup_candles: int = 20_000,
    test_candles: int = 5_000, initial_equity: float = 1_000.0,
    max_cost_bps: float = 100.0, iterations: int = 45,
) -> list[dict]:
    """Find roots for combined 5:2 costs, fee-only, and slippage-only."""
    if max_cost_bps <= 0 or iterations < 1:
        raise ValueError("max_cost_bps must be positive and iterations >= 1")

    common = {
        "warmup_candles": warmup_candles,
        "test_candles": test_candles,
        "initial_equity": initial_equity,
    }
    definitions = (
        ("combined_5_to_2_fee_slippage_scale", lambda x: (5.0 * x, 2.0 * x), "scale"),
        ("fee_only_at_2bps_slippage", lambda x: (x, 2.0), "fee"),
        ("slippage_only_at_5bps_fee", lambda x: (5.0, x), "slippage"),
    )
    rows = []
    for name, costs, axis in definitions:
        def objective(x: float) -> float:
            fee, slip = costs(x)
            return _total_net(candles, fee, slip, **common)

        result = _bisect_zero(
            objective, low=0.0, high=max_cost_bps, iterations=iterations,
        )
        root = result.get("cost_bps")
        if root is None:
            fee = slip = None
        else:
            fee, slip = costs(float(root))
        rows.append({
            "scenario": name,
            "status": result["status"],
            "break_even_axis_bps": root,
            "fee_bps_per_side_at_break_even": fee,
            "slippage_bps_per_side_at_break_even": slip,
            "net_pnl_at_break_even": result.get("net_pnl"),
            "net_pnl_at_zero_axis": objective(0.0),
            "net_pnl_at_max_search_axis": objective(max_cost_bps),
            "max_search_axis_bps": max_cost_bps,
            "iterations": iterations,
        })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Continuous 1h OHLCV CSV")
    parser.add_argument("--warmup-candles", type=int, default=20_000)
    parser.add_argument("--test-candles", type=int, default=5_000)
    parser.add_argument("--initial-equity", type=float, default=1_000.0)
    parser.add_argument("--max-cost-bps", type=float, default=100.0)
    parser.add_argument("--iterations", type=int, default=45)
    parser.add_argument(
        "--output", default="data/backtests/sma_long_only_break_even_costs.csv"
    )
    args = parser.parse_args()

    candles = load_candles_csv(args.input)
    rows = find_break_even_costs(
        candles, warmup_candles=args.warmup_candles,
        test_candles=args.test_candles, initial_equity=args.initial_equity,
        max_cost_bps=args.max_cost_bps, iterations=args.iterations,
    )
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print("NOVARA QUANT X — SMA 20/50 BREAK-EVEN COST ANALYSIS (research only)")
    print(f"Candles: {len(candles)} | max search axis: {args.max_cost_bps:g} bps")
    for row in rows:
        if row["status"] == "BREAK_EVEN_FOUND":
            print(
                f"{row['scenario']}: breakEvenAxis={row['break_even_axis_bps']:.6f}bps "
                f"fee={row['fee_bps_per_side_at_break_even']:.6f}bps/side "
                f"slippage={row['slippage_bps_per_side_at_break_even']:.6f}bps/side "
                f"netPnL={row['net_pnl_at_break_even']:.8f}"
            )
        else:
            print(
                f"{row['scenario']}: {row['status']} "
                f"netAtZero={row['net_pnl_at_zero_axis']:.2f} "
                f"netAtMax={row['net_pnl_at_max_search_axis']:.2f}"
            )
    print(f"Report: {destination}")
    print("Each fold is an independent account; summed net PnL is not compounded.")
    print("Break-even estimates are historical model outputs, not guaranteed executable limits.")


if __name__ == "__main__":
    main()

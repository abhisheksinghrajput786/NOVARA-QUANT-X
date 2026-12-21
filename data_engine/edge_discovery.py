"""Nested chronological TP/SL/horizon discovery with conservative OOS evaluation.

At each fold, candidate parameters are evaluated only on completed outcomes
strictly before the fold. The candidate with the strongest positive 95% lower
confidence bound on mean net trade return is selected. If none qualifies, the
fold stays flat (NO_TRADE). Test signals and their maximum-horizon outcome
windows do not overlap.

Research only: no forecasting, exchange orders, or execution.
"""
from __future__ import annotations

import math
from typing import Any, Iterable


def _outcome(
    candles: list[dict[str, Any]], index: int, side: str,
    target_pct: float, stop_pct: float, horizon: int,
) -> bool | None:
    entry = float(candles[index]["close"])
    if entry <= 0:
        return None
    target = entry * (1 + target_pct if side == "LONG" else 1 - target_pct)
    stop = entry * (1 - stop_pct if side == "LONG" else 1 + stop_pct)
    for candle in candles[index + 1:index + horizon + 1]:
        high, low = float(candle["high"]), float(candle["low"])
        hit_target = high >= target if side == "LONG" else low <= target
        hit_stop = low <= stop if side == "LONG" else high >= stop
        if hit_stop:  # Conservative same-candle tie break.
            return False
        if hit_target:
            return True
    return None


def _net_return_pct(
    won: bool, target_pct: float, stop_pct: float, cost_pct: float,
) -> float:
    return target_pct * 100 - cost_pct if won else -(stop_pct * 100 + cost_pct)


def _stats(returns: list[float]) -> dict[str, Any]:
    n = len(returns)
    if not n:
        return {
            "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
            "average_net_return_pct": None, "std_error_pct": None,
            "lower_confidence_bound_net_pct": None,
        }
    wins = sum(value > 0 for value in returns)
    mean = sum(returns) / n
    variance = sum((value - mean) ** 2 for value in returns) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(variance / n)
    return {
        "trades": n, "wins": wins, "losses": n - wins,
        "win_rate_pct": wins / n * 100,
        "average_net_return_pct": mean,
        "std_error_pct": se,
        "lower_confidence_bound_net_pct": mean - 1.96 * se,
    }


def _portfolio_stats(records: list[dict[str, Any]], cost_pct: float) -> dict[str, Any]:
    returns = [
        _net_return_pct(
            bool(row["won"]), float(row["target_pct"]),
            float(row["stop_pct"]), cost_pct,
        ) for row in records
    ]
    base = _stats(returns)
    equity = peak = 1.0
    max_drawdown = 0.0
    gross_wins = gross_losses = 0.0
    for value in returns:
        equity *= max(0.0, 1.0 + value / 100.0)
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)
        if value > 0:
            gross_wins += value
        elif value < 0:
            gross_losses += abs(value)
    base.update({
        "compounded_return_pct": (equity - 1.0) * 100,
        "max_drawdown_pct": max_drawdown * 100,
        "profit_factor": gross_wins / gross_losses if gross_losses else None,
        "round_trip_cost_pct": cost_pct,
    })
    return base


def _candidate_stats(
    candles: list[dict[str, Any]], indices: Iterable[int], side: str,
    target_pct: float, stop_pct: float, horizon: int, cost_pct: float,
) -> tuple[list[float], int]:
    returns: list[float] = []
    unresolved = 0
    for index in indices:
        won = _outcome(candles, index, side, target_pct, stop_pct, horizon)
        if won is None:
            unresolved += 1
        else:
            returns.append(_net_return_pct(won, target_pct, stop_pct, cost_pct))
    return returns, unresolved


def run_walk_forward_edge_discovery(
    candles: list[dict[str, Any]], *,
    train_lookback: int = 20000,
    test_size: int = 5000,
    targets: tuple[float, ...] = (0.005, 0.0075, 0.01, 0.015, 0.02),
    stops: tuple[float, ...] = (0.003, 0.005, 0.0075, 0.01),
    horizons: tuple[int, ...] = (6, 12, 24, 48),
    min_train_trades: int = 40,
    fee_bps: float = 5.0,
    slippage_bps: float = 2.0,
) -> dict[str, Any]:
    """Select TP/SL/horizon on prior data and evaluate only on the next fold."""
    if train_lookback < 100 or test_size < 100 or min_train_trades < 2:
        raise ValueError("train_lookback/test_size must be >=100 and min_train_trades >=2")
    if not targets or not stops or not horizons:
        raise ValueError("target, stop, and horizon grids must not be empty")
    if any(not 0 < value < 1 or not math.isfinite(value) for value in (*targets, *stops)):
        raise ValueError("target and stop values must be finite fractions between 0 and 1")
    if any(not isinstance(value, int) or value < 1 for value in horizons):
        raise ValueError("horizons must be positive integers")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fees and slippage must be non-negative")
    if len(candles) <= train_lookback + max(horizons) + 100:
        raise ValueError("not enough candles for at least one train/test fold")
    for index, candle in enumerate(candles):
        values = [float(candle[key]) for key in ("high", "low", "close")]
        if not all(math.isfinite(value) and value > 0 for value in values):
            raise ValueError(f"invalid OHLC price at candle index {index}")
        if values[0] < values[1]:
            raise ValueError(f"high is below low at candle index {index}")

    max_horizon = max(horizons)
    stride = max_horizon  # Non-overlap even for the longest candidate horizon.
    base_cost_pct = 2.0 * (fee_bps + slippage_bps) / 100.0
    signal_limit = len(candles) - max_horizon
    cost_multipliers = (0.5, 1.0, 1.5, 2.0)
    sides: dict[str, Any] = {}

    for side in ("LONG", "SHORT"):
        fold_reports: list[dict[str, Any]] = []
        oos_records: list[dict[str, Any]] = []
        test_start = train_lookback
        fold_number = 0
        while test_start + max_horizon < signal_limit:
            fold_number += 1
            test_end = min(test_start + test_size, signal_limit)
            train_start = max(0, test_start - train_lookback)
            train_indices = range(train_start, test_start - max_horizon, stride)
            test_indices = range(test_start, test_end - max_horizon, stride)
            candidate_rows: list[dict[str, Any]] = []

            for target in targets:
                for stop in stops:
                    for horizon in horizons:
                        train_returns, unresolved = _candidate_stats(
                            candles, train_indices, side, target, stop,
                            horizon, base_cost_pct,
                        )
                        stats = _stats(train_returns)
                        candidate_rows.append({
                            "target_pct": target,
                            "stop_pct": stop,
                            "horizon_candles": horizon,
                            **stats,
                            "unresolved_training_windows": unresolved,
                        })

            eligible = [
                row for row in candidate_rows
                if row["trades"] >= min_train_trades
                and row["lower_confidence_bound_net_pct"] is not None
                and row["lower_confidence_bound_net_pct"] > 0
            ]
            eligible.sort(
                key=lambda row: (
                    row["lower_confidence_bound_net_pct"],
                    row["average_net_return_pct"],
                    row["trades"],
                ),
                reverse=True,
            )
            selected = eligible[0] if eligible else None
            test_records: list[dict[str, Any]] = []
            if selected is not None:
                for index in test_indices:
                    won = _outcome(
                        candles, index, side, selected["target_pct"],
                        selected["stop_pct"], selected["horizon_candles"],
                    )
                    if won is None:
                        continue
                    record = {
                        "fold": fold_number,
                        "signal_index": index,
                        "won": won,
                        "target_pct": selected["target_pct"],
                        "stop_pct": selected["stop_pct"],
                        "horizon_candles": selected["horizon_candles"],
                    }
                    test_records.append(record)
                    oos_records.append(record)

            diagnostic_candidates = sorted(
                candidate_rows,
                key=lambda row: (
                    row["lower_confidence_bound_net_pct"]
                    if row["lower_confidence_bound_net_pct"] is not None else float("-inf"),
                    row["average_net_return_pct"]
                    if row["average_net_return_pct"] is not None else float("-inf"),
                    row["trades"],
                ),
                reverse=True,
            )
            fold_reports.append({
                "fold": fold_number,
                "training_signal_range": [train_start, test_start - max_horizon - 1],
                "test_signal_range": [test_start, test_end - max_horizon - 1],
                "training_candidates": len(candidate_rows),
                "eligible_candidates": len(eligible),
                "selection": selected or {"status": "NO_TRADE"},
                "test": _portfolio_stats(test_records, base_cost_pct),
                "unresolved_test_windows": (
                    max(0, len(test_indices) - len(test_records))
                    if selected is not None else 0
                ),
                # Show the strongest candidates even when none passes the
                # strict eligibility rule, so NO_TRADE is auditable.
                "top_training_candidates": diagnostic_candidates[:5],
                "top_eligible_candidates": eligible[:5],
            })
            test_start = test_end

        sensitivity = {}
        for multiplier in cost_multipliers:
            sensitivity[f"{multiplier:.1f}x"] = _portfolio_stats(
                oos_records, base_cost_pct * multiplier
            )
        sides[side] = {
            "folds": fold_reports,
            "out_of_sample": _portfolio_stats(oos_records, base_cost_pct),
            "cost_sensitivity": sensitivity,
            "selected_parameter_counts": {
                f"TP={target:g}|SL={stop:g}|H={horizon}": sum(
                    1 for fold in fold_reports
                    if fold["selection"].get("target_pct") == target
                    and fold["selection"].get("stop_pct") == stop
                    and fold["selection"].get("horizon_candles") == horizon
                )
                for target in targets for stop in stops for horizon in horizons
            },
            "no_trade_folds": sum(
                fold["selection"].get("status") == "NO_TRADE"
                for fold in fold_reports
            ),
        }

    return {
        "evaluation": "nested_chronological_tp_sl_horizon_selection",
        "candles": len(candles),
        "train_lookback_candles": train_lookback,
        "test_fold_size_candles": test_size,
        "signal_stride_candles": stride,
        "maximum_candidate_horizon_candles": max_horizon,
        "candidate_grid": {
            "targets_pct": list(targets),
            "stops_pct": list(stops),
            "horizons_candles": list(horizons),
        },
        "candidate_grid_size": len(targets) * len(stops) * len(horizons),
        "minimum_training_trades": min_train_trades,
        "selection_rule": (
            "Highest positive 95% lower confidence bound of mean net training return; "
            "otherwise NO_TRADE. Candidates use strictly prior, non-overlapping labels."
        ),
        "fee_bps_per_side": fee_bps,
        "slippage_bps_per_side": slippage_bps,
        "base_round_trip_cost_pct": base_cost_pct,
        "training_test_windows_disjoint": True,
        "test_outcome_windows_non_overlapping": True,
        "forecast": False,
        "order_placed": False,
        "limitations": [
            "Exploratory parameter search; selection across many candidates can still overfit.",
            "A final untouched holdout and paper execution study are required before any deployment.",
            "Funding, market impact, queue position, liquidation, and partial fills are excluded.",
            "OHLC candles cannot reveal the true intrabar path; same-candle target/stop ties assume stop first.",
            "Flat folds are intentionally retained when no candidate clears the training confidence threshold.",
        ],
        "LONG": sides["LONG"],
        "SHORT": sides["SHORT"],
    }

"""Chronological walk-forward calibration for empirical TP-before-SL probabilities.

Research only: predictions use prior candles; evaluation outcomes are future,
non-overlapping windows. This measures calibration, not future profitability.
"""
from __future__ import annotations

import math
from typing import Any

from data_engine.probability_engine import estimate_tp_before_sl_probability


def _wilson(successes: int, total: int, z: float = 1.96) -> list[float] | None:
    if total <= 0:
        return None
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _outcome(
    candles: list[dict[str, Any]], signal_index: int, side: str,
    target_pct: float, stop_pct: float, horizon: int,
) -> bool | None:
    entry = float(candles[signal_index]["close"])
    if entry <= 0:
        return None
    tp = entry * (1 + target_pct if side == "LONG" else 1 - target_pct)
    sl = entry * (1 - stop_pct if side == "LONG" else 1 + stop_pct)
    for bar in candles[signal_index + 1:signal_index + horizon + 1]:
        high, low = float(bar["high"]), float(bar["low"])
        hit_tp = high >= tp if side == "LONG" else low <= tp
        hit_sl = low <= sl if side == "LONG" else high >= sl
        if hit_sl:
            return False
        if hit_tp:
            return True
    return None


def _summarize(records: list[dict[str, Any]], min_samples: int) -> dict[str, Any]:
    if not records:
        return {
            "evaluated_signals": 0, "wins": 0, "losses": 0,
            "observed_win_rate": None, "mean_predicted_probability": None,
            "brier_score": None, "calibration_error": None,
            "average_predicted_net_ev_pct": None, "average_realized_net_return_pct": None,
            "probability_bins": [],
        }
    labels = [int(row["outcome"]) for row in records]
    predictions = [float(row["predicted_probability"]) for row in records]
    count = len(records)
    brier = sum((p - y) ** 2 for p, y in zip(predictions, labels)) / count
    bins = []
    weighted_error = 0.0
    for lower in (0.0, 0.2, 0.4, 0.6, 0.8):
        upper = lower + 0.2
        group = [
            row for row in records
            if lower <= row["predicted_probability"] < upper
            or (upper == 1.0 and row["predicted_probability"] == 1.0)
        ]
        if not group:
            continue
        observed = sum(int(row["outcome"]) for row in group) / len(group)
        predicted = sum(float(row["predicted_probability"]) for row in group) / len(group)
        weighted_error += len(group) / count * abs(predicted - observed)
        bins.append({
            "range": [lower, upper],
            "count": len(group),
            "mean_predicted_probability": predicted,
            "observed_win_rate": observed,
            "observed_win_rate_wilson_95": _wilson(
                sum(int(row["outcome"]) for row in group), len(group)
            ),
        })
    return {
        "evaluated_signals": count,
        "wins": sum(labels),
        "losses": count - sum(labels),
        "observed_win_rate": sum(labels) / count,
        "mean_predicted_probability": sum(predictions) / count,
        "brier_score": brier,
        "calibration_error": weighted_error,
        "average_predicted_net_ev_pct": sum(float(r["predicted_net_ev_pct"]) for r in records) / count,
        "average_realized_net_return_pct": sum(float(r["realized_net_return_pct"]) for r in records) / count,
        "probability_bins": bins,
        "minimum_training_samples": min_samples,
    }


def run_probability_walk_forward_calibration(
    candles: list[dict[str, Any]], *,
    start_index: int | None = None,
    lookback: int = 8000,
    horizon: int = 24,
    target_pct: float = 0.01,
    stop_pct: float = 0.005,
    min_samples: int = 100,
    fee_bps: float = 5.0,
    slippage_bps: float = 2.0,
) -> dict[str, Any]:
    """Evaluate both sides at non-overlapping chronological signal points."""
    if lookback < 1 or horizon < 1 or min_samples < 1:
        raise ValueError("lookback, horizon, and min_samples must be positive")
    if not 0 < target_pct < 1 or not 0 < stop_pct < 1:
        raise ValueError("target_pct and stop_pct must be between 0 and 1")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fee_bps and slippage_bps must be non-negative")
    if len(candles) <= horizon + 1:
        raise ValueError("not enough candles for the requested horizon")

    # Start late enough to allow a meaningful history while retaining a test segment.
    default_start = max(horizon * min_samples * 2, min(lookback // 2, len(candles) // 2))
    first_signal = default_start if start_index is None else start_index
    first_signal = max(first_signal, horizon)
    last_signal = len(candles) - horizon - 1
    if first_signal > last_signal:
        raise ValueError("start_index leaves no future evaluation window")

    cost_pct = 2.0 * (fee_bps + slippage_bps) / 100.0
    net_win = target_pct * 100.0 - cost_pct
    net_loss = stop_pct * 100.0 + cost_pct
    sides: dict[str, Any] = {}
    for side in ("LONG", "SHORT"):
        records: list[dict[str, Any]] = []
        skipped_insufficient = skipped_unresolved = 0
        for index in range(first_signal, last_signal + 1, horizon):
            probability = estimate_tp_before_sl_probability(
                candles, index, side, target_pct=target_pct, stop_pct=stop_pct,
                horizon=horizon, lookback=lookback, min_samples=min_samples,
            )
            if not probability["sufficient_sample"] or probability["probability_tp_before_sl"] is None:
                skipped_insufficient += 1
                continue
            outcome = _outcome(candles, index, side, target_pct, stop_pct, horizon)
            if outcome is None:
                skipped_unresolved += 1
                continue
            p = float(probability["probability_tp_before_sl"])
            records.append({
                "signal_index": index,
                "predicted_probability": p,
                "outcome": outcome,
                "training_samples": probability["resolved_samples"],
                "predicted_net_ev_pct": p * net_win - (1.0 - p) * net_loss,
                "realized_net_return_pct": net_win if outcome else -net_loss,
            })
        sides[side] = {
            **_summarize(records, min_samples),
            "skipped_insufficient_training_samples": skipped_insufficient,
            "skipped_unresolved_test_outcomes": skipped_unresolved,
            "test_signal_stride_candles": horizon,
            "test_outcome_windows_non_overlapping": True,
            "records": records,
        }
    return {
        "evaluation": "chronological_walk_forward_probability_calibration",
        "start_index": first_signal,
        "last_signal_index": last_signal,
        "lookback_candles": lookback,
        "horizon_candles": horizon,
        "target_pct": target_pct,
        "stop_pct": stop_pct,
        "fee_bps_per_side": fee_bps,
        "slippage_bps_per_side": slippage_bps,
        "estimated_round_trip_cost_pct": cost_pct,
        "training_examples_strictly_prior": True,
        "test_outcome_windows_non_overlapping": True,
        "same_candle_tie_break": "stop_first",
        "forecast": False,
        "order_placed": False,
        "LONG": sides["LONG"],
        "SHORT": sides["SHORT"],
    }

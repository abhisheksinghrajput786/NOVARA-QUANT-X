"""Hierarchical regime-conditioned, leakage-aware probability calibration.

Training fallback order:
1. Same directional/volatility regime AND psychology bucket.
2. Same regime, ignoring psychology bucket.
3. All prior market regimes as an explicitly labelled baseline.

Every training outcome is strictly prior and uses non-overlapping horizon windows.
Research only; this module does not forecast or place orders.
"""
from __future__ import annotations

import math
from typing import Any

from data_engine.market_psychology import build_psychology_features
from data_engine.market_regimes import classify_market_regimes


def _bucket(score: float) -> str:
    return "bull" if score >= 0.25 else "bear" if score <= -0.25 else "mixed"


def _outcome(candles: list[dict[str, Any]], index: int, side: str,
             target_pct: float, stop_pct: float, horizon: int) -> bool | None:
    entry = float(candles[index]["close"])
    if entry <= 0:
        return None
    tp = entry * (1 + target_pct if side == "LONG" else 1 - target_pct)
    sl = entry * (1 - stop_pct if side == "LONG" else 1 + stop_pct)
    for bar in candles[index + 1:index + horizon + 1]:
        high, low = float(bar["high"]), float(bar["low"])
        hit_tp = high >= tp if side == "LONG" else low <= tp
        hit_sl = low <= sl if side == "LONG" else high >= sl
        if hit_sl:
            return False
        if hit_tp:
            return True
    return None


def _wilson(successes: int, total: int, z: float = 1.96) -> list[float] | None:
    if total == 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _summarize(records: list[dict[str, Any]], min_samples: int) -> dict[str, Any]:
    n = len(records)
    if not n:
        return {
            "evaluated_signals": 0, "wins": 0, "losses": 0,
            "observed_win_rate": None, "mean_predicted_probability": None,
            "brier_score": None, "calibration_error": None,
            "average_predicted_net_ev_pct": None,
            "average_realized_net_return_pct": None,
            "observed_win_rate_wilson_95": None,
            "minimum_training_samples": min_samples,
        }
    wins = sum(int(r["outcome"]) for r in records)
    observed = wins / n
    predicted = sum(r["predicted_probability"] for r in records) / n
    brier = sum((r["predicted_probability"] - int(r["outcome"])) ** 2 for r in records) / n
    return {
        "evaluated_signals": n,
        "wins": wins,
        "losses": n - wins,
        "observed_win_rate": observed,
        "observed_win_rate_wilson_95": _wilson(wins, n),
        "mean_predicted_probability": predicted,
        "brier_score": brier,
        "calibration_error": abs(predicted - observed),
        "average_predicted_net_ev_pct": sum(r["predicted_net_ev_pct"] for r in records) / n,
        "average_realized_net_return_pct": sum(r["realized_net_return_pct"] for r in records) / n,
        "minimum_training_samples": min_samples,
    }


def run_regime_probability_calibration(
    candles: list[dict[str, Any]], *, start_index: int | None = None,
    lookback: int = 8000, horizon: int = 24, target_pct: float = 0.01,
    stop_pct: float = 0.005, min_samples: int = 100,
    fee_bps: float = 5.0, slippage_bps: float = 2.0,
    ema_period: int = 50, slope_lookback: int = 10,
    trend_threshold_pct: float = 0.5, volatility_period: int = 20,
    volatility_history: int = 100,
) -> dict[str, Any]:
    """Calibrate each side using the most specific prior-data tier with enough samples."""
    if lookback < 1 or horizon < 1 or min_samples < 1:
        raise ValueError("lookback, horizon, and min_samples must be positive")
    if not 0 < target_pct < 1 or not 0 < stop_pct < 1:
        raise ValueError("target_pct and stop_pct must be between 0 and 1")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fee_bps and slippage_bps must be non-negative")
    if len(candles) <= horizon + 1:
        raise ValueError("not enough candles for the requested horizon")
    regimes = classify_market_regimes(
        candles, ema_period=ema_period, slope_lookback=slope_lookback,
        trend_threshold_pct=trend_threshold_pct,
        volatility_period=volatility_period, volatility_history=volatility_history,
    )
    psychology = build_psychology_features(candles)
    first = max(horizon, start_index if start_index is not None else
                max(horizon * min_samples * 2, min(lookback // 2, len(candles) // 2)))
    last = len(candles) - horizon - 1
    if first > last:
        raise ValueError("start_index leaves no future evaluation window")

    cost_pct = 2 * (fee_bps + slippage_bps) / 100
    net_win = target_pct * 100 - cost_pct
    net_loss = stop_pct * 100 + cost_pct
    results: dict[str, Any] = {}
    for side in ("LONG", "SHORT"):
        groups: dict[str, list[dict[str, Any]]] = {}
        skipped_insufficient = skipped_unknown = skipped_unresolved = 0
        match_counts = {"regime_and_psychology": 0, "regime_only": 0, "all_prior_regimes_baseline": 0}
        for index in range(first, last + 1, horizon):
            regime = regimes[index]
            if "UNKNOWN" in regime:
                skipped_unknown += 1
                continue
            psych_bucket = _bucket(float(psychology[index]["psychology_score_proxy"]))
            begin = max(0, index - lookback)
            exact: list[bool] = []
            same_regime: list[bool] = []
            all_prior: list[bool] = []
            # Each historical label's complete outcome ends before this signal.
            for entry_i in range(begin, index - horizon, horizon):
                if "UNKNOWN" in regimes[entry_i]:
                    continue
                outcome = _outcome(candles, entry_i, side, target_pct, stop_pct, horizon)
                if outcome is None:
                    continue
                all_prior.append(outcome)
                if regimes[entry_i] == regime:
                    same_regime.append(outcome)
                    if _bucket(float(psychology[entry_i]["psychology_score_proxy"])) == psych_bucket:
                        exact.append(outcome)

            if len(exact) >= min_samples:
                training = exact
                match_level = "regime_and_psychology"
            elif len(same_regime) >= min_samples:
                training = same_regime
                match_level = "regime_only"
            elif len(all_prior) >= min_samples:
                training = all_prior
                match_level = "all_prior_regimes_baseline"
            else:
                skipped_insufficient += 1
                continue

            outcome = _outcome(candles, index, side, target_pct, stop_pct, horizon)
            if outcome is None:
                skipped_unresolved += 1
                continue
            p = sum(training) / len(training)
            match_counts[match_level] += 1
            groups.setdefault(regime, []).append({
                "signal_index": index, "predicted_probability": p,
                "outcome": outcome, "training_samples": len(training),
                "training_match": match_level,
                "predicted_net_ev_pct": p * net_win - (1 - p) * net_loss,
                "realized_net_return_pct": net_win if outcome else -net_loss,
            })
        results[side] = {
            "by_regime": {
                regime: {
                    **_summarize(records, min_samples),
                    "training_match_counts": {
                        level: sum(1 for r in records if r["training_match"] == level)
                        for level in match_counts
                    },
                }
                for regime, records in sorted(groups.items())
            },
            "overall": _summarize(
                [r for rows in groups.values() for r in rows], min_samples
            ),
            "training_match_counts": match_counts,
            "skipped_insufficient_training_samples": skipped_insufficient,
            "skipped_unknown_regime": skipped_unknown,
            "skipped_unresolved_test_outcomes": skipped_unresolved,
            "test_signal_stride_candles": horizon,
            "test_outcome_windows_non_overlapping": True,
        }
    return {
        "evaluation": "hierarchical_regime_conditioned_chronological_probability_calibration",
        "start_index": first,
        "last_signal_index": last,
        "lookback_candles": lookback,
        "horizon_candles": horizon,
        "target_pct": target_pct,
        "stop_pct": stop_pct,
        "estimated_round_trip_cost_pct": cost_pct,
        "fee_bps_per_side": fee_bps,
        "slippage_bps_per_side": slippage_bps,
        "regime_method": "EMA slope and close position; volatility vs prior median",
        "training_match_fallback_order": [
            "same directional-volatility regime and psychology bucket",
            "same directional-volatility regime, any psychology bucket",
            "all prior regimes as explicitly labelled baseline",
        ],
        "training_examples_strictly_prior": True,
        "test_outcome_windows_non_overlapping": True,
        "same_candle_tie_break": "stop_first",
        "forecast": False,
        "order_placed": False,
        "LONG": results["LONG"],
        "SHORT": results["SHORT"],
    }

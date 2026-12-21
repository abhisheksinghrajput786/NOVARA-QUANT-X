"""Diagnose why fixed-horizon OHLCV entry edges fail; research only."""
from __future__ import annotations

import math
from typing import Any

from data_engine.edge_discovery import _net_return_pct, _outcome
from data_engine.market_psychology import build_psychology_features
from data_engine.market_regimes import classify_market_regimes


def _stats(values: list[float]) -> dict[str, Any]:
    n = len(values)
    if not n:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
                "mean_net_return_pct": None, "standard_error_pct": None,
                "ci95_low_pct": None, "ci95_high_pct": None}
    wins = sum(x > 0 for x in values)
    mean = sum(values) / n
    variance = sum((x - mean) ** 2 for x in values) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(variance / n)
    return {"trades": n, "wins": wins, "losses": n - wins,
            "win_rate_pct": wins / n * 100, "mean_net_return_pct": mean,
            "standard_error_pct": se, "ci95_low_pct": mean - 1.96 * se,
            "ci95_high_pct": mean + 1.96 * se}


def _bucket_features(feature: dict[str, Any]) -> dict[str, str]:
    vr = float(feature["volume_ratio_vs_prior"])
    close = float(feature["close_location"])
    pressure = float(feature["psychology_score_proxy"])
    return {
        "volume": "LOW(<0.80)" if vr < 0.80 else "NORMAL(0.80-1.50)" if vr < 1.50 else "HIGH(>=1.50)",
        "close_location": "LOW(<0.33)" if close < 1/3 else "MID(0.33-0.67)" if close < 2/3 else "HIGH(>=0.67)",
        "pressure": "BEARISH(<=-0.25)" if pressure <= -0.25 else "BULLISH(>=0.25)" if pressure >= 0.25 else "MIXED",
        "sweep": "SWEEP_LOW" if feature["liquidity_sweep_low_proxy"] else
                 "SWEEP_HIGH" if feature["liquidity_sweep_high_proxy"] else "NO_SWEEP",
    }


def run_edge_failure_diagnosis(
    candles: list[dict[str, Any]], *, target_pct: float = 0.01,
    stop_pct: float = 0.005, horizon: int = 24,
    fee_bps: float = 5.0, slippage_bps: float = 2.0,
    start_index: int = 120, max_samples: int = 0,
) -> dict[str, Any]:
    """Measure outcome, regime, feature-bucket and transaction-cost diagnostics."""
    if not 0 < target_pct < 1 or not 0 < stop_pct < 1:
        raise ValueError("target_pct and stop_pct must be between 0 and 1")
    if horizon < 1 or start_index < 20 or max_samples < 0:
        raise ValueError("horizon must be >=1, start_index >=20 and max_samples >=0")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fees and slippage must be non-negative")
    if len(candles) <= start_index + horizon:
        raise ValueError("not enough candles for diagnosis")
    for i, row in enumerate(candles):
        values = [float(row[k]) for k in ("open", "high", "low", "close", "volume")]
        if not all(math.isfinite(v) for v in values) or min(values[:4]) <= 0 or values[4] < 0:
            raise ValueError(f"invalid OHLCV at candle index {i}")
        if values[1] < max(values[0], values[2], values[3]) or values[2] > min(values[0], values[3]):
            raise ValueError(f"inconsistent OHLC at candle index {i}")

    regimes = classify_market_regimes(candles)
    features = build_psychology_features(candles)
    stride = horizon
    indices = list(range(start_index, len(candles) - horizon, stride))
    if max_samples:
        indices = indices[-max_samples:]
    base_cost = 2.0 * (fee_bps + slippage_bps) / 100.0
    cost_multipliers = (0.0, 0.5, 1.0, 1.5, 2.0)
    sides: dict[str, Any] = {}

    for side in ("LONG", "SHORT"):
        resolved: list[dict[str, Any]] = []
        unresolved = 0
        for idx in indices:
            outcome = _outcome(candles, idx, side, target_pct, stop_pct, horizon)
            if outcome is None:
                unresolved += 1
                continue
            resolved.append({"index": idx, "won": outcome, "regime": regimes[idx],
                             "buckets": _bucket_features(features[idx])})

        cost_sensitivity = []
        for multiplier in cost_multipliers:
            cost = base_cost * multiplier
            returns = [_net_return_pct(row["won"], target_pct, stop_pct, cost) for row in resolved]
            gross_win = target_pct * 100.0
            gross_loss = stop_pct * 100.0
            breakeven = (gross_loss + cost) / (gross_win + gross_loss) * 100.0
            cost_sensitivity.append({"cost_multiplier": multiplier,
                                     "round_trip_cost_pct": cost,
                                     "break_even_win_rate_pct": breakeven,
                                     **_stats(returns)})

        regime_rows = []
        for regime in sorted({row["regime"] for row in resolved}):
            subset = [row for row in resolved if row["regime"] == regime]
            vals = [_net_return_pct(row["won"], target_pct, stop_pct, base_cost) for row in subset]
            regime_rows.append({"regime": regime, **_stats(vals)})

        feature_rows = {}
        for dimension in ("volume", "close_location", "pressure", "sweep"):
            labels = sorted({row["buckets"][dimension] for row in resolved})
            feature_rows[dimension] = []
            for label in labels:
                subset = [row for row in resolved if row["buckets"][dimension] == label]
                vals = [_net_return_pct(row["won"], target_pct, stop_pct, base_cost) for row in subset]
                feature_rows[dimension].append({"bucket": label, **_stats(vals)})

        base = cost_sensitivity[2]
        sides[side] = {
            "signals_tested": len(indices), "resolved_outcomes": len(resolved),
            "unresolved_timeouts": unresolved,
            "unresolved_pct_of_signals": unresolved / len(indices) * 100 if indices else None,
            "base_cost_result": base,
            "cost_sensitivity": cost_sensitivity,
            "regime_breakdown": regime_rows,
            "feature_bucket_breakdown": feature_rows,
        }

    return {
        "evaluation": "edge_failure_diagnosis",
        "candles": len(candles), "start_index": start_index,
        "signal_stride_candles": stride, "signals_tested_per_side": len(indices),
        "fixed_outcome": {"target_pct": target_pct, "stop_pct": stop_pct, "horizon_candles": horizon},
        "fee_bps_per_side": fee_bps, "slippage_bps_per_side": slippage_bps,
        "base_round_trip_cost_pct": base_cost,
        "sampling": "chronological, non-overlapping outcome windows; descriptive diagnostics, not model selection",
        "feature_timing": "signal candle and prior data only",
        "forecast": False, "order_placed": False,
        "limitations": [
            "This is a descriptive full-sample diagnostic, not an untouched holdout or proof of predictive edge.",
            "OHLCV psychology, sweep and volume fields are heuristic proxies, not observed trader intent.",
            "Same-candle target/stop ties resolve stop-first; outcomes with neither barrier hit are reported as unresolved.",
            "Confidence intervals are normal approximations and do not correct for regime dependence or multiple comparisons.",
            "Funding, market impact, queue position, liquidation and partial fills are excluded.",
            "No live signals or exchange orders are produced.",
        ],
        "LONG": sides["LONG"], "SHORT": sides["SHORT"],
    }

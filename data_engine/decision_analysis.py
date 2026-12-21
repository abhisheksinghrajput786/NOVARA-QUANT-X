"""Research-only combined LONG/SHORT decision diagnostics."""
from __future__ import annotations

from typing import Any

from data_engine.market_psychology import build_psychology_features
from data_engine.probability_engine import estimate_tp_before_sl_probability


def analyze_trade_decision(
    candles: list[dict[str, Any]], signal_index: int, side: str, *,
    target_pct: float = 0.01, stop_pct: float = 0.005,
    horizon: int = 24, lookback: int = 2000, min_samples: int = 100,
    min_probability_lower_bound: float = 0.50,
) -> dict[str, Any]:
    """Return diagnostics and a conservative research label, never an order."""
    side = side.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if not 0 <= min_probability_lower_bound <= 1:
        raise ValueError("min_probability_lower_bound must be between 0 and 1")
    if not 0 <= signal_index < len(candles):
        raise ValueError("signal_index out of range")

    psychology = build_psychology_features(candles)[signal_index]
    probability = estimate_tp_before_sl_probability(
        candles, signal_index, side, target_pct=target_pct, stop_pct=stop_pct,
        horizon=horizon, lookback=lookback, min_samples=min_samples,
    )
    reasons: list[str] = []
    if not probability["sufficient_sample"]:
        reasons.append("INSUFFICIENT_HISTORICAL_SAMPLES")
    interval = probability["confidence_interval_95"]
    if interval is None or interval[0] <= min_probability_lower_bound:
        reasons.append("PROBABILITY_LOWER_BOUND_NOT_ABOVE_THRESHOLD")
    score = psychology["psychology_score_proxy"]
    if side == "LONG" and score < 0:
        reasons.append("PSYCHOLOGY_PROXY_CONTRADICTS_LONG")
    if side == "SHORT" and score > 0:
        reasons.append("PSYCHOLOGY_PROXY_CONTRADICTS_SHORT")
    status = "RESEARCH_PASS" if not reasons else "REJECT_OR_INSUFFICIENT_EVIDENCE"
    return {
        "side": side,
        "status": status,
        "reasons": reasons,
        "psychology": psychology,
        "probability": probability,
        "order_placed": False,
        "forecast_guaranteed": False,
    }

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
    fee_bps: float = 5.0, slippage_bps: float = 2.0,
) -> dict[str, Any]:
    """Return fee-aware diagnostics and a conservative research label, never an order."""
    side = side.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if not 0 <= min_probability_lower_bound <= 1:
        raise ValueError("min_probability_lower_bound must be between 0 and 1")
    if not 0 <= signal_index < len(candles):
        raise ValueError("signal_index out of range")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fee_bps and slippage_bps must be non-negative")

    psychology = build_psychology_features(candles)[signal_index]
    probability = estimate_tp_before_sl_probability(
        candles, signal_index, side, target_pct=target_pct, stop_pct=stop_pct,
        horizon=horizon, lookback=lookback, min_samples=min_samples,
    )
    # Approximate round trip cost on notional: entry + exit fee and adverse slippage.
    round_trip_cost_pct = 2.0 * (fee_bps + slippage_bps) / 100.0
    net_win_pct = target_pct * 100.0 - round_trip_cost_pct
    net_loss_pct = stop_pct * 100.0 + round_trip_cost_pct
    break_even_probability = net_loss_pct / (net_win_pct + net_loss_pct) if net_win_pct + net_loss_pct > 0 else 1.0
    p = probability["probability_tp_before_sl"]
    interval = probability["confidence_interval_95"]
    expected_value_pct = p * net_win_pct - (1.0 - p) * net_loss_pct if p is not None else None
    ev_interval = None
    if interval is not None:
        ev_interval = [
            interval[0] * net_win_pct - (1.0 - interval[0]) * net_loss_pct,
            interval[1] * net_win_pct - (1.0 - interval[1]) * net_loss_pct,
        ]

    reasons: list[str] = []
    if not probability["sufficient_sample"]:
        reasons.append("INSUFFICIENT_HISTORICAL_SAMPLES")
    if interval is None or interval[0] <= max(min_probability_lower_bound, break_even_probability):
        reasons.append("PROBABILITY_LOWER_BOUND_NOT_ABOVE_THRESHOLD_AND_NET_BREAK_EVEN")
    if ev_interval is None or ev_interval[0] <= 0:
        reasons.append("NET_EXPECTED_VALUE_LOWER_BOUND_NOT_POSITIVE")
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
        "cost_and_expectancy": {
            "fee_bps_per_side": fee_bps,
            "slippage_bps_per_side": slippage_bps,
            "estimated_round_trip_cost_pct": round_trip_cost_pct,
            "net_win_if_target_hit_pct": net_win_pct,
            "net_loss_if_stop_hit_pct": net_loss_pct,
            "break_even_win_probability": break_even_probability,
            "estimated_net_expected_value_pct_per_trade": expected_value_pct,
            "net_expected_value_95_interval_pct": ev_interval,
            "cost_model": "approximate_round_trip_fee_and_adverse_slippage_on_notional",
        },
        "order_placed": False,
        "forecast_guaranteed": False,
    }


def analyze_both_sides(candles: list[dict[str, Any]], signal_index: int, **kwargs: Any) -> dict[str, Any]:
    """Evaluate LONG and SHORT with identical assumptions for direct comparison."""
    return {
        "signal_index": signal_index,
        "LONG": analyze_trade_decision(candles, signal_index, "LONG", **kwargs),
        "SHORT": analyze_trade_decision(candles, signal_index, "SHORT", **kwargs),
        "comparison_is_order": False,
    }

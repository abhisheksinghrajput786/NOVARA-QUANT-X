"""Transparent OHLCV proxies for crowd behaviour; not direct emotion detection."""
from __future__ import annotations

import math
from typing import Any


def build_psychology_features(candles: list[dict[str, Any]], *, lookback: int = 20) -> list[dict[str, Any]]:
    if lookback < 2:
        raise ValueError("lookback must be at least 2")
    result: list[dict[str, Any]] = []
    closes = [float(c["close"]) for c in candles]
    for i, candle in enumerate(candles):
        o, h, low, close = (float(candle[k]) for k in ("open", "high", "low", "close"))
        volume = float(candle["volume"])
        span = max(h - low, 1e-12)
        body = close - o
        body_ratio = min(1.0, abs(body) / span)
        upper_wick = max(0.0, h - max(o, close)) / span
        lower_wick = max(0.0, min(o, close) - low) / span
        close_location = (close - low) / span

        prior = candles[max(0, i - lookback):i]
        prior_volumes = [float(x["volume"]) for x in prior]
        avg_volume = sum(prior_volumes) / len(prior_volumes) if prior_volumes else 0.0
        volume_ratio = volume / avg_volume if avg_volume > 0 else 0.0
        prior_high = max((float(x["high"]) for x in prior), default=h)
        prior_low = min((float(x["low"]) for x in prior), default=low)
        # A sweep is only flagged when price pierces a prior extreme and closes back inside.
        sweep_high = bool(prior and h > prior_high and close < prior_high)
        sweep_low = bool(prior and low < prior_low and close > prior_low)
        prior_ranges = [float(x["high"]) - float(x["low"]) for x in prior]
        avg_range = sum(prior_ranges) / len(prior_ranges) if prior_ranges else 0.0
        range_expansion = span / avg_range if avg_range > 0 else 0.0
        returns = [
            closes[j] / closes[j - 1] - 1.0
            for j in range(max(1, i - lookback + 1), i + 1)
            if closes[j - 1] > 0
        ]
        volatility = math.sqrt(sum(x * x for x in returns) / len(returns)) if returns else 0.0

        # Heuristic score combines close location, candle direction, wick rejection and sweeps.
        score = 0.35 * (2.0 * close_location - 1.0)
        score += 0.20 * (1.0 if body > 0 else -1.0 if body < 0 else 0.0) * body_ratio
        score += 0.20 * (lower_wick - upper_wick)
        score += 0.15 * (1.0 if sweep_low else -1.0 if sweep_high else 0.0)
        score += 0.10 * (1.0 if volume_ratio >= 1.5 and body > 0 else -1.0 if volume_ratio >= 1.5 and body < 0 else 0.0)
        score = max(-1.0, min(1.0, score))
        result.append({
            "open_time": candle.get("open_time"),
            "body_ratio": body_ratio,
            "upper_wick_ratio": upper_wick,
            "lower_wick_ratio": lower_wick,
            "close_location": close_location,
            "volume_ratio_vs_prior": volume_ratio,
            "range_expansion_vs_prior": range_expansion,
            "realized_volatility_proxy": volatility,
            "liquidity_sweep_high_proxy": sweep_high,
            "liquidity_sweep_low_proxy": sweep_low,
            "psychology_score_proxy": score,
            "psychology_label_proxy": "bullish_pressure" if score >= 0.25 else "bearish_pressure" if score <= -0.25 else "mixed",
        })
    return result

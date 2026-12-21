"""Leakage-aware empirical trade probabilities and bootstrap risk simulations."""
from __future__ import annotations

import math
import random
from typing import Any

from data_engine.market_psychology import build_psychology_features


def _wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 1.0
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) / total) + z * z / (4 * total * total)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def estimate_tp_before_sl_probability(
    candles: list[dict[str, Any]], signal_index: int, side: str, *,
    target_pct: float = 0.01, stop_pct: float = 0.005,
    horizon: int = 24, lookback: int = 2000, min_samples: int = 30,
    sample_stride: int | None = None,
) -> dict[str, Any]:
    """Estimate TP-before-SL from prior, non-overlapping historical outcome windows.

    Each sampled example's forward outcome window ends strictly before signal_index.
    By default, entries are spaced one full horizon apart to avoid overlapping labels.
    Same-candle TP/SL ambiguity is conservatively labelled stop-first.
    """
    side = side.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if not (0 < target_pct < 1 and 0 < stop_pct < 1) or horizon < 1 or lookback < 1:
        raise ValueError("invalid target, stop, horizon, or lookback")
    stride = horizon if sample_stride is None else sample_stride
    if stride < horizon:
        raise ValueError("sample_stride must be at least horizon to prevent overlapping outcomes")
    if not 0 <= signal_index < len(candles):
        raise ValueError("signal_index out of range")
    features = build_psychology_features(candles)
    current = features[signal_index]
    bucket = "bull" if current["psychology_score_proxy"] >= 0.25 else "bear" if current["psychology_score_proxy"] <= -0.25 else "mixed"
    first = max(0, signal_index - lookback)
    successes = total = 0
    for entry_i in range(first, signal_index - horizon, stride):
        feature = features[entry_i]
        entry_bucket = "bull" if feature["psychology_score_proxy"] >= 0.25 else "bear" if feature["psychology_score_proxy"] <= -0.25 else "mixed"
        if entry_bucket != bucket:
            continue
        entry = float(candles[entry_i]["close"])
        if entry <= 0:
            continue
        tp = entry * (1 + target_pct if side == "LONG" else 1 - target_pct)
        sl = entry * (1 - stop_pct if side == "LONG" else 1 + stop_pct)
        outcome = None
        for bar in candles[entry_i + 1:entry_i + horizon + 1]:
            high, low = float(bar["high"]), float(bar["low"])
            hit_tp = high >= tp if side == "LONG" else low <= tp
            hit_sl = low <= sl if side == "LONG" else high >= sl
            if hit_sl:
                outcome = False
                break
            if hit_tp:
                outcome = True
                break
        if outcome is not None:
            total += 1
            successes += int(outcome)
    low, high = _wilson(successes, total)
    return {
        "side": side,
        "probability_tp_before_sl": successes / total if total else None,
        "confidence_interval_95": [low, high] if total else None,
        "successes": successes,
        "resolved_samples": total,
        "minimum_samples": min_samples,
        "sufficient_sample": total >= min_samples,
        "psychology_bucket": bucket,
        "target_pct": target_pct,
        "stop_pct": stop_pct,
        "horizon_candles": horizon,
        "sample_stride_candles": stride,
        "non_overlapping_outcome_windows": True,
        "strictly_prior_training_examples": True,
        "same_candle_tie_break": "stop_first",
    }


def monte_carlo_trade_bootstrap(
    trade_returns_pct: list[float], *, simulations: int = 5000,
    trades_per_simulation: int | None = None, seed: int = 7,
) -> dict[str, Any]:
    """Bootstrap observed trade returns; scenario analysis, not a forecast."""
    if not trade_returns_pct or any(not math.isfinite(x) or x <= -100 for x in trade_returns_pct):
        raise ValueError("trade returns must be non-empty, finite, and greater than -100%")
    if simulations < 1:
        raise ValueError("simulations must be positive")
    count = trades_per_simulation or len(trade_returns_pct)
    if count < 1:
        raise ValueError("trades_per_simulation must be positive")
    rng = random.Random(seed)
    finals: list[float] = []
    drawdowns: list[float] = []
    for _ in range(simulations):
        equity = peak = 1.0
        max_dd = 0.0
        for _ in range(count):
            ret = rng.choice(trade_returns_pct) / 100.0
            equity *= 1.0 + ret
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak - equity) / peak if peak else 0.0)
        finals.append(equity - 1.0)
        drawdowns.append(max_dd)
    finals.sort()
    drawdowns.sort()
    return {
        "simulations": simulations,
        "trades_per_simulation": count,
        "probability_of_loss": sum(x < 0 for x in finals) / simulations,
        "median_compounded_return_pct": finals[simulations // 2] * 100,
        "p05_compounded_return_pct": finals[int(0.05 * (simulations - 1))] * 100,
        "p95_compounded_return_pct": finals[int(0.95 * (simulations - 1))] * 100,
        "median_max_drawdown_pct": drawdowns[simulations // 2] * 100,
        "method": "with_replacement_bootstrap_of_observed_trade_returns",
        "forecast": False,
    }

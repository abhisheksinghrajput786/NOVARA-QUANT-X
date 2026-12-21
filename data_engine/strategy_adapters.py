"""Research-only strategy candidate adapters; never submits orders."""
from __future__ import annotations

import math
from typing import Any

from data_engine.multi_timeframe import timeframe_ms
from data_engine.strategy_research import ema, rsi, sma


def _validate(candles: list[dict[str, Any]], minimum: int) -> list[dict[str, float]]:
    if len(candles) < minimum:
        raise ValueError(f"at least {minimum} candles are required")
    rows = []
    previous = -1
    for i, row in enumerate(candles):
        try:
            timestamp = int(row["open_time"])
            o, h, low, close, volume = (
                float(row[k]) for k in ("open", "high", "low", "close", "volume")
            )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid OHLCV candle at index {i}") from exc
        if timestamp < 0 or timestamp <= previous:
            raise ValueError("timestamps must be non-negative and strictly increasing")
        if not all(math.isfinite(x) for x in (o, h, low, close, volume)):
            raise ValueError(f"non-finite OHLCV value at index {i}")
        if min(o, h, low, close) <= 0 or volume < 0:
            raise ValueError(f"invalid price or volume at index {i}")
        if h < max(o, low, close) or low > min(o, h, close):
            raise ValueError(f"invalid OHLC range at index {i}")
        rows.append({"open_time": timestamp, "open": o, "high": h,
                     "low": low, "close": close, "volume": volume})
        previous = timestamp
    return rows


def evaluate_strategy_candidate(
    candles: list[dict[str, Any]],
    strategy: str,
    *,
    timeframe: str = "1h",
    lookback: int = 20,
) -> dict[str, Any]:
    """Return the latest LONG/SHORT/NO_TRADE candidate from completed bars.

    This is a feature/rule adapter, not an execution or profitability claim.
    The caller must supply completed candles with no gaps in the analyzed window.
    """
    interval = timeframe_ms(timeframe)
    if not isinstance(lookback, int) or lookback < 5:
        raise ValueError("lookback must be an integer >= 5")
    if strategy not in {"trend", "momentum", "mean_reversion", "grid_range", "scalping"}:
        raise ValueError(f"unknown strategy: {strategy}")
    if strategy == "scalping" and timeframe not in {"1m", "3m", "5m", "15m"}:
        raise ValueError("scalping adapter supports only 1m, 3m, 5m, or 15m research bars")
    minimum = max(lookback + 1, 14 if strategy == "mean_reversion" else 5)
    rows = _validate(candles, minimum)
    # Reject gaps in the supplied window rather than allowing indicators to bridge them.
    window = rows[-(lookback + 1):]
    if any(b["open_time"] - a["open_time"] != interval for a, b in zip(window, window[1:])):
        raise ValueError("strategy window contains missing or misaligned timeframe candles")
    closes = [r["close"] for r in rows]
    side, reason = "NO_TRADE", "conditions_not_met"
    features: dict[str, float] = {"last_close": closes[-1]}

    if strategy == "trend":
        fast, slow = sma(closes, 5)[-1], sma(closes, lookback)[-1]
        features.update(fast_sma=float(fast), slow_sma=float(slow))
        if fast > slow:
            side, reason = "LONG", "fast_sma_above_slow_sma"
        elif fast < slow:
            side, reason = "SHORT", "fast_sma_below_slow_sma"

    elif strategy == "momentum":
        change_pct = (closes[-1] / closes[-lookback] - 1.0) * 100.0
        features["momentum_pct"] = change_pct
        if change_pct > 0:
            side, reason = "LONG", "positive_lookback_momentum"
        elif change_pct < 0:
            side, reason = "SHORT", "negative_lookback_momentum"

    elif strategy == "mean_reversion":
        value = rsi(closes, 14)[-1]
        features["rsi_14"] = float(value)
        if value <= 30:
            side, reason = "LONG", "rsi_oversold_research_threshold"
        elif value >= 70:
            side, reason = "SHORT", "rsi_overbought_research_threshold"

    elif strategy == "grid_range":
        recent = rows[-lookback:]
        floor = min(r["low"] for r in recent)
        ceiling = max(r["high"] for r in recent)
        width = ceiling - floor
        location = (closes[-1] - floor) / width if width > 0 else 0.5
        features.update(range_low=floor, range_high=ceiling, range_position=location)
        if location <= 0.2:
            side, reason = "LONG", "near_observed_range_low"
        elif location >= 0.8:
            side, reason = "SHORT", "near_observed_range_high"

    elif strategy == "scalping":
        fast, slow = ema(closes, 5)[-1], ema(closes, 13)[-1]
        recent = rows[-14:]
        atr = sum(
            max(r["high"] - r["low"],
                abs(r["high"] - rows[rows.index(r)-1]["close"]),
                abs(r["low"] - rows[rows.index(r)-1]["close"]))
            for r in recent[1:]
        ) / 13
        atr_pct = atr / closes[-1]
        features.update(fast_ema=float(fast), slow_ema=float(slow), atr_pct=atr_pct)
        if atr_pct > 0.02:
            reason = "volatility_filter_blocked"
        elif fast > slow:
            side, reason = "LONG", "fast_ema_above_slow_ema"
        elif fast < slow:
            side, reason = "SHORT", "fast_ema_below_slow_ema"

    return {
        "strategy": strategy,
        "timeframe": timeframe,
        "interval_ms": interval,
        "side": side,
        "reason": reason,
        "signal_open_time": rows[-1]["open_time"],
        "features": features,
        "status": "research_candidate_only",
        "live_execution": False,
    }

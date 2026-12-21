"""Research-only market regime and volatility features from OHLCV candles.

The classifier is descriptive, not a trading signal. It uses only the supplied
window and does not make claims about future returns.
"""
from __future__ import annotations

import math
from typing import Any


def _validated_rows(candles: list[dict[str, Any]]) -> list[dict[str, float]]:
    rows = []
    previous_time = None
    for index, candle in enumerate(candles):
        try:
            timestamp = int(candle["open_time"])
            o, h, low, close = (
                float(candle[key]) for key in ("open", "high", "low", "close")
            )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid OHLC candle at index {index}") from exc
        if timestamp < 0 or (previous_time is not None and timestamp <= previous_time):
            raise ValueError("open_time values must be non-negative and strictly increasing")
        if not all(math.isfinite(value) for value in (o, h, low, close)):
            raise ValueError(f"non-finite OHLC value at index {index}")
        if min(o, h, low, close) <= 0 or h < max(o, low, close) or low > min(o, h, close):
            raise ValueError(f"invalid OHLC range at index {index}")
        rows.append({"open_time": timestamp, "open": o, "high": h,
                     "low": low, "close": close})
        previous_time = timestamp
    return rows


def classify_market_regime(
    candles: list[dict[str, Any]],
    *,
    lookback: int = 20,
    high_volatility_atr_pct: float = 0.03,
    trend_efficiency_threshold: float = 0.35,
) -> dict[str, Any]:
    """Classify the final candle's trailing window as high_volatility, trend, or range.

    ATR percentage is mean true range divided by mean close. Efficiency ratio
    is absolute net close movement divided by the sum of absolute close changes.
    """
    if not isinstance(lookback, int) or lookback < 2:
        raise ValueError("lookback must be an integer >= 2")
    if not math.isfinite(high_volatility_atr_pct) or high_volatility_atr_pct <= 0:
        raise ValueError("high_volatility_atr_pct must be finite and > 0")
    if (not math.isfinite(trend_efficiency_threshold)
            or not 0 <= trend_efficiency_threshold <= 1):
        raise ValueError("trend_efficiency_threshold must be between 0 and 1")
    rows = _validated_rows(candles)
    if len(rows) < lookback + 1:
        raise ValueError(f"at least {lookback + 1} candles are required")
    window = rows[-(lookback + 1):]
    true_ranges = []
    changes = []
    for previous, current in zip(window, window[1:]):
        true_ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous["close"]),
            abs(current["low"] - previous["close"]),
        ))
        changes.append(current["close"] - previous["close"])
    mean_close = sum(row["close"] for row in window[1:]) / lookback
    atr = sum(true_ranges) / lookback
    path = sum(abs(change) for change in changes)
    net_change = window[-1]["close"] - window[0]["close"]
    efficiency = abs(net_change) / path if path else 0.0
    atr_pct = atr / mean_close
    if atr_pct >= high_volatility_atr_pct:
        regime = "high_volatility"
    elif efficiency >= trend_efficiency_threshold:
        regime = "trend_up" if net_change > 0 else "trend_down" if net_change < 0 else "range"
    else:
        regime = "range"
    return {
        "regime": regime,
        "lookback": lookback,
        "atr": atr,
        "atr_pct": atr_pct,
        "efficiency_ratio": efficiency,
        "net_change": net_change,
        "last_close": window[-1]["close"],
        "last_open_time": window[-1]["open_time"],
        "classification": "research_feature_only",
    }


def build_regime_series(
    candles: list[dict[str, Any]],
    *,
    lookback: int = 20,
    high_volatility_atr_pct: float = 0.03,
    trend_efficiency_threshold: float = 0.35,
) -> list[dict[str, Any]]:
    """Return rolling regime observations, each using data available at that bar."""
    rows = _validated_rows(candles)
    if len(rows) < lookback + 1:
        raise ValueError(f"at least {lookback + 1} candles are required")
    return [
        classify_market_regime(
            rows[:end + 1],
            lookback=lookback,
            high_volatility_atr_pct=high_volatility_atr_pct,
            trend_efficiency_threshold=trend_efficiency_threshold,
        )
        for end in range(lookback, len(rows))
    ]

"""Advanced OHLCV-only strategy candidates inspired by public market-analysis methods.

These are original, transparent research rules, not proprietary Bloomberg,
TradingView, or bloXroute algorithms. Signals use completed candles only.
"""
from __future__ import annotations

import math
from typing import Any

from data_engine.strategy_research import build_targets, ema, rsi, sma


def build_advanced_targets(candles: list[dict[str, Any]]) -> dict[str, list[int | None]]:
    if not candles:
        raise ValueError("candles cannot be empty")
    closes = [float(c["close"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]
    volumes = [float(c["volume"]) for c in candles]
    count = len(candles)

    # UTC-day anchored VWAP (hlc3 * volume), plus EMA trend and volume confirmation.
    vwap: list[float | None] = [None] * count
    numerator = denominator = 0.0
    prior_day = None
    for i, candle in enumerate(candles):
        day = int(candle["open_time"]) // 86_400_000
        if day != prior_day:
            numerator = denominator = 0.0
            prior_day = day
        typical = (highs[i] + lows[i] + closes[i]) / 3.0
        numerator += typical * volumes[i]
        denominator += volumes[i]
        if denominator > 0:
            vwap[i] = numerator / denominator

    trend = ema(closes, 50)
    vol_avg = sma(volumes, 20)
    vwap_trend: list[int | None] = [None] * count
    for i in range(count):
        if (
            vwap[i] is None
            or trend[i] is None
            or i < 10
            or trend[i - 10] is None
            or vol_avg[i] is None
        ):
            continue
        rising = trend[i] > trend[i - 10]
        falling = trend[i] < trend[i - 10]
        active = volumes[i] > vol_avg[i] * 1.2
        if closes[i] > vwap[i] and closes[i] > trend[i] and rising and active:
            vwap_trend[i] = 1
        elif closes[i] < vwap[i] and closes[i] < trend[i] and falling and active:
            vwap_trend[i] = -1
        else:
            vwap_trend[i] = 0

    # Breakout above/below the preceding 20 completed bars with volume expansion.
    breakout: list[int | None] = [None] * count
    for i in range(20, count):
        prior_high = max(highs[i - 20:i])
        prior_low = min(lows[i - 20:i])
        avg_volume = vol_avg[i]
        if avg_volume is None:
            continue
        if closes[i] > prior_high and volumes[i] > avg_volume * 1.5:
            breakout[i] = 1
        elif closes[i] < prior_low and volumes[i] > avg_volume * 1.5:
            breakout[i] = -1
        else:
            breakout[i] = 0

    # Bollinger(20, 2) + RSI(14) extreme reversion; flat outside extremes.
    middle = sma(closes, 20)
    rsi_values = rsi(closes, 14)
    bb_rsi: list[int | None] = [None] * count
    for i in range(19, count):
        if middle[i] is None or rsi_values[i] is None:
            continue
        window = closes[i - 19:i + 1]
        mean = float(middle[i])
        deviation = math.sqrt(sum((x - mean) ** 2 for x in window) / 20)
        upper, lower = mean + 2 * deviation, mean - 2 * deviation
        if closes[i] < lower and rsi_values[i] < 30:
            bb_rsi[i] = 1
        elif closes[i] > upper and rsi_values[i] > 70:
            bb_rsi[i] = -1
        else:
            bb_rsi[i] = 0

    return {
        "vwap_ema_volume": vwap_trend,
        "volume_breakout_20": breakout,
        "bollinger_rsi_reversion": bb_rsi,
    }


def build_all_targets(candles: list[dict[str, Any]]) -> dict[str, list[int | None]]:
    closes = [float(c["close"]) for c in candles]
    result = {name: build_targets(closes, name) for name in ("sma", "ema", "rsi")}
    result.update(build_advanced_targets(candles))
    return result

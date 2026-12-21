"""Deterministic candlestick pattern features for completed OHLC candles.

Patterns are descriptive features, not standalone trading signals. Callers must
provide only completed candles and supply regime/context separately.
"""
from __future__ import annotations

from typing import Any


def _validate(candles: list[dict[str, Any]]) -> None:
    for i, c in enumerate(candles):
        try:
            o, h, low, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid OHLC candle at index {i}") from exc
        if not all(v > 0 for v in (o, h, low, close)):
            raise ValueError(f"OHLC prices must be positive at index {i}")
        if h < max(o, close, low) or low > min(o, close, h):
            raise ValueError(f"inconsistent OHLC range at index {i}")


def _parts(c: dict[str, Any]) -> tuple[float, float, float, float, float, float, float]:
    o, h, low, close = (float(c[k]) for k in ("open", "high", "low", "close"))
    body = abs(close - o)
    span = h - low
    upper = h - max(o, close)
    lower = min(o, close) - low
    return o, h, low, close, body, upper, lower


def detect_candlestick_patterns(
    candles: list[dict[str, Any]], *, doji_body_ratio: float = 0.10,
    wick_body_ratio: float = 2.0,
) -> list[list[str]]:
    """Return pattern names for each candle index using completed OHLC bars only.

    Multi-candle patterns are assigned to their final candle. The function
    intentionally does not create LONG/SHORT signals.
    """
    if not 0 < doji_body_ratio < 1:
        raise ValueError("doji_body_ratio must be between 0 and 1")
    if wick_body_ratio <= 0:
        raise ValueError("wick_body_ratio must be positive")
    _validate(candles)
    found: list[list[str]] = [[] for _ in candles]
    for i, cur in enumerate(candles):
        o, h, low, close, body, upper, lower = _parts(cur)
        span = h - low
        if span <= 0:
            continue
        if body / span <= doji_body_ratio:
            found[i].append("doji")
        # A zero-body candle is not treated as a hammer/shooting star.
        if body > 0 and lower >= wick_body_ratio * body and upper <= body:
            found[i].append("hammer")
        if body > 0 and upper >= wick_body_ratio * body and lower <= body:
            found[i].append("shooting_star")
        if i == 0:
            continue
        po, ph, pl, pc, pb, pu, pdown = _parts(candles[i - 1])
        if h < ph and low > pl:
            found[i].append("inside_bar")
        if h > ph and low < pl:
            found[i].append("outside_bar")
        prev_bear = pc < po
        prev_bull = pc > po
        cur_bull = close > o
        cur_bear = close < o
        if prev_bear and cur_bull and o <= pc and close >= po:
            found[i].append("bullish_engulfing")
        if prev_bull and cur_bear and o >= pc and close <= po:
            found[i].append("bearish_engulfing")
        prev_mid = (po + pc) / 2
        if prev_bear and cur_bull and o < pl and close > prev_mid and close < po:
            found[i].append("piercing_line")
        if prev_bull and cur_bear and o > ph and close < prev_mid and close > po:
            found[i].append("dark_cloud_cover")
        if i < 2:
            continue
        first = candles[i - 2]
        fo, fh, fl, fc, fb, fu, fd = _parts(first)
        first_bear, first_bull = fc < fo, fc > fo
        middle_small = pb <= (ph - pl) * 0.30
        if first_bear and middle_small and cur_bull and close > (fo + fc) / 2:
            found[i].append("morning_star")
        if first_bull and middle_small and cur_bear and close < (fo + fc) / 2:
            found[i].append("evening_star")
    return found

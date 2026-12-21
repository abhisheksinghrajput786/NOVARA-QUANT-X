"""UTC-aligned multi-timeframe OHLCV validation and aggregation.

Only complete source bars are aggregated. Incomplete target buckets are omitted;
no synthetic candles are ever created. This module is for research data handling.
"""
from __future__ import annotations

import math
from typing import Any

TIMEFRAME_MS = {
    "1m": 60_000,
    "2m": 120_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
}


def timeframe_ms(timeframe: str) -> int:
    """Return the fixed UTC duration for a supported timeframe."""
    try:
        return TIMEFRAME_MS[timeframe]
    except KeyError as exc:
        raise ValueError(f"unsupported timeframe: {timeframe}") from exc


def validate_candles(
    candles: list[dict[str, Any]],
    timeframe: str,
    *,
    now_ms: int | None = None,
    require_contiguous: bool = True,
) -> dict[str, Any]:
    """Validate OHLCV bars, UTC grid alignment, ordering and optional continuity.

    If now_ms is supplied, any bar whose close time is later than now_ms is
    considered incomplete and rejected. Timestamps represent candle open times.
    """
    interval = timeframe_ms(timeframe)
    if now_ms is not None and (not isinstance(now_ms, int) or now_ms < 0):
        raise ValueError("now_ms must be a non-negative integer")
    previous = None
    gaps: list[dict[str, int]] = []
    for index, candle in enumerate(candles):
        try:
            open_time = int(candle["open_time"])
            o, h, low, close, volume = (
                float(candle[k]) for k in ("open", "high", "low", "close", "volume")
            )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid OHLCV candle at index {index}") from exc
        if open_time < 0 or open_time % interval:
            raise ValueError(f"open_time is not UTC-aligned to {timeframe} at index {index}")
        if not all(math.isfinite(v) for v in (o, h, low, close, volume)):
            raise ValueError(f"non-finite OHLCV value at index {index}")
        if min(o, h, low, close) <= 0 or volume < 0:
            raise ValueError(f"invalid price or volume at index {index}")
        if h < max(o, close, low) or low > min(o, close, h):
            raise ValueError(f"inconsistent OHLC range at index {index}")
        if now_ms is not None and open_time + interval > now_ms:
            raise ValueError(f"incomplete {timeframe} candle at index {index}")
        if previous is not None:
            delta = open_time - previous
            if delta <= 0:
                raise ValueError("candles must have unique, strictly increasing open_time")
            if delta > interval:
                gaps.append({
                    "previous_open_time": previous,
                    "next_open_time": open_time,
                    "missing_candles": delta // interval - 1,
                })
            elif delta != interval:
                raise ValueError("timestamps are not on a continuous timeframe grid")
        previous = open_time
    if gaps and require_contiguous:
        total = sum(g["missing_candles"] for g in gaps)
        raise ValueError(f"{total} missing {timeframe} candles across {len(gaps)} gaps")
    return {
        "timeframe": timeframe,
        "interval_ms": interval,
        "candle_count": len(candles),
        "gap_count": len(gaps),
        "missing_candles": sum(g["missing_candles"] for g in gaps),
        "gaps": gaps,
        "complete_through_open_time": candles[-1]["open_time"] if candles else None,
    }


def aggregate_candles(
    candles: list[dict[str, Any]],
    source_timeframe: str,
    target_timeframe: str,
    *,
    now_ms: int | None = None,
) -> list[dict[str, Any]]:
    """Aggregate smaller UTC-aligned bars into complete larger bars only.

    Missing source bars invalidate their entire target bucket. The final
    unfinished target bucket is omitted even when its available source bars
    are individually complete.
    """
    source_ms = timeframe_ms(source_timeframe)
    target_ms = timeframe_ms(target_timeframe)
    if target_ms <= source_ms or target_ms % source_ms:
        raise ValueError("target timeframe must be an integer multiple larger than source")
    validate_candles(
        candles, source_timeframe, now_ms=now_ms, require_contiguous=False
    )
    expected = target_ms // source_ms
    buckets: dict[int, list[dict[str, Any]]] = {}
    for candle in candles:
        start = (int(candle["open_time"]) // target_ms) * target_ms
        buckets.setdefault(start, []).append(candle)

    aggregated: list[dict[str, Any]] = []
    for start in sorted(buckets):
        rows = sorted(buckets[start], key=lambda row: int(row["open_time"]))
        expected_times = [start + i * source_ms for i in range(expected)]
        actual_times = [int(row["open_time"]) for row in rows]
        if actual_times != expected_times:
            continue
        if now_ms is not None and start + target_ms > now_ms:
            continue
        aggregated.append({
            "open_time": start,
            "open": float(rows[0]["open"]),
            "high": max(float(row["high"]) for row in rows),
            "low": min(float(row["low"]) for row in rows),
            "close": float(rows[-1]["close"]),
            "volume": sum(float(row["volume"]) for row in rows),
        })
    return aggregated


def align_timeframes(
    candles_by_timeframe: dict[str, list[dict[str, Any]]],
    *,
    now_ms: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Validate supplied timeframe datasets independently and return reports."""
    return {
        timeframe: validate_candles(
            candles, timeframe, now_ms=now_ms, require_contiguous=False
        )
        for timeframe, candles in candles_by_timeframe.items()
    }

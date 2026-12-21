"""Build observed short-interval OHLCV bars from timestamped trade records.

Input timestamps must be Unix microseconds. Empty buckets are never fabricated.
This module is research-only and does not connect to an exchange or place orders.
"""
from __future__ import annotations

import math
from typing import Any

# Source timestamps may be millisecond-precision; shorter intervals are only
# exploratory and do not imply corresponding execution-time accuracy.
SUBSECOND_INTERVAL_US = {
    "1ms": 1_000,
    "10ms": 10_000,
    "50ms": 50_000,
    "100ms": 100_000,
    "250ms": 250_000,
    "500ms": 500_000,
    "1s": 1_000_000,
    "2s": 2_000_000,
    "5s": 5_000_000,
}


def interval_us(interval: str) -> int:
    try:
        return SUBSECOND_INTERVAL_US[interval]
    except KeyError as exc:
        raise ValueError(f"unsupported interval: {interval}") from exc


def build_subsecond_candles(
    trades: list[dict[str, Any]],
    interval: str,
) -> list[dict[str, Any]]:
    """Aggregate ordered trades into observed UTC-aligned OHLCV bars.

    Each trade requires timestamp_us, price, quantity, and is_buyer_maker.
    Optional trade_id is preserved only for input validation. Empty time buckets
    are omitted. Multiple trades with identical timestamps are valid.
    """
    width = interval_us(interval)
    buckets: dict[int, dict[str, Any]] = {}
    previous_time = -1
    seen_ids: set[int] = set()
    for index, trade in enumerate(trades):
        try:
            timestamp = trade["timestamp_us"]
            price = float(trade["price"])
            quantity = float(trade["quantity"])
            buyer_maker = trade["is_buyer_maker"]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid trade at index {index}") from exc
        if not isinstance(timestamp, int) or timestamp < 0:
            raise ValueError(f"timestamp_us must be a non-negative integer at index {index}")
        if timestamp < previous_time:
            raise ValueError("trades must be ordered by non-decreasing timestamp_us")
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"trade price must be finite and positive at index {index}")
        if not math.isfinite(quantity) or quantity <= 0:
            raise ValueError(f"trade quantity must be finite and positive at index {index}")
        if not isinstance(buyer_maker, bool):
            raise ValueError(f"is_buyer_maker must be boolean at index {index}")
        if "trade_id" in trade:
            trade_id = trade["trade_id"]
            if not isinstance(trade_id, int) or trade_id < 0 or trade_id in seen_ids:
                raise ValueError(f"invalid or duplicate trade_id at index {index}")
            seen_ids.add(trade_id)

        start = (timestamp // width) * width
        bucket = buckets.get(start)
        quote_quantity = price * quantity
        if bucket is None:
            bucket = {
                "open_time_us": start,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 0.0,
                "quote_volume": 0.0,
                "trade_count": 0,
                "taker_buy_volume": 0.0,
                "taker_sell_volume": 0.0,
            }
            buckets[start] = bucket
        bucket["high"] = max(bucket["high"], price)
        bucket["low"] = min(bucket["low"], price)
        bucket["close"] = price
        bucket["volume"] += quantity
        bucket["quote_volume"] += quote_quantity
        bucket["trade_count"] += 1
        # In Binance trade streams, buyer is maker means the seller was taker.
        if buyer_maker:
            bucket["taker_sell_volume"] += quantity
        else:
            bucket["taker_buy_volume"] += quantity
        previous_time = timestamp

    result = []
    for start in sorted(buckets):
        row = buckets[start]
        row["close_time_us"] = start + width - 1
        row["interval"] = interval
        result.append(row)
    return result


def validate_subsecond_candles(
    candles: list[dict[str, Any]],
    interval: str,
) -> dict[str, Any]:
    """Validate observed bars; report missing buckets without filling."""
    width = interval_us(interval)
    previous = None
    gaps = []
    for index, row in enumerate(candles):
        try:
            start = row["open_time_us"]
            values = [float(row[k]) for k in ("open", "high", "low", "close", "volume")]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid candle at index {index}") from exc
        if not isinstance(start, int) or start < 0 or start % width:
            raise ValueError(f"open_time_us is not aligned to {interval} at index {index}")
        if not all(math.isfinite(v) for v in values):
            raise ValueError(f"non-finite OHLCV value at index {index}")
        o, h, low, close, volume = values
        if min(o, h, low, close) <= 0 or volume < 0 or h < max(o, low, close) or low > min(o, h, close):
            raise ValueError(f"invalid OHLCV range at index {index}")
        if previous is not None:
            if start <= previous:
                raise ValueError("candles must be strictly increasing")
            if start - previous > width:
                gaps.append({
                    "previous_open_time_us": previous,
                    "next_open_time_us": start,
                    "missing_buckets": (start - previous) // width - 1,
                })
        previous = start
    return {
        "interval": interval,
        "interval_us": width,
        "candle_count": len(candles),
        "gap_count": len(gaps),
        "missing_buckets": sum(g["missing_buckets"] for g in gaps),
        "gaps": gaps,
        "synthetic_candles_created": 0,
    }

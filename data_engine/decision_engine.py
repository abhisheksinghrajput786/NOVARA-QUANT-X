"""Conservative multi-timeframe candidate alignment; research only."""
from __future__ import annotations

from typing import Any

from data_engine.multi_timeframe import timeframe_ms

DEFAULT_WEIGHTS = {
    "1m": 0.5, "2m": 0.6, "3m": 0.7, "5m": 1.0, "15m": 1.5,
    "30m": 2.0, "1h": 3.0, "2h": 3.5, "4h": 4.0, "6h": 4.5,
    "8h": 5.0, "12h": 5.5, "1d": 6.0,
}


def align_candidate_signals(
    candidates: list[dict[str, Any]],
    *,
    as_of_ms: int,
    min_timeframes: int = 2,
    min_agreement: float = 0.75,
    max_staleness_intervals: float = 1.0,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Combine current timeframe candidates; conflict/insufficient data => NO_TRADE.

    A candle is usable only after its timeframe duration has elapsed. Candidate
    timestamps are candle open times. No future or still-forming candle is used.
    """
    if not isinstance(as_of_ms, int) or as_of_ms < 0:
        raise ValueError("as_of_ms must be a non-negative integer")
    if not isinstance(min_timeframes, int) or min_timeframes < 1:
        raise ValueError("min_timeframes must be an integer >= 1")
    if not 0.5 < min_agreement <= 1:
        raise ValueError("min_agreement must be in (0.5, 1]")
    if max_staleness_intervals < 0:
        raise ValueError("max_staleness_intervals must be non-negative")
    weight_map = DEFAULT_WEIGHTS if weights is None else weights
    usable = []
    excluded = []
    seen = set()
    for index, item in enumerate(candidates):
        try:
            timeframe = item["timeframe"]
            side = item["side"]
            open_time = item["signal_open_time"]
            interval = timeframe_ms(timeframe)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid candidate at index {index}") from exc
        if timeframe in seen:
            raise ValueError(f"duplicate candidate timeframe: {timeframe}")
        seen.add(timeframe)
        if side not in {"LONG", "SHORT", "NO_TRADE"}:
            raise ValueError(f"invalid candidate side at index {index}")
        if not isinstance(open_time, int) or open_time < 0 or open_time % interval:
            raise ValueError(f"candidate timestamp is not aligned for {timeframe}")
        if open_time + interval > as_of_ms:
            excluded.append({"timeframe": timeframe, "reason": "candle_not_closed"})
            continue
        age = as_of_ms - (open_time + interval)
        if age > interval * max_staleness_intervals:
            excluded.append({"timeframe": timeframe, "reason": "stale_candidate"})
            continue
        if side == "NO_TRADE":
            excluded.append({"timeframe": timeframe, "reason": "strategy_no_trade"})
            continue
        weight = float(weight_map.get(timeframe, 1.0))
        if not weight > 0:
            raise ValueError(f"weight for {timeframe} must be positive")
        usable.append({"timeframe": timeframe, "side": side, "weight": weight,
                       "signal_open_time": open_time, "age_ms": age})

    long_weight = sum(x["weight"] for x in usable if x["side"] == "LONG")
    short_weight = sum(x["weight"] for x in usable if x["side"] == "SHORT")
    total = long_weight + short_weight
    count = len(usable)
    if count < min_timeframes or total == 0:
        decision, reason, agreement = "NO_TRADE", "insufficient_current_timeframes", 0.0
    else:
        winner_weight = max(long_weight, short_weight)
        agreement = winner_weight / total
        if long_weight and short_weight and agreement < min_agreement:
            decision, reason = "NO_TRADE", "conflicting_timeframe_signals"
        elif agreement < min_agreement:
            decision, reason = "NO_TRADE", "insufficient_signal_agreement"
        else:
            decision = "LONG" if long_weight > short_weight else "SHORT"
            reason = "multi_timeframe_agreement"
    return {
        "decision": decision,
        "reason": reason,
        "usable_timeframes": count,
        "long_weight": long_weight,
        "short_weight": short_weight,
        "agreement_ratio": agreement,
        "minimum_agreement": min_agreement,
        "candidates_used": usable,
        "excluded_candidates": excluded,
        "as_of_ms": as_of_ms,
        "status": "research_decision_only",
        "live_execution": False,
    }

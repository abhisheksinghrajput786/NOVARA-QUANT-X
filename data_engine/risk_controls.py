"""Deterministic pre-trade risk checks; no exchange or order integration."""
from __future__ import annotations

import math
from typing import Any


def assess_trade_risk(
    *, equity: float, price: float, stop_distance_pct: float,
    daily_loss_pct: float = 0.0, drawdown_pct: float = 0.0,
    consecutive_losses: int = 0, risk_per_trade_pct: float = 0.5,
    max_daily_loss_pct: float = 2.0, max_drawdown_pct: float = 10.0,
    max_consecutive_losses: int = 3, max_notional_multiple: float = 1.0,
) -> dict[str, Any]:
    """Return a risk decision and quantity estimate for a hypothetical paper trade.

    Quantity is capped by both stop-distance risk sizing and a maximum notional
    multiple of equity. This function never submits or simulates an order.
    """
    numeric = {
        "equity": equity, "price": price, "stop_distance_pct": stop_distance_pct,
        "daily_loss_pct": daily_loss_pct, "drawdown_pct": drawdown_pct,
        "risk_per_trade_pct": risk_per_trade_pct,
        "max_daily_loss_pct": max_daily_loss_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "max_notional_multiple": max_notional_multiple,
    }
    if any(not math.isfinite(float(value)) for value in numeric.values()):
        raise ValueError("risk inputs must be finite")
    if equity <= 0 or price <= 0 or stop_distance_pct <= 0:
        raise ValueError("equity, price, and stop_distance_pct must be positive")
    if not 0 < risk_per_trade_pct <= 5:
        raise ValueError("risk_per_trade_pct must be in (0, 5]")
    if max_daily_loss_pct <= 0 or max_drawdown_pct <= 0 or max_notional_multiple <= 0:
        raise ValueError("risk limits and notional cap must be positive")
    if consecutive_losses < 0 or max_consecutive_losses < 1:
        raise ValueError("loss streak settings are invalid")
    if daily_loss_pct >= max_daily_loss_pct:
        return {"allowed": False, "quantity": 0.0, "notional": 0.0,
                "risk_amount": 0.0, "reason": "DAILY_LOSS_LIMIT"}
    if drawdown_pct >= max_drawdown_pct:
        return {"allowed": False, "quantity": 0.0, "notional": 0.0,
                "risk_amount": 0.0, "reason": "MAX_DRAWDOWN_LIMIT"}
    if consecutive_losses >= max_consecutive_losses:
        return {"allowed": False, "quantity": 0.0, "notional": 0.0,
                "risk_amount": 0.0, "reason": "LOSS_STREAK_LIMIT"}

    risk_amount = equity * risk_per_trade_pct / 100.0
    stop_fraction = stop_distance_pct / 100.0
    risk_sized_notional = risk_amount / stop_fraction
    notional_cap = equity * max_notional_multiple
    notional = min(risk_sized_notional, notional_cap)
    quantity = notional / price
    return {
        "allowed": True, "quantity": quantity, "notional": notional,
        "risk_amount": notional * stop_fraction,
        "reason": "WITHIN_LIMITS",
    }

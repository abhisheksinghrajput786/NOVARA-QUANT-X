"""Past-only market regime labels and regime-conditioned strategy diagnostics.

Labels are computed from completed candles only. Volatility thresholds use
historical observations strictly before the current candle.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from statistics import median
from typing import Any

from data_engine.backtesting import load_candles_csv
from data_engine.strategy_research import build_targets


def _ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period < 1:
        raise ValueError("ema_period must be positive")
    if len(values) < period:
        return out
    current = sum(values[:period]) / period
    out[period - 1] = current
    alpha = 2.0 / (period + 1.0)
    for i in range(period, len(values)):
        current = alpha * values[i] + (1.0 - alpha) * current
        out[i] = current
    return out


def _rolling_volatility(candles: list[dict[str, Any]], period: int) -> list[float | None]:
    if period < 2:
        raise ValueError("volatility_period must be at least 2")
    closes = [float(row["close"]) for row in candles]
    returns = [None] + [
        math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))
    ]
    result: list[float | None] = [None] * len(candles)
    for i in range(period, len(candles)):
        window = [float(value) for value in returns[i - period + 1:i + 1]
                  if value is not None]
        if len(window) == period:
            mean = sum(window) / period
            result[i] = math.sqrt(sum((value - mean) ** 2 for value in window) / period)
    return result


def classify_market_regimes(
    candles: list[dict[str, Any]], *, ema_period: int = 50,
    slope_lookback: int = 10, trend_threshold_pct: float = 0.5,
    volatility_period: int = 20, volatility_history: int = 100,
) -> list[str]:
    """Return BULL/BEAR/SIDEWAYS + HIGH/LOW/UNKNOWN volatility per candle."""
    if ema_period < 2 or slope_lookback < 1 or volatility_history < 10:
        raise ValueError("invalid regime lookback settings")
    if trend_threshold_pct < 0 or not math.isfinite(trend_threshold_pct):
        raise ValueError("trend_threshold_pct must be finite and non-negative")
    closes = [float(row["close"]) for row in candles]
    averages = _ema(closes, ema_period)
    volatility = _rolling_volatility(candles, volatility_period)
    labels: list[str] = []
    for i in range(len(candles)):
        direction = "UNKNOWN"
        prior = i - slope_lookback
        if prior >= 0 and averages[i] is not None and averages[prior] is not None:
            baseline = float(averages[prior])
            slope_pct = ((float(averages[i]) / baseline) - 1.0) * 100 if baseline else 0.0
            if slope_pct >= trend_threshold_pct and closes[i] >= float(averages[i]):
                direction = "BULL"
            elif slope_pct <= -trend_threshold_pct and closes[i] <= float(averages[i]):
                direction = "BEAR"
            else:
                direction = "SIDEWAYS"

        vol_label = "UNKNOWN"
        current_vol = volatility[i]
        # Strictly prior volatility observations: no current/future threshold leakage.
        history = [float(value) for value in volatility[max(0, i - volatility_history):i]
                   if value is not None]
        if current_vol is not None and len(history) >= 10:
            vol_label = "HIGH_VOL" if current_vol > median(history) else "LOW_VOL"
        labels.append(f"{direction}_{vol_label}")
    return labels


def regime_strategy_report(
    candles: list[dict[str, Any]], *, symbol: str = "UNKNOWN",
    fee_bps: float = 5.0, slippage_bps: float = 2.0,
    ema_period: int = 50, slope_lookback: int = 10,
    trend_threshold_pct: float = 0.5, volatility_period: int = 20,
    volatility_history: int = 100,
) -> list[dict[str, Any]]:
    """Measure each fixed strategy by the regime known at its signal candle.

    Each interval is open[i] to open[i+1]. Exposure is the target from close[i-1],
    applied at open[i]. Fee/slippage are charged on position changes at open[i].
    """
    if not 0 <= fee_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("fee_bps and slippage_bps must be in [0, 10000)")
    if len(candles) < max(ema_period + slope_lookback + 2, volatility_period + 12):
        raise ValueError("not enough candles for regime warmup")
    labels = classify_market_regimes(
        candles, ema_period=ema_period, slope_lookback=slope_lookback,
        trend_threshold_pct=trend_threshold_pct, volatility_period=volatility_period,
        volatility_history=volatility_history,
    )
    closes = [float(row["close"]) for row in candles]
    fee_cost = (fee_bps + slippage_bps) / 10000.0
    rows: list[dict[str, Any]] = []
    for strategy in ("sma", "ema", "rsi"):
        targets = build_targets(closes, strategy)
        groups: dict[str, list[float]] = {}
        current_position = 0
        for i in range(1, len(candles) - 1):
            target = targets[i - 1]
            if target is None:
                target = current_position
            target = int(target)
            turnover_cost = abs(target - current_position) * fee_cost
            open_now = float(candles[i]["open"])
            open_next = float(candles[i + 1]["open"])
            underlying_return = open_next / open_now - 1.0
            interval_return = target * underlying_return - turnover_cost
            groups.setdefault(labels[i - 1], []).append(interval_return)
            current_position = target

        for regime, returns in sorted(groups.items()):
            equity = 1.0
            peak = 1.0
            max_drawdown = 0.0
            for value in returns:
                equity *= max(0.0, 1.0 + value)
                peak = max(peak, equity)
                if peak > 0:
                    max_drawdown = max(max_drawdown, (peak - equity) / peak)
            rows.append({
                "symbol": symbol, "strategy": strategy, "regime": regime,
                "intervals": len(returns),
                "positive_interval_pct": sum(value > 0 for value in returns) / len(returns) * 100,
                "compounded_return_pct": (equity - 1.0) * 100,
                "max_drawdown_pct": max_drawdown * 100,
                "fee_bps": fee_bps, "slippage_bps": slippage_bps,
            })
    return rows


def write_regime_report(input_path: str | Path, symbol: str, output_path: str | Path,
                        **kwargs: Any) -> list[dict[str, Any]]:
    candles = load_candles_csv(input_path)
    rows = regime_strategy_report(candles, symbol=symbol, **kwargs)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = ["symbol", "strategy", "regime", "intervals", "positive_interval_pct",
              "compounded_return_pct", "max_drawdown_pct", "fee_bps", "slippage_bps"]
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return rows

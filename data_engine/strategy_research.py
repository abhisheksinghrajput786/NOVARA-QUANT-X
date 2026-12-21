"""Fixed-rule strategy comparison with chronological out-of-sample evaluation.

Signals use completed closes and are filled at the following candle open.
This module is for research only; it does not place orders.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

from data_engine.backtesting import load_candles_csv


def sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    total = 0.0
    for i, value in enumerate(values):
        total += value
        if i >= period:
            total -= values[i - period]
        if i >= period - 1:
            out[i] = total / period
    return out


def ema(values: list[float], period: int) -> list[float | None]:
    if period < 1:
        raise ValueError("EMA period must be positive")
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    current = sum(values[:period]) / period
    out[period - 1] = current
    alpha = 2.0 / (period + 1.0)
    for i in range(period, len(values)):
        current = alpha * values[i] + (1.0 - alpha) * current
        out[i] = current
    return out


def rsi(values: list[float], period: int = 14) -> list[float | None]:
    if period < 1:
        raise ValueError("RSI period must be positive")
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    gains = [max(values[i] - values[i - 1], 0.0) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], 0.0) for i in range(1, len(values))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def value(gain: float, loss: float) -> float:
        if loss == 0:
            return 100.0 if gain > 0 else 50.0
        return 100.0 - 100.0 / (1.0 + gain / loss)

    out[period] = value(avg_gain, avg_loss)
    for i in range(period + 1, len(values)):
        change_index = i - 1
        avg_gain = (avg_gain * (period - 1) + gains[change_index]) / period
        avg_loss = (avg_loss * (period - 1) + losses[change_index]) / period
        out[i] = value(avg_gain, avg_loss)
    return out


def build_targets(closes: list[float], strategy: str) -> list[int | None]:
    """Return desired exposure: +1 long, -1 short, 0 flat; None during warmup."""
    if strategy == "sma":
        fast, slow = sma(closes, 20), sma(closes, 50)
        return [None if a is None or b is None else (1 if a > b else -1 if a < b else 0)
                for a, b in zip(fast, slow)]
    if strategy == "ema":
        fast, slow = ema(closes, 12), ema(closes, 26)
        return [None if a is None or b is None else (1 if a > b else -1 if a < b else 0)
                for a, b in zip(fast, slow)]
    if strategy == "rsi":
        values = rsi(closes, 14)
        # Mean-reversion baseline: enter against extremes, flatten near midpoint.
        return [None if value is None else (1 if value < 30 else -1 if value > 70 else 0)
                for value in values]
    raise ValueError(f"unknown strategy: {strategy}")


def evaluate_targets(
    candles: list[dict[str, Any]], targets: list[int | None], *,
    start_index: int, end_index: int, initial_equity: float, fee_bps: float, slippage_bps: float,
) -> dict[str, Any]:
    """Evaluate a segment; position changes fill at next open after a close signal."""
    if len(candles) != len(targets):
        raise ValueError("targets length must match candles")
    if start_index < 0 or end_index > len(candles) or end_index - start_index < 2:
        raise ValueError("segment must contain at least two candles")
    if initial_equity <= 0 or not math.isfinite(initial_equity):
        raise ValueError("initial_equity must be finite and positive")
    if not 0 <= fee_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("fee/slippage must be in [0, 10000)")
    fee, slip = fee_bps / 10000, slippage_bps / 10000
    cash, direction, qty, entry, entry_fee = initial_equity, 0, 0.0, 0.0, 0.0
    trades: list[dict[str, Any]] = []
    curve = [{"open_time": candles[start_index]["open_time"], "equity": cash}]
    entry_time = None

    def close(raw: float, timestamp: int) -> None:
        nonlocal cash, direction, qty, entry, entry_fee, entry_time
        fill = raw * (1 - slip if direction == 1 else 1 + slip)
        gross = qty * (fill - entry) * direction
        exit_fee = qty * fill * fee
        net = gross - entry_fee - exit_fee
        cash += gross - exit_fee
        trades.append({"entry_open_time": entry_time, "exit_open_time": timestamp,
                       "side": "LONG" if direction == 1 else "SHORT",
                       "entry_price": entry, "exit_price": fill,
                       "gross_pnl": gross, "entry_fee": entry_fee,
                       "exit_fee": exit_fee, "total_fees": entry_fee + exit_fee,
                       "net_pnl": net})
        direction, qty, entry, entry_fee, entry_time = 0, 0.0, 0.0, 0.0, None

    def open_pos(target: int, raw: float, timestamp: int) -> None:
        nonlocal cash, direction, qty, entry, entry_fee, entry_time
        direction = target
        entry = raw * (1 + slip if target == 1 else 1 - slip)
        qty = cash / entry
        entry_fee = qty * entry * fee
        cash -= entry_fee
        entry_time = timestamp

    for i in range(start_index + 1, end_index):
        target = targets[i - 1]
        if target is None:
            target = direction
        if target != direction:
            if direction:
                close(float(candles[i]["open"]), int(candles[i]["open_time"]))
            if target:
                open_pos(int(target), float(candles[i]["open"]), int(candles[i]["open_time"]))
        mark = float(candles[i]["close"])
        equity = cash + (qty * (mark - entry) * direction if direction else 0.0)
        curve.append({"open_time": candles[i]["open_time"], "equity": equity})
    if direction:
        close(float(candles[end_index - 1]["close"]), int(candles[end_index - 1]["open_time"]))
        curve[-1]["equity"] = cash

    peak, max_dd = initial_equity, 0.0
    for point in curve:
        peak = max(peak, point["equity"])
        max_dd = max(max_dd, (peak - point["equity"]) / peak if peak > 0 else 0.0)
    wins = sum(t["net_pnl"] > 0 for t in trades)
    gross_wins = sum(t["net_pnl"] for t in trades if t["net_pnl"] > 0)
    gross_losses = abs(sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0))
    total_gross_pnl = sum(t["gross_pnl"] for t in trades)
    total_fees = sum(t["total_fees"] for t in trades)
    gross_profit = sum(t["gross_pnl"] for t in trades if t["gross_pnl"] > 0)
    gross_loss = abs(sum(t["gross_pnl"] for t in trades if t["gross_pnl"] < 0))
    return {
        "initial_equity": initial_equity, "final_equity": cash,
        "net_pnl": cash - initial_equity, "total_gross_pnl": total_gross_pnl,
        "gross_profit": gross_profit, "gross_loss": gross_loss,
        "total_fees": total_fees,
        "return_pct": (cash / initial_equity - 1) * 100,
        "max_drawdown_pct": max_dd * 100, "trades": len(trades),
        "win_rate_pct": wins / len(trades) * 100 if trades else 0.0,
        "profit_factor": gross_wins / gross_losses if gross_losses else (math.inf if gross_wins else 0.0),
        "trade_details": trades,
    }


def run_research(
    candles: list[dict[str, Any]], *, split_ratio: float = 0.7,
    initial_equity: float = 1000.0, fee_bps: float = 5.0, slippage_bps: float = 2.0,
) -> list[dict[str, Any]]:
    """Compare fixed baselines on chronological in-sample and out-of-sample segments."""
    if not 0.5 <= split_ratio <= 0.9:
        raise ValueError("split_ratio must be between 0.5 and 0.9")
    split = int(len(candles) * split_ratio)
    if split < 52 or len(candles) - split < 10:
        raise ValueError("need at least 52 in-sample and 10 out-of-sample candles")
    closes = [float(row["close"]) for row in candles]
    results = []
    for strategy in ("sma", "ema", "rsi"):
        targets = build_targets(closes, strategy)
        for segment, start, end in (("in_sample", 0, split), ("out_of_sample", split - 1, len(candles))):
            result = evaluate_targets(
                candles, targets, start_index=start, end_index=end,
                initial_equity=initial_equity, fee_bps=fee_bps, slippage_bps=slippage_bps,
            )
            results.append({"strategy": strategy, "segment": segment,
                            "candles": end - start - 1, **{
                                key: value for key, value in result.items() if key != "trade_details"
                            }})
    return results


def research_csv(input_path: str | Path, symbol: str, output_path: str | Path, **kwargs: Any) -> list[dict[str, Any]]:
    candles = load_candles_csv(input_path)
    results = run_research(candles, **kwargs)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = ["symbol", "strategy", "segment", "candles", "initial_equity", "final_equity",
              "return_pct", "max_drawdown_pct", "trades", "win_rate_pct", "profit_factor"]
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in results:
            writer.writerow({"symbol": symbol, **row})
    return results

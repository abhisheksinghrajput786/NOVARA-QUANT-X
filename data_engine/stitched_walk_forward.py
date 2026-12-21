"""Continuous, stitched walk-forward portfolio simulation (research only)."""
from __future__ import annotations

import math
from typing import Any

from data_engine.advanced_strategies import build_all_targets
from data_engine.strategy_research import evaluate_targets


def run_stitched_walk_forward(
    candles: list[dict[str, Any]], *, train_candles: int = 720,
    test_candles: int = 168, initial_equity: float = 1000.0,
    fee_bps: float = 5.0, slippage_bps: float = 2.0,
    min_train_trades: int = 2,
) -> dict[str, Any]:
    """Select on each prior train window, then trade contiguous OOS candles.

    Unlike run_walk_forward's independent fold summaries, this carries cash and
    any open position across fold boundaries. It forces liquidation only once,
    at the final OOS candle close, and includes that exit fee/slippage.
    """
    if train_candles < 52 or test_candles < 2:
        raise ValueError("train_candles must be >= 52 and test_candles >= 2")
    if len(candles) < train_candles + 2:
        raise ValueError("not enough candles for the first train/test fold")
    if initial_equity <= 0 or not math.isfinite(initial_equity):
        raise ValueError("initial_equity must be finite and positive")
    if not 0 <= fee_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("fee/slippage must be in [0, 10000)")
    if min_train_trades < 0:
        raise ValueError("min_train_trades must be non-negative")

    # Build all six fixed candidates once from past-only indicator calculations.
    targets = build_all_targets(candles)
    strategy_names = tuple(sorted(targets))
    fee, slip = fee_bps / 10000.0, slippage_bps / 10000.0
    cash, direction, qty, entry, entry_fee = initial_equity, 0, 0.0, 0.0, 0.0
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    folds: list[dict[str, Any]] = []

    def mark(price: float) -> float:
        return cash + (qty * (price - entry) * direction if direction else 0.0)

    def close_position(raw_price: float, timestamp: int) -> None:
        nonlocal cash, direction, qty, entry, entry_fee
        fill = raw_price * (1.0 - slip if direction == 1 else 1.0 + slip)
        gross = qty * (fill - entry) * direction
        exit_fee = qty * fill * fee
        net = gross - entry_fee - exit_fee
        cash += gross - exit_fee
        trades.append({"exit_open_time": timestamp,
                       "side": "LONG" if direction == 1 else "SHORT",
                       "quantity": qty, "entry_price": entry, "exit_price": fill,
                       "gross_pnl": gross, "entry_fee": entry_fee,
                       "exit_fee": exit_fee, "net_pnl": net})
        direction, qty, entry, entry_fee = 0, 0.0, 0.0, 0.0

    def open_position(target: int, raw_price: float, timestamp: int) -> None:
        nonlocal cash, direction, qty, entry, entry_fee
        direction = target
        entry = raw_price * (1.0 + slip if target == 1 else 1.0 - slip)
        qty = cash / entry
        entry_fee = qty * entry * fee
        cash -= entry_fee

    first_test = train_candles
    equity_curve.append({"index": first_test - 1,
                         "open_time": candles[first_test - 1]["open_time"],
                         "equity": initial_equity, "event": "OOS_START"})
    fold_number = 0
    for test_start in range(first_test, len(candles), test_candles):
        test_end = min(test_start + test_candles, len(candles))
        if test_end - test_start < 1:
            continue
        train_start = max(0, test_start - train_candles)
        scores = []
        candidate_diagnostics: dict[str, dict[str, float | int]] = {}
        for name in strategy_names:
            train_result = evaluate_targets(
                candles, targets[name], start_index=train_start,
                end_index=test_start, initial_equity=initial_equity,
                fee_bps=fee_bps, slippage_bps=slippage_bps,
            )
            score = train_result["return_pct"] - 0.5 * train_result["max_drawdown_pct"]
            candidate_diagnostics[name] = {
                "score": score,
                "return_pct": train_result["return_pct"],
                "max_drawdown_pct": train_result["max_drawdown_pct"],
                "trades": train_result["trades"],
            }
            if train_result["trades"] >= min_train_trades:
                scores.append((score, name))
        selected = max(scores, key=lambda item: (item[0], item[1]))[1] if scores else "flat"
        selection_score = max(scores, key=lambda item: (item[0], item[1]))[0] if scores else 0.0
        start_equity = mark(float(candles[test_start - 1]["close"]))
        start_trade_count = len(trades)

        for i in range(test_start, test_end):
            target = 0 if selected == "flat" else targets[selected][i - 1]
            if target is None:
                target = direction
            if target != direction:
                if direction:
                    close_position(float(candles[i]["open"]), int(candles[i]["open_time"]))
                if target:
                    open_position(int(target), float(candles[i]["open"]), int(candles[i]["open_time"]))
            equity = mark(float(candles[i]["close"]))
            equity_curve.append({"index": i, "open_time": candles[i]["open_time"],
                                 "equity": equity, "event": "OOS"})
        end_equity = mark(float(candles[test_end - 1]["close"]))
        fold_number += 1
        folds.append({
            "fold": fold_number, "train_start_index": train_start,
            "train_end_index_exclusive": test_start, "test_start_index": test_start,
            "test_end_index_exclusive": test_end, "selected_strategy": selected,
            "selection_score": selection_score, "start_equity": start_equity,
            "end_equity": end_equity,
            "return_pct": (end_equity / start_equity - 1.0) * 100.0 if start_equity else 0.0,
            "closed_trades": len(trades) - start_trade_count,
            # Persist all six training-window scores so selection is auditable.
            **{
                f"train_{metric}_{name}": value
                for name, metrics in candidate_diagnostics.items()
                for metric, value in metrics.items()
            },
        })

    # One final liquidation makes the stitched account fully realized.
    if direction:
        last = candles[-1]
        close_position(float(last["close"]), int(last["open_time"]))
        equity_curve[-1]["equity"] = cash
        equity_curve[-1]["event"] = "FINAL_LIQUIDATION"
    else:
        equity_curve[-1]["event"] = "FINAL_OOS_CLOSE"

    peak = initial_equity
    max_drawdown = 0.0
    for point in equity_curve:
        peak = max(peak, float(point["equity"]))
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - float(point["equity"])) / peak)
    final_equity = cash
    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] < 0]
    gross_wins = sum(t["net_pnl"] for t in wins)
    gross_losses = abs(sum(t["net_pnl"] for t in losses))
    summary = {
        "initial_equity": initial_equity, "final_equity": final_equity,
        "net_pnl": final_equity - initial_equity,
        "total_return_pct": (final_equity / initial_equity - 1.0) * 100.0,
        "max_drawdown_pct": max_drawdown * 100.0,
        "folds": len(folds), "profitable_folds": sum(f["return_pct"] > 0 for f in folds),
        "losing_folds": sum(f["return_pct"] < 0 for f in folds),
        "trades": len(trades), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": len(wins) / len(trades) * 100.0 if trades else 0.0,
        "profit_factor": gross_wins / gross_losses if gross_losses else ("infinite" if gross_wins else 0.0),
        "total_entry_fees": sum(t["entry_fee"] for t in trades),
        "total_exit_fees": sum(t["exit_fee"] for t in trades),
        "funding_included": False, "live_orders_enabled": False,
    }
    return {"summary": summary, "folds": folds, "equity_curve": equity_curve, "trades": trades}

"""Expanding-window walk-forward research with strict train/test separation."""
from __future__ import annotations

from typing import Any

from data_engine.strategy_research import build_targets, evaluate_targets

STRATEGIES = ("sma", "ema", "rsi")


def run_walk_forward(
    candles: list[dict[str, Any]], *, train_candles: int = 120,
    test_candles: int = 48, step_candles: int | None = None,
    initial_equity: float = 1000.0, fee_bps: float = 5.0,
    slippage_bps: float = 2.0, min_train_trades: int = 2,
) -> list[dict[str, Any]]:
    """Choose a baseline using only the immediately preceding training window.

    Each test fold is simulated flat from its first next-open execution. The
    chosen strategy is not reselected using any data inside that test fold.
    """
    if train_candles < 52 or test_candles < 2:
        raise ValueError("train_candles must be >= 52 and test_candles >= 2")
    step = test_candles if step_candles is None else step_candles
    if step < 1 or min_train_trades < 0:
        raise ValueError("step_candles must be positive and min_train_trades non-negative")
    if len(candles) < train_candles + 2:
        raise ValueError("not enough candles for the first train/test fold")
    closes = [float(row["close"]) for row in candles]
    targets = {name: build_targets(closes, name) for name in STRATEGIES}
    output: list[dict[str, Any]] = []
    fold = 0
    test_start = train_candles
    while test_start < len(candles):
        test_end = min(test_start + test_candles, len(candles))
        if test_end - test_start < 2:
            break
        train_start = max(0, test_start - train_candles)
        scored = []
        for strategy in STRATEGIES:
            result = evaluate_targets(
                candles, targets[strategy], start_index=train_start,
                end_index=test_start, initial_equity=initial_equity,
                fee_bps=fee_bps, slippage_bps=slippage_bps,
            )
            score = result["return_pct"] - 0.5 * result["max_drawdown_pct"]
            eligible = result["trades"] >= min_train_trades
            scored.append((eligible, score, strategy, result))
        eligible_rows = [item for item in scored if item[0]]
        if eligible_rows:
            selected = max(eligible_rows, key=lambda item: (item[1], item[2]))
            strategy = selected[2]
            selection_reason = "BEST_TRAINING_SCORE"
        else:
            strategy = "flat"
            selection_reason = "INSUFFICIENT_TRAINING_TRADES"
        if strategy == "flat":
            test_targets = [0] * len(candles)
        else:
            test_targets = targets[strategy]
        test_result = evaluate_targets(
            candles, test_targets, start_index=test_start - 1,
            end_index=test_end, initial_equity=initial_equity,
            fee_bps=fee_bps, slippage_bps=slippage_bps,
        )
        fold += 1
        output.append({
            "fold": fold, "train_start_index": train_start,
            "train_end_index_exclusive": test_start,
            "test_start_index": test_start, "test_end_index_exclusive": test_end,
            "selected_strategy": strategy, "selection_reason": selection_reason,
            "training_score": selected[1] if eligible_rows else 0.0,
            "test_candles": test_end - test_start,
            "test_return_pct": test_result["return_pct"],
            "test_max_drawdown_pct": test_result["max_drawdown_pct"],
            "test_trades": test_result["trades"],
            "test_win_rate_pct": test_result["win_rate_pct"],
        })
        test_start += step
    return output

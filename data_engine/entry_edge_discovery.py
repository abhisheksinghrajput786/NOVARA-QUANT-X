"""Chronological entry-filter discovery using past-only OHLCV features.

Filters are evaluated on a fixed TP/SL/horizon outcome. This module is
research-only: it never forecasts live prices or places exchange orders.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from data_engine.edge_discovery import _net_return_pct, _outcome
from data_engine.market_psychology import build_psychology_features
from data_engine.market_regimes import classify_market_regimes


def _mean_stats(values: list[float]) -> dict[str, Any]:
    n = len(values)
    if not n:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
                "average_net_return_pct": None, "std_error_pct": None,
                "lower_confidence_bound_net_pct": None}
    wins = sum(v > 0 for v in values)
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(variance / n)
    return {"trades": n, "wins": wins, "losses": n - wins,
            "win_rate_pct": wins / n * 100,
            "average_net_return_pct": mean, "std_error_pct": se,
            "lower_confidence_bound_net_pct": mean - 1.96 * se}


def _filters(side: str) -> list[tuple[str, Callable[[int, list[str], list[dict[str, Any]]], bool]]]:
    pressure = (lambda f: f["psychology_score_proxy"] >= 0.25) if side == "LONG" else (
        lambda f: f["psychology_score_proxy"] <= -0.25)
    close_ok = (lambda f: f["close_location"] >= 0.70) if side == "LONG" else (
        lambda f: f["close_location"] <= 0.30)
    sweep_key = "liquidity_sweep_low_proxy" if side == "LONG" else "liquidity_sweep_high_proxy"
    trend = "BULL" if side == "LONG" else "BEAR"

    specs: list[tuple[str, Callable[[int, list[str], list[dict[str, Any]]], bool]]] = [
        ("ALL_SIGNALS", lambda i, r, f: True),
    ]
    for regime in ("BULL", "BEAR", "SIDEWAYS"):
        for volatility in ("HIGH_VOL", "LOW_VOL"):
            label = f"{regime}_{volatility}"
            specs.append((f"REGIME={label}", lambda i, r, f, label=label: r[i] == label))
    specs.extend([
        ("VOLUME_RATIO>=1.25", lambda i, r, f: f[i]["volume_ratio_vs_prior"] >= 1.25),
        ("VOLUME_RATIO>=1.50", lambda i, r, f: f[i]["volume_ratio_vs_prior"] >= 1.50),
        ("CLOSE_LOCATION_DIRECTIONAL", lambda i, r, f: close_ok(f[i])),
        ("PSYCHOLOGY_PRESSURE_DIRECTIONAL", lambda i, r, f: pressure(f[i])),
        ("SWEEP_RECLAIM_DIRECTIONAL", lambda i, r, f: bool(f[i][sweep_key])),
        (f"{trend}_REGIME_AND_PRESSURE", lambda i, r, f: r[i].startswith(trend + "_") and pressure(f[i])),
        ("VOLUME_AND_PRESSURE", lambda i, r, f: f[i]["volume_ratio_vs_prior"] >= 1.25 and pressure(f[i])),
        ("CLOSE_LOCATION_AND_PRESSURE", lambda i, r, f: close_ok(f[i]) and pressure(f[i])),
    ])
    return specs


def run_entry_edge_discovery(
    candles: list[dict[str, Any]], *, train_lookback: int = 20000,
    test_size: int = 5000, target_pct: float = 0.01,
    stop_pct: float = 0.005, horizon: int = 24,
    min_train_trades: int = 40, fee_bps: float = 5.0,
    slippage_bps: float = 2.0,
) -> dict[str, Any]:
    """Select entry filters on strictly prior data; evaluate once on each next fold."""
    if train_lookback < 100 or test_size < 100 or min_train_trades < 2 or horizon < 1:
        raise ValueError("train_lookback/test_size must be >=100, min_train_trades >=2, horizon >=1")
    if not 0 < target_pct < 1 or not 0 < stop_pct < 1:
        raise ValueError("target_pct and stop_pct must be between 0 and 1")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("fees and slippage must be non-negative")
    if len(candles) <= train_lookback + horizon + 100:
        raise ValueError("not enough candles for at least one train/test fold")
    for i, row in enumerate(candles):
        vals = [float(row[k]) for k in ("open", "high", "low", "close", "volume")]
        if not all(math.isfinite(v) for v in vals) or min(vals[:4]) <= 0 or vals[4] < 0:
            raise ValueError(f"invalid OHLCV at candle index {i}")
        if vals[1] < max(vals[0], vals[2], vals[3]) or vals[2] > min(vals[0], vals[3]):
            raise ValueError(f"inconsistent OHLC at candle index {i}")

    regimes = classify_market_regimes(candles)
    psychology = build_psychology_features(candles)
    cost_pct = 2.0 * (fee_bps + slippage_bps) / 100.0
    stride = horizon
    signal_limit = len(candles) - horizon
    sides: dict[str, Any] = {}

    for side in ("LONG", "SHORT"):
        specs = _filters(side)
        folds: list[dict[str, Any]] = []
        oos_records: list[dict[str, Any]] = []
        test_start = train_lookback
        fold_no = 0
        while test_start + horizon < signal_limit:
            fold_no += 1
            test_end = min(test_start + test_size, signal_limit)
            train_start = max(0, test_start - train_lookback)
            train_indices = list(range(train_start, test_start - horizon, stride))
            test_indices = list(range(test_start, test_end - horizon, stride))
            rows = []
            for name, predicate in specs:
                returns = []
                for idx in train_indices:
                    if not predicate(idx, regimes, psychology):
                        continue
                    won = _outcome(candles, idx, side, target_pct, stop_pct, horizon)
                    if won is not None:
                        returns.append(_net_return_pct(won, target_pct, stop_pct, cost_pct))
                rows.append({"filter": name, **_mean_stats(returns)})
            eligible = [row for row in rows if row["trades"] >= min_train_trades
                        and row["lower_confidence_bound_net_pct"] is not None
                        and row["lower_confidence_bound_net_pct"] > 0]
            eligible.sort(key=lambda x: (x["lower_confidence_bound_net_pct"],
                                         x["average_net_return_pct"], x["trades"]), reverse=True)
            selected = eligible[0] if eligible else None
            test_values = []
            if selected:
                predicate = next(fn for name, fn in specs if name == selected["filter"])
                for idx in test_indices:
                    if not predicate(idx, regimes, psychology):
                        continue
                    won = _outcome(candles, idx, side, target_pct, stop_pct, horizon)
                    if won is None:
                        continue
                    value = _net_return_pct(won, target_pct, stop_pct, cost_pct)
                    test_values.append(value)
                    oos_records.append({"return_pct": value, "filter": selected["filter"],
                                        "fold": fold_no, "signal_index": idx})
            diagnostics = sorted(rows, key=lambda x: (
                x["lower_confidence_bound_net_pct"] if x["lower_confidence_bound_net_pct"] is not None else float("-inf"),
                x["average_net_return_pct"] if x["average_net_return_pct"] is not None else float("-inf"),
                x["trades"]), reverse=True)
            folds.append({
                "fold": fold_no,
                "training_signal_range": [train_start, test_start - horizon - 1],
                "test_signal_range": [test_start, test_end - horizon - 1],
                "candidate_filters": len(rows),
                "eligible_filters": len(eligible),
                "selection": selected or {"status": "NO_TRADE"},
                "test": _mean_stats(test_values),
                "top_training_filters": diagnostics[:8],
                "top_eligible_filters": eligible[:8],
            })
            test_start = test_end

        oos_values = [x["return_pct"] for x in oos_records]
        sides[side] = {
            "folds": folds,
            "out_of_sample": _mean_stats(oos_values),
            "selected_filter_counts": {
                name: sum(1 for f in folds if f["selection"].get("filter") == name)
                for name, _ in specs
            },
            "no_trade_folds": sum(f["selection"].get("status") == "NO_TRADE" for f in folds),
            "oos_selected_filters": [x["filter"] for x in oos_records],
        }

    return {
        "evaluation": "nested_chronological_entry_filter_discovery",
        "candles": len(candles), "train_lookback_candles": train_lookback,
        "test_fold_size_candles": test_size, "signal_stride_candles": stride,
        "fixed_outcome": {"target_pct": target_pct, "stop_pct": stop_pct,
                          "horizon_candles": horizon},
        "minimum_training_trades": min_train_trades,
        "fee_bps_per_side": fee_bps, "slippage_bps_per_side": slippage_bps,
        "round_trip_cost_pct": cost_pct,
        "training_test_windows_disjoint": True,
        "test_outcome_windows_non_overlapping": True,
        "features_use_signal_candle_and_prior_data_only": True,
        "selection_rule": "Select the filter with the highest positive 95% lower confidence bound of mean net training return; otherwise NO_TRADE.",
        "forecast": False, "order_placed": False,
        "limitations": [
            "OHLCV psychology and sweep fields are heuristic proxies, not observed trader intent or full order flow.",
            "The fixed TP/SL outcome is candle-based; same-candle target/stop ties resolve stop-first.",
            "Filter search creates multiple-comparison risk; a final untouched holdout and paper study remain mandatory.",
            "Funding, market impact, queue position, liquidation, and partial fills are excluded.",
            "No live signals or exchange orders are produced.",
        ],
        "LONG": sides["LONG"], "SHORT": sides["SHORT"],
    }

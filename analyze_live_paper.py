"""Analyze a saved NOVARA live paper account; performs no network calls or orders."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def analyze_state(state: dict[str, Any]) -> dict[str, Any]:
    cfg = state.get("config", {})
    trades = state.get("trades", [])
    curve = state.get("equity_curve", [])
    initial = float(cfg.get("initial_equity", 0.0))
    if not math.isfinite(initial) or initial <= 0:
        raise ValueError("state has an invalid initial_equity")
    if not isinstance(trades, list) or not isinstance(curve, list):
        raise ValueError("state trades and equity_curve must be lists")

    realized = sum(float(t.get("net_pnl", 0.0)) for t in trades)
    wins = [float(t.get("net_pnl", 0.0)) for t in trades if float(t.get("net_pnl", 0.0)) > 0]
    losses = [float(t.get("net_pnl", 0.0)) for t in trades if float(t.get("net_pnl", 0.0)) < 0]
    gross_profit = sum(wins)
    gross_loss_abs = abs(sum(losses))
    profit_factor = gross_profit / gross_loss_abs if gross_loss_abs else (None if not gross_profit else "infinite")

    peak = initial
    max_dd = 0.0
    for point in curve:
        equity = float(point["equity"])
        if not math.isfinite(equity):
            raise ValueError("equity curve contains a non-finite value")
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100)

    direction = int(state.get("direction", 0))
    quantity = float(state.get("quantity", 0.0))
    entry = float(state.get("entry_price", 0.0))
    entry_fee = float(state.get("entry_fee", 0.0))
    mark = float(curve[-1]["mark_price"]) if curve else entry
    open_gross = quantity * (mark - entry) * direction if direction else 0.0
    fee_rate = float(cfg.get("fee_bps", 0.0)) / 10000.0
    slip_rate = float(cfg.get("slippage_bps", 0.0)) / 10000.0
    estimated_exit_fill = mark * (1 - slip_rate if direction == 1 else 1 + slip_rate) if direction else mark
    estimated_exit_fee = quantity * estimated_exit_fill * fee_rate if direction else 0.0
    open_net_estimate = open_gross - entry_fee - estimated_exit_fee if direction else 0.0
    current_equity = float(curve[-1]["equity"]) if curve else float(state.get("cash", initial))
    total_fees = sum(float(t.get("entry_fee", 0.0)) + float(t.get("exit_fee", 0.0)) for t in trades)
    total_fees += entry_fee + estimated_exit_fee if direction else 0.0

    return {
        "initial_equity": initial,
        "current_marked_equity": current_equity,
        "marked_pnl": current_equity - initial,
        "marked_return_pct": (current_equity / initial - 1) * 100,
        "realized_net_pnl": realized,
        "closed_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": len(wins) / len(trades) * 100 if trades else 0.0,
        "average_win": gross_profit / len(wins) if wins else 0.0,
        "average_loss": sum(losses) / len(losses) if losses else 0.0,
        "profit_factor": profit_factor,
        "max_drawdown_pct": max_dd,
        "total_fees_including_open_estimate": total_fees,
        "open_position": "LONG" if direction == 1 else "SHORT" if direction == -1 else "FLAT",
        "open_quantity": quantity,
        "open_unrealized_gross_pnl": open_gross,
        "open_net_pnl_if_closed_now_estimate": open_net_estimate,
        "estimated_net_pnl_if_closed_now": realized + open_net_estimate,
        "blocked_entries": int(state.get("blocked_entries", 0)),
        "risk_checks": int(state.get("risk_checks", 0)),
        "missed_signals": int(state.get("missed_signals", 0)),
        "funding_included": False,
        "live_orders_enabled": False,
        "note": "Open-position close estimate includes configured adverse slippage and exit fee; funding, liquidation and market impact are excluded."
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", default="data/live_paper/BTCUSDT_1m_state.json")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    state = json.loads(Path(args.state_file).read_text(encoding="utf-8"))
    report = analyze_state(state)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    print("NOVARA QUANT X | LIVE PAPER PERFORMANCE")
    print("Paper-only report; no exchange orders or network calls.")
    for key, value in report.items():
        if isinstance(value, float):
            print(f"{key}: {value:.6f}")
        else:
            print(f"{key}: {value}")


if __name__ == "__main__":
    main()

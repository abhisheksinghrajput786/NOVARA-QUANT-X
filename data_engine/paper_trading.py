"""Historical-candle paper broker with risk gates; never connects to an exchange."""
from __future__ import annotations

import csv
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data_engine.risk_controls import assess_trade_risk
from data_engine.strategy_research import build_targets


def run_paper_simulation(
    candles: list[dict[str, Any]], *, strategy: str = "sma",
    initial_equity: float = 1000.0, fee_bps: float = 5.0,
    slippage_bps: float = 2.0, stop_distance_pct: float = 1.0,
    risk_per_trade_pct: float = 0.5, max_daily_loss_pct: float = 2.0,
    max_drawdown_pct: float = 10.0, max_consecutive_losses: int = 3,
    max_notional_multiple: float = 1.0,
) -> dict[str, Any]:
    """Replay a fixed signal strategy. Signals at close fill at next candle open.

    stop_distance_pct is used ONLY for sizing risk estimates. No stop orders are
    simulated. Funding is excluded because no funding-rate series is supplied.
    """
    if len(candles) < 2:
        raise ValueError("at least two candles are required")
    numeric = (initial_equity, fee_bps, slippage_bps, stop_distance_pct,
               risk_per_trade_pct, max_daily_loss_pct, max_drawdown_pct,
               max_notional_multiple)
    if any(not math.isfinite(float(x)) for x in numeric):
        raise ValueError("all numeric parameters must be finite")
    if initial_equity <= 0 or not 0 <= fee_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("invalid equity, fee, or slippage")
    if stop_distance_pct <= 0:
        raise ValueError("stop_distance_pct must be positive")

    closes = [float(c["close"]) for c in candles]
    targets = build_targets(closes, strategy)
    fee, slip = fee_bps / 10000.0, slippage_bps / 10000.0
    cash = initial_equity
    direction, qty, entry_price, entry_fee = 0, 0.0, 0.0, 0.0
    entry_time = None
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    peak_equity = initial_equity
    day_key = None
    day_start_equity = initial_equity
    consecutive_losses = 0
    blocked_entries = 0
    risk_checks = 0

    def marked_equity(mark: float) -> float:
        return cash + (qty * (mark - entry_price) * direction if direction else 0.0)

    def close_position(raw_price: float, timestamp: int) -> None:
        nonlocal cash, direction, qty, entry_price, entry_fee, entry_time, consecutive_losses
        fill = raw_price * (1.0 - slip if direction == 1 else 1.0 + slip)
        gross = qty * (fill - entry_price) * direction
        exit_fee = qty * fill * fee
        net = gross - entry_fee - exit_fee
        cash += gross - exit_fee
        trades.append({
            "entry_open_time": entry_time, "exit_open_time": timestamp,
            "side": "LONG" if direction == 1 else "SHORT",
            "quantity": qty, "entry_price": entry_price, "exit_price": fill,
            "gross_pnl": gross, "entry_fee": entry_fee, "exit_fee": exit_fee,
            "net_pnl": net,
        })
        consecutive_losses = consecutive_losses + 1 if net < 0 else 0
        direction, qty, entry_price, entry_fee, entry_time = 0, 0.0, 0.0, 0.0, None

    for i in range(1, len(candles)):
        candle = candles[i]
        timestamp = int(candle["open_time"])
        utc_day = datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).date().isoformat()
        current_mark = float(candle["open"])
        if utc_day != day_key:
            day_key = utc_day
            day_start_equity = marked_equity(current_mark)
        current_equity = marked_equity(current_mark)
        peak_equity = max(peak_equity, current_equity)
        daily_loss_pct = max(0.0, (day_start_equity - current_equity) / day_start_equity * 100.0) if day_start_equity > 0 else 0.0
        drawdown_pct = max(0.0, (peak_equity - current_equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0

        target = targets[i - 1]
        if target is None:
            target = direction
        target = int(target)
        if target != direction:
            if direction:
                close_position(current_mark, timestamp)
                current_equity = cash
                peak_equity = max(peak_equity, current_equity)
                daily_loss_pct = max(0.0, (day_start_equity - current_equity) / day_start_equity * 100.0) if day_start_equity > 0 else 0.0
                drawdown_pct = max(0.0, (peak_equity - current_equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0
            if target:
                risk_checks += 1
                risk = assess_trade_risk(
                    equity=max(cash, 1e-12), price=current_mark,
                    stop_distance_pct=stop_distance_pct,
                    daily_loss_pct=daily_loss_pct, drawdown_pct=drawdown_pct,
                    consecutive_losses=consecutive_losses,
                    risk_per_trade_pct=risk_per_trade_pct,
                    max_daily_loss_pct=max_daily_loss_pct,
                    max_drawdown_pct=max_drawdown_pct,
                    max_consecutive_losses=max_consecutive_losses,
                    max_notional_multiple=max_notional_multiple,
                )
                if risk["allowed"]:
                    direction = target
                    entry_price = current_mark * (1.0 + slip if target == 1 else 1.0 - slip)
                    qty = float(risk["quantity"])
                    entry_fee = qty * entry_price * fee
                    cash -= entry_fee
                    entry_time = timestamp
                else:
                    blocked_entries += 1

        close_mark = float(candle["close"])
        equity = marked_equity(close_mark)
        peak_equity = max(peak_equity, equity)
        equity_curve.append({"open_time": timestamp, "equity": equity})
    if direction:
        last = candles[-1]
        close_position(float(last["close"]), int(last["open_time"]))
        if equity_curve:
            equity_curve[-1]["equity"] = cash

    final_equity = cash
    peak = initial_equity
    max_dd = 0.0
    for point in equity_curve:
        peak = max(peak, float(point["equity"]))
        max_dd = max(max_dd, (peak - float(point["equity"])) / peak if peak > 0 else 0.0)
    wins = sum(t["net_pnl"] > 0 for t in trades)
    gross_wins = sum(t["net_pnl"] for t in trades if t["net_pnl"] > 0)
    gross_losses = abs(sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0))
    return {
        "strategy": strategy, "candles": len(candles),
        "initial_equity": initial_equity, "final_equity": final_equity,
        "net_pnl": final_equity - initial_equity,
        "return_pct": (final_equity / initial_equity - 1.0) * 100.0,
        "max_drawdown_pct": max_dd * 100.0, "trade_count": len(trades),
        "win_rate_pct": wins / len(trades) * 100.0 if trades else 0.0,
        "profit_factor": gross_wins / gross_losses if gross_losses else (math.inf if gross_wins else 0.0),
        "blocked_entries": blocked_entries, "risk_checks": risk_checks,
        "fee_bps": fee_bps, "slippage_bps": slippage_bps,
        "funding_included": False, "stop_orders_simulated": False,
        "trades": trades, "equity_curve": equity_curve,
    }


def write_paper_outputs(result: dict[str, Any], output_dir: str | Path, symbol: str) -> tuple[Path, Path, Path]:
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    summary = destination / f"{symbol}_paper_summary.csv"
    trades_path = destination / f"{symbol}_paper_trades.csv"
    equity_path = destination / f"{symbol}_paper_equity.csv"
    summary_fields = [k for k, v in result.items() if k not in {"trades", "equity_curve"}]
    with summary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["symbol", *summary_fields])
        writer.writeheader()
        writer.writerow({"symbol": symbol, **{k: result[k] for k in summary_fields}})
    trade_fields = ["entry_open_time", "exit_open_time", "side", "quantity", "entry_price",
                    "exit_price", "gross_pnl", "entry_fee", "exit_fee", "net_pnl"]
    with trades_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=trade_fields)
        writer.writeheader()
        writer.writerows(result["trades"])
    with equity_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["open_time", "equity"])
        writer.writeheader()
        writer.writerows(result["equity_curve"])
    return summary, trades_path, equity_path

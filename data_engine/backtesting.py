"""Conservative candle-based SMA crossover backtester.

Signals are computed from completed candle closes and executed at the next
candle open. Fees and adverse slippage are charged on both entry and exit.
This is research simulation, not an execution engine.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = ("open_time", "open", "high", "low", "close", "volume")
EXPECTED_INTERVAL_MS = 3_600_000


def find_candle_gaps(candles: list[dict[str, Any]], expected_interval_ms: int = EXPECTED_INTERVAL_MS) -> list[dict[str, int]]:
    """Return explicit missing-hour intervals; never infer or synthesize candles."""
    if expected_interval_ms <= 0:
        raise ValueError("expected_interval_ms must be positive")
    gaps = []
    for previous, current in zip(candles, candles[1:]):
        delta = int(current["open_time"]) - int(previous["open_time"])
        if delta > expected_interval_ms and delta % expected_interval_ms == 0:
            missing = delta // expected_interval_ms - 1
            gaps.append({
                "previous_open_time": int(previous["open_time"]),
                "next_open_time": int(current["open_time"]),
                "missing_candles": missing,
            })
        elif delta != expected_interval_ms:
            raise ValueError(
                f"timestamps are not on a continuous {expected_interval_ms} ms grid: "
                f"delta={delta} ms"
            )
    return gaps


def load_candles_csv(path: str | Path, *, allow_gaps: bool = False) -> list[dict[str, Any]]:
    """Load and validate OHLCV candles; reject hourly gaps unless explicitly allowed.

    Research runners use the safe default. allow_gaps=True is intended only
    for diagnostics; downstream outcome calculations must segment the data first.
    """
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)
    candles: list[dict[str, Any]] = []
    previous_time = -1
    with source.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [field for field in REQUIRED_FIELDS if field not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"CSV missing required columns: {', '.join(missing)}")
        for line_number, row in enumerate(reader, start=2):
            try:
                candle = {
                    "open_time": int(row["open_time"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid numeric candle at CSV line {line_number}") from exc
            values = [candle[key] for key in ("open", "high", "low", "close", "volume")]
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f"non-finite OHLCV value at CSV line {line_number}")
            if candle["open_time"] <= previous_time:
                raise ValueError("candles must have unique, strictly increasing open_time")
            if min(candle["open"], candle["high"], candle["low"], candle["close"]) <= 0:
                raise ValueError(f"OHLC prices must be positive at CSV line {line_number}")
            if candle["volume"] < 0:
                raise ValueError(f"volume cannot be negative at CSV line {line_number}")
            if candle["high"] < max(candle["open"], candle["close"], candle["low"]):
                raise ValueError(f"inconsistent high price at CSV line {line_number}")
            if candle["low"] > min(candle["open"], candle["close"], candle["high"]):
                raise ValueError(f"inconsistent low price at CSV line {line_number}")
            candles.append(candle)
            previous_time = candle["open_time"]
    if not candles:
        raise ValueError("CSV contains no candles")
    gaps = find_candle_gaps(candles)
    if gaps and not allow_gaps:
        missing_count = sum(item["missing_candles"] for item in gaps)
        first = gaps[0]
        raise ValueError(
            f"CSV contains {missing_count} missing hourly candles across {len(gaps)} gaps; "
            f"first gap: {first['previous_open_time']} -> {first['next_open_time']}. "
            "Research on gapped data is blocked to prevent indicators and trade outcomes "
            "from crossing missing intervals. Use the dataset gap audit; do not synthesize candles."
        )
    return candles


def _sma(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    rolling = 0.0
    for index, value in enumerate(values):
        rolling += value
        if index >= period:
            rolling -= values[index - period]
        if index >= period - 1:
            result[index] = rolling / period
    return result


def run_sma_backtest(
    candles: list[dict[str, Any]],
    *,
    fast_period: int = 20,
    slow_period: int = 50,
    initial_equity: float = 1000.0,
    fee_bps: float = 5.0,
    slippage_bps: float = 2.0,
    allow_short: bool = True,
) -> dict[str, Any]:
    """Run 1x-notional SMA crossover simulation with next-open fills.

    Direction is +1 long, -1 short, or 0 flat. No leverage, funding, liquidation,
    or intra-candle stop simulation is included; those limitations are reported.
    """
    if fast_period < 1 or slow_period <= fast_period:
        raise ValueError("periods must satisfy 1 <= fast_period < slow_period")
    if initial_equity <= 0 or not math.isfinite(initial_equity):
        raise ValueError("initial_equity must be a finite positive number")
    if not 0 <= fee_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("fee_bps and slippage_bps must be between 0 and 10000")
    if len(candles) < slow_period + 2:
        raise ValueError(f"at least {slow_period + 2} candles are required")
    closes = [float(row["close"]) for row in candles]
    fast = _sma(closes, fast_period)
    slow = _sma(closes, slow_period)
    fee_rate = fee_bps / 10000.0
    slip_rate = slippage_bps / 10000.0

    cash = float(initial_equity)
    direction = 0
    quantity = 0.0
    entry_fill = 0.0
    entry_fee = 0.0
    entry_index = -1
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = [
        {"open_time": candles[0]["open_time"], "equity": cash}
    ]

    def close_position(raw_price: float, index: int) -> None:
        nonlocal cash, direction, quantity, entry_fill, entry_fee, entry_index
        exit_fill = raw_price * (1 - slip_rate if direction == 1 else 1 + slip_rate)
        gross_pnl = quantity * (exit_fill - entry_fill) * direction
        exit_fee = quantity * exit_fill * fee_rate
        net_pnl = gross_pnl - entry_fee - exit_fee
        cash += gross_pnl - exit_fee
        trades.append({
            "entry_open_time": candles[entry_index]["open_time"],
            "exit_open_time": candles[index]["open_time"],
            "side": "LONG" if direction == 1 else "SHORT",
            "entry_price": entry_fill,
            "exit_price": exit_fill,
            "quantity": quantity,
            "gross_pnl": gross_pnl,
            "entry_fee": entry_fee,
            "exit_fee": exit_fee,
            "net_pnl": net_pnl,
            "return_on_initial_equity_pct": net_pnl / initial_equity * 100,
        })
        direction = 0
        quantity = 0.0
        entry_fill = 0.0
        entry_fee = 0.0
        entry_index = -1

    def open_position(target: int, raw_price: float, index: int) -> None:
        nonlocal cash, direction, quantity, entry_fill, entry_fee, entry_index
        direction = target
        entry_fill = raw_price * (1 + slip_rate if target == 1 else 1 - slip_rate)
        quantity = cash / entry_fill
        entry_fee = quantity * entry_fill * fee_rate
        cash -= entry_fee
        entry_index = index

    # At candle i open, execute the signal calculated using candle i-1 close.
    for index in range(1, len(candles)):
        prior = index - 1
        target = direction
        if fast[prior] is not None and slow[prior] is not None:
            if fast[prior] > slow[prior]:
                target = 1
            elif fast[prior] < slow[prior]:
                target = -1 if allow_short else 0

        if target != direction:
            if direction:
                close_position(float(candles[index]["open"]), index)
            if target:
                open_position(target, float(candles[index]["open"]), index)

        mark = float(candles[index]["close"])
        unrealized = quantity * (mark - entry_fill) * direction if direction else 0.0
        equity_curve.append({
            "open_time": candles[index]["open_time"],
            "equity": cash + unrealized,
        })

    if direction:
        close_position(float(candles[-1]["close"]), len(candles) - 1)
        equity_curve[-1]["equity"] = cash

    peak = float(initial_equity)
    max_drawdown = 0.0
    for point in equity_curve:
        peak = max(peak, point["equity"])
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - point["equity"]) / peak)

    final_equity = cash
    wins = [trade for trade in trades if trade["net_pnl"] > 0]
    losses = [trade for trade in trades if trade["net_pnl"] < 0]
    gross_wins = sum(trade["net_pnl"] for trade in wins)
    gross_losses = abs(sum(trade["net_pnl"] for trade in losses))
    profit_factor = gross_wins / gross_losses if gross_losses else (math.inf if wins else 0.0)
    return {
        "initial_equity": initial_equity,
        "final_equity": final_equity,
        "net_profit": final_equity - initial_equity,
        "total_return_pct": (final_equity / initial_equity - 1) * 100,
        "max_drawdown_pct": max_drawdown * 100,
        "trade_count": len(trades),
        "win_rate_pct": len(wins) / len(trades) * 100 if trades else 0.0,
        "profit_factor": profit_factor,
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
        "fast_period": fast_period,
        "slow_period": slow_period,
        "allow_short": allow_short,
        "candles": len(candles),
        "trades": trades,
        "equity_curve": equity_curve,
        "limitations": [
            "1x notional sizing; no leverage or liquidation model",
            "funding payments are not included",
            "signals use completed closes and execute at next candle open",
            "no intra-candle stop-loss or take-profit simulation",
            "results are historical simulation, not a forecast",
        ],
    }


def write_backtest_outputs(result: dict[str, Any], output_dir: str | Path, symbol: str) -> tuple[Path, Path]:
    """Write human-readable summary and detailed trades/equity CSVs."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    summary_path = target / f"{symbol}_sma_backtest_summary.csv"
    trades_path = target / f"{symbol}_sma_backtest_trades.csv"
    summary_fields = [
        "initial_equity", "final_equity", "net_profit", "total_return_pct",
        "max_drawdown_pct", "trade_count", "win_rate_pct", "profit_factor",
        "fee_bps", "slippage_bps", "fast_period", "slow_period", "allow_short", "candles",
    ]
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_fields)
        writer.writeheader()
        writer.writerow({key: result[key] for key in summary_fields})
    trade_fields = [
        "entry_open_time", "exit_open_time", "side", "entry_price", "exit_price",
        "quantity", "gross_pnl", "entry_fee", "exit_fee", "net_pnl",
        "return_on_initial_equity_pct",
    ]
    with trades_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=trade_fields)
        writer.writeheader()
        writer.writerows(result["trades"])
    return summary_path, trades_path

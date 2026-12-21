"""Public REST polling + persistent virtual portfolio. No exchange orders."""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from data_engine.historical_data import VALID_INTERVALS, normalize_kline
from data_engine.risk_controls import assess_trade_risk
from data_engine.strategy_research import build_targets


class TransientMarketDataError(RuntimeError):
    """A temporary network or exchange response failure that may be retried."""


def fetch_latest_klines(
    symbol: str, interval: str = "1m", limit: int = 500,
    base_url: str = "https://fapi.binance.com",
) -> list[dict[str, Any]]:
    """Fetch public USD-M Futures candles. HTTP 451 is surfaced, never bypassed."""
    if not symbol.isalnum() or symbol.upper() != symbol:
        raise ValueError("symbol must be uppercase alphanumeric")
    if interval not in VALID_INTERVALS:
        raise ValueError(f"unsupported interval: {interval}")
    if not 2 <= limit <= 1500:
        raise ValueError("limit must be between 2 and 1500")
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    url = f"{base_url.rstrip('/')}/fapi/v1/klines?{query}"
    request = urllib.request.Request(url, headers={"User-Agent": "NOVARA-QUANT-X/0.2"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 451:
            raise RuntimeError(
                "Binance returned HTTP 451: this network/region cannot access this endpoint. "
                "Stop here; do not use proxies or geographic restriction bypasses."
            ) from exc
        if exc.code in (408, 425, 429) or 500 <= exc.code <= 599:
            raise TransientMarketDataError(
                f"Binance temporary HTTP {exc.code}; retry is permitted"
            ) from exc
        raise RuntimeError(f"Binance public klines request failed: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise TransientMarketDataError(
            f"Binance temporary network/response failure: {exc}"
        ) from exc
    if not isinstance(payload, list):
        raise RuntimeError("Unexpected Binance klines response")
    rows = [normalize_kline(row) for row in payload]
    rows.sort(key=lambda row: row["open_time"])
    if any(rows[i]["open_time"] >= rows[i + 1]["open_time"] for i in range(len(rows) - 1)):
        raise RuntimeError("Exchange returned duplicate or unordered candle timestamps")
    return rows


def fetch_with_retries(
    symbol: str, interval: str, limit: int, *,
    attempts: int = 5, base_delay: float = 2.0, max_delay: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """Retry temporary public-data failures with bounded exponential backoff."""
    if attempts < 1 or base_delay < 0 or max_delay < base_delay:
        raise ValueError("invalid retry configuration")
    for attempt in range(attempts):
        try:
            return fetch_latest_klines(symbol, interval, limit)
        except TransientMarketDataError:
            if attempt + 1 >= attempts:
                raise
            delay = min(max_delay, base_delay * (2 ** attempt))
            print(
                f"Temporary market-data connection failure; "
                f"retry {attempt + 1}/{attempts - 1} in {delay:g}s."
            )
            sleep(delay)
    raise RuntimeError("unreachable retry state")


class LivePaperAccount:
    """Persistent one-symbol paper account; each completed signal fills next candle open."""

    def __init__(
        self, state_path: str | Path, *, initial_equity: float = 1000.0,
        fee_bps: float = 5.0, slippage_bps: float = 2.0,
        stop_distance_pct: float = 1.0, risk_per_trade_pct: float = 0.5,
        max_daily_loss_pct: float = 2.0, max_drawdown_pct: float = 10.0,
        max_consecutive_losses: int = 3, max_notional_multiple: float = 1.0,
    ) -> None:
        values = (initial_equity, fee_bps, slippage_bps, stop_distance_pct,
                  risk_per_trade_pct, max_daily_loss_pct, max_drawdown_pct,
                  max_notional_multiple)
        if any(not math.isfinite(float(x)) for x in values):
            raise ValueError("all configuration values must be finite")
        if initial_equity <= 0 or fee_bps < 0 or slippage_bps < 0 or stop_distance_pct <= 0:
            raise ValueError("invalid equity, costs, or stop-distance sizing assumption")
        self.path = Path(state_path)
        self.config = {
            "initial_equity": initial_equity, "fee_bps": fee_bps,
            "slippage_bps": slippage_bps, "stop_distance_pct": stop_distance_pct,
            "risk_per_trade_pct": risk_per_trade_pct,
            "max_daily_loss_pct": max_daily_loss_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "max_consecutive_losses": max_consecutive_losses,
            "max_notional_multiple": max_notional_multiple,
        }
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if self.state.get("config") != self.config:
                raise RuntimeError("Saved paper account config differs; use a new --state-file to reset")
        else:
            self.state = {
                "config": self.config, "cash": initial_equity, "direction": 0,
                "quantity": 0.0, "entry_price": 0.0, "entry_fee": 0.0,
                "entry_time": None, "peak_equity": initial_equity,
                "day_key": None, "day_start_equity": initial_equity,
                "consecutive_losses": 0, "last_signal_open_time": None, "missed_signals": 0,
                "blocked_entries": 0, "risk_checks": 0, "trades": [],
                "equity_curve": [],
            }
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(self.state, indent=2, allow_nan=False), encoding="utf-8")
        temp.replace(self.path)

    def _equity(self, mark: float) -> float:
        s = self.state
        unrealized = s["quantity"] * (mark - s["entry_price"]) * s["direction"] if s["direction"] else 0.0
        return s["cash"] + unrealized

    def _close(self, raw_price: float, timestamp: int) -> None:
        s, cfg = self.state, self.config
        direction = s["direction"]
        slip, fee = cfg["slippage_bps"] / 10000, cfg["fee_bps"] / 10000
        fill = raw_price * (1 - slip if direction == 1 else 1 + slip)
        gross = s["quantity"] * (fill - s["entry_price"]) * direction
        exit_fee = s["quantity"] * fill * fee
        net = gross - s["entry_fee"] - exit_fee
        s["cash"] += gross - exit_fee
        s["trades"].append({
            "entry_timestamp_ms": s["entry_time"], "exit_timestamp_ms": timestamp,
            "side": "LONG" if direction == 1 else "SHORT",
            "quantity": s["quantity"], "entry_price": s["entry_price"],
            "exit_price": fill, "gross_pnl": gross, "entry_fee": s["entry_fee"],
            "exit_fee": exit_fee, "net_pnl": net,
        })
        s["consecutive_losses"] = s["consecutive_losses"] + 1 if net < 0 else 0
        s.update({"direction": 0, "quantity": 0.0, "entry_price": 0.0,
                  "entry_fee": 0.0, "entry_time": None})

    def mark_to_market(self, price: float, timestamp_ms: int) -> float:
        """Mark the virtual account at the latest observed market price."""
        if not math.isfinite(price) or price <= 0:
            raise ValueError("mark price must be finite and positive")
        s = self.state
        day_key = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).date().isoformat()
        equity_before_mark = self._equity(price)
        if day_key != s["day_key"]:
            s["day_key"] = day_key
            s["day_start_equity"] = equity_before_mark
        equity = self._equity(price)
        s["peak_equity"] = max(s["peak_equity"], equity)
        s["equity_curve"].append({"timestamp_ms": timestamp_ms, "equity": equity, "mark_price": price})
        self.save()
        return equity

    def process_signal(
        self, history: list[dict[str, Any]], signal_index: int,
        execution_candle: dict[str, Any], strategy: str,
        *, observed_time_ms: int | None = None,
    ) -> bool:
        """Process a completed signal at the latest price observed after its close."""
        s, cfg = self.state, self.config
        if signal_index < 0 or signal_index >= len(history):
            raise ValueError("signal_index is outside history")
        signal = history[signal_index]
        signal_time = int(signal["open_time"])
        if s["last_signal_open_time"] is not None and signal_time <= s["last_signal_open_time"]:
            return False
        closes = [float(row["close"]) for row in history[:signal_index + 1]]
        target = build_targets(closes, strategy)[-1]
        s["last_signal_open_time"] = signal_time
        if target is None:
            self.save()
            return False

        # The current candle's close field is the latest traded price observed
        # by this poll, not a future candle-open fill.
        timestamp = int(observed_time_ms if observed_time_ms is not None else execution_candle["open_time"])
        price = float(execution_candle["close"])
        self.mark_to_market(price, timestamp)
        equity = self._equity(price)
        s["peak_equity"] = max(s["peak_equity"], equity)
        daily_loss = max(0.0, (s["day_start_equity"] - equity) / s["day_start_equity"] * 100) if s["day_start_equity"] > 0 else 0.0
        drawdown = max(0.0, (s["peak_equity"] - equity) / s["peak_equity"] * 100) if s["peak_equity"] > 0 else 0.0
        target = int(target)
        if target != s["direction"]:
            if s["direction"]:
                self._close(price, timestamp)
                equity = self._equity(price)
                s["peak_equity"] = max(s["peak_equity"], equity)
                daily_loss = max(0.0, (s["day_start_equity"] - equity) / s["day_start_equity"] * 100) if s["day_start_equity"] > 0 else 0.0
                drawdown = max(0.0, (s["peak_equity"] - equity) / s["peak_equity"] * 100) if s["peak_equity"] > 0 else 0.0
            if target:
                s["risk_checks"] += 1
                risk = assess_trade_risk(
                    equity=max(equity, 1e-12), price=price,
                    stop_distance_pct=cfg["stop_distance_pct"],
                    daily_loss_pct=daily_loss, drawdown_pct=drawdown,
                    consecutive_losses=s["consecutive_losses"],
                    risk_per_trade_pct=cfg["risk_per_trade_pct"],
                    max_daily_loss_pct=cfg["max_daily_loss_pct"],
                    max_drawdown_pct=cfg["max_drawdown_pct"],
                    max_consecutive_losses=cfg["max_consecutive_losses"],
                    max_notional_multiple=cfg["max_notional_multiple"],
                )
                if risk["allowed"]:
                    slip, fee = cfg["slippage_bps"] / 10000, cfg["fee_bps"] / 10000
                    s["direction"] = target
                    s["entry_price"] = price * (1 + slip if target == 1 else 1 - slip)
                    s["quantity"] = float(risk["quantity"])
                    s["entry_fee"] = s["quantity"] * s["entry_price"] * fee
                    s["cash"] -= s["entry_fee"]
                    s["entry_time"] = timestamp
                else:
                    s["blocked_entries"] += 1

        self.mark_to_market(price, timestamp)
        return True

    def export_reports(self, output_dir: str | Path, symbol: str) -> tuple[Path, Path, Path]:
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        s = self.state
        summary = output / f"{symbol}_live_paper_status.json"
        trades = output / f"{symbol}_live_paper_trades.csv"
        equity = output / f"{symbol}_live_paper_equity.csv"
        latest_mark = float(s["equity_curve"][-1]["equity"]) if s["equity_curve"] else s["cash"]
        summary.write_text(json.dumps({
            "symbol": symbol, "mode": "PUBLIC_MARKET_DATA_PAPER_ONLY",
            "cash": s["cash"], "latest_marked_equity": latest_mark,
            "open_position": "LONG" if s["direction"] == 1 else "SHORT" if s["direction"] == -1 else "FLAT",
            "open_quantity": s["quantity"], "closed_trades": len(s["trades"]),
            "blocked_entries": s["blocked_entries"], "risk_checks": s["risk_checks"],
            "missed_signals": s["missed_signals"],
            "funding_included": False, "stop_orders_simulated": False,
            "live_orders_enabled": False, "last_signal_open_time": s["last_signal_open_time"],
        }, indent=2), encoding="utf-8")
        trade_fields = ["entry_timestamp_ms", "exit_timestamp_ms", "side", "quantity", "entry_price",
                        "exit_price", "gross_pnl", "entry_fee", "exit_fee", "net_pnl"]
        with trades.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=trade_fields)
            writer.writeheader()
            writer.writerows(s["trades"])
        with equity.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["timestamp_ms", "equity", "mark_price"])
            writer.writeheader()
            writer.writerows(s["equity_curve"])
        return summary, trades, equity


def run_loop(args: argparse.Namespace) -> None:
    symbol = args.symbol.upper()
    state_path = Path(args.state_file or f"data/live_paper/{symbol}_{args.interval}_state.json")
    account = LivePaperAccount(
        state_path, initial_equity=args.initial_equity, fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps, stop_distance_pct=args.stop_distance_pct,
        risk_per_trade_pct=args.risk_per_trade_pct,
        max_daily_loss_pct=args.max_daily_loss_pct,
        max_drawdown_pct=args.max_drawdown_pct,
        max_consecutive_losses=args.max_consecutive_losses,
        max_notional_multiple=args.max_notional_multiple,
    )
    print(f"NOVARA live-data paper mode | {symbol} | {args.interval} | {args.strategy}")
    print("Public market data only. No API key, no exchange orders, no live trading.")
    while True:
        try:
            rows = fetch_with_retries(
                symbol, args.interval, args.limit,
                attempts=args.retry_attempts,
                base_delay=args.retry_base_delay,
                max_delay=args.retry_max_delay,
            )
        except TransientMarketDataError as exc:
            # Keep the saved account untouched and retry on the next poll cycle.
            print(f"Market data still unavailable after retries: {exc}")
            print(f"Will try again in {args.poll_seconds}s; saved paper state is preserved.")
            time.sleep(args.poll_seconds)
            continue
        now_ms = int(time.time() * 1000)
        closed = [row for row in rows if int(row["close_time"]) < now_ms]
        if len(closed) < 50:
            raise RuntimeError("Not enough completed candles to warm up the selected indicators")
        latest_price = float(rows[-1]["close"])
        if int(rows[-1]["close_time"]) < now_ms:
            print("Waiting for the next forming candle so a current observed price is available.")
        else:
            last_done = account.state["last_signal_open_time"]
            if last_done is None:
                account.state["last_signal_open_time"] = int(closed[-1]["open_time"])
                account.save()
                print("Initialized indicator history; waiting for the next completed candle.")
            else:
                new_signals = [row for row in closed if int(row["open_time"]) > int(last_done)]
                if new_signals:
                    # Do not pretend missed signals filled at old candle opens.
                    # Process only the newest signal at the current observed price.
                    account.state["missed_signals"] += max(0, len(new_signals) - 1)
                    account.process_signal(
                        closed, len(closed) - 1, rows[-1], args.strategy,
                        observed_time_ms=now_ms,
                    )
                    print(
                        f"Processed completed signal {closed[-1]['open_time']} at observed price "
                        f"{latest_price:.8f}; skipped missed signals: "
                        f"{account.state['missed_signals']}"
                    )
            account.mark_to_market(latest_price, now_ms)
        account.export_reports(args.output_dir, symbol)
        if args.once:
            return
        time.sleep(args.poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="1m", choices=sorted(VALID_INTERVALS))
    parser.add_argument("--strategy", choices=("sma", "ema", "rsi"), default="ema")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--poll-seconds", type=int, default=15)
    parser.add_argument("--retry-attempts", type=int, default=5,
                        help="attempts per poll cycle for temporary network/HTTP failures")
    parser.add_argument("--retry-base-delay", type=float, default=2.0,
                        help="initial retry delay in seconds; doubles after each failure")
    parser.add_argument("--retry-max-delay", type=float, default=30.0,
                        help="maximum retry delay in seconds")
    parser.add_argument("--once", action="store_true", help="fetch/process one cycle then exit")
    parser.add_argument("--initial-equity", type=float, default=1000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    parser.add_argument("--stop-distance-pct", type=float, default=1.0,
                        help="position sizing assumption only; no stop order is simulated")
    parser.add_argument("--risk-per-trade-pct", type=float, default=0.5)
    parser.add_argument("--max-daily-loss-pct", type=float, default=2.0)
    parser.add_argument("--max-drawdown-pct", type=float, default=10.0)
    parser.add_argument("--max-consecutive-losses", type=int, default=3)
    parser.add_argument("--max-notional-multiple", type=float, default=1.0)
    parser.add_argument("--state-file")
    parser.add_argument("--output-dir", default="data/live_paper")
    args = parser.parse_args()
    if args.poll_seconds < 5:
        parser.error("--poll-seconds must be at least 5 seconds")
    if args.retry_attempts < 1 or args.retry_base_delay < 0 or args.retry_max_delay < args.retry_base_delay:
        parser.error("invalid retry settings; attempts >= 1 and max delay >= base delay >= 0 are required")
    if not 50 <= args.limit <= 1500:
        parser.error("--limit must be between 50 and 1500")
    run_loop(args)


if __name__ == "__main__":
    main()

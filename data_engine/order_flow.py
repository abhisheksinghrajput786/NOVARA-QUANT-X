"""Order-flow and market-microstructure diagnostics from public snapshots.

Order-book depth is displayed liquidity, not executed volume. Snapshot walls can
be cancelled or spoofed. Signals are descriptive hypotheses, never causal proof.
"""
from __future__ import annotations

from typing import Any


def _levels(levels: list[list[Any]]) -> list[tuple[float, float]]:
    result = []
    for level in levels:
        if len(level) < 2:
            continue
        price, qty = float(level[0]), float(level[1])
        if price > 0 and qty > 0:
            result.append((price, qty))
    return result


def _imbalance(bid_value: float, ask_value: float) -> float:
    total = bid_value + ask_value
    return (bid_value - ask_value) / total if total else 0.0


def analyze_order_flow(
    order_book: dict[str, Any],
    trades: list[dict[str, Any]],
    candles: list[dict[str, Any]],
    *,
    open_interest_history: list[dict[str, Any]] | None = None,
    funding_history: list[dict[str, Any]] | None = None,
    depth_bands_bps: tuple[int, ...] = (5, 10, 25, 50),
) -> dict[str, Any]:
    """Describe displayed depth, executed taker flow, candle context and derivatives context."""
    bids = sorted(_levels(order_book.get("bids", [])), reverse=True)
    asks = sorted(_levels(order_book.get("asks", [])))
    if not bids or not asks:
        raise ValueError("order book must contain at least one valid bid and ask")
    if not candles:
        raise ValueError("at least one candle is required")
    best_bid, best_ask = bids[0][0], asks[0][0]
    if best_ask <= best_bid:
        raise ValueError("order book is crossed or invalid")
    mid = (best_bid + best_ask) / 2.0
    spread_bps = (best_ask - best_bid) / mid * 10000.0

    depth = {}
    for band in depth_bands_bps:
        if band <= 0:
            raise ValueError("depth bands must be positive")
        bid_notional = sum(p * q for p, q in bids if p >= mid * (1 - band / 10000))
        ask_notional = sum(p * q for p, q in asks if p <= mid * (1 + band / 10000))
        depth[str(band)] = {
            "bid_notional": bid_notional,
            "ask_notional": ask_notional,
            "imbalance": _imbalance(bid_notional, ask_notional),
            "interpretation": "bid_side_heavier" if bid_notional > ask_notional else "ask_side_heavier" if ask_notional > bid_notional else "balanced",
        }

    all_levels = [("bid", p, p * q) for p, q in bids] + [("ask", p, p * q) for p, q in asks]
    walls = sorted(all_levels, key=lambda row: row[2], reverse=True)[:5]

    buy_taker = sell_taker = 0.0
    buy_count = sell_count = 0
    for trade in trades:
        price = float(trade.get("price", trade.get("p", 0)))
        qty = float(trade.get("qty", trade.get("q", 0)))
        if price <= 0 or qty <= 0:
            continue
        notional = float(trade.get("quoteQty", price * qty))
        # Buyer is maker => seller was taker/aggressor.
        if bool(trade.get("isBuyerMaker", trade.get("m", False))):
            sell_taker += notional
            sell_count += 1
        else:
            buy_taker += notional
            buy_count += 1
    total_taker = buy_taker + sell_taker
    delta = buy_taker - sell_taker
    delta_pct = delta / total_taker if total_taker else 0.0

    candle = candles[-1]
    open_price, high, low, close = (float(candle[k]) for k in ("open", "high", "low", "close"))
    volume = float(candle.get("volume", 0))
    candle_direction = "up" if close > open_price else "down" if close < open_price else "flat"
    candle_range = max(high - low, 1e-12)
    close_location = (close - low) / candle_range
    taker_buy_quote = candle.get("taker_buy_quote_volume")
    taker_buy_base = candle.get("taker_buy_base_volume")
    candle_taker_buy_ratio = None
    prior_volumes = [float(row.get("volume", 0)) for row in candles[:-1][-20:]]
    avg_prior_volume = sum(prior_volumes) / len(prior_volumes) if prior_volumes else 0.0
    volume_ratio_vs_prior = volume / avg_prior_volume if avg_prior_volume > 0 else None
    if taker_buy_quote is not None and candle.get("quote_volume") is not None:
        quote_volume = float(candle["quote_volume"])
        candle_taker_buy_ratio = float(taker_buy_quote) / quote_volume if quote_volume else None
    elif taker_buy_base is not None and volume:
        candle_taker_buy_ratio = float(taker_buy_base) / volume

    oi_change_pct = None
    oi_direction = "unavailable"
    if open_interest_history and len(open_interest_history) >= 2:
        first_oi = float(open_interest_history[0].get("sumOpenInterest", open_interest_history[0].get("openInterest", 0)))
        last_oi = float(open_interest_history[-1].get("sumOpenInterest", open_interest_history[-1].get("openInterest", 0)))
        if first_oi > 0:
            oi_change_pct = (last_oi / first_oi - 1.0) * 100.0
            oi_direction = "rising" if oi_change_pct > 0.05 else "falling" if oi_change_pct < -0.05 else "flat"

    latest_funding = None
    if funding_history:
        latest_funding = float(funding_history[-1].get("fundingRate", 0))

    explanations: list[str] = []
    if delta_pct > 0.10:
        explanations.append("Recent executed trades show stronger aggressive buying.")
    elif delta_pct < -0.10:
        explanations.append("Recent executed trades show stronger aggressive selling.")
    else:
        explanations.append("Recent executed trade flow is relatively balanced.")
    if depth["10"]["imbalance"] > 0.15:
        explanations.append("Displayed bids outweigh asks near mid-price; this is potential support, not proof of demand.")
    elif depth["10"]["imbalance"] < -0.15:
        explanations.append("Displayed asks outweigh bids near mid-price; this is potential resistance, not proof of supply.")
    else:
        explanations.append("Near-price displayed depth is relatively balanced.")
    if candle_direction == "up" and delta_pct < -0.10:
        explanations.append("Price rose despite aggressive selling: possible passive-buy absorption or short covering; verify with follow-up data.")
    elif candle_direction == "down" and delta_pct > 0.10:
        explanations.append("Price fell despite aggressive buying: possible passive-sell absorption or trapped buyers; verify with follow-up data.")
    elif candle_direction == "up" and delta_pct > 0.10:
        explanations.append("Candle direction and aggressive buying agree.")
    elif candle_direction == "down" and delta_pct < -0.10:
        explanations.append("Candle direction and aggressive selling agree.")

    if oi_direction == "rising" and candle_direction == "up":
        explanations.append("Price and open interest both rose: new positions entered; trade-flow context is needed to infer directional pressure.")
    elif oi_direction == "rising" and candle_direction == "down":
        explanations.append("Price fell while open interest rose: new positions entered; short build-up is plausible if sell aggression confirms.")
    elif oi_direction == "falling" and candle_direction == "up":
        explanations.append("Price rose while open interest fell: position closing or short covering may contribute.")
    elif oi_direction == "falling" and candle_direction == "down":
        explanations.append("Price and open interest both fell: long unwinding or position reduction may contribute.")
    if latest_funding is not None:
        if latest_funding > 0.0005:
            explanations.append("Funding is notably positive: long-side positioning may be crowded; this is not a standalone reversal signal.")
        elif latest_funding < -0.0005:
            explanations.append("Funding is notably negative: short-side positioning may be crowded; this is not a standalone reversal signal.")

    return {
        "mid_price": mid,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread_bps": spread_bps,
        "order_book": {
            "depth_by_band_bps": depth,
            "largest_visible_levels": [
                {"side": side, "price": price, "notional": notional}
                for side, price, notional in walls
            ],
            "warning": "Snapshot liquidity can be cancelled, spoofed, hidden, or replenished; it is not executed volume.",
        },
        "executed_trade_flow": {
            "buy_taker_notional": buy_taker,
            "sell_taker_notional": sell_taker,
            "delta_notional": delta,
            "delta_pct_of_total": delta_pct,
            "buy_taker_trades": buy_count,
            "sell_taker_trades": sell_count,
            "trade_count": buy_count + sell_count,
        },
        "candle_context": {
            "direction": candle_direction,
            "open": open_price, "high": high, "low": low, "close": close,
            "volume": volume,
            "average_prior_volume": avg_prior_volume if prior_volumes else None,
            "volume_ratio_vs_prior": volume_ratio_vs_prior,
            "number_of_trades": candle.get("number_of_trades"),
            "close_location_in_range": close_location,
            "taker_buy_volume_ratio_if_available": candle_taker_buy_ratio,
        },
        "derivatives_context": {
            "open_interest_change_pct": oi_change_pct,
            "open_interest_direction": oi_direction,
            "latest_funding_rate": latest_funding,
        },
        "possible_explanations": explanations,
        "causal_proof": False,
        "next_candle_prediction_guaranteed": False,
        "order_placed": False,
    }

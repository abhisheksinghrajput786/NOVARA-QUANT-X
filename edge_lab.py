"""NOVARA EDGE LAB: causal hypothesis screening with chronological walk-forward OOS."""
import argparse
import json
import math
from data_engine.backtesting import load_candles_csv


def build_features(candles):
    n = len(candles)
    close = [float(c["close"]) for c in candles]
    high = [float(c["high"]) for c in candles]
    low = [float(c["low"]) for c in candles]
    volume = [float(c["volume"]) for c in candles]
    tr = []
    for i in range(n):
        prev = close[i - 1] if i else close[i]
        tr.append(max(high[i] - low[i], abs(high[i] - prev), abs(low[i] - prev)))
    rows = [None] * n
    for i in range(60, n):
        c = close[i]
        sma20 = sum(close[i-20:i]) / 20
        sma50 = sum(close[i-50:i]) / 50
        sd20 = math.sqrt(sum((x-sma20)**2 for x in close[i-20:i]) / 20)
        mom12 = c / close[i-12] - 1 if close[i-12] else 0
        atr = sum(tr[i-14:i]) / 14
        span = high[i] - low[i]
        vbase = sum(volume[i-20:i]) / 20
        prior_hi = max(high[i-20:i])
        prior_lo = min(low[i-20:i])
        rows[i] = {
            "trend": sma20 > sma50,
            "momentum": mom12,
            "zscore": (c-sma20)/sd20 if sd20 else 0,
            "vol_ratio": volume[i]/vbase if vbase else 0,
            "range_atr": span/atr if atr else 0,
            "close_loc": (c-low[i])/span if span else 0.5,
            "break_up": c > prior_hi,
            "break_down": c < prior_lo,
            "sweep_low": low[i] < prior_lo and c > prior_lo,
            "sweep_high": high[i] > prior_hi and c < prior_hi,
        }
    return rows


def hypotheses(f):
    if f is None:
        return []
    out = []
    # Fixed, interpretable hypotheses; thresholds are declared before OOS evaluation.
    if f["trend"] and f["momentum"] > 0.001:
        out.append(("trend_momentum", "LONG"))
    if (not f["trend"]) and f["momentum"] < -0.001:
        out.append(("trend_momentum", "SHORT"))
    if f["zscore"] <= -1.5:
        out.append(("mean_reversion", "LONG"))
    if f["zscore"] >= 1.5:
        out.append(("mean_reversion", "SHORT"))
    if f["break_up"] and f["vol_ratio"] >= 1.2 and f["close_loc"] >= 0.65:
        out.append(("volume_breakout", "LONG"))
    if f["break_down"] and f["vol_ratio"] >= 1.2 and f["close_loc"] <= 0.35:
        out.append(("volume_breakout", "SHORT"))
    if f["sweep_low"] and f["close_loc"] >= 0.65:
        out.append(("liquidity_sweep_reversal", "LONG"))
    if f["sweep_high"] and f["close_loc"] <= 0.35:
        out.append(("liquidity_sweep_reversal", "SHORT"))
    if f["range_atr"] >= 1.2 and f["close_loc"] >= 0.8:
        out.append(("volatility_expansion", "LONG"))
    if f["range_atr"] >= 1.2 and f["close_loc"] <= 0.2:
        out.append(("volatility_expansion", "SHORT"))
    return out


def evaluate(candles, rows, start, end, stride, horizon, cost_pct):
    grouped = {}
    for i in range(max(start, 60), min(end, len(candles)-horizon-1), stride):
        for name, side in hypotheses(rows[i]):
            entry = float(candles[i+1]["open"])
            exit_price = float(candles[i+horizon]["close"])
            sign = 1 if side == "LONG" else -1
            ret = (exit_price-entry)*sign/entry*100-cost_pct
            grouped.setdefault(name + "|" + side, []).append(ret)
    report = {}
    for key, values in grouped.items():
        n = len(values)
        mean = sum(values)/n
        var = sum((x-mean)**2 for x in values)/(n-1) if n > 1 else 0
        report[key] = {
            "trades": n, "mean_net_return_pct": mean,
            "lower_95_ci_pct": mean-1.96*math.sqrt(var/n),
            "win_rate_pct": sum(x > 0 for x in values)/n*100,
        }
    return report


def run(candles, train_lookback, test_size, min_trades, stride, horizon, fee_bps, slippage_bps):
    rows = build_features(candles)
    cost = 2*(fee_bps+slippage_bps)/100
    folds, start = [], max(train_lookback, 100)
    while start+horizon+1 < len(candles):
        end = min(start+test_size, len(candles)-horizon-1)
        train = evaluate(candles, rows, start-train_lookback, start-horizon, stride, horizon, cost)
        eligible = [(k,v) for k,v in train.items()
                    if v["trades"] >= min_trades and v["lower_95_ci_pct"] > 0]
        eligible.sort(key=lambda kv: (kv[1]["lower_95_ci_pct"], kv[1]["mean_net_return_pct"]), reverse=True)
        chosen = [{"hypothesis": k.split("|")[0], "side": k.split("|")[1], "training": v}
                  for k,v in eligible[:3]]
        oos = {}
        for item in chosen:
            key = item["hypothesis"] + "|" + item["side"]
            oos[key] = evaluate(candles, rows, start, end-horizon, stride, horizon, cost).get(key,
                {"trades": 0, "mean_net_return_pct": None, "lower_95_ci_pct": None, "win_rate_pct": None})
        folds.append({"fold": len(folds)+1, "training_range": [start-train_lookback, start-1],
                      "test_range": [start, end-1], "status": "SELECTED" if chosen else "NO_TRADE",
                      "eligible_hypothesis_count": len(eligible), "selected": chosen,
                      "out_of_sample": oos})
        if end >= len(candles)-horizon-1:
            break
        start = end
    selected_oos = [v for f in folds for v in f["out_of_sample"].values()]
    return {
        "evaluation": "novara_edge_lab_hypothesis_walk_forward",
        "candles": len(candles), "train_lookback": train_lookback, "test_size": test_size,
        "minimum_training_trades": min_trades, "signal_stride_candles": stride,
        "holding_horizon_candles": horizon, "estimated_round_trip_cost_pct": cost,
        "hypotheses": ["trend_momentum", "mean_reversion", "volume_breakout",
                       "liquidity_sweep_reversal", "volatility_expansion"],
        "fold_count": len(folds), "no_trade_folds": sum(f["status"] == "NO_TRADE" for f in folds),
        "selected_fold_count": sum(f["status"] == "SELECTED" for f in folds),
        "oos_trade_count": sum(v["trades"] for v in selected_oos),
        "folds": folds,
        "limitations": ["Fixed hypotheses and thresholds; not machine learning or a forecast.",
                        "Signals use completed candles and enter at the next candle open.",
                        "Close-to-close horizon exit; intrabar path and executable liquidity are unknown.",
                        "Funding, market impact, order-book depth, partial fills and gaps are excluded.",
                        "Multiple hypothesis testing can inflate false discoveries; require a final untouched holdout.",
                        "No exchange orders or live trading."]
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True)
    p.add_argument("--train-lookback", type=int, default=20000)
    p.add_argument("--test-size", type=int, default=5000)
    p.add_argument("--min-train-trades", type=int, default=40)
    p.add_argument("--stride", type=int, default=12)
    p.add_argument("--horizon", type=int, default=12)
    p.add_argument("--fee-bps", type=float, default=5)
    p.add_argument("--slippage-bps", type=float, default=2)
    a = p.parse_args()
    if not 1000 <= a.train_lookback <= 50000 or not 500 <= a.test_size <= 20000:
        raise ValueError("lookback/test outside safe limits")
    if not 10 <= a.min_train_trades <= 500 or not 1 <= a.stride <= 240 or not 1 <= a.horizon <= 240:
        raise ValueError("minimum/stride/horizon outside safe limits")
    if not 0 <= a.fee_bps <= 50 or not 0 <= a.slippage_bps <= 50:
        raise ValueError("cost outside safe limits")
    print(json.dumps(run(load_candles_csv(a.input), a.train_lookback, a.test_size,
                         a.min_train_trades, a.stride, a.horizon, a.fee_bps, a.slippage_bps),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Independent fixed-rule validation of the previously observed liquidity-sweep SHORT hypothesis."""
import argparse, json, math
from pathlib import Path
from data_engine.backtesting import load_candles_csv


def evaluate_symbol(path, horizon, costs, holdout_fraction):
    candles = load_candles_csv(str(path))
    n = len(candles)
    split = int(n * (1.0 - holdout_fraction))
    signals = []
    # Freeze rule from discovery: sweep above prior 20-candle high, close back below it,
    # and close in bottom 35% of the signal candle. Enter next open, exit after horizon.
    for i in range(max(60, split), n-horizon-1):
        prior_high = max(float(x["high"]) for x in candles[i-20:i])
        hi, lo, close = float(candles[i]["high"]), float(candles[i]["low"]), float(candles[i]["close"])
        span = hi-lo
        close_loc = (close-lo)/span if span > 0 else 0.5
        if hi > prior_high and close < prior_high and close_loc <= 0.35:
            entry = float(candles[i+1]["open"])
            exit_price = float(candles[i+horizon]["close"])
            if entry > 0:
                gross = (entry-exit_price)/entry*100
                signals.append(gross)
    results = {}
    for cost in costs:
        net = [x-cost for x in signals]
        count = len(net)
        mean = sum(net)/count if count else None
        var = sum((x-mean)**2 for x in net)/(count-1) if count > 1 else 0
        results[str(round(cost, 3))] = {
            "trades": count, "mean_net_return_pct": mean,
            "lower_95_ci_pct": mean-1.96*math.sqrt(var/count) if count else None,
            "win_rate_pct": sum(x>0 for x in net)/count*100 if count else None,
            "profit_factor": (sum(x for x in net if x>0)/abs(sum(x for x in net if x<0)))
                if any(x<0 for x in net) else (None if not any(x>0 for x in net) else "infinite")
        }
    return {"symbol": path.stem.replace("_1h",""), "candles": n,
            "holdout_start_index": split, "holdout_fraction": holdout_fraction,
            "fixed_rule": "20-candle prior-high sweep; close below prior high; close location <= 0.35; SHORT",
            "horizon_candles": horizon, "raw_signal_count": len(signals), "cost_scenarios": results}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols", default="BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT")
    p.add_argument("--data-dir", default="data/historical")
    p.add_argument("--horizon", type=int, default=12)
    p.add_argument("--holdout-fraction", type=float, default=0.30)
    a=p.parse_args()
    if not 1 <= a.horizon <= 240 or not 0.1 <= a.holdout_fraction <= 0.5:
        raise ValueError("horizon or holdout fraction outside safe limits")
    costs=[0.14,0.20,0.30]
    reports=[]; missing=[]; excluded=[]
    for symbol in [x.strip().upper() for x in a.symbols.split(",") if x.strip()]:
        path=Path(a.data_dir)/(symbol+"_1h.csv")
        if not path.exists():
            missing.append(symbol)
            continue
        try:
            reports.append(evaluate_symbol(path,a.horizon,costs,a.holdout_fraction))
        except ValueError as exc:
            excluded.append({"symbol": symbol, "reason": str(exc)})
    print(json.dumps({
        "evaluation":"independent_fixed_liquidity_sweep_short_validation",
        "selection_or_optimization":"none; rule frozen before validation",
        "holdout_policy":"last chronological 30% of each available symbol file; no parameter fitting",
        "cost_scenarios_pct_round_trip":costs,
        "symbols_requested":[x.strip().upper() for x in a.symbols.split(",") if x.strip()],
        "symbols_evaluated":[x["symbol"] for x in reports],
        "symbols_missing":missing,
        "symbols_excluded_for_data_quality":excluded,
        "reports":reports,
        "limitations":["This is a historical holdout, not a guarantee of future results.",
          "Cross-symbol validation is only possible for locally available CSVs.",
          "Close-based exits simplify execution; funding, order-book depth, impact, gaps and partial fills are excluded.",
          "The hypothesis was previously observed during BTC research; BTC holdout is not fully pristine.",
          "No exchange orders or live trading."]
    },indent=2,allow_nan=False))


if __name__=="__main__":
    main()

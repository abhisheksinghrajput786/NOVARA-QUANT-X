"""Causal volume/price-action entry-timing walk-forward study. Research only."""
import argparse
import json
import math
from data_engine.backtesting import load_candles_csv


def features(candles, lookback):
    n=len(candles); rows=[None]*n; trs=[]
    for i,c in enumerate(candles):
        h,l,cl=float(c["high"]),float(c["low"]),float(c["close"])
        prev=float(candles[i-1]["close"]) if i else cl
        trs.append(max(h-l,abs(h-prev),abs(l-prev)))
        if i < max(lookback,20): continue
        prior=candles[i-lookback:i]
        prior_high=max(float(x["high"]) for x in prior)
        prior_low=min(float(x["low"]) for x in prior)
        vol_hist=[float(x["volume"]) for x in candles[i-20:i]]
        vol_base=sum(vol_hist)/len(vol_hist) if vol_hist else 0
        atr=sum(trs[i-14:i])/14
        span=h-l
        rows[i]={
            "break_up":cl>prior_high,"break_down":cl<prior_low,
            "volume_ratio":float(c["volume"])/vol_base if vol_base>0 else 0,
            "close_location":(cl-l)/span if span>0 else 0.5,
            "range_atr":span/atr if atr>0 else 0,
        }
    return rows


def signal_indices(rows, start, end, stride, side, vol_min, close_min, range_min):
    out=[]
    for i in range(start,end,stride):
        f=rows[i]
        if f is None: continue
        if side=="LONG":
            ok=f["break_up"] and f["close_location"]>=close_min
        else:
            ok=f["break_down"] and f["close_location"]<=(1-close_min)
        if ok and f["volume_ratio"]>=vol_min and f["range_atr"]>=range_min:
            out.append(i)
    return out


def returns_for(candles, indices, side, horizon, cost_pct):
    sign=1 if side=="LONG" else -1
    values=[]; excursions=[]; adverse=[]; false_breaks=0
    for i in indices:
        entry_i=i+1
        if entry_i+horizon>len(candles): continue
        entry=float(candles[entry_i]["open"])
        path=candles[entry_i:entry_i+horizon]
        end=(float(path[-1]["close"])-entry)*sign/entry*100-cost_pct
        mfe=max((float(x["high"])-entry)*sign/entry*100 for x in path)
        mae=max(-(float(x["low"])-entry)*sign/entry*100 for x in path)
        # Conservative close-based failure: price closes back through the prior breakout level.
        # Level is not available here; report excursion and terminal outcomes instead.
        values.append(end); excursions.append(mfe); adverse.append(mae)
    n=len(values)
    if not n: return {"trades":0,"mean_net_return_pct":None,"lower_95_ci_pct":None,
                      "win_rate_pct":None,"mean_mfe_pct":None,"mean_mae_pct":None}
    mean=sum(values)/n
    var=sum((x-mean)**2 for x in values)/(n-1) if n>1 else 0
    return {"trades":n,"mean_net_return_pct":mean,
            "lower_95_ci_pct":mean-1.96*math.sqrt(var/n),
            "win_rate_pct":sum(x>0 for x in values)/n*100,
            "mean_mfe_pct":sum(excursions)/n,"mean_mae_pct":sum(adverse)/n}


def run(candles, train_lookback, test_size, min_trades, stride, horizon,
        fee_bps, slippage_bps, lookbacks, volume_thresholds, close_thresholds, range_thresholds):
    max_lb=max(lookbacks)
    rows_by_lb={lb:features(candles,lb) for lb in lookbacks}
    cost=2*(fee_bps+slippage_bps)/100
    folds=[]; start=max(train_lookback,max_lb+30); fold=0
    while start+horizon+1<len(candles):
        end=min(start+test_size,len(candles)-horizon-1)
        selected=[]
        for side in ("LONG","SHORT"):
            for lb in lookbacks:
                rows=rows_by_lb[lb]
                for vol in volume_thresholds:
                    for close in close_thresholds:
                        for rng in range_thresholds:
                            train_i=signal_indices(rows,max(lb+30,start-train_lookback),start-horizon,stride,side,vol,close,rng)
                            train=returns_for(candles,train_i,side,horizon,cost)
                            if train["trades"]<min_trades or train["lower_95_ci_pct"] is None or train["lower_95_ci_pct"]<=0:
                                continue
                            selected.append({"side":side,"breakout_lookback":lb,
                                "volume_ratio_min":vol,"close_location_min":close,
                                "range_atr_min":rng,"training":train})
        # De-duplicate identical configs and evaluate only on the next untouched fold.
        for cfg in selected:
            test_i=signal_indices(rows_by_lb[cfg["breakout_lookback"]],start,max(start,end-horizon),stride,
                cfg["side"],cfg["volume_ratio_min"],cfg["close_location_min"],cfg["range_atr_min"])
            cfg["out_of_sample"]=returns_for(candles,test_i,cfg["side"],horizon,cost)
        folds.append({"fold":fold+1,"training_range":[max(0,start-train_lookback),start-1],
                      "test_range":[start,end-1],"status":"SELECTED" if selected else "NO_TRADE",
                      "selected_config_count":len(selected),"selected":selected})
        fold+=1
        if end>=len(candles)-horizon-1: break
        start=end
    return {"evaluation":"volume_price_action_entry_timing_walk_forward",
        "candles":len(candles),"train_lookback":train_lookback,"test_size":test_size,
        "minimum_training_trades":min_trades,"signal_stride_candles":stride,
        "holding_horizon_candles":horizon,"breakout_lookbacks":lookbacks,
        "volume_ratio_thresholds":volume_thresholds,"close_location_thresholds":close_thresholds,
        "range_atr_thresholds":range_thresholds,"atr_period":14,"volume_baseline":"mean of prior 20 completed candles",
        "entry":"next candle open after completed signal candle",
        "cost_model":{"fee_bps_per_side":fee_bps,"slippage_bps_per_side":slippage_bps,"round_trip_pct":cost},
        "selection_rule":"Training mean net return 95% normal-approximation lower bound must be > 0 and sample >= minimum.",
        "folds":folds,"fold_count":len(folds),
        "no_trade_folds":sum(x["status"]=="NO_TRADE" for x in folds),
        "selected_config_count":sum(x["selected_config_count"] for x in folds),
        "oos_trade_count":sum(c["out_of_sample"]["trades"] for f in folds for c in f["selected"]),
        "limitations":["Signals use completed candle data only; execution is next candle open.",
        "Fixed-stride sampling means this is not a continuous execution simulation.",
        "OHLC extremes do not reveal intrabar path or executable liquidity.",
        "Funding, market impact, queue position and partial fills are excluded.",
        "Many candidate comparisons create selection bias despite chronological folds.",
        "No forecast or order placement; positive historical results require independent confirmation."]}


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--input",required=True)
    p.add_argument("--train-lookback",type=int,default=20000); p.add_argument("--test-size",type=int,default=5000)
    p.add_argument("--min-train-trades",type=int,default=40); p.add_argument("--stride",type=int,default=12)
    p.add_argument("--horizon",type=int,default=12); p.add_argument("--fee-bps",type=float,default=5)
    p.add_argument("--slippage-bps",type=float,default=2); p.add_argument("--lookbacks",default="20,50")
    p.add_argument("--volume-thresholds",default="1.0,1.5,2.0")
    p.add_argument("--close-thresholds",default="0.6,0.75"); p.add_argument("--range-thresholds",default="0.5,1.0")
    a=p.parse_args()
    if not 1000<=a.train_lookback<=50000 or not 500<=a.test_size<=20000: raise ValueError("lookback/test outside safe limits")
    if not 10<=a.min_train_trades<=500 or not 1<=a.stride<=240 or not 1<=a.horizon<=240: raise ValueError("minimum/stride/horizon outside safe limits")
    if not 0<=a.fee_bps<=50 or not 0<=a.slippage_bps<=50: raise ValueError("cost outside safe limits")
    lbs=[int(x) for x in a.lookbacks.split(",")]; vs=[float(x) for x in a.volume_thresholds.split(",")]
    cs=[float(x) for x in a.close_thresholds.split(",")]; rs=[float(x) for x in a.range_thresholds.split(",")]
    if not 1<=len(lbs)<=3 or any(not 5<=x<=200 for x in lbs): raise ValueError("lookbacks must be 5..200, max 3")
    if not 1<=len(vs)<=5 or any(not 0.5<=x<=10 for x in vs): raise ValueError("volume thresholds invalid")
    if not 1<=len(cs)<=4 or any(not 0.5<=x<=0.95 for x in cs): raise ValueError("close thresholds invalid")
    if not 1<=len(rs)<=4 or any(not 0<=x<=5 for x in rs): raise ValueError("range thresholds invalid")
    report=run(load_candles_csv(a.input),a.train_lookback,a.test_size,a.min_train_trades,a.stride,a.horizon,a.fee_bps,a.slippage_bps,lbs,vs,cs,rs)
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__ == "__main__": main()

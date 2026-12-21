"""Dynamic ATR exits with causal volatility regimes and walk-forward selection.

Research only. Fixed-stride hypothetical entries; no forecasting or orders.
"""
import argparse
import json
import math
from statistics import median
from data_engine.backtesting import load_candles_csv


def build_features(candles, atr_period=14, regime_window=100):
    tr=[]; atr=[None]*len(candles); atr_pct=[None]*len(candles); regime=[None]*len(candles)
    for i,c in enumerate(candles):
        h,l,cl=float(c["high"]),float(c["low"]),float(c["close"])
        prev=float(candles[i-1]["close"]) if i else cl
        tr.append(max(h-l,abs(h-prev),abs(l-prev)))
        if i+1 >= atr_period:
            a=sum(tr[i-atr_period+1:i+1])/atr_period
            atr[i]=a
            if cl > 0: atr_pct[i]=a/cl*100
        if atr_pct[i] is not None and i >= regime_window:
            hist=[x for x in atr_pct[i-regime_window:i] if x is not None]
            if len(hist) >= max(30, regime_window//2):
                regime[i]="HIGH_VOL" if atr_pct[i] >= median(hist) else "LOW_VOL"
    return atr, atr_pct, regime


def evaluate(candles, indices, atr, regimes, side, regime_name, tp_mult, sl_mult,
             horizon, fee_bps, slippage_bps):
    sign=1 if side=="LONG" else -1
    cost=2*(fee_bps+slippage_bps)/100.0
    returns=[]
    for i in indices:
        if i+1 >= len(candles) or regimes[i] != regime_name or atr[i] is None:
            continue
        entry_i=i+1; entry=float(candles[entry_i]["open"])
        if entry <= 0: continue
        vol_pct=atr[i]/entry*100
        tp=vol_pct*tp_mult; sl=vol_pct*sl_mult
        path=candles[entry_i:entry_i+horizon]
        if len(path)<horizon: continue
        outcome=None
        for c in path:
            hi,lo=float(c["high"]),float(c["low"])
            hit_tp=hi>=entry*(1+tp/100) if sign==1 else lo<=entry*(1-tp/100)
            hit_sl=lo<=entry*(1-sl/100) if sign==1 else hi>=entry*(1+sl/100)
            if hit_tp and hit_sl: outcome=-sl; break
            if hit_sl: outcome=-sl; break
            if hit_tp: outcome=tp; break
        if outcome is None:
            outcome=(float(path[-1]["close"])-entry)*sign/entry*100
        returns.append(outcome-cost)
    return returns


def stats(values):
    n=len(values)
    if not n: return {"trades":0,"mean_net_pct":None,"lower_95_ci_pct":None,"profit_factor":None}
    mean=sum(values)/n
    variance=sum((x-mean)**2 for x in values)/(n-1) if n>1 else 0.0
    lower=mean-1.96*math.sqrt(variance/n)
    wins=sum(x for x in values if x>0); losses=-sum(x for x in values if x<0)
    return {"trades":n,"mean_net_pct":mean,"lower_95_ci_pct":lower,
            "profit_factor":wins/losses if losses else None}


def run(candles, train_lookback, test_size, min_trades, stride, horizon,
        fee_bps, slippage_bps, tp_multipliers, sl_multipliers):
    atr,atr_pct,regimes=build_features(candles)
    start=max(train_lookback, 120)
    folds=[]; fold_no=0
    while start+horizon+1 < len(candles):
        end=min(start+test_size, len(candles)-horizon-1)
        train_idx=range(max(0,start-train_lookback), start-horizon-1, stride)
        test_idx=range(start, end, stride)
        selections=[]
        for side in ("LONG","SHORT"):
            for reg in ("LOW_VOL","HIGH_VOL"):
                best=None
                for tm in tp_multipliers:
                    for sm in sl_multipliers:
                        vals=evaluate(candles,train_idx,atr,regimes,side,reg,tm,sm,horizon,fee_bps,slippage_bps)
                        st=stats(vals)
                        if st["trades"] < min_trades or st["lower_95_ci_pct"] is None or st["lower_95_ci_pct"] <= 0:
                            continue
                        rank=st["lower_95_ci_pct"]
                        if best is None or rank>best["training"]["lower_95_ci_pct"]:
                            best={"side":side,"regime":reg,"tp_atr_multiple":tm,"sl_atr_multiple":sm,"training":st}
                if best:
                    vals=evaluate(candles,test_idx,atr,regimes,side,reg,best["tp_atr_multiple"],best["sl_atr_multiple"],horizon,fee_bps,slippage_bps)
                    best["out_of_sample"]=stats(vals)
                    selections.append(best)
        folds.append({"fold":fold_no+1,"train_start":max(0,start-train_lookback),
                      "train_end_exclusive":start,"test_start":start,"test_end_exclusive":end,
                      "status":"SELECTED" if selections else "NO_TRADE",
                      "selected":selections})
        fold_no+=1
        if end >= len(candles)-horizon-1: break
        start=end
    chosen=[s for f in folds for s in f["selected"]]
    all_oos=[]
    for s in chosen:
        st=s["out_of_sample"]
        if st["trades"] and st["mean_net_pct"] is not None:
            all_oos.append(st["mean_net_pct"])
    return {"evaluation":"dynamic_atr_volatility_regime_walk_forward",
            "candles":len(candles),"train_lookback":train_lookback,"test_size":test_size,
            "stride_candles":stride,"horizon_candles":horizon,"min_train_trades":min_trades,
            "atr_period":14,"regime_definition":"HIGH_VOL when current ATR% >= median of prior 100 ATR% observations; otherwise LOW_VOL",
            "tp_atr_multipliers":tp_multipliers,"sl_atr_multipliers":sl_multipliers,
            "fee_bps_per_side":fee_bps,"slippage_bps_per_side":slippage_bps,
            "selection_rule":"Only select a side/regime/TP/SL combination when training sample meets minimum and mean net return 95% normal-approximation lower bound is > 0.",
            "folds":folds,"fold_count":len(folds),
            "no_trade_folds":sum(f["status"]=="NO_TRADE" for f in folds),
            "selected_config_count":len(chosen),
            "oos_trade_count":sum(s["out_of_sample"]["trades"] for s in chosen),
            "limitations":["Fixed-stride entries are not predictive signals.",
             "ATR and regime features are causal; selection uses training data only.",
             "OHLC cannot determine intrabar order; ambiguous TP/SL ties are stop-first.",
             "Fees/slippage are estimates; funding, market impact, liquidity and partial fills are excluded.",
             "Small samples and repeated parameter selection can still overfit; this is not evidence of a tradable edge.",
             "No forecasts and no orders were placed."]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",required=True)
    p.add_argument("--train-lookback",type=int,default=20000)
    p.add_argument("--test-size",type=int,default=5000)
    p.add_argument("--min-train-trades",type=int,default=40)
    p.add_argument("--stride",type=int,default=12)
    p.add_argument("--horizon",type=int,default=24)
    p.add_argument("--fee-bps",type=float,default=5)
    p.add_argument("--slippage-bps",type=float,default=2)
    p.add_argument("--tp-multipliers",default="1.0,1.5,2.0")
    p.add_argument("--sl-multipliers",default="0.75,1.0,1.25")
    a=p.parse_args()
    if not 1000<=a.train_lookback<=50000 or not 500<=a.test_size<=20000: raise ValueError("lookback/test outside safe limits")
    if not 10<=a.min_train_trades<=500 or not 1<=a.stride<=240 or not 1<=a.horizon<=240: raise ValueError("minimum/stride/horizon outside safe limits")
    if not 0<=a.fee_bps<=50 or not 0<=a.slippage_bps<=50: raise ValueError("cost outside safe limits")
    t=[float(x) for x in a.tp_multipliers.split(",")]; s=[float(x) for x in a.sl_multipliers.split(",")]
    if not 1<=len(t)<=5 or not 1<=len(s)<=5 or any(not 0.25<=x<=5 for x in t+s): raise ValueError("ATR multipliers must be 0.25..5 with 1..5 values")
    report=run(load_candles_csv(a.input),a.train_lookback,a.test_size,a.min_train_trades,a.stride,a.horizon,a.fee_bps,a.slippage_bps,t,s)
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__=="__main__": main()

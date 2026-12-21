#!/usr/bin/env python3
"""Safe, allowlisted GitHub task runner for NOVARA research (no live trading)."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANCH = "termux-tasks"
TASK_DIR = "tasks/queue"
RESULT_DIR = "tasks/results"
TASK_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}$")


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=check)


def validate(task: dict) -> tuple[str, list[str]]:
    task_id = task.get("task_id")
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError("Invalid task_id")
    operation = task.get("operation")
    args = task.get("parameters")
    if not isinstance(args, dict):
        raise ValueError("parameters must be an object")
    common = {"train_lookback", "test_size", "min_train_trades", "fee_bps", "slippage_bps"}
    train = int(args.get("train_lookback", 20000))
    test = int(args.get("test_size", 5000))
    minimum = int(args.get("min_train_trades", 40))
    fee = float(args.get("fee_bps", 5))
    slip = float(args.get("slippage_bps", 2))
    if not (1000 <= train <= 50000 and 500 <= test <= 20000 and 10 <= minimum <= 500):
        raise ValueError("Lookback/test/minimum outside safe limits")
    if not (0 <= fee <= 50 and 0 <= slip <= 50):
        raise ValueError("Fee/slippage outside safe limits")
    base = [sys.executable]
    if operation == "edge_discovery":
        allowed = common | {"targets", "stops", "horizons"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        targets = args.get("targets", [0.005, 0.01, 0.015, 0.02])
        stops = args.get("stops", [0.005, 0.0075, 0.01])
        horizons = args.get("horizons", [24, 48, 72, 120])
        if not isinstance(targets, list) or not 1 <= len(targets) <= 8:
            raise ValueError("targets must contain 1..8 values")
        if not isinstance(stops, list) or not 1 <= len(stops) <= 8:
            raise ValueError("stops must contain 1..8 values")
        if not isinstance(horizons, list) or not 1 <= len(horizons) <= 8:
            raise ValueError("horizons must contain 1..8 values")
        targets = [float(x) for x in targets]
        stops = [float(x) for x in stops]
        horizons = [int(x) for x in horizons]
        if any(not 0.001 <= x <= 0.05 for x in targets + stops):
            raise ValueError("TP/SL values must be between 0.1% and 5%")
        if any(not 1 <= x <= 240 for x in horizons):
            raise ValueError("Horizons must be 1..240 candles")
        if len(targets) * len(stops) * len(horizons) > 256:
            raise ValueError("Candidate grid exceeds 256")
        cmd = base + ["edge_discovery.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--train-lookback", str(train), "--test-size", str(test),
              "--targets", ",".join(map(str, targets)), "--stops", ",".join(map(str, stops)),
              "--horizons", ",".join(map(str, horizons)), "--min-train-trades", str(minimum),
              "--fee-bps", str(fee), "--slippage-bps", str(slip)]
    elif operation == "entry_edge_discovery":
        allowed = common | {"target", "stop", "horizon"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        target = float(args.get("target", 0.01))
        stop = float(args.get("stop", 0.005))
        horizon = int(args.get("horizon", 12))
        if not (0.001 <= target <= 0.05 and 0.001 <= stop <= 0.05 and 1 <= horizon <= 240):
            raise ValueError("Target/stop must be 0.1%-5%; horizon must be 1..240")
        cmd = base + ["entry_edge_discovery.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--train-lookback", str(train), "--test-size", str(test),
              "--target", str(target), "--stop", str(stop), "--horizon", str(horizon),
              "--min-train-trades", str(minimum), "--fee-bps", str(fee),
              "--slippage-bps", str(slip)]
    elif operation == "probability_calibration":
        allowed = common | {"horizon", "target_pct", "stop_pct", "min_samples"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        horizon = int(args.get("horizon", 6))
        target_pct = float(args.get("target_pct", 0.01))
        stop_pct = float(args.get("stop_pct", 0.005))
        min_samples = int(args.get("min_samples", 100))
        if horizon not in {1, 3, 6, 12}:
            raise ValueError("Probability calibration horizon must be 1, 3, 6, or 12 candles")
        if not (0.001 <= target_pct <= 0.05 and 0.001 <= stop_pct <= 0.05):
            raise ValueError("Target/stop must be between 0.1% and 5%")
        if not (10 <= min_samples <= 500):
            raise ValueError("min_samples must be 10..500")
        cmd = base + ["regime_probability_calibration.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--lookback", str(train), "--horizon", str(horizon),
              "--target-pct", str(target_pct), "--stop-pct", str(stop_pct),
              "--min-samples", str(min_samples), "--fee-bps", str(fee),
              "--slippage-bps", str(slip)]
    elif operation == "trade_path_analysis":
        allowed = common | {"target", "stop", "horizons", "stride"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        target = float(args.get("target", 0.01))
        stop = float(args.get("stop", 0.005))
        horizons = args.get("horizons", [6, 12, 24, 48])
        stride = int(args.get("stride", 24))
        if not (0.001 <= target <= 0.05 and 0.001 <= stop <= 0.05):
            raise ValueError("Target/stop must be 0.1%-5%")
        if not isinstance(horizons, list) or not 1 <= len(horizons) <= 8:
            raise ValueError("horizons must contain 1..8 values")
        horizons = [int(x) for x in horizons]
        if any(x < 1 or x > 240 for x in horizons) or not 1 <= stride <= 240:
            raise ValueError("Horizons and stride must be 1..240")
        cmd = base + ["trade_path_analysis.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--holdout-size", str(test), "--horizons", ",".join(map(str, horizons)),
              "--target", str(target), "--stop", str(stop), "--stride", str(stride),
              "--fee-bps", str(fee), "--slippage-bps", str(slip)]
    elif operation == "dynamic_atr_walk_forward":
        allowed = common | {"stride", "horizon", "tp_multipliers", "sl_multipliers"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        stride = int(args.get("stride", 12))
        horizon = int(args.get("horizon", 24))
        tps = args.get("tp_multipliers", [1.0, 1.5, 2.0])
        sls = args.get("sl_multipliers", [0.75, 1.0, 1.25])
        if not 1 <= stride <= 240 or not 1 <= horizon <= 240:
            raise ValueError("stride/horizon must be 1..240")
        if not isinstance(tps, list) or not 1 <= len(tps) <= 5 or not isinstance(sls, list) or not 1 <= len(sls) <= 5:
            raise ValueError("ATR multiplier lists must contain 1..5 values")
        tps = [float(x) for x in tps]
        sls = [float(x) for x in sls]
        if any(not 0.25 <= x <= 5 for x in tps + sls):
            raise ValueError("ATR multipliers must be 0.25..5")
        cmd = base + ["dynamic_atr_walk_forward.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--train-lookback", str(train), "--test-size", str(test),
              "--min-train-trades", str(minimum), "--stride", str(stride),
              "--horizon", str(horizon), "--tp-multipliers", ",".join(map(str, tps)),
              "--sl-multipliers", ",".join(map(str, sls)), "--fee-bps", str(fee),
              "--slippage-bps", str(slip)]
    elif operation == "microstructure_entry_timing":
        allowed = common | {"stride", "horizon", "lookbacks", "volume_thresholds", "close_thresholds", "range_thresholds"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        stride, horizon = int(args.get("stride", 12)), int(args.get("horizon", 12))
        lbs, vs = args.get("lookbacks", [20, 50]), args.get("volume_thresholds", [1.0, 1.5, 2.0])
        cs, rs = args.get("close_thresholds", [0.6, 0.75]), args.get("range_thresholds", [0.5, 1.0])
        if not 1 <= stride <= 240 or not 1 <= horizon <= 240:
            raise ValueError("stride/horizon must be 1..240")
        for values, low, high, count, label in ((lbs,5,200,3,"lookbacks"),(vs,0.5,10,5,"volume_thresholds"),(cs,0.5,0.95,4,"close_thresholds"),(rs,0,5,4,"range_thresholds")):
            if not isinstance(values,list) or not 1 <= len(values) <= count or any(not low <= float(x) <= high for x in values):
                raise ValueError(label + " outside safe limits")
        cmd = base + ["microstructure_entry_timing.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--train-lookback", str(train), "--test-size", str(test), "--min-train-trades", str(minimum),
              "--stride", str(stride), "--horizon", str(horizon), "--lookbacks", ",".join(map(str,lbs)),
              "--volume-thresholds", ",".join(map(str,vs)), "--close-thresholds", ",".join(map(str,cs)),
              "--range-thresholds", ",".join(map(str,rs)), "--fee-bps", str(fee), "--slippage-bps", str(slip)]
    elif operation == "edge_lab":
        allowed = common | {"stride", "horizon"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        stride, horizon = int(args.get("stride", 12)), int(args.get("horizon", 12))
        if not 1 <= stride <= 240 or not 1 <= horizon <= 240:
            raise ValueError("stride/horizon must be 1..240")
        cmd = base + ["edge_lab.py", "--input", "data/historical/BTCUSDT_1h.csv",
              "--train-lookback", str(train), "--test-size", str(test),
              "--min-train-trades", str(minimum), "--stride", str(stride),
              "--horizon", str(horizon), "--fee-bps", str(fee), "--slippage-bps", str(slip)]
    elif operation == "liquidity_sweep_validation":
        allowed = {"symbols", "horizon", "holdout_fraction"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        symbols = args.get("symbols", ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"])
        if not isinstance(symbols, list) or not 1 <= len(symbols) <= 10:
            raise ValueError("symbols must contain 1..10 symbols")
        symbols = [str(x).upper() for x in symbols]
        if any(not re.fullmatch(r"[A-Z0-9]{3,20}", x) for x in symbols):
            raise ValueError("Invalid symbol")
        horizon = int(args.get("horizon", 12))
        holdout = float(args.get("holdout_fraction", 0.30))
        if not 1 <= horizon <= 240 or not 0.1 <= holdout <= 0.5:
            raise ValueError("horizon/holdout_fraction outside safe limits")
        cmd = base + ["liquidity_sweep_validation.py", "--symbols", ",".join(symbols),
              "--horizon", str(horizon), "--holdout-fraction", str(holdout)]
    elif operation == "dataset_quality_audit":
        allowed = {"symbols"}
        if set(args) - allowed:
            raise ValueError("Unknown parameter(s): " + ", ".join(sorted(set(args) - allowed)))
        symbols = args.get("symbols", ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"])
        if not isinstance(symbols, list) or not 1 <= len(symbols) <= 10:
            raise ValueError("symbols must contain 1..10 symbols")
        symbols = [str(x).upper() for x in symbols]
        if any(not re.fullmatch(r"[A-Z0-9]{3,20}", x) for x in symbols):
            raise ValueError("Invalid symbol")
        cmd = base + ["dataset_quality_audit.py", "--symbols", ",".join(symbols)]
    else:
        raise ValueError("Unsupported operation; allowed: edge_discovery, entry_edge_discovery, probability_calibration, trade_path_analysis, dynamic_atr_walk_forward, microstructure_entry_timing, edge_lab, liquidity_sweep_validation, dataset_quality_audit")
    return task_id, cmd


def run_once() -> int:
    fetch = git("fetch", "origin", BRANCH, check=False)
    if fetch.returncode:
        print(fetch.stdout)
        return fetch.returncode
    listing = git("ls-tree", "-r", "--name-only", f"origin/{BRANCH}", TASK_DIR, check=False)
    if listing.returncode:
        print(listing.stdout)
        return listing.returncode
    tasks = [p for p in listing.stdout.splitlines() if p.endswith(".json")]
    pending = []
    for path in tasks:
        raw = git("show", f"origin/{BRANCH}:{path}", check=False)
        if raw.returncode:
            continue
        try:
            obj = json.loads(raw.stdout)
            task_id = obj.get("task_id", "")
            result_path = f"{RESULT_DIR}/{task_id}.json"
            exists = git("cat-file", "-e", f"origin/{BRANCH}:{result_path}", check=False)
            if exists.returncode != 0:
                pending.append((path, obj))
        except Exception as exc:
            print(f"Skipping malformed task {path}: {exc}")
    if not pending:
        print("No pending NOVARA research tasks.")
        return 0

    for task_path, task in pending:
        task_id = str(task.get("task_id", "invalid-task"))
        result_path = f"{RESULT_DIR}/{task_id}.json"
        started = datetime.now(timezone.utc).isoformat()
        try:
            safe_id, command = validate(task)
            print(f"Executing allowlisted research task: {safe_id}")
            proc = subprocess.run(command, cwd=ROOT, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=1800)
            if proc.returncode:
                raise RuntimeError(f"Research process exited {proc.returncode}: {proc.stdout[-12000:]}")
            report = json.loads(proc.stdout)
            result = {"task_id": safe_id, "status": "completed",
                      "started_at": started,
                      "completed_at": datetime.now(timezone.utc).isoformat(),
                      "execution": "local historical research only",
                      "order_placed": False, "report": report}
        except Exception as exc:
            result = {"task_id": task_id, "status": "failed",
                      "started_at": started,
                      "completed_at": datetime.now(timezone.utc).isoformat(),
                      "order_placed": False, "error": str(exc)[:12000]}
        with tempfile.TemporaryDirectory(prefix="novara-task-result-") as temp:
            work = Path(temp) / "repo"
            add_worktree = git("worktree", "add", "--detach", str(work), f"origin/{BRANCH}", check=False)
            if add_worktree.returncode:
                print(add_worktree.stdout)
                return add_worktree.returncode
            try:
                out = work / result_path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
                def work_git(*args: str, check: bool = True):
                    return subprocess.run(["git", *args], cwd=work, text=True,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           check=check)
                work_git("add", "--", result_path)
                commit = work_git("commit", "-m", f"Record NOVARA task result {task_id}", check=False)
                if commit.returncode:
                    print(commit.stdout)
                    return commit.returncode
                push = work_git("push", "origin", f"HEAD:{BRANCH}", check=False)
                if push.returncode:
                    print(push.stdout)
                    print("Result remains in the temporary worktree until cleanup; retry after checking branch synchronization.")
                    return push.returncode
                print(f"Published {result['status']} result: {result_path}")
            finally:
                git("worktree", "remove", "--force", str(work), check=False)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.parse_args()
    return run_once()


if __name__ == "__main__":
    raise SystemExit(main())

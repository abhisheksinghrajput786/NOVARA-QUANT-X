#!/usr/bin/env python3
"""Safe GitHub-to-Termux sync bridge for NOVARA-QUANT-X.

- Fetches origin/main and fast-forwards only.
- Never resets, cleans, stashes, or overwrites tracked local edits.
- Leaves untracked research data untouched.
- Runs the local pytest suite after a successful sync.
- Does not place exchange orders or start live trading.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANCH = "main"


def run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, check=check,
    )


def tracked_changes_exist() -> bool:
    result = run_git("status", "--porcelain", "--untracked-files=no")
    return bool(result.stdout.strip())


def sync_once() -> int:
    stamp = datetime.now(timezone.utc).isoformat()
    print(f"\n[{stamp}] NOVARA Termux bridge")
    try:
        run_git("rev-parse", "--is-inside-work-tree")
        if tracked_changes_exist():
            print("STOP: tracked local edits detected. Commit or safely back them up first.")
            print("No files were changed.")
            return 2

        fetch = run_git("fetch", "origin", BRANCH, check=False)
        print(fetch.stdout.strip() or "Fetched origin/main.")
        if fetch.returncode:
            print("Fetch failed; check internet/GitHub access.")
            return fetch.returncode

        counts = run_git("rev-list", "--left-right", "--count", f"HEAD...origin/{BRANCH}")
        ahead, behind = (int(x) for x in counts.stdout.split())
        if ahead:
            print(f"STOP: local branch is {ahead} commit(s) ahead of origin/{BRANCH}.")
            print("No automatic push or overwrite will be attempted.")
            return 3
        if behind:
            merge = run_git("merge", "--ff-only", f"origin/{BRANCH}", check=False)
            print(merge.stdout.strip())
            if merge.returncode:
                print("Fast-forward failed; no reset/force operation was attempted.")
                return merge.returncode
        else:
            print("Already up to date.")

        print("\nRunning tests: python -m pytest -q")
        tests = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"], cwd=ROOT
        )
        if tests.returncode:
            print("Tests failed. Review the output before using updated code.")
            return tests.returncode
        print("SYNC AND TESTS PASSED.")
        print("\nChecking GitHub research task queue...")
        tasks = subprocess.run(
            [sys.executable, "task_runner.py", "--once"], cwd=ROOT
        )
        if tasks.returncode:
            print("Task runner reported an error; inspect output before retrying.")
            return tasks.returncode
        print("TASK QUEUE CHECK COMPLETE.")
        return 0
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Bridge error: {exc}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="sync once and exit")
    parser.add_argument("--interval", type=int, default=300, help="poll interval in seconds (minimum 60)")
    args = parser.parse_args()
    if args.interval < 60:
        parser.error("--interval must be at least 60 seconds")
    if args.once:
        return sync_once()
    print(f"Polling every {args.interval} seconds. Press Ctrl+C to stop.")
    try:
        while True:
            sync_once()
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nBridge stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

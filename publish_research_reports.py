#!/usr/bin/env python3
"""Publish a small allowlisted set of local research reports to a separate branch.

Never uploads raw candle history, credentials, environment files, or arbitrary files.
Uses a temporary Git worktree so the user's main checkout and untracked files stay untouched.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANCH = "termux-reports"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024

# Deliberate allowlist: report outputs only. No historical/raw market data.
PATTERNS = (
    "data/edge_failure_diagnosis_*.json",
    "data/walk_forward/*.csv",
    "data/research/*.csv",
    "data/backtests/*_summary.csv",
)


def git(args: list[str], cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=cwd, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, check=check,
    )


def collect_reports() -> list[Path]:
    found: dict[str, Path] = {}
    for pattern in PATTERNS:
        for path in ROOT.glob(pattern):
            if path.is_file() and not path.is_symlink():
                rel = path.relative_to(ROOT).as_posix()
                found[rel] = path
    return [found[name] for name in sorted(found)]


def main() -> int:
    try:
        git(["rev-parse", "--is-inside-work-tree"])
        reports = collect_reports()
        if not reports:
            print("No allowlisted research reports found. Nothing uploaded.")
            return 0

        total = 0
        for path in reports:
            size = path.stat().st_size
            if size <= 0 or size > MAX_FILE_BYTES:
                print(f"SKIP {path.relative_to(ROOT)}: empty or larger than 2 MiB")
                continue
            total += size
        reports = [p for p in reports if 0 < p.stat().st_size <= MAX_FILE_BYTES]
        if total > MAX_TOTAL_BYTES:
            print("STOP: selected reports exceed the 8 MiB total upload limit.")
            return 2
        if not reports:
            print("No eligible reports to upload.")
            return 0

        fetch = git(["fetch", "origin", "main", BRANCH], check=False)
        if fetch.returncode:
            # A missing remote reporting branch is normal; main must still fetch.
            fetch = git(["fetch", "origin", "main"], check=False)
            if fetch.returncode:
                print(fetch.stdout)
                return fetch.returncode

        remote_branch = git(["rev-parse", "--verify", f"refs/remotes/origin/{BRANCH}"], check=False)
        base = f"origin/{BRANCH}" if remote_branch.returncode == 0 else "origin/main"

        with tempfile.TemporaryDirectory(prefix="novara-report-") as temp:
            work = Path(temp) / "repo"
            add = git(["worktree", "add", "--detach", str(work), base], check=False)
            if add.returncode:
                print(add.stdout)
                return add.returncode
            try:
                checkout = git(["checkout", "-B", BRANCH], cwd=work, check=False)
                if checkout.returncode:
                    print(checkout.stdout)
                    return checkout.returncode

                copied = []
                for source in reports:
                    rel = source.relative_to(ROOT)
                    destination = work / "reports" / "termux" / rel
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
                    copied.append(destination.relative_to(work).as_posix())

                git(["add", "--", *copied], cwd=work)
                diff = git(["diff", "--cached", "--quiet"], cwd=work, check=False)
                if diff.returncode == 0:
                    print("Reports are unchanged; no new commit needed.")
                    return 0

                summary = []
                for source in reports:
                    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
                    summary.append(f"{source.relative_to(ROOT)} sha256={digest}")
                message = "Publish Termux research reports"
                commit = git(["commit", "-m", message, "-m", "\n".join(summary)], cwd=work, check=False)
                if commit.returncode:
                    print(commit.stdout)
                    return commit.returncode

                push = git(["push", "-u", "origin", BRANCH], cwd=work, check=False)
                print(push.stdout)
                if push.returncode:
                    print("Push failed. Reports remain safely on this device; configure GitHub CLI authentication with: gh auth login")
                    return push.returncode
                print(f"Published {len(copied)} report file(s) to branch {BRANCH}.")
                print("Raw historical candles and unrelated local files were not uploaded.")
                return 0
            finally:
                git(["worktree", "remove", "--force", str(work)], check=False)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Publisher error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

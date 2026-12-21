# NOVARA Termux ↔ GitHub bridge

This bridge lets a Termux checkout periodically fetch code committed to GitHub.

## Safety behavior

- Uses `git fetch` and fast-forward-only updates.
- Stops if tracked local edits exist or the local branch is ahead of GitHub.
- Does not run `git reset`, `git clean`, `git stash`, or force-push.
- Untracked local research files (for example files under `data/`) are not staged or uploaded.
- Runs `python -m pytest -q` after syncing.
- Checks a dedicated `termux-tasks` branch for queued, allowlisted research tasks.
- Executes only the fixed historical `edge_discovery.py` workflow with validated numeric parameters; no arbitrary shell commands or exchange orders.
- Publishes task results to `tasks/results/` on `termux-tasks`.
- Does not connect to an exchange account or place orders.

## First run in Termux

From the repository directory:

```bash
git pull --ff-only origin main
python termux_bridge.py --once
```

## Keep checking for updates

```bash
python termux_bridge.py --interval 300
```

This checks every five minutes. Keep Termux running; Android battery/background restrictions may pause it. Press Ctrl+C to stop.

## Important

ChatGPT can update the connected GitHub repository. Termux then fetches those committed changes. This is not a direct ChatGPT-to-phone terminal connection. Test results remain in the Termux session; they are not automatically pushed to GitHub. Share the output here or add a separately reviewed report-upload workflow later.


## Automatic research tasks

After syncing and passing tests, the bridge checks the `termux-tasks` branch. Queued JSON tasks under `tasks/queue/` are validated and run by `task_runner.py`. Only the allowlisted historical edge-discovery operation is supported. The input is fixed to `data/historical/BTCUSDT_1h.csv`; parameters are bounded; each task has a 30-minute timeout; results are committed under `tasks/results/`. A result records `order_placed: false`. Do not put secrets or exchange credentials in task files. The phone must remain online with Termux running.

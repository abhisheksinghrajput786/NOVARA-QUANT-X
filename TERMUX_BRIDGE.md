# NOVARA Termux ↔ GitHub bridge

This bridge lets a Termux checkout periodically fetch code committed to GitHub.

## Safety behavior

- Uses `git fetch` and fast-forward-only updates.
- Stops if tracked local edits exist or the local branch is ahead of GitHub.
- Does not run `git reset`, `git clean`, `git stash`, or force-push.
- Untracked local research files (for example files under `data/`) are not staged or uploaded.
- Runs `python -m pytest -q` after syncing.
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

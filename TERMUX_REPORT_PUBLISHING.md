# Publishing Termux research reports

Run from the repository root:

```bash
python publish_research_reports.py
```

The publisher creates/updates the `termux-reports` branch. It uses a temporary Git worktree and does not switch or commit on your main checkout.

## Authentication (one-time)

The repository can be cloned publicly, but pushing reports requires GitHub write access. On Termux:

```bash
pkg install gh
gh auth login
gh auth setup-git
```

Choose GitHub.com, HTTPS, and authenticate in the browser/device flow. Never paste a personal access token into ChatGPT or commit it to the repository.

## Exact upload allowlist

- `data/edge_failure_diagnosis_*.json`
- `data/walk_forward/*.csv`
- `data/research/*.csv`
- `data/backtests/*_summary.csv`

Each file must be at most 2 MiB and the total at most 8 MiB. Raw historical candles, secrets, environment files, arbitrary files, and trade execution credentials are not uploaded. Reports are copied under `reports/termux/` on the reporting branch.

This is a manual publish command for now. Review the allowlist and uploaded reports before enabling any scheduled publishing.

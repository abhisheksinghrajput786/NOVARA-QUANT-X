# NOVARA-QUANT-X

AI-assisted crypto quantitative research project. The current milestone uses **Binance USD-M Futures public market data only**.

## Safety status

- Public endpoints only; no Binance API key is required.
- No order placement or live trading is implemented.
- Historical candles are saved locally and excluded from Git.
- Backtests and paper trading must be completed before considering any live execution.

## Current modules

- `data_engine/binance_public.py`: discovers eligible USDT perpetual contracts and ranks them by 24-hour quote volume.
- `data_engine/historical_data.py`: downloads paginated historical OHLCV candles and merges them into a duplicate-free CSV.
- `download_history.py`: command-line historical data downloader.
- `data_engine/universe_history.py` and `snapshot_universe.py`: UTC-dated point-in-time universe membership snapshots.
- `main.py`: current top-symbol scanner.

## Download historical candles

Requires Python 3.10 or newer. Runtime uses only the Python standard library.

```bash
python download_history.py --symbol BTCUSDT --interval 1h --days 30
```

Examples:

```bash
python download_history.py --symbol ETHUSDT --interval 15m --days 7
python download_history.py --symbol BTCUSDT --interval 1d --days 365
```

Supported intervals: `1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M`.

Files are written under `data/historical/` and named `SYMBOL_INTERVAL.csv`. Re-running a download merges candles by open timestamp rather than adding duplicate rows. Do not commit generated data files.

## Tests

Install the optional test dependency and run:

```bash
python -m pip install pytest
python -m pytest -q
```

GitHub Actions runs the test suite on pushes to `main` and pull requests.

## Daily point-in-time universe snapshots

GitHub Actions runs `snapshot_universe.py --limit 10` every day at 00:10 UTC and can also be started manually from the Actions tab using **Daily Binance universe snapshot → Run workflow**. Each successful run commits a date-named JSON file under `data/universe_snapshots/`. The snapshot stores the selected symbols, quote-volume ranking values, UTC timestamp, and selection definition. Re-running on the same UTC date updates that date's file rather than creating duplicates.

The workflow needs repository Actions permissions that allow the workflow to write repository contents. It uses public Binance endpoints only and no API secrets.

## Important research note

Do not apply today's Top 10 symbols to the entire historical period and treat it as an unbiased universe. That creates survivorship bias. A future milestone will archive daily universe membership snapshots and use point-in-time membership in research.

## Planned milestones

1. Public market scanner
2. Historical candle collection
3. Point-in-time universe snapshots (daily workflow added)
4. Market features and research signals
5. Fee/slippage-aware backtesting
6. Paper trading and risk controls

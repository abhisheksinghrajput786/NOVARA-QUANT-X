# NOVARA-QUANT-X

AI-assisted crypto quantitative research project. The current milestone uses **Binance USD-M Futures public market data only**.

## Safety status

- Public endpoints only; no Binance API key is required.
- No order placement or live trading is implemented.
- Historical candles are saved locally and excluded from Git.
- Backtests and paper trading must be completed before considering any live execution.

## Current modules

- `data_engine/binance_public.py`: discovers eligible USDT perpetual contracts and ranks them by 24-hour quote volume when the USD-M Futures REST API is reachable.
- `data_engine/historical_data.py`: normalizes historical OHLCV candles and merges them into duplicate-free CSV files.
- `data_engine/binance_archive.py`: downloads historical USD-M Futures monthly kline ZIPs from Binance's official public archive.
- `download_history.py`: historical downloader using the USD-M Futures REST API.
- `download_archive_history.py`: historical downloader using the official public archive.
- `data_engine/universe_history.py` and `snapshot_universe.py`: UTC-dated point-in-time universe membership snapshots (requires the live USD-M Futures metadata/ticker endpoints).
- `main.py`: current top-symbol scanner (requires the live USD-M Futures REST API).

## Historical candles: official archive route

Use this route when the live Futures REST API is unavailable from the runner/network. It downloads monthly archive ZIPs and merges candles locally:

```bash
python download_archive_history.py --symbol BTCUSDT --interval 1h --days 30
```

Examples:

```bash
python download_archive_history.py --symbol ETHUSDT --interval 15m --days 7
python download_archive_history.py --symbol BTCUSDT --interval 1d --days 365
```

The archive contains historical USD-M Futures klines sourced from Binance's Futures kline data. Archive availability can lag; it is not a real-time feed and does not provide a live Top-10 universe ranking. See the official [Binance Public Data documentation](https://github.com/binance/binance-public-data).

## Batch historical research universe

Download several symbols and intervals over a range of **completed UTC calendar months** (the current, potentially incomplete month is excluded):

```bash
python download_research_universe.py
```

By default this downloads BTCUSDT and ETHUSDT at 1-hour resolution for the last 6 completed months. To expand the research set:

```bash
python download_research_universe.py --symbols BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT --intervals 1h,4h --months 12
```

You can include a larger, explicitly selected symbol list (for example, a manually maintained candidate Top-10 list). The script does **not** claim these symbols are today's live Top 10 or historical point-in-time constituents. It processes requests sequentially, continues after individual symbol/interval errors, prints a per-market candle count, and exits non-zero if any pair fails or no candles are returned. Data is merged into `data/historical/` and remains excluded from Git.

## Historical candles: REST route

When the USD-M Futures API is reachable, use:

```bash
python download_history.py --symbol BTCUSDT --interval 1h --days 30
```

Supported intervals: `1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M`.

Files are written under `data/historical/` and named `SYMBOL_INTERVAL.csv`. Re-running a download merges candles by open timestamp rather than adding duplicates. Do not commit generated data files.

## Research backtesting engine (new)

A baseline SMA crossover backtester is available for saved OHLCV CSV data. It calculates signals from a completed candle close and executes at the **next candle open** to avoid look-ahead bias. It charges configurable taker-style fees and adverse slippage on both entry and exit, uses 1x notional sizing, and reports return, maximum drawdown, trade count, win rate, and profit factor.

Example (after downloading candles):

```bash
python backtest_sma.py --input data/historical/BTCUSDT_1h.csv --symbol BTCUSDT --fast 20 --slow 50 --initial-equity 1000 --fee-bps 5 --slippage-bps 2
```

Long-only variant:

```bash
python backtest_sma.py --input data/historical/ETHUSDT_1h.csv --symbol ETHUSDT --fast 20 --slow 50 --long-only
```

Reports are written to `data/backtests/` (summary CSV and trade-by-trade CSV) and are excluded from Git. This is a deliberately simple baseline, not an optimized strategy. Funding payments, liquidation, market impact beyond the fixed slippage assumption, and intra-candle stops are not modeled. Test across multiple symbols and out-of-sample periods before drawing conclusions. No live orders are placed.

## Current network limitation

A GitHub Actions run on 2026-12-17 reached the Binance USD-M Futures REST endpoint but received HTTP 451 from `fapi.binance.com/fapi/v1/exchangeInfo`. This is a network/region availability restriction, not a Python or GitHub permission failure. The archive downloader is the supported fallback for **historical candles only**. The dynamic live Top-10 snapshot workflow remains dependent on the Futures REST endpoints and is not considered operational until a permitted live market-data source is available. No proxy or geographic restriction bypass is used.

## Tests

Install the optional test dependency and run:

```bash
python -m pip install pytest
python -m pytest -q
```

GitHub Actions runs the test suite on pushes to `main` and pull requests.

## Daily point-in-time universe snapshots

The workflow is configured for 00:10 UTC daily and manual dispatch. It requires the public USD-M Futures metadata and 24-hour ticker endpoints. If those endpoints return HTTP 451 from the GitHub runner, the snapshot will fail rather than write a fabricated or stale Top-10 list. Successful snapshots are stored under `data/universe_snapshots/`.

## Important research note

Do not apply today's Top 10 symbols to the entire historical period and treat it as an unbiased universe. That creates survivorship bias. Historical research should use point-in-time membership data.

## Planned milestones

1. Public market scanner
2. Historical candle collection
3. Point-in-time universe snapshots
4. Market features and research signals
5. Fee/slippage-aware backtesting
6. Paper trading and risk controls

## Strategy research engine (fixed baselines)

Compare three transparent, non-optimized baselines on saved OHLCV files:

- SMA 20/50 crossover
- EMA 12/26 crossover
- RSI(14) mean reversion (long below 30, short above 70, otherwise flat)

Run one or more downloaded files:

```bash
python research_strategies.py --inputs data/historical/BTCUSDT_1h.csv,data/historical/ETHUSDT_1h.csv --symbols BTCUSDT,ETHUSDT
```

The default chronological split is 70% in-sample / 30% out-of-sample. Indicator history is calculated from the full past-only close series, while the out-of-sample simulation starts flat at the split; no future candles are used to form a signal. Results include fees and adverse slippage, assume 1x notional, and write CSVs to `data/research/`. This is a comparison framework, not a parameter optimizer or a recommendation to trade. Funding, liquidation, market impact beyond fixed slippage, and intrabar execution are not modeled. Do not select a strategy based only on in-sample results; require stable out-of-sample performance across multiple symbols and market regimes.

### Cross-market robustness report

Run the fixed-baseline comparison across multiple saved markets:

```bash
python research_strategies.py --inputs data/historical/BTCUSDT_1h.csv,data/historical/ETHUSDT_1h.csv,data/historical/BNBUSDT_1h.csv,data/historical/SOLUSDT_1h.csv --symbols BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT
```

The CLI writes `ALL_MARKETS_strategy_research.csv` and `ROBUSTNESS_summary.csv` under `data/research/`. The summary reports each strategy's positive out-of-sample market share, median out-of-sample return, median drawdown, and trade counts. Its ordering is descriptive only; a positive return on a small set of symbols is not proof of an edge. Use identical date ranges where possible, add more market regimes, and account for funding before any derivatives paper-trading decision. The CI smoke test checks BTCUSDT and ETHUSDT archive data for October 2026; it is a reproducibility check, not broad evidence of strategy quality.


## Market regime detection and conditional strategy diagnostics

Classify each completed candle into a directional regime (BULL, BEAR, SIDEWAYS, or UNKNOWN) and a volatility bucket (HIGH_VOL, LOW_VOL, or UNKNOWN). Direction uses the EMA slope and the close relative to EMA; volatility uses rolling return volatility compared with the median of **prior** volatility observations only. No future candles are used to label a regime.

Run the diagnostics across archived markets:

```bash
python regime_research.py --inputs data/historical/BTCUSDT_1h.csv,data/historical/ETHUSDT_1h.csv --symbols BTCUSDT,ETHUSDT
```

The report `data/regime_research/STRATEGY_BY_MARKET_REGIME.csv` compares the fixed SMA, EMA, and RSI baselines within the regimes observed on each symbol. It uses next-open intervals, 1x exposure, and configurable fee/slippage assumptions. It is descriptive research—not an automatic strategy selector, not a prediction, and not proof of an edge. Regime buckets can have very few observations; require larger multi-month, multi-symbol samples and include Futures funding before making any paper-trading decision.

Regime module CI validation is enabled in the Python tests workflow.


## Walk-forward validation and risk controls

Run an expanding-window, sequential walk-forward comparison on historical candle CSVs:

```bash
python walk_forward_research.py --inputs data/historical/BTCUSDT_1h.csv,data/historical/ETHUSDT_1h.csv --symbols BTCUSDT,ETHUSDT --train-candles 120 --test-candles 48
```

Each test fold selects among the fixed SMA, EMA, and RSI baselines using only the immediately preceding training window. The selected strategy is held fixed for that test fold; if the training window has fewer than the configured minimum number of trades, the fold stays flat. Output is `data/walk_forward/WALK_FORWARD_OOS.csv`. These are sequential out-of-sample fold diagnostics, not a guarantee of future performance.

The pre-trade risk gate is available as `data_engine.risk_controls.assess_trade_risk`. It estimates position quantity from a supplied stop distance and risk budget, caps notional exposure (default 1x equity), and blocks when daily loss, peak-to-equity drawdown, or consecutive-loss limits are reached. It requires the caller to maintain accurate equity, daily loss, drawdown, and loss-streak state. This is a pure decision helper—not a stop-loss execution system, persistent circuit breaker, or exchange order integration.

Default example limits are 0.5% equity risk per trade, 2% daily loss, 10% drawdown, 3 consecutive losses, and 1x maximum notional. These are conservative software defaults for testing only, not personalized investment guidance. Fees, slippage, Futures funding, gaps, and execution failures can cause actual losses to exceed a planned stop risk. No live trading is enabled.


## Historical paper-trading simulator (offline only)

Run a historical replay after downloading candles:

```bash
python paper_trade.py --input data/historical/BTCUSDT_1h.csv --symbol BTCUSDT --strategy sma --initial-equity 1000
```

Choose `sma`, `ema`, or `rsi`. Signals are formed from completed candle closes and simulated at the next candle open. The simulator tracks virtual equity, fees, adverse slippage, trade journal, equity curve, peak drawdown, UTC-day loss, consecutive losing trades, and risk-gated entries. Default exposure is capped at 1x equity.

Three CSV outputs are written under `data/paper_trading/`: summary, trades, and equity curve. These generated files are excluded from Git. This is a **historical replay**, not a live market paper account or live data stream. No Binance API key, exchange connection, or real order is used.

Important limitations: funding is excluded (no funding-rate series is supplied); `--stop-distance-pct` is a position-sizing assumption only and does not create or execute a stop order; fills are simplified next-open estimates with fixed slippage; gaps, partial fills, order-book depth, liquidation, and market impact are not modeled. A risk gate cannot guarantee the realized loss stays within its planned risk budget. Compare multiple symbols and unseen time periods before drawing conclusions. This is not evidence of profitability.


## Continuous live-data paper trading (local device only)

When your network is permitted to reach Binance USD-M Futures public market data, start a persistent virtual account:

```bash
python run_live_paper.py --symbol BTCUSDT --interval 1m --strategy ema
```

The runner polls public klines (default every 15 seconds), waits for completed candles, calculates the chosen fixed strategy from past closes, and applies a new signal at the latest traded price observed by that poll (the current forming candle's reported close), with configured adverse slippage. It does **not** backdate fills to the next candle open. If the process was offline across multiple signal candles, it processes only the newest signal and records older missed signals as skipped rather than inventing historical fills. It stores a restartable virtual account state plus status, trade, and equity reports under `data/live_paper/`. Stop it with Ctrl+C. To perform one fetch/process cycle use `--once`. Temporary DNS, timeout, HTTP 408/425/429, and HTTP 5xx failures are retried with bounded exponential backoff (defaults: 5 attempts, 2-second initial delay, 30-second cap). If one poll cycle exhausts retries, the process preserves the saved paper account, waits for the next poll cycle, and tries again. HTTP 451 and other non-retryable client errors stop immediately; no proxy or geographic restriction bypass is attempted. Retry behavior can be tuned with `--retry-attempts`, `--retry-base-delay`, and `--retry-max-delay`.

**Run this on a device you control, not GitHub Actions.** Actions runners are temporary and not suitable for a persistent process; their earlier Binance REST access returned HTTP 451. Android users can run it locally with Termux and Python if their own network is permitted to access the endpoint. Example setup after installing Termux:

```bash
pkg update && pkg install python git
git clone https://github.com/abhisheksinghrajput786/NOVARA-QUANT-X.git
cd NOVARA-QUANT-X
python run_live_paper.py --symbol BTCUSDT --interval 1m --strategy ema
```

If Binance returns HTTP 451, the program stops and reports the restriction. It does not use proxies, VPNs, or geographic restriction workarounds. Availability depends on local network and applicable rules; no guarantee is made that the endpoint is accessible from India or any particular connection.

This is still **paper trading only**: no API credentials, no account balances, no orders, and no real positions. Default position cap is 1x virtual equity. Fees and fixed slippage are modeled; funding is excluded. The stop-distance value is only a sizing assumption—there are no stop orders or liquidation simulation. The process must remain running on your device; Android battery optimization or app suspension can interrupt it. Do not treat this as a continuously monitored or production-grade trading service.

## Live paper performance analyzer

After stopping the local paper runner with Ctrl+C, inspect its saved account without changing state or contacting Binance:

```bash
python analyze_live_paper.py --state-file data/live_paper/BTCUSDT_1m_state.json
```

For machine-readable output:

```bash
python analyze_live_paper.py --state-file data/live_paper/BTCUSDT_1m_state.json --json
```

The report separates closed-trade realized net PnL from open-position unrealized PnL, estimates the open position's net result if closed at the latest recorded mark (including configured adverse slippage and exit fee), and reports win rate, profit factor, fees, and equity-curve drawdown. Funding, liquidation, and market impact are not included. It is a diagnostic report, not a profitability guarantee or a trading recommendation.


## Compact same-market strategy comparison

For one downloaded market, generate one compact row per fixed baseline (SMA 20/50, EMA 12/26, RSI 14). All three use the same historical candles, chronological split, initial equity, fees, and adverse slippage. The console table and CSV show in-sample return alongside out-of-sample return, out-of-sample drawdown, trade count, win rate, and profit factor:

```bash
python compare_strategies.py --input data/historical/BTCUSDT_1h.csv --symbol BTCUSDT --split 0.7 --initial-equity 1000 --fee-bps 5 --slippage-bps 2
```

The default output is `data/research/BTCUSDT_strategy_comparison.csv`; override it with `--output`. The table is sorted by out-of-sample return for readability only. It does not select or activate a live strategy. Use several symbols, longer date ranges, different market regimes, and funding-aware validation before drawing conclusions. No exchange orders or network calls are made by this comparison script.


## Six-candidate stitched walk-forward OOS portfolio

The stitched simulator evaluates all six fixed OHLCV candidates (SMA, EMA, RSI, VWAP+EMA+volume, 20-bar volume breakout, and Bollinger+RSI) on each immediately preceding training window. It selects the eligible candidate with the highest training score (training return minus half the training maximum drawdown), subject to the minimum training trade count. The selected candidate is then used only in the next contiguous OOS fold. All six candidates' training return, drawdown, trade count and score are written into each fold row so the selection can be audited. The OOS simulation remains one continuous virtual account: equity and any open position carry across fold boundaries, gains/losses compound, and the final position is liquidated once at the end.


```bash
python stitched_walk_forward.py --input data/historical/BTCUSDT_1h.csv --symbol BTCUSDT --train-candles 720 --test-candles 168 --initial-equity 1000 --fee-bps 5 --slippage-bps 2
```

Outputs are written under `data/walk_forward/` as `BTCUSDT_STITCHED_SUMMARY.csv`, `BTCUSDT_STITCHED_FOLDS.csv`, `BTCUSDT_STITCHED_EQUITY.csv`, and `BTCUSDT_STITCHED_TRADES.csv`. The portfolio starts flat at the first OOS boundary, maintains a single 1x-notional virtual position across folds, and charges configured fees/adverse slippage on position changes and final liquidation. The final return is compounded from the one continuous equity curve; maximum drawdown is measured on that curve. This remains a simplified research simulation: no Futures funding, liquidation, order-book/market impact, intrabar stops, or live orders. Fold selection is based on a rolling training window and is not a profitability guarantee.

## Advanced OHLCV strategy research (research only)

Compare the three fixed baselines with three transparent candidates inspired by public technical-analysis concepts:

- `vwap_ema_volume`: UTC-day anchored HLC3 VWAP, EMA(50) trend/slope and 1.2x average-volume confirmation.
- `volume_breakout_20`: close beyond the prior 20-bar high/low with 1.5x average-volume confirmation.
- `bollinger_rsi_reversion`: Bollinger(20, 2 standard deviations) plus RSI(14) extremes.

Run on saved Binance OHLCV data:

```bash
python advanced_strategy_research.py --input data/historical/BTCUSDT_1h.csv --symbol BTCUSDT --split 0.7 --initial-equity 1000 --fee-bps 5 --slippage-bps 2
```

The script compares SMA, EMA, RSI, and all three advanced candidates using identical chronological in-sample/out-of-sample windows, next-open fills, 1x notional, fees, and adverse slippage. Output defaults to `data/research/BTCUSDT_advanced_comparison.csv`.

These are original simplified OHLCV rules, not proprietary algorithms from bloXroute, Bloomberg, or TradingView. OHLCV candle data cannot reproduce true trade-side footprint delta, order-book depth, mempool/MEV signals, institutional news feeds, or Bloomberg execution analytics. TradingView documents that Volume Profile distributes volume across price levels using lower-timeframe data and that footprint tools can expose buy/sell volume and delta; those granular source data are not present in this candle CSV. The current VWAP candidate resets at UTC day boundaries. No candidate is automatically promoted into walk-forward or live paper trading based on this one test. Validate across more symbols, periods and regimes, and include funding and more realistic execution before considering further stages. No exchange orders are placed.


## Market psychology proxies and probability research (research only)

- `data_engine.market_psychology.build_psychology_features` derives transparent OHLCV proxies: candle body/wicks, close location, volume/range expansion, volatility, prior-high/low sweep-and-reclaim patterns, and a bounded heuristic pressure score. These are observable price/volume proxies, **not direct measurements of trader emotions, intent, or actual stop orders**.
- `data_engine.probability_engine.estimate_tp_before_sl_probability` estimates historical TP-before-SL frequency for a LONG or SHORT setup with a matching coarse psychology bucket. It only uses historical examples whose full forward outcome horizon ends before the requested signal index. If TP and SL are both touched in one candle, it conservatively counts the stop first. It reports resolved sample count and a 95% Wilson interval; do not use the estimate when the sample is below the configured minimum.
- `monte_carlo_trade_bootstrap` resamples observed trade returns to show scenario ranges, loss frequency and drawdown distribution. This is a bootstrap sensitivity exercise, **not a prediction or guarantee**.

Example API usage is covered by `tests/test_psychology_probability.py`. These modules are standalone research components and are not yet wired into strategy selection, paper execution, or live orders. Probability estimates depend on the quality and representativeness of historical data, target/stop definitions, fees, funding and execution assumptions. Validate calibration on untouched future periods and multiple symbols before using any probability threshold. Never interpret a 62% estimate as a guaranteed chance of profit.


## Combined psychology + probability decision diagnostics

Run a research-only LONG or SHORT assessment on the latest candle (or a chosen historical index):

```bash
python analyze_market_decision.py --input data/historical/BTCUSDT_1h.csv --side LONG
python analyze_market_decision.py --input data/historical/BTCUSDT_1h.csv --side SHORT --index -2
```

The report combines the candle-based psychology proxy with strictly prior TP-before-SL historical outcomes, a 95% Wilson interval, sample sufficiency, and explicit rejection reasons. The default gate requires at least 100 resolved examples and the lower 95% probability bound to exceed 50%; psychology proxy disagreement also blocks the research pass. These are deliberately conservative research labels, not calibrated forecasts. This tool is not yet wired into stitched strategy selection or paper execution and never places orders. Validate the gate on untouched future data before considering integration into any execution workflow.


### Probability sampling and fee-aware decision comparison (research only)

The probability estimator now samples historical entry points at least one full outcome horizon apart by default, so the labelled forward windows do not overlap. The report exposes the sample stride and non-overlap flag. This reduces dependence caused by overlapping labels but does not make market observations fully independent or guarantee calibrated confidence intervals.

The combined decision CLI accepts `--side BOTH` to evaluate LONG and SHORT using identical assumptions. It estimates round-trip costs from fee and adverse-slippage basis points on each side (defaults: 5 bps fee + 2 bps slippage per side), reports approximate net win/loss, break-even probability and expected value with a transformed Wilson interval. The conservative research gate requires the probability lower bound to clear both the configured threshold and estimated net break-even, and the net expected-value interval lower bound to be positive. Cost estimates are simplified and exclude funding, spread variation, market impact, gaps and execution uncertainty.

Example:

```bash
python analyze_market_decision.py --input data/historical/BTCUSDT_1h.csv --side BOTH --fee-bps 5 --slippage-bps 2
```

These diagnostics remain research-only. Non-overlapping labels do not remove regime dependence, selection bias or all statistical uncertainty. No orders are placed.


## Probability walk-forward calibration (research only)

Run chronological probability calibration for LONG and SHORT on historical OHLCV data:

```bash
python calibrate_probabilities.py --input data/historical/BTCUSDT_1h.csv --lookback 8000 --min-samples 100 --fee-bps 5 --slippage-bps 2
```

At each test point, the probability estimate uses only strictly prior candles and non-overlapping historical outcome windows. Test signals are spaced one full outcome horizon apart, so their future evaluation windows do not overlap. The report includes evaluated signal count, skipped points, observed win rate, mean predicted probability, Brier score, probability-bin calibration error, and approximate fee/slippage-adjusted predicted versus realized returns. Use `--include-records` to include individual signal records, or `--start-index` to choose the first test point.

Calibration is descriptive and can remain unstable with few evaluated signals or changing market regimes. The reported Wilson intervals are not a guarantee of statistical independence; markets remain serially dependent. The fixed target/stop outcome labels, OHLCV-only data, simplified costs, excluded Futures funding, and absence of realistic execution all limit interpretation. This tool does not forecast, approve trades, connect to execution, or place orders. Require multiple symbols and untouched periods before considering any probability threshold.


## Order-flow and market microstructure snapshot (research only)

Fetch a one-time public USD-M Futures snapshot and combine it with a local candle file:

```bash
python analyze_order_flow.py --symbol BTCUSDT --interval 1m --depth-limit 100 --trades-limit 500
```

The analyzer reports:
- Bid/ask displayed notional and imbalance in 5, 10, 25 and 50 basis-point bands around mid-price.
- Largest visible bid/ask liquidity levels and quoted spread.
- Aggressive buyer versus aggressive seller notional from recent executed trades. When `isBuyerMaker=true`, the seller was the taker; otherwise the buyer was the taker.
- Candle direction, close location, and taker-buy volume ratio when available.
- Recent open-interest change and funding context, plus cautious possible explanations such as absorption, position build-up or position closing.

This is a **single REST snapshot**, not a continuously synchronized order book. A real-time order-flow engine requires a WebSocket depth-diff stream plus snapshot synchronization and persistent local-book updates. Visible orders can be cancelled, spoofed, hidden or replenished; a wall is not proof of support/resistance. Open interest does not reveal whether new positions are long or short by itself. Candle explanations are hypotheses from observable signals, not verified causes or guaranteed next-candle predictions. Public endpoint access may fail with HTTP 451 on some networks; the program reports the restriction and does not attempt to bypass it. No API key, private account data or orders are used.


## Regime-aware probability calibration (research only)

Run a second chronological calibration that conditions each LONG/SHORT probability estimate on both the signal candle's directional/volatility regime and its psychology-proxy bucket:

```bash
python regime_probability_calibration.py --input data/historical/BTCUSDT_1h.csv --lookback 8000 --min-samples 100 --fee-bps 5 --slippage-bps 2
```

The regime label uses EMA slope and close location for BULL/BEAR/SIDEWAYS, plus current rolling volatility compared with the median of strictly prior volatility observations. At each test point, the calibration uses a transparent fallback hierarchy: (1) same regime and psychology bucket, (2) same regime across psychology buckets, then (3) all prior regimes as an explicitly labelled baseline. Each training outcome window ends before the signal, and test signals are spaced by one full horizon. The report shows how many evaluated signals used each training tier, both overall and by regime. The minimum training-sample threshold applies to every tier.

The global fallback is not a regime-specific estimate; it is a baseline used only when more specific groups are too sparse, and is clearly counted separately. Compare results against unconditioned calibration across several symbols and untouched time periods. Regime labels are descriptive features, not proof of causal market states. Do not lower the sample threshold merely to obtain more outputs. This is research only: no forecast, trade approval, paper execution integration, or live order placement.


## UTC-window aggregate trade sampling (research only)

Collect separate historical samples from selected UTC periods instead of repeatedly taking only the first records of a rolling multi-day window. Both timestamps are required together; use ISO-8601 with an explicit timezone (prefer `Z`) or Unix milliseconds. Each run writes a separate CSV and metadata file. Pick a new output directory for every sample because the downloader deliberately refuses to overwrite existing files.

Example for a two-hour UTC window:

```bash
python download_um_aggtrades.py --symbol BTCUSDT --start-time 2026-12-20T00:00:00Z --end-time 2026-12-20T02:00:00Z --max-records 100000 --out-dir data/trades/samples/2026-12-20_0000_utc
```

For a later sample, change both UTC timestamps and the output directory. The seven-day maximum applies to each requested window, and `--max-records` is a hard cap: if reached, the downloaded file covers only the beginning of that requested window. Always inspect the CSV's first/last timestamps and record count; do not assume a requested two-hour window was fully covered. Binance aggTrades are compressed aggregate records with millisecond timestamps, not raw individual fills or true microsecond data. No synthetic trades are created and no live orders are placed.

Build observed 1-second, 2-second, and 5-second bars from a downloaded sample (these are still derived from compressed aggTrades, not raw fills):

```bash
python build_um_subsecond_candles.py --input data/trades/samples/2026-12-20_0000_utc/BTCUSDT_um_aggTrades.csv --out-dir data/trades/samples/2026-12-20_0000_utc/seconds --intervals 1s,2s,5s
```

The builder omits empty buckets and reports gaps. Do not forward-fill missing bars or run indicators/trades across a gap. Compare coverage, continuous-segment lengths, OHLC validity, and volume/trade-count reconciliation before considering any interval for research.


## Observed short-interval bars and continuity segments (research only)

Build 1-second, 2-second, or 5-second observed bars from the downloaded USD-M aggregate-trade sample:

```bash
python build_um_subsecond_candles.py --input data/trades/samples/2026-12-20_0000_utc/BTCUSDT_um_aggTrades.csv --out-dir data/trades/samples/2026-12-20_0000_utc/subsecond --intervals 1s,2s,5s
```

Each output row includes `continuous_segment_id` and `segment_index`. A new segment begins after every missing bucket; the audit reports segment count, longest and median segment lengths, and counts of segments with at least 10 or 100 bars. Downstream indicators, feature windows, signals, and simulated trades must reset at each segment boundary and must never bridge a gap. Empty buckets remain absent—no forward-filling or synthetic candles. These bars are derived from compressed Binance aggTrades with millisecond source timestamps, not raw individual fills or proof of executable short-interval prices. A gap-free 5-second sample is only a continuity observation for that sample, not proof of a profitable strategy or reliable execution.

## Source-to-candle integrity audit (research only)

After building observed short-interval bars, independently recompute them from the exact source aggTrades file and compare every saved OHLC, volume, quote-volume, taker-volume, trade-count, timestamp, and segment field:

```bash
python audit_um_subsecond_candles.py --source data/trades/archives/2026-12-19/BTCUSDT-aggTrades-2026-12-19.csv --candles-dir data/trades/samples/2026-12-19_0000_utc/candles --intervals 2s,5s --start-time-ms 1797638400000 --end-time-ms 1797645600000
```

The end timestamp is exclusive. The JSON report is written beside the candle files. PASS means the saved bars reproduce the supplied compressed aggregate-trade records; it does not prove archive completeness, raw individual-trade coverage, order-book state, queue position, or executable fills. Repeat the audit on every source date and preserve each report. See [the external benchmark audit and upgrade plan](docs/EXTERNAL_BENCHMARK_AUDIT_AND_UPGRADE_PLAN.md) for the HftBacktest, NautilusTrader, LEAN, VectorBT, and Qlib comparison and staged engineering gaps. All work remains research/paper-only; no exchange orders are placed.


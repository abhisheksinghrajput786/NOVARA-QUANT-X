# NOVARA-QUANT-X: External Benchmark Audit and Upgrade Plan

Status: research/engineering plan; no live execution authorization or order placement.

## Current repository baseline (verified from main)

Existing capabilities include historical Binance USD-M Futures OHLCV and aggTrade ingestion, archive downloads, point-in-time universe snapshots, candle quality checks, multi-timeframe alignment, candlestick patterns, regime features, strategy adapters, order-flow diagnostics, walk-forward research, risk decision helpers, offline historical paper simulation, and a local live-data paper runner.

Important limitations:
- The current short-interval builder uses compressed Binance UM aggTrades with millisecond timestamps. A derived timestamp_us is milliseconds multiplied by 1,000, not microsecond source precision.
- A gap-free 2s/5s candle series proves continuity only in the supplied aggregate records, not raw-trade completeness or executable fills.
- Existing order-flow analysis consumes supplied snapshots/trades; it is not a historical L2 order-book reconstruction engine.
- Current paper fills use simplified price/slippage assumptions. They do not model queue priority, partial fills, matching-engine state, market impact, or exchange acknowledgements.
- Existing risk controls are pure decision helpers and do not guarantee realized loss bounds.
- Existing strategy and ML experiments must remain separate from a validated production signal. No strategy is currently proven profitable.

## Reference repositories and what to study

| Repository | Study area | NOVARA integration boundary |
|---|---|---|
| nkaz001/hftbacktest | L2/L3 replay, queue/fill models, latency assumptions | Build a separate execution-research simulator; do not imply current bars contain queue data |
| nautechsystems/nautilus_trader | Event-driven market-data and execution architecture | Borrow lifecycle/state-machine concepts, not a wholesale dependency initially |
| QuantConnect/Lean | Event scheduling, portfolio accounting, fee/slippage models | Improve research event model and accounting tests |
| polakowo/vectorbt | Fast vectorized parameter experiments | Optional research acceleration; preserve independent OOS validation |
| microsoft/qlib | Feature/label/experiment workflows and ML evaluation | Add only after robust datasets and leakage controls |
| hummingbot/hummingbot | Crypto market-making and connector design | Study spread/inventory controls; paper-only adapter later |
| freqtrade/freqtrade | Strategy testing and crypto research workflow | Compare strategy test discipline and reporting |
| ccxt/ccxt | Exchange market-data connectivity abstractions | Public data adapter only; never store keys in this milestone |
| jesse-ai/jesse | Crypto strategy/backtest ergonomics | Compare report and strategy APIs |
| mementum/backtrader | Event-driven backtest patterns | Reference only |
| vnpy/vnpy | Modular trading platform structure | Reference only |
| AI4Finance-Foundation/FinRL | Reinforcement-learning research | Defer until sufficient leakage-safe data exists |
| wilsonfreitas/awesome-quant | Quant library discovery | Reference index, not runtime dependency |
| paperswithbacktest/awesome-systematic-trading | Systematic trading research index | Reference index, not runtime dependency |

These projects are not interchangeable and their repository popularity is not evidence of strategy profitability. Study public engineering patterns; do not copy proprietary formulas or assume licensing compatibility without checking each license.

## Capability gap register

| Capability | Current status | Required evidence before calling it complete |
|---|---|---|
| Multi-symbol OHLCV research | Present, uneven data quality | Aligned ranges, gap audits, point-in-time universe |
| Aggregate-trade short bars | Present | Source-to-bar reconciliation across multiple days |
| Historical L2 book capture | Missing | Timestamped snapshots plus incremental update sequence and checksum validation |
| L2 book reconstruction | Missing | Sequence-gap handling, snapshot resync, crossed-book checks |
| L3 order/queue data | Missing | A source that actually supplies order-level events; L2 cannot prove exact queue position |
| Queue-aware fill model | Missing | Calibrated assumptions and replay tests against observable fills |
| Latency model | Missing | Measured feed, decision, network and acknowledgement latency distributions |
| Partial-fill / cancel-replace model | Missing | Event-driven order lifecycle and deterministic tests |
| Market impact model | Missing | Calibrated against depth/participation and out-of-sample execution observations |
| Funding and liquidation | Partial/absent in existing backtests | Historical funding, margin and liquidation model tests |
| ML experiment pipeline | Partial research scripts | Point-in-time features, leakage tests, baselines, nested/untouched holdout |
| Production monitoring | Missing | Health, stale-data, restart, audit and kill-switch tests; still paper-only |

## Upgrade sequence

### Stage 1 — Data integrity (active priority)
1. Reconcile saved 1s/2s/5s candles against the exact source aggTrade records.
2. Verify aggregate-record counts, base/quote volume, OHLC, taker-side volume, timestamps and gap segmentation.
3. Repeat on several UTC windows and symbols; keep source files and reports immutable.
4. Label the result as source-to-derived consistency, not source completeness.

### Stage 2 — Order-book data foundation
1. Identify a permitted historical and real-time USD-M Futures depth source.
2. Capture snapshot plus diff updates with event time, transaction time, update IDs and checksum where available.
3. Reject or resynchronize on sequence gaps; never forward-fill missing depth.
4. Persist raw events before building normalized books.
5. Do not claim L3 queue priority from L2 market-by-price data.

### Stage 3 — Event-driven execution research
1. Define market-data, strategy, order, acknowledgement, fill, cancel and fee events.
2. Model feed/decision/order/ack latency as explicit distributions or measured samples.
3. Model partial fills, queue assumptions, cancel/replace races, spread and fees.
4. Add conservative market impact and funding where applicable.
5. Validate replay behavior against observed data; publish assumptions with every result.

### Stage 4 — Quant/ML research quality
1. Standardize experiment manifests, immutable data hashes and configuration snapshots.
2. Use chronological train/validation/test and walk-forward folds.
3. Add leakage checks, multiple-testing controls, confidence intervals and minimum sample thresholds.
4. Compare to naive baselines and report costs, drawdown, turnover and exposure.
5. Keep untouched holdout data untouched.

### Stage 5 — Paper-only integration
1. Connect the research decision interface to a simulated event-driven account.
2. Add persistent state, restart recovery, stale-feed gates and audit logs.
3. Add daily-loss/drawdown circuit-breaker tests.
4. No exchange order endpoint or private API key in this milestone.

## Definition of done

A stage is complete only when code, tests, source/data assumptions, reproducible commands, and failure behavior are documented. A green unit test does not prove data-source completeness or profitability. All components remain research/paper-only until separately reviewed.

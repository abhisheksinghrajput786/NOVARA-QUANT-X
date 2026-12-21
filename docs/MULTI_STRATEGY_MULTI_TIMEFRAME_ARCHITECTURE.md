# NOVARA Multi-Strategy, Multi-Timeframe Research Architecture

Status: design specification; research-only. No live order placement.

## Goal

Build a transparent strategy research system that can evaluate multiple public strategy families across supported candle intervals from 1m through 1d (and optionally 3d, 1w, 1M). The system must not claim to predict every candle or guarantee profit. A candle pattern is a feature, not a trade signal by itself.

## Public strategy concepts to study

- Trend following: SMA/EMA structure, slope, ADX-style trend strength, breakout continuation.
- Momentum: ROC, RSI/MACD-style momentum confirmation, volume expansion.
- Mean reversion: RSI/Bollinger-style extremes, only when the regime is range-bound.
- Range/grid research: range boundaries, volatility-scaled spacing, inventory/exposure limits; stop evaluating when price exits the range.
- DCA research: fixed-size staged entries only as a position-management experiment; no unbounded martingale or doubling ladder.
- Scalping: 1m/3m/5m signals with spread, fees, slippage, latency and fill assumptions. Candle-only results must be labelled approximate.
- Liquidity/order-flow research: requires actual historical trades/order-book snapshots; OHLCV candle volume is not order-book imbalance.
- Arbitrage: requires synchronized multi-venue bid/ask, fees, transfer/settlement and latency data; candles alone cannot validate it.

These are public strategy families, not proprietary company formulas or copied source code.

## Multi-timeframe design

1. Each interval is loaded and validated independently: 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M.
2. A higher timeframe may provide regime context; a lower timeframe may provide entry timing. Only fully closed higher-timeframe candles may be used.
3. Signals are timestamp-aligned using candle open/close times. No forward fill from future candles, look-ahead, or mixing incomplete candles.
4. Gaps split the data into segments. Indicators and trades must not bridge missing intervals.
5. Evaluate every interval separately first; do not assume a 1m strategy scales to 1d or vice versa.

## Candlestick feature library

Implement deterministic, testable features for:
- candle body, upper/lower wick, total range, close location;
- doji / long-legged doji;
- hammer and shooting-star family;
- bullish/bearish engulfing;
- piercing / dark-cloud style two-candle patterns;
- morning/evening star only when the required three completed candles exist;
- inside/outside bars and range expansion.

Pattern definitions must use only completed candles and explicit tolerance parameters. Patterns must be evaluated with trend/regime, volatility, volume and location context. No pattern should independently force an entry.

## Strategy selection and NO TRADE

For each timestamp, compare eligible strategy candidates under the same data, fees and execution assumptions. Return LONG, SHORT or NO_TRADE plus:
- strategy family and timeframe;
- signal reasons and features;
- expected holding horizon;
- invalidation/stop logic used in the simulation;
- confidence/calibration bucket only when empirically calibrated;
- data-quality and cost assumptions.

NO_TRADE is the default if data is incomplete, costs exceed expected edge, signals conflict, sample size is inadequate, or risk gates fail.

## Validation requirements

- Chronological train/validation/untouched-test separation.
- Walk-forward tests and multiple symbols / market regimes.
- Fees, spread, adverse slippage, funding for futures, and conservative fill assumptions.
- Report trade count, net expectancy, profit factor, drawdown, exposure, turnover, costs, and confidence intervals.
- Control multiple-testing/selection bias; preserve a final untouched holdout.
- Compare against buy-and-hold and simple baselines.
- Paper-trading simulation before any consideration of execution.
- Never optimize repeatedly on the final holdout.

## Explicit limitations

- A finite library cannot recognize every possible candle formation.
- OHLCV candles cannot reveal the true order book, queue position, hidden liquidity, or exact intrabar path.
- A 1m candle backtest cannot establish reliable high-frequency scalping fills.
- Grid and DCA can accumulate inventory during sustained trends; martingale sizing can create rapidly growing losses.
- Historical positive results are not evidence of future profitability.

## Implementation sequence

1. Multi-interval dataset downloader/validator and gap-aware segmenter.
2. Candlestick feature/pattern library with unit tests.
3. Regime and volatility features.
4. Strategy adapters for trend, momentum, mean reversion, range/grid, and scalping.
5. Multi-timeframe signal alignment and LONG/SHORT/NO_TRADE decision report.
6. Cost-aware walk-forward evaluator and untouched holdout.
7. Offline paper-trading replay. No exchange order API in this milestone.

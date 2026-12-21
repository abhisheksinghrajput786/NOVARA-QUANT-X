# Nested TP/SL/Horizon Edge Discovery

Run from the repository root:

```bash
python edge_discovery.py --input data/historical/BTCUSDT_1h.csv --train-lookback 20000 --test-size 5000 --min-train-trades 40 --fee-bps 5 --slippage-bps 2
```

The default candidate grid tests five take-profit levels (0.5%, 0.75%, 1%, 1.5%, 2%), four stop levels (0.3%, 0.5%, 0.75%, 1%), and four holding horizons (6, 12, 24, 48 candles). LONG and SHORT are selected independently.

For each chronological fold, candidates are evaluated only on training outcomes whose maximum-horizon windows end before the test fold. A candidate is eligible only when it has at least the configured minimum number of training trades and a positive 95% lower confidence bound on mean net return after the configured round-trip costs. The eligible candidate with the highest lower bound is selected. If none qualifies, the fold remains flat (NO_TRADE).

Test signals are spaced by the maximum candidate horizon. Test outcomes must finish before the fold boundary, so test outcome windows do not overlap each other or cross into the next fold. The report includes per-fold selections, out-of-sample portfolio metrics, and cost sensitivity at 0.5x, 1x, 1.5x, and 2x.

## Important limitations

This is a research screen, not a forecast or trading system. Searching many candidates can still create selection bias even with a confidence-bound rule. Preserve a final untouched chronological holdout before making any strategy decision. OHLC candles cannot reveal the true intrabar path; if target and stop are both touched in one candle, the stop is assumed first. Funding, market impact, queue position, liquidation, and partial fills are excluded. No exchange API keys or orders are used.

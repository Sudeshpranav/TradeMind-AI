# TradeMind V4 — comparative backtest

2026-12-13T11:45:00+05:30 to 2026-12-27T11:45:00+05:30; split 2026-12-20T11:45:00+05:30. Six independent INR 550 portfolios plus cash reference. 43,200 five-minute closed candles including warm-up.

| Bot | First week net INR | Recent week net INR | Recent closes | Recent drawdown INR | Gate |
|---|---:|---:|---:|---:|---|
| Cash benchmark | +0.00 | +0.00 | 0 | 0.00 | Not qualified |
| Adaptive spot grid | -23.59 | -12.50 | 22 | 16.21 | Not qualified |
| Trend pullback | -26.10 | -18.22 | 14 | 25.98 | Not qualified |
| RSI recovery | -30.71 | -22.57 | 9 | 25.23 | Not qualified |
| Volume breakout | -30.88 | -23.02 | 15 | 27.27 | Not qualified |
| Range mean reversion | -22.39 | -23.86 | 11 | 25.19 | Not qualified |
| EMA trend | -27.38 | -26.56 | 23 | 26.71 | Not qualified |

Gate: positive realized and marked net, at least 10 closed trades and profit factor >= 1.2 when losses exist, in both folds. Cash is a reference, not a strategy.

Same sampled-quote engine for historical and live checks. Previous closed-bar indicators; next bar open proxy with 0.05% full spread, configured fees and slippage, current filters, no historical depth. No intra-candle fills; missed stops may overshoot. Two independently funded seven-day folds. Some historical periods overlap V3.2 tests; not a clean unseen holdout.

Data hash: f10e29e3c77e8a2a0ac198ab5c28df5d8425bbdd270342e7018ae2aa954d6fc1

[Machine-readable benchmark](benchmark.json) · [Live paper portfolios](dashboard.md)

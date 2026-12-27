# TradeMind V3.2 historical validation

No strategy qualified. New virtual entries are gated off. Existing positions remain managed by the live engine.

Window: 2026-12-12T20:40:00+05:30 to 2026-12-26T20:40:00+05:30; chronological split 2026-12-19T20:40:00+05:30. 14 days plus warm-up, 10 pairs, 43,200 closed candles.

| Strategy | Calibration net INR | Calibration closed | Holdout net INR | Holdout closed | Qualified |
|---|---:|---:|---:|---:|---|
| EMA trend | -26.47 | 8 | -26.32 | 11 | No |
| Volume breakout | -23.96 | 8 | -20.44 | 10 | No |
| Trend pullback | -26.18 | 7 | -22.75 | 12 | No |
| RSI recovery | +0.00 | 0 | +0.00 | 0 | No |
| Original unrestricted signals | -24.97 | 7 | -25.15 | 9 | Reference only |

## Gate
At least 10 closed trades per fold, positive realized and marked net, profit factor >= 1.2 when losses exist, no blocked exits; combined portfolio must also pass.

## Assumptions
Binance public spot klines; fee and spread assumptions; current filters used as proxy; 0.05% assumed full spread; next candle open entries; stop first when both hit; no historical book depth; test period before original live trial; final open marked, not force sold.

The two folds each begin with independent virtual INR 550. No strategy was modified using the holdout results. Today's filters are a proxy for historical exchange filters; fills are modeled, not actual order-book executions. Data hash: 72d65e39448fb74d45c09ba719b7f4857adaabda31017eddf23c612ee9e70f16

Reproduce from repository root:
```sh
python historical.py --output history.json
python backtest.py --history history.json
```
The downloaded historical file is intentionally not committed. Exchange data corrections may change its hash.

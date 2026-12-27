# TradeMind AI V3.2 | Crypto forward-test lab

**Paper only · 550 virtual INR · 10 spot pairs · 5-minute candles**

[Performance dashboard](data/dashboard.md) | [Trading log](data/trades.csv) | [Scan log](data/events.csv) | [GitHub Actions](../../actions)

This is an educational, seven-day forward test of an experimental software strategy. It uses only unsigned public Binance market data GET requests. It cannot access an exchange account, place an order or handle funds. No API key, payment card, LLM subscription, GPU, futures, leverage or private data is needed. The four technical rules are deterministic hypotheses, not ML models or promises of profit.

## V3.2 update

[Historical validation report](data/validation.md) · [Machine-readable evidence](data/validation.json)

14 days of Binance five-minute history (plus warm-up), fixed before the V3.1 live trial, were split chronologically into seven-day calibration and holdout folds. Each strategy was tested separately; a shared portfolio must also pass before new entries are permitted. Results include modeled fees, spread and slippage, lot/notional constraints, conservative same-candle stop precedence and next-candle open fills. No candidate qualified, so V3.2 blocks new entries without resetting the original ledger. Backtest assumptions are explicitly stated in the report.

New entries require an uptrend, ATR between 0.06% and 0.8%, relative volume >= 1.1, a validated strategy, and two consecutive timely observations after gaps. Candidate ranking uses calibration mean closed net, signal count, reward/risk and relative volume. On missing or delayed observations, the bot logs uncertain stop/target touches in fully known candles and exits an existing position only at a fresh observed bid when exchange constraints allow. No retroactive fills, no guaranteed profits.

GitHub Actions remains best-effort; no change can guarantee five-minute triggers. The schedule runs one minute after candle boundaries where possible, and the dashboard exposes missed observations. For an existing always-on Linux host, `python observe_loop.py` provides a single-writer, aligned loop with timeout recovery and a local persistent ledger. Disable GitHub Actions before migrating state, use the current state snapshot and existing config, and never run both writers. The alternate host must stay online and have Binance endpoint access; it is not deployed here. No new paid resources or credentials were added.

## Parameters

- INR 550 converted at the configurable illustrative rate of INR 90/USDT (6.1111 virtual USDT). Shared portfolio, one position at a time. No replenishment.
- BTC, ETH, BNB, SOL, XRP, DOGE, ADA, TRX, LINK, LTC against USDT. Live exchange filters; minimum 24h quote volume 5 million USDT.
- EMA 9/21 trend, 20-bar volume breakout, trend pullback, RSI recovery; with RSI 14, MACD 12/26/9, ATR 14 and relative volume. Multiple signals and then RVOL determine priority.
- 0.10% fee each side, 0.05% adverse slippage each side on best bid/ask. Quote-currency fee assumption, no tax/TDS or INR conversion costs.
- 3% gross price target, stop at greater of 0.6% or 1.5 ATR, modeled net reward/risk at least 1.5. INR 5 planned loss per entry, INR 10 daily realized loss threshold (IST), 3 daily entries, 10-minute cooldown, INR 25 maximum drawdown halt, 120-minute time exit. Actual modeled losses can exceed planned limits if prices gap or execution is blocked.
- Live LOT_SIZE, MARKET_LOT_SIZE and market notional filters. Conservative public average-price proxy for exact exchange reference, book depth, fee allowance and 0.2% stop headroom. Other actual account rules can differ. Exit may become blocked if minimum notional fails; it stays in the ledger for retry.
- Signals use only complete 5m candles. No late fills or retrospective execution. Entries require a newly observed candle less than 180 seconds old; quotes must be recent. A skipped job can miss a move; stops checked only on observations. Marked equity estimates liquidation, even if untradeable, and flags stale holdings.

## Use

Python 3.10+ standard library only. Run from this directory:

```sh
python -m unittest -v
python run.py --probe
python run.py
```

The workflow uses Linux standard public-repository runners, with cron at minutes 1,6,...56 UTC. Scheduled jobs may start late or be dropped. Private repositories are explicitly skipped to avoid metered runner usage. Only repository data is committed. Concurrency prevents parallel portfolio writers, a push conflict fails without overwriting state, and state integrity is checked by SHA-256 at every restart. A corrupted or mismatched configuration fails closed; recover the state from Git history. Do not alter config during a trial. Use a fresh experiment for parameter changes.

In Actions, select **TradeMind forward test** → **Run workflow**. Enable probe_only to verify market access without trading. The normal run uses public snapshots and updates the dashboard. Automatic scheduling is best-effort, not a guaranteed always-on server. At the configured UTC deadline (seven days after project creation), or after seven days from the first observation if earlier, the next scheduled job attempts to disable its workflow. Any open hypothetical position is retained and can be stale at the end. Disable the workflow at any time in Actions. The absolute deadline also limits experiments that never get a successful observation. Public repositories have free standard runners, subject to GitHub usage limits/policies; never choose a larger paid runner. The purpose of this schedule is to test this repository's own software and publish experimental results for review, not operate a commercial trading service or mine crypto.

If Binance is blocked from a runner, the workflow fails closed. Do not bypass geographical restrictions. Logs provide status and the saved ledger remains unchanged on global data failures. A local probe does not establish access from GitHub's runner network.

## Sources

- Binance public data: https://developers.binance.com/en/docs/products/spot/rest-api
- GitHub scheduling: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule
- GitHub Actions billing: https://docs.github.com/en/billing/concepts/product-billing/github-actions
- GitHub Actions terms: https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features

## V4 comparative paper arena

Six virtual portfolios (INR 550 each, independent of V3.2), identical ten-pair market observations and modeled fees, slippage, exchange limits and risk constraints. EMA trend, volume breakout, trend pullback, RSI recovery, adaptive sampled spot grid and range mean reversion. Cash is a no-trade benchmark. Grid uses up to three lots when minimum orders and risk allow; it is not a recreation of Binance's resting-order bot. No real order endpoints or keys.

- [Historical two-week comparison](data/v4/benchmark.md)
- [Forward-test leaderboard](data/v4/dashboard.md)
- [Machine-readable forward metrics](data/v4/summary.json)
- Reproduce: `python -m v4.history --out history.json`, then `python -m v4.benchmark --history history.json`.
- Tests: `python -m unittest -q`.
- The existing V3.2 account and its validation gate are unchanged. All V4 strategies are experiments, even those rejected by historical validation; they cannot place real orders.
- The existing five-minute best-effort scheduled workflow runs both engines on the same snapshot and persists V4 separately. It retains the existing trial expiry. Missing observations can cause stop overshoot; no fictitious gap fills. Live rank is not evidence of future profit. Historical equity is hypothetical, based on sampled quotes and current exchange constraints, not a clean unseen holdout.

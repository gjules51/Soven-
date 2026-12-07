# Swing engine — stage 1 results

**Question:** does the RSI(2) pullback with the SPY market filter have a repeatable
edge, and is it ready to run on its own?

**Answer:** there is a small, statistically real edge per trade that survives
costs and shows up in most years, but only while SPY is in an uptrend. As a
portfolio it does **not** beat buying and holding SPY, and under target-based
exits it does not even beat the buy-any-day baseline. Paper trading is useful
to check how real fills compare with the backtest, not to make money yet.

Full generated report: [`swing_validation_report.md`](swing_validation_report.md)
(Trading backtest workflow, mode `swing`, Alpaca SIP daily bars).

## Setup

- 99 stocks from `soven/trading/universes/active100.txt` (SPY used as the market),
  daily bars Oct 2016 to Dec 2026, adjusted for splits and dividends. Trading
  starts after the 200-day warm-up (Aug 2017).
- **Entry:** close above the 50- and 200-day averages, RSI(2) under 10, SPY above
  its 200-day average. Buy at the next open.
- **Risk unit (R):** 2 × ATR(14) below the signal close, fixed at the signal. It
  sizes each trade and is the unit all results are measured in.
- **Exits compared under identical conditions:**
  - `target-2r` / `target-3r`: stop at −1R, take profit at 2R or 3R, sell after 15 days.
  - `connors`: Connors' original rule. Sell at the open after a close above the 5-day average. No stop.
  - `connors-stop`: the same with a −1R protective stop.
- **Baseline:** buy any stock on any day (with the same SPY filter, exits, costs
  and timing). Any profit the baseline makes comes from the market and the
  stock list, not from the signal.
- **Costs:** 0.05% slippage per side plus the SEC fee. Stress-tested at 0.10% and 0.20%.
- **Overnight gaps:** a stop gapped through fills at the (worse) open. An entry
  that opens below its stop is skipped.

- **Tradability (added in the follow-up, applied to strategy and baseline alike):**
  price at least $5, at least $10M traded a day (20-day average), planned risk
  at least 1% of the price. On these 99 stocks it removes about 1.5% of trades.

These rules were fixed before the test. Nothing was tuned to these results.

## Results

### 1. Per trade: the signal beats the baseline under every exit

| exit | trades | win% | avg R | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | 2,435 | 49% | +0.165 | +0.106 | +0.059 | 2.1 |
| target-3r | 2,393 | 48% | +0.205 | +0.112 | +0.093 | 3.0 |
| **connors** | 2,826 | 64% | +0.063 | +0.016 | **+0.046** | **3.2** |
| connors-stop | 2,856 | 62% | +0.034 | +0.006 | +0.027 | 2.1 |

- The edge is real but small, about +0.03 to +0.09R per trade over the baseline.
- A big part of the raw profit (especially with target exits) is just being long
  these stocks: the baseline makes +0.11R with the same exits.
- Connors' original exit has the most reliable edge (t = 3.2), but with no stop
  it carries tail risk: 115 trades lost more than 1.5R and the worst lost 6R
  (PANW, Mar 2020).

### 2. Across market conditions

- **Years:** the strategy beat the baseline in 6–7 of 10 years under every exit. Losing years
  include 2019 and 2023, two strong bull years when the baseline did better.
- **Regime:** with SPY above its 200-day average, the edge holds (t 2.1–3.1).
  With SPY below it there is no edge, and with target exits it is negative
  (−0.17R). That is why the SPY filter belongs in the strategy. Few trades fall
  in bear regimes (about 170–190), so this side is less certain.
- **2022 bear market:** the filter kept the strategy mostly out (29–34 trades).
  The trades it did take lost.

### 3. Costs

The edge over the baseline barely moves as slippage rises from 0.05% to 0.20%
per side (+0.046 → +0.044R for `connors`). Absolute profit does shrink:
`connors-stop` turns negative at 0.20% (−0.026R), and `connors` falls to
breakeven. Liquid large caps usually trade well under 0.10%.

### 4. Overnight gaps

About 19% of stop exits gapped through the stop and averaged −1.26 to −1.31R
instead of −1R. The worst gapped stop was −3.64R (Boeing, March 2019). Gap risk
is real, so the stop doesn't cap losses at 1R.

### 5. Portfolio ($100k, 1% risk per trade, up to 8 positions, no margin)

| exit | strategy | CAGR | max DD | Sharpe | 20% halt would fire |
|---|---|---|---|---|---|
| connors | pullback+spy | **5.7%** | 20.8% | 0.48 | Jan 2024 |
| connors | baseline+spy | 4.9% | 29.8% | 0.36 | Mar 2020 |
| connors-stop | pullback+spy | 2.0% | 19.1% | 0.22 | never |
| connors-stop | baseline+spy | 2.6% | 29.8% | 0.24 | Sep 2018 |
| target-2r | pullback+spy | 2.9% | 32.6% | 0.27 | Mar 2020 |
| target-2r | baseline+spy | 12.1% | 24.7% | 0.71 | Dec 2018 |
| target-3r | pullback+spy | 5.1% | 32.6% | 0.40 | Jan 2022 |
| target-3r | baseline+spy | 12.2% | 23.0% | 0.71 | Dec 2018 |
| — | SPY buy & hold | **14.0%** | 33.8% | — | — |

- **No version beats holding SPY.** The best (`connors`, 5.7% a year) is in the
  market only about 38% of the time and earns less than half of SPY's return.
- **With target exits, the random baseline portfolio wins clearly.** The
  per-trade edge does not survive the portfolio step. Inside the portfolio the
  strategy's average R drops from +0.17 to +0.06. The likely cause is the
  "deepest RSI(2) first" ranking when there are more signals than slots: the
  deepest dips may be the worst trades. This was not tuned; it is the next
  thing to investigate.
- With Connors' original exit the strategy portfolio beats the baseline
  portfolio modestly, with smaller drawdowns; with `connors-stop` it does not.
- Follow-up: [`SWING_PORTFOLIO_RESEARCH.md`](SWING_PORTFOLIO_RESEARCH.md)
  investigates this gap (ranking methods, a point-in-time S&P 500 universe,
  and real Alpaca paper API checks).
- The 20% drawdown halt would have fired in most versions. In live paper
  trading it stops new trades until a human resets it.

## What this means

1. The RSI(2) pullback is a real but weak signal. It is worth keeping as a
   building block, not deploying as a money-maker.
2. Of the exits, **`connors` has the best edge and portfolio** but no stop.
   **`connors-stop` is the safer default for unattended running**, at the cost
   of a weaker edge. The paper trader defaults to `connors-stop`.
3. Before more capital or autonomy: investigate the portfolio ranking and test
   on a broader, less biased stock list (see limitations).

## Limitations

- **Survivorship bias.** The 100 stocks were chosen in 2026 and include
  today's big winners. That inflates absolute returns for both the strategy
  and the baseline. Comparing the two removes much of it, but not all.
- **One stock list, one period.** Ten years with one fast crash (2020) and one
  bear market (2022). No test outside these stocks yet.
- **Daily bars only.** When a day touches both stop and target, the stop is
  assumed first. That's conservative, but the real order within the day is unknown.
- **Opening fills.** Entries and close-based exits assume the opening price
  plus slippage. Market-on-open orders fill in the opening auction, which
  should be close for liquid stocks, but this is unverified.
- **Dividends.** Prices are dividend-adjusted, so returns include dividends.
  A live account receives them as cash.
- **Paper trader execution** was checked against the real paper API in the
  follow-up (see `SWING_PORTFOLIO_RESEARCH.md`); a few items still need a fill to verify.
- **Long only, whole shares, one strategy.** No shorts, no position scaling.
- **Edge t-statistics treat trades as independent.** Trades on the same day are
  correlated, so the true uncertainty is somewhat larger than shown.

## How to run

- Validation: Actions → **Trading backtest** → mode `swing`. Or locally:
  `python -m soven.trading.fetch --universe active100 --timeframe 1Day --days 3700 --out data/daily`
  then `python -m soven.trading.swing_validate data/daily --out report.md`.
- Paper trader: Actions → **Trading swing paper** → Run. It only decides and
  reports (dry run) unless the variable `SOVEN_SWING_SEND_ORDERS=1` is set, which
  should wait until the open items in `SWING_PORTFOLIO_RESEARCH.md` are done. To
  schedule it, set `SOVEN_SWING_ENABLED=1`. To stop it immediately, set
  `SOVEN_TRADING_PAUSED=1`. It only ever uses Alpaca's paper endpoint.

Modules: `swing_engine.py` (shared rules), `swing_portfolio.py` (account
backtest), `swing_validate.py` (this report), `swing_paper.py` (end-of-day paper
trader). The intraday engine (`backtest.py`, `strategy.py`, `paper_trader.py`)
is unchanged.

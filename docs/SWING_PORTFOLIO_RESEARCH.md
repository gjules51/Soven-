# Swing engine — why the per-trade edge doesn't become a good portfolio

**Question:** the RSI(2) pullback beats random entries trade by trade, so why
does its portfolio trail SPY (and, with target exits, even the random
portfolio)? Does the edge survive outside the hand-picked 99 stocks? Is the
paper trader ready to send orders?

**Short answer**

1. **The ranking is not the cause.** Random ranking does about as well as any
   ranking method. "Deepest dip first" (RSI) is never the best and is the
   worst on the S&P 500 out-of-sample. Ranking by low volatility is the best
   method found, but it does not reliably beat random. **No method beats SPY.**
2. **The edge is real but too small to matter as a portfolio.** It is about
   +0.03 to +0.06R per trade over random entries. At 1% risk per trade, that is
   roughly +0.5 to +1% a year. SPY returned 14% a year over the period. The
   strategy is invested 33–60% of the time with a beta of 0.2–0.45, and its
   exits cut the long winning runs that buy-and-hold keeps. Random entries
   with the same exits also trail SPY by a wide margin.
3. **The edge survives a broader, survivorship-free universe.** On every
   S&P 500 member since 2015, with point-in-time membership, the per-trade
   edge over the baseline holds in-sample and out-of-sample (t 2.5–5.1 for 3
   of 4 exits). Survivorship bias raises absolute returns by about 3
   percentage points a year, but barely moves the edge.
4. **Execution:** the paper API accepts every order shape the trader uses that
   can be tested without a fill. The checks found two real problems, both now
   fixed or flagged: the trader would have used IEX bars instead of SIP in
   the evening, and the **paper account holds only $250**, too little for the
   sizing rules. The trader stays in dry run: orders now need a separate
   switch, which should stay off until the open items below are checked.

Generated report with every table:
[`swing_portfolio_research_report.md`](swing_portfolio_research_report.md)
(Trading backtest workflow, mode `swing-research`, Alpaca SIP daily bars,
Aug 2017 – Dec 2026).

## Method

- Same rules as stage 1 ([`SWING_RESULTS.md`](SWING_RESULTS.md)): $100k, 1% risk
  per trade, up to 8 positions, 20% per position, no margin, four exits, costs
  0.05% a side, entries and close-based exits at the next open.
- **New tradability filter**, the same for the strategy and the baseline:
  price at least $5, at least $10M traded a day, and planned risk at least 1%
  of the price. It was added after the first S&P 500 run produced a trade
  with R ≈ 10⁹ (a stock with near-zero risk). On the 99 stocks it removes
  about 1.5% of trades; the stage-1 numbers were re-run and barely change.
- **Out-of-sample discipline:** in-sample to 2022-12-31, out-of-sample from
  2023. The selection rule was fixed in advance: a method qualifies if it
  beats the baseline's in-sample Sharpe under at least 3 of 4 exits. The best
  method is the qualifier with the highest average in-sample Sharpe.
  Out-of-sample results are reported, never used to choose.
- **Selection methods**, used when there are more signals than free slots:
  - `rsi`: deepest RSI(2) first (stage-1 default)
  - `distance`: furthest below the 5-day average, in ATRs
  - `strength`: strongest 6-month return relative to SPY
  - `low-vol`: lowest ATR as a share of price
  - `random`: the control
  - each with and without a correlation cap that skips a signal whose 60-day
    correlation with a held or already-chosen stock is above 0.7.
- **Universe validation:** all 771 stocks that were in the S&P 500 at any time
  since 2015. A stock can be bought only while it was in the index. Membership
  data: [fja05680/sp500](https://github.com/fja05680/sp500) (MIT), built into
  `soven/trading/universes/sp500_membership.csv` by `tools/build_sp500_membership.py`.
  This is compared with the usual biased approach, in which today's members
  trade over the whole period.

**How much to trust differences:** with 4–5 years per period, the standard
error of a Sharpe ratio is about 0.45–0.5. Most differences between methods
below are smaller than that. About 50 portfolio variants were run, so some
look good by chance. Read the tables for consistent patterns, not for the
single best cell.

## Phase 1 — Selection methods (99 stocks)

No method qualified under the pre-registered rule. The best average
in-sample Sharpe was **`low-vol`** (0.52, beating the baseline under 2 of 4
exits).

CAGR / Sharpe / max drawdown:

| exit | period | rsi (stage 1) | low-vol | random | baseline (buy any day) | SPY |
|---|---|---|---|---|---|---|
| target-2r | IS | 3.6% / 0.32 / 22% | 7.5% / 0.61 / 18% | 1.9% / 0.20 / 21% | 9.6% / 0.63 / 25% | 10.2% / 0.58 / 34% |
| target-2r | OOS | 2.0% / 0.20 / 19% | 6.4% / 0.49 / 18% | 6.3% / 0.45 / 22% | 15.6% / 0.81 / 22% | 19.3% / 1.23 / 19% |
| target-3r | IS | 4.8% / 0.39 / 24% | 7.1% / 0.58 / 17% | 4.5% / 0.39 / 17% | 11.7% / 0.73 / 23% | 10.2% / 0.58 / 34% |
| target-3r | OOS | 5.7% / 0.42 / 16% | 1.2% / 0.15 / 22% | 10.3% / 0.64 / 24% | 12.9% / 0.68 / 18% | 19.3% / 1.23 / 19% |
| connors | IS | 5.5% / 0.49 / 18% | 5.7% / 0.54 / 14% | 5.8% / 0.53 / 15% | 3.0% / 0.26 / 30% | 10.2% / 0.58 / 34% |
| connors | OOS | 6.1% / 0.47 / 21% | **9.8% / 0.74 / 17%** | 6.8% / 0.52 / 19% | 7.5% / 0.51 / 22% | 19.3% / 1.23 / 19% |
| connors-stop | IS | 1.2% / 0.17 / 17% | 3.0% / 0.34 / 15% | 0.0% / 0.06 / 19% | 0.7% / 0.12 / 30% | 10.2% / 0.58 / 34% |
| connors-stop | OOS | 3.1% / 0.29 / 19% | 4.2% / 0.38 / 20% | 1.5% / 0.18 / 19% | 5.3% / 0.40 / 17% | 19.3% / 1.23 / 19% |

What the tests show:

- **Ranking scores don't predict trades.** The report splits every strategy
  trade into fifths by each score. No score sorts trades consistently, and
  none holds from in-sample to out-of-sample. For RSI with target exits, the
  deepest dips were the *worst* fifth in-sample (+0.12R vs +0.24R for the
  shallowest) and the best fifth out-of-sample.
- **The correlation cap doesn't help consistently.** It lowers in-sample
  Sharpe for most rankers and raises out-of-sample Sharpe for some. That is
  the pattern noise would produce.
- **Capacity:** with target exits only ~30% of signals get a slot (46–54% with
  Connors exits). The portfolio's trades average about +0.06 to +0.09R, against
  +0.165R for all signals, and this is just as true with *random* ranking. So
  the drop comes from *when* slots are free, not from which signal is picked.
  Signals cluster on broad sell-off days, and the 8 slots fill with
  correlated positions on the first day of a sell-off. This is a hypothesis
  consistent with the data, not yet tested directly.
- **With target exits the random-entry baseline portfolio wins** (it is
  invested 70–83% of the time, beta 0.45–0.85). With Connors exits the
  strategy beats the baseline.

## Phase 2 — Outside the 99 stocks: S&P 500, point-in-time

**Data quality** turned out to be the main obstacle. Alpaca returns prices for
a ticker's *current* owner. Old members' files can therefore contain another
company's prices: BBBY jumps 11,897% when the ticker is reused, FI jumps
3,576% when Fiserv takes it over, and POM, STI and SPLS have similar breaks.
The first run included junk trades of −55R (APC after its acquisition). The
fix splits each series at one-day moves above 50% and gaps longer than 10
days. It keeps the piece that overlaps the stock's index membership, and a
position whose data ends is sold at the last close. 51 series were cut and 14
dropped. 725 of 771 symbols remain, covering 99.6% of member-days. A few
corporate-action artefacts remain (FOX/FOXA around the 2019 Disney deal, KDP
in 2018, ±12–14R); they are a handful among thousands of trades.

**Per-trade edge over buy-any-day (point-in-time):**

| exit | in-sample edge (t) | out-of-sample edge (t) | biased universe, OOS |
|---|---|---|---|
| target-2r | +0.053R (3.4) | +0.046R (2.7) | +0.053R (3.1) |
| target-3r | +0.060R (3.7) | +0.045R (2.5) | +0.054R (2.9) |
| connors | +0.017R (1.8) | +0.046R (5.1) | +0.049R (5.5) |
| connors-stop | +0.000R (0.1) | +0.029R (3.6) | +0.036R (4.5) |

The edge holds outside the original stock list, and out-of-sample, at about
the same size as before. `connors-stop` has no edge in-sample on this universe.

**Portfolio, point-in-time.** CAGR / Sharpe / max DD; `low-vol` was chosen on
the 99 stocks, so this is an independent test of that choice:

| exit | period | rsi | low-vol | random | baseline | SPY |
|---|---|---|---|---|---|---|
| target-2r | IS | −0.1% / 0.06 / 16% | 5.4% / 0.54 / 13% | 6.8% / 0.57 / 15% | 1.3% / 0.16 / 30% | 10.2% / 0.58 / 34% |
| target-2r | OOS | −1.0% / 0.00 / 20% | 2.7% / 0.28 / 21% | 1.6% / 0.19 / 21% | 8.2% / 0.63 / 22% | 19.3% / 1.23 / 19% |
| target-3r | IS | 4.2% / 0.38 / 20% | 5.5% / 0.54 / 15% | 8.0% / 0.66 / 18% | 1.7% / 0.19 / 33% | 10.2% / 0.58 / 34% |
| target-3r | OOS | −0.4% / 0.04 / 20% | 3.4% / 0.33 / 21% | 8.9% / 0.67 / 16% | −0.4% / 0.04 / 27% | 19.3% / 1.23 / 19% |
| connors | IS | 3.4% / 0.33 / 17% | 2.9% / 0.31 / 15% | −2.6% / −0.14 / 30% | −5.8% / −0.34 / 50% | 10.2% / 0.58 / 34% |
| connors | OOS | −0.5% / 0.04 / 26% | **7.4% / 0.62 / 15%** | 2.1% / 0.22 / 22% | −6.0% / −0.42 / 27% | 19.3% / 1.23 / 19% |
| connors-stop | IS | −1.3% / −0.05 / 27% | 1.8% / 0.24 / 16% | −2.4% / −0.15 / 26% | −4.5% / −0.35 / 33% | 10.2% / 0.58 / 34% |
| connors-stop | OOS | −3.1% / −0.18 / 28% | 3.8% / 0.36 / 21% | 2.0% / 0.21 / 17% | −7.4% / −0.60 / 29% | 19.3% / 1.23 / 19% |

- `low-vol` beat `rsi` in 7 of 8 exit/period cells, and `random` in 5 of 8.
- On this broader list, random entries are much worse than on the 99 stocks,
  especially with Connors exits (−6% a year, 50% drawdown). The strategy
  beats the baseline portfolio in most cells, but its own returns are small.
- **Survivorship bias:** letting today's members trade over the whole period
  adds about 3.4 points of CAGR a year to `rsi` and 2.6 to the baseline, on
  average. The per-trade edge barely changes, so stage 1's *relative*
  conclusion survives. Its *absolute* returns were inflated.

## Phase 3 — Execution on Alpaca's paper API

Checked on the real paper API (Sunday 2026-12-06, 7:05pm ET) with
`swing_api_check.py`. The test orders could not fill: buy limits far below
the market, cancelled at once. All of them were confirmed cancelled.

| check | result |
|---|---|
| trading URL is the paper endpoint | pass |
| account active | pass |
| account large enough for the sizing rules | **fail: equity $250**. With a 20% cap a position can be at most $50. The trader would place almost no trades |
| all 99 universe stocks are active and tradable | pass |
| market-on-open (`opg`) order accepted after 7pm, then cancelled | pass |
| GTC order, then cancelled | pass |
| entry with an attached stop (OTO), stop leg created | pass |
| repeated `client_order_id` refused (422, code 40010001) | pass, so a re-run cannot double an order |
| order lookup by `client_order_id` | pass |
| order history paging / reconciling positions from order IDs | pass (account empty, so only trivially tested) |
| evening dry run of the trader (`paper-dry-run`) | ran end to end. Sunday: correctly stopped at "no bar for today". Monday 2026-12-07, 7:36pm ET: read today's bars and found SPY below its 200-day average, so no signals and nothing would be submitted (correct under the SPY filter) |
| today's SIP daily bar exists after the close (Monday 2026-12-07, 7:36pm ET) | pass: the 2026-12-07 bar was there, from SIP |

**Fixed in this round**

- **Data feed:** Alpaca's free plan refuses SIP data from the last 15
  minutes. The evening request (up to midnight) was refused, and the client
  silently switched to IEX for the whole run. IEX daily bars cover a small
  slice of volume and differ from the SIP bars the backtest used. The client
  now trims the end time and stays on SIP.
- Order history is paged past Alpaca's 500-order limit (it was cut off before).
- A repeated submit after a restart or retry is recognised as already placed
  (looked up by order ID), instead of being logged as a rejection.
- If the evening exit order is refused after the protective stop was
  cancelled, the stop is put back at once. Before, the position was
  unprotected overnight.
- A dropped connection is retried only when that's safe: reads, and orders
  with an ID. The intraday engine's bracket orders, which have no ID, are not
  retried.
- **Orders need an explicit switch.** The paper trader sends nothing unless
  started with `--send-orders`. The workflow passes that flag only when the
  repository variable `SOVEN_SWING_SEND_ORDERS=1` is set. It is not set.

**Still unverified (needs a weekday or a real fill)**

1. What a market-on-open entry looks like in the dry-run log on a real
   evening. On the first weekday check SPY was below its 200-day average, so
   the filter allowed no entries. (Today's SIP bar being there after the
   close is now verified.)
2. Opening-auction fill prices against the backtest's open + 0.05%.
3. Protective stop and OCO orders on a **real position**. Alpaca only takes
   these against shares held, so they can't be tested without a fill.
4. Cancel-then-sell timing: whether a cancelled stop frees the shares in
   time for the market-on-open exit.
5. Partly filled opening orders.
6. Splits while a position is held. The stop in the entry order ID is in
   pre-split dollars, and whether Alpaca adjusts open stop orders is unverified.
7. Pattern-day-trader rules if a stop fills on the entry day. This doesn't
   matter on a $100k paper account but does under $25k.

## Phase 4 — Answers

| question | answer |
|---|---|
| best selection method | **`low-vol`** (lowest ATR % first). It was the best in-sample on the 99 stocks, but it failed the pre-registered 3-of-4 test against the baseline. On the independent S&P 500 test it beat deepest-RSI-first in 7 of 8 cells. It does not reliably beat random. |
| vs SPY | Behind in every case. Out-of-sample, SPY made 19.3% a year (Sharpe 1.23, max DD 18.8%). The best strategy portfolio made 9.8% (99 stocks, connors + low-vol, Sharpe 0.74) and 7.4% (S&P point-in-time, Sharpe 0.62). |
| vs random baseline | Per trade: ahead in both universes and both periods for 3 of 4 exits (t 2.5–5). As a portfolio: ahead with Connors exits, behind with target exits on the 99 stocks, mostly ahead on the S&P 500. |
| max drawdown | Lower than SPY in-sample (mostly 13–24% vs 34%). Out-of-sample about the same (15–28% vs 19%). |
| risk-adjusted | Sharpe is below SPY everywhere out-of-sample. Beta is 0.2–0.45, and alpha against SPY is +2 to +5% a year in-sample and about 0 to +2.5% out-of-sample for the better variants. That is within noise. |
| out-of-sample | The per-trade edge held (and on the S&P 500 was stronger out-of-sample for Connors exits). Portfolio rankings between methods did not hold. |
| execution | Order types, idempotency and the opg window work on the paper API. The account needs resetting to about $100k. Items 1–7 above are still open. |

## Recommendation

1. **Don't deploy this as a standalone money-maker.** It is a real but small
   edge with low market exposure. As built, it earns far less than holding
   SPY.
2. If the strategy is kept, **switch the ranking from deepest-RSI to
   `low-vol`** (not applied yet; it changes the paper trader). The case
   against deepest-dip-first is consistent; the case for low-vol over random
   is weak.
3. **Next research** (pre-register before running): use it as a *low-beta
   overlay*, holding SPY with idle cash and the swing trades on top, instead
   of competing with SPY. Separately, test the sell-off clustering hypothesis
   directly, for example by spreading entries across days.
4. **Before switching orders on:** the account owner has chosen to keep the
   paper account at $250. At that size the 20% cap allows positions of $50,
   so the trader will rarely find a stock it can buy until the sizing rules
   or the account change. Run `paper-dry-run` on a few
   weekday evenings and compare its signals with the backtest's. Then set
   `SOVEN_SWING_SEND_ORDERS=1` to verify items 2–5 with paper fills. Live
   trading is not built and should not be until paper fills match the
   backtest.

## How to run

- Research: Actions → **Trading backtest** → mode `swing-research` (about 15
  minutes). Locally:
  `python -m soven.trading.fetch --universe sp500 --timeframe 1Day --days 3700 --out data/sp500` (plus SPY), then
  `python -m soven.trading.swing_research --data data/daily --sp500-data data/sp500 --membership soven/trading/universes/sp500_membership.csv --out report.md`.
- API check: mode `paper-api-check`. Read-only by default; `probe_orders`
  adds the orders that can't fill.
- Evening dry run of the trader: mode `paper-dry-run`. It sends no orders.

Modules: `swing_research.py`, `swing_api_check.py`. Changed: `swing_engine.py`
(rankers, tradability filter), `swing_portfolio.py` (selection methods,
correlation cap, eligibility, data-end exits), `swing_paper.py` (restart
safety, dry run unless `--send-orders`), `alpaca.py` (paging, client-ID lookup,
safe retries, SIP trim). The intraday engine (`backtest.py`, `strategy.py`,
`paper_trader.py`) is unchanged.

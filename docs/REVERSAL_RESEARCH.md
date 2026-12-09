# Morning reversal research (Riley Coleman style)

Research only. No orders, the intraday engine is untouched. Code:
`soven/trading/reversal.py`; run with the `reversal` mode of the Trading
backtest workflow. Full generated tables: `reversal_research_report.md`.

## What was tested

His checklist, written as fixed rules before the first run:

- Levels: yesterday's high/low, premarket high/low, 15-minute swing points of the last 5 sessions
- A fast move into a level (fair value gap on the 5-minute chart)
- 1-minute break of structure, entry next bar, stop just past the extreme, 3R target
- 9:35-11:00 ET only, one trade a day, skip days more than 2% from yesterday's close
- Nine variations and a random-entry baseline; in-sample 2018-2022, out-of-sample 2023-2026
- QQQ (stand-in for Nasdaq futures), SPY, TQQQ; 1-minute SIP bars, $0.01 slippage each side

## Results (run 2026-12-09, 2018-01 to 2026-12)

| | trades | win % | avg R | t | out-of-sample avg R |
|---|---|---|---|---|---|
| QQQ base | 832 | 34% | +0.057 | 1.0 | -0.031 |
| QQQ random entries | 44,460 | 32% | +0.011 | 1.5 | +0.013 |
| SPY base | 818 | 29% | -0.056 | -1.0 | +0.076 |
| TQQQ base | 466 | 33% | -0.085 | -1.3 | -0.056 |

- **No edge.** The base rules are not distinguishable from random entries on any symbol, and
  in-sample and out-of-sample disagree in sign. The pre-set test (positive out-of-sample with
  t >= 2, beating random, same sign on SPY) fails.
- The parts that help a little: the break-of-structure trigger beats a simple reversal candle on
  all three symbols (by 0.1-0.15R), and the FVG filter beats no filter. Neither turns it positive.
- Win rate about 34% at 3R matches what he describes; the problem is that most winners never
  reach 3R (16% hit the target) and the rest are closed at small gains or losses.

## The $40 account

- **Shares (cash, long only):** the whole $40 buys about $40 of QQQ; a 3R win is about $0.25.
  Out of sample: $40 -> $41.79 over 193 trades. Even a real edge would make cents.
- **One MNQ contract:** zero trades fit. The median stop (0.30% of QQQ, about 60 Nasdaq points)
  risks about $120 on one micro contract, three times the account.
- **Risking 10% per trade with unlimited leverage** (his "$5 on $50"): every variant loses
  60-98% of the account. With no edge, 10% risk per trade ends in ruin.

## Caveats

This is one objective translation of a discretionary method. His judgment (A+/B grading,
trend lines, choosing which levels matter, scaling in and out) is not captured, and QQQ is a
stand-in for the futures he trades. The result says these written rules have no edge, not that
no trader can make money with the idea.

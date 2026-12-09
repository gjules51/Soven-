# Day-trading strategy lab: findings

Research only, no orders. Code: `soven/trading/daytrade.py`; full tables:
`daytrade_lab_report.md` (run 2026-12-09, 1-minute SIP bars 2018-01 to 2026-12,
$0.01/share slippage each side, in-sample before 2023, out-of-sample from 2023).

## Result

| QQQ, 1x money | Sharpe | t | max DD | in-sample Sharpe | out-of-sample Sharpe |
|---|---|---|---|---|---|
| noise-area momentum | 1.35 | 4.0 | 10.0% | 1.28 | 1.47 |
| confluence (noise + ORB + VWAP agree) | 1.34 | 4.0 | 5.5% | 1.48 | 1.15 |
| noise, long only | 1.05 | 3.1 | 4.8% | 1.01 | 1.10 |
| ORB (5-minute) | 0.45 | 1.3 | 14.0% | 0.67 | 0.09 |
| reversal (Riley style) | 0.57 | 1.7 | 11.7% | 0.92 | 0.02 |
| VWAP trend | 0.00 | 0.0 | 42.4% | 0.35 | -0.52 |
| hold 9:31 to close | 0.13 | 0.4 | 29.3% | -0.10 | 0.47 |

- **Noise-area momentum is the only rule with a robust edge**: positive every year 2018-2026 on
  QQQ, holds out of sample, also positive on SPY (Sharpe 0.98, out-of-sample 0.78).
- **Confluence** keeps about the same return with half the drawdown; out of sample it is a bit
  weaker than noise alone. Combining with ORB and VWAP is a risk filter, not an extra edge.
- ORB, VWAP trend and the reversal do not hold out of sample. VWAP trend (16 trades a day) is
  destroyed by costs, badly on TQQQ. The equal-weight blend is dragged down by VWAP.
- Long-only keeps roughly half the return. Shorts need a margin account ($2,000 minimum).

## The $40 cash account (out-of-sample, 2023-2026)

Long only, whole account, first trade of the day (settlement): noise QQQ $40 -> $42.53,
confluence $40 -> $41.47, noise TQQQ $40 -> $43.21. The edge is real-looking, but at 1x money
on $40 it is worth cents a week. The paper's returns use both sides and up to 4x leverage.

## Symbol scan (noise breakout, 13 more symbols, 2018-2026)

Full tables: [daytrade_symbol_scan.md](daytrade_symbol_scan.md). Long-only noise breakout,
Sharpe in-sample (2018-2022) / out-of-sample (2023-2026):

| symbol | IS | OOS | t (all) | verdict |
|---|---|---|---|---|
| TSLA | 1.54 | 0.91 | 3.8 | pass, strongest |
| AMD | 0.56 | 0.66 | 1.8 | pass |
| SMH | 0.37 | 0.36 | 1.1 | weak pass |
| XLK | 0.25 | 0.46 | 1.0 | weak pass |
| MSFT | 0.24 | 0.33 | 0.8 | marginal |
| AAPL | 0.21 | 0.30 | 0.7 | marginal |
| SOXL | -0.01 | 0.72 | 1.0 | fail (only recent) |
| META | 0.53 | -0.51 | 0.2 | fail (stopped working) |
| AMZN | 0.91 | -0.79 | 0.6 | fail (stopped working) |
| NVDA | -1.47 | -0.03 | -2.6 | fail |
| DIA | -0.21 | -0.10 | -0.5 | fail |
| IWM | -0.58 | -0.73 | -1.9 | fail |
| XLF | -1.03 | -2.28 | -4.2 | fail |

Thirteen symbols tested means some will look good by luck; only TSLA is clearly beyond that.
Paper-test set: QQQ, SPY, TSLA, AMD, SMH, XLK (about 3 trades a day together).

## Exit study: hard stop and take-profit (paper rules, 6 paper symbols)

Full tables: [daytrade_exit_study.md](daytrade_exit_study.md). Paper rules: long only, one entry per
symbol per day, out at 15:55. Budget split equally across QQQ SPY TSLA AMD SMH XLK:

| exit rule | Sharpe | IS | OOS | max DD % |
|---|---|---|---|---|
| as traded (trail only) | 1.03 | 1.48 | 0.35 | 8.4 |
| **hard stop 1.0%** | **1.11** | **1.42** | **0.66** | **6.3** |
| stop 1.0% + target 2.0% | 1.00 | 1.20 | 0.71 | 5.6 |
| stop 0.5% | 0.97 | 1.21 | 0.61 | 5.7 |
| target 1.0% | 0.79 | 0.96 | 0.57 | 4.3 |
| target 0.5% | 0.71 | 0.48 | 0.99 | 5.4 |

- A 1% hard stop keeps the full return, nearly doubles the out-of-sample Sharpe and cuts the
  worst single trade from about -5.6% (TSLA) to about -1.2%. It mostly hits on TSLA and AMD.
- Fixed take-profits cut the big trend days that pay for the losers: lower in-sample everywhere.
  The 0.5% target's good out-of-sample number comes with a bad in-sample one, so it is not trusted.
- Tight stops (0.3%) get hit by normal noise on the volatile names (TSLA 525 of 682 trades).

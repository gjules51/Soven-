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

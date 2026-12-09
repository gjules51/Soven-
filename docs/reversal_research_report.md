# Morning reversal research (Riley Coleman style)

Rules fixed before the first run. In-sample before 2023-01-01, out-of-sample from 2023-01-01.
R = result in multiples of the planned risk, after $0.01 slippage each side. At a 3R target the setup needs to win more than 25% of trades to make money.

## QQQ  (2223 sessions, 2018-01-24 to 2026-12-08)

| rules | trades | win % | hit target % | avg R | t | PF | IS avg R | OOS trades | OOS avg R | OOS t |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 832 | 34% | 16% | +0.057 | 1.0 | 1.09 | +0.133 | 387 | -0.031 | -0.4 |
| long only | 453 | 36% | 12% | +0.038 | 0.5 | 1.06 | +0.031 | 217 | +0.045 | 0.5 |
| no FVG | 2074 | 31% | 18% | +0.000 | 0.0 | 1.00 | +0.037 | 927 | -0.045 | -0.9 |
| no BOS (reversal candle) | 1280 | 24% | 23% | -0.093 | -2.0 | 0.88 | -0.159 | 584 | -0.015 | -0.2 |
| touch only (no FVG, no BOS) | 2134 | 26% | 22% | -0.044 | -1.2 | 0.94 | -0.084 | 949 | +0.005 | 0.1 |
| + volume climax | 318 | 36% | 14% | +0.043 | 0.5 | 1.07 | +0.159 | 132 | -0.121 | -1.0 |
| pullback entry | 502 | 25% | 23% | -0.075 | -1.0 | 0.90 | -0.044 | 219 | -0.114 | -1.0 |
| 2R target | 832 | 37% | 28% | +0.005 | 0.1 | 1.01 | +0.052 | 387 | -0.048 | -0.7 |
| 50% retrace target | 57 | 26% | 23% | -0.341 | -2.2 | 0.55 | -0.445 | 26 | -0.217 | -0.9 |
| no big-day filter | 867 | 33% | 16% | +0.038 | 0.7 | 1.06 | +0.104 | 395 | -0.041 | -0.5 |
| random entries (baseline) | 44460 | 32% | 16% | +0.011 | 1.5 | 1.02 | +0.009 | 19720 | +0.013 | 1.2 |

Base rules by year (avg R / trades): 2018 +0.23/88, 2019 -0.10/78, 2020 +0.64/77, 2021 -0.09/100, 2022 +0.07/102, 2023 -0.18/108, 2024 +0.07/82, 2025 -0.06/103, 2026 +0.09/94
Base rules by side: long +0.076R over 400, short +0.038R over 432
Median stop distance: 0.30% of price.

### $40 account, out-of-sample only

| rules | account | trades | skipped (3 per 5 days) | end | return | worst drawdown |
|---|---|---|---|---|---|---|
| base | cash, long only | 193 | 2 | $41.79 | +4.5% | 6.0% |
| base | ideal 10% risk (unlimited leverage) | 170 | 20 | $0.94 | -97.7% | 98.7% |
| base | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| long only | cash, long only | 210 | 7 | $42.67 | +6.7% | 5.8% |
| long only | ideal 10% risk (unlimited leverage) | 210 | 7 | $14.11 | -64.7% | 94.5% |
| long only | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| no FVG | cash, long only | 400 | 64 | $37.20 | -7.0% | 13.1% |
| no FVG | ideal 10% risk (unlimited leverage) | 220 | 138 | $0.91 | -97.7% | 97.7% |
| no FVG | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| no BOS (reversal candle) | cash, long only | 300 | 20 | $40.98 | +2.4% | 6.7% |
| no BOS (reversal candle) | ideal 10% risk (unlimited leverage) | 191 | 57 | $0.90 | -97.8% | 98.3% |
| no BOS (reversal candle) | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| touch only (no FVG, no BOS) | cash, long only | 422 | 86 | $40.93 | +2.3% | 9.8% |
| touch only (no FVG, no BOS) | ideal 10% risk (unlimited leverage) | 397 | 249 | $0.98 | -97.5% | 99.3% |
| touch only (no FVG, no BOS) | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| + volume climax | cash, long only | 60 | 0 | $39.66 | -0.8% | 3.2% |
| + volume climax | ideal 10% risk (unlimited leverage) | 132 | 0 | $2.57 | -93.6% | 94.6% |
| + volume climax | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| pullback entry | cash, long only | 93 | 0 | $38.22 | -4.4% | 5.0% |
| pullback entry | ideal 10% risk (unlimited leverage) | 111 | 3 | $0.96 | -97.6% | 97.6% |
| pullback entry | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| 2R target | cash, long only | 193 | 2 | $40.45 | +1.1% | 6.8% |
| 2R target | ideal 10% risk (unlimited leverage) | 153 | 20 | $0.97 | -97.6% | 98.4% |
| 2R target | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| 50% retrace target | cash, long only | 11 | 0 | $39.26 | -1.9% | 2.2% |
| 50% retrace target | ideal 10% risk (unlimited leverage) | 26 | 0 | $18.76 | -53.1% | 62.6% |
| 50% retrace target | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |
| no big-day filter | cash, long only | 195 | 2 | $41.57 | +3.9% | 6.3% |
| no big-day filter | ideal 10% risk (unlimited leverage) | 157 | 20 | $0.93 | -97.7% | 98.7% |
| no big-day filter | 1 MNQ contract | 0 | 0 | $40.00 | +0.0% | 0.0% |

## SPY  (2230 sessions, 2018-01-24 to 2026-12-08)

| rules | trades | win % | hit target % | avg R | t | PF | IS avg R | OOS trades | OOS avg R | OOS t |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 818 | 29% | 17% | -0.056 | -1.0 | 0.92 | -0.161 | 363 | +0.076 | 0.9 |
| long only | 439 | 31% | 13% | -0.092 | -1.3 | 0.86 | -0.174 | 197 | +0.008 | 0.1 |
| no FVG | 2090 | 30% | 20% | +0.004 | 0.1 | 1.01 | +0.001 | 939 | +0.009 | 0.2 |
| no BOS (reversal candle) | 1315 | 22% | 21% | -0.180 | -4.0 | 0.78 | -0.226 | 611 | -0.127 | -1.9 |
| touch only (no FVG, no BOS) | 2163 | 24% | 22% | -0.101 | -2.8 | 0.87 | -0.117 | 965 | -0.082 | -1.5 |
| + volume climax | 353 | 27% | 15% | -0.120 | -1.5 | 0.83 | -0.175 | 137 | -0.033 | -0.2 |
| pullback entry | 467 | 23% | 22% | -0.134 | -1.8 | 0.83 | -0.176 | 210 | -0.082 | -0.7 |
| 2R target | 818 | 33% | 27% | -0.077 | -1.6 | 0.88 | -0.147 | 363 | +0.011 | 0.1 |
| 50% retrace target | 62 | 35% | 35% | -0.013 | -0.1 | 0.98 | -0.010 | 31 | -0.016 | -0.1 |
| no big-day filter | 831 | 29% | 17% | -0.062 | -1.1 | 0.91 | -0.168 | 364 | +0.073 | 0.9 |
| random entries (baseline) | 44600 | 32% | 17% | +0.008 | 1.1 | 1.01 | +0.009 | 19740 | +0.007 | 0.6 |

Base rules by year (avg R / trades): 2018 -0.22/94, 2019 -0.32/83, 2020 +0.02/93, 2021 -0.17/90, 2022 -0.14/95, 2023 -0.16/98, 2024 +0.04/89, 2025 +0.27/94, 2026 +0.17/82
Base rules by side: long -0.112R over 392, short -0.004R over 426
Median stop distance: 0.21% of price.

### $40 account, out-of-sample only

| rules | account | trades | skipped (3 per 5 days) | end | return | worst drawdown |
|---|---|---|---|---|---|---|
| base | cash, long only | 173 | 2 | $41.52 | +3.8% | 3.7% |
| base | ideal 10% risk (unlimited leverage) | 102 | 13 | $0.94 | -97.6% | 99.0% |
| long only | cash, long only | 194 | 3 | $41.26 | +3.1% | 4.5% |
| long only | ideal 10% risk (unlimited leverage) | 194 | 3 | $5.57 | -86.1% | 95.7% |
| no FVG | cash, long only | 427 | 85 | $39.47 | -1.3% | 9.7% |
| no FVG | ideal 10% risk (unlimited leverage) | 210 | 134 | $0.97 | -97.6% | 98.2% |
| no BOS (reversal candle) | cash, long only | 297 | 13 | $41.67 | +4.2% | 1.9% |
| no BOS (reversal candle) | ideal 10% risk (unlimited leverage) | 80 | 24 | $0.95 | -97.6% | 98.6% |
| touch only (no FVG, no BOS) | cash, long only | 431 | 88 | $36.48 | -8.8% | 11.4% |
| touch only (no FVG, no BOS) | ideal 10% risk (unlimited leverage) | 113 | 74 | $0.95 | -97.6% | 97.8% |
| + volume climax | cash, long only | 70 | 0 | $40.53 | +1.3% | 2.4% |
| + volume climax | ideal 10% risk (unlimited leverage) | 137 | 0 | $5.72 | -85.7% | 97.2% |
| pullback entry | cash, long only | 94 | 0 | $38.99 | -2.5% | 3.4% |
| pullback entry | ideal 10% risk (unlimited leverage) | 49 | 1 | $0.97 | -97.6% | 97.6% |
| 2R target | cash, long only | 173 | 2 | $40.92 | +2.3% | 4.0% |
| 2R target | ideal 10% risk (unlimited leverage) | 123 | 15 | $0.96 | -97.6% | 98.4% |
| 50% retrace target | cash, long only | 9 | 0 | $39.73 | -0.7% | 0.7% |
| 50% retrace target | ideal 10% risk (unlimited leverage) | 31 | 0 | $28.97 | -27.6% | 55.1% |
| no big-day filter | cash, long only | 173 | 2 | $41.52 | +3.8% | 3.7% |
| no big-day filter | ideal 10% risk (unlimited leverage) | 102 | 13 | $0.94 | -97.6% | 99.0% |

## TQQQ  (2225 sessions, 2018-01-24 to 2026-12-08)

| rules | trades | win % | hit target % | avg R | t | PF | IS avg R | OOS trades | OOS avg R | OOS t |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 466 | 33% | 12% | -0.085 | -1.3 | 0.87 | -0.110 | 214 | -0.056 | -0.6 |
| long only | 254 | 36% | 9% | -0.061 | -0.7 | 0.90 | -0.210 | 119 | +0.109 | 0.8 |
| no FVG | 1546 | 31% | 15% | -0.102 | -2.6 | 0.86 | -0.162 | 708 | -0.030 | -0.5 |
| no BOS (reversal candle) | 857 | 24% | 21% | -0.208 | -3.7 | 0.75 | -0.352 | 386 | -0.032 | -0.4 |
| touch only (no FVG, no BOS) | 1688 | 24% | 19% | -0.217 | -5.5 | 0.74 | -0.261 | 772 | -0.166 | -2.8 |
| + volume climax | 147 | 35% | 12% | -0.001 | -0.0 | 1.00 | -0.007 | 58 | +0.008 | 0.0 |
| pullback entry | 266 | 27% | 24% | -0.068 | -0.6 | 0.92 | -0.085 | 117 | -0.046 | -0.3 |
| 2R target | 466 | 35% | 23% | -0.102 | -1.7 | 0.84 | -0.090 | 214 | -0.116 | -1.3 |
| 50% retrace target | 13 | 15% | 15% | -0.666 | -2.4 | 0.27 | -1.106 | 8 | -0.391 | -0.9 |
| no big-day filter | 741 | 32% | 12% | -0.092 | -1.7 | 0.86 | -0.118 | 328 | -0.060 | -0.7 |
| random entries (baseline) | 44500 | 33% | 12% | -0.099 | -14.6 | 0.85 | -0.137 | 19740 | -0.052 | -5.1 |

Base rules by year (avg R / trades): 2018 -0.32/61, 2019 -0.25/47, 2020 +0.13/41, 2021 +0.11/57, 2022 -0.18/46, 2023 -0.06/50, 2024 -0.07/48, 2025 +0.00/67, 2026 -0.12/49
Base rules by side: long -0.018R over 233, short -0.152R over 233
Median stop distance: 1.01% of price.

### $40 account, out-of-sample only

| rules | account | trades | skipped (3 per 5 days) | end | return | worst drawdown |
|---|---|---|---|---|---|---|
| base | cash, long only | 110 | 0 | $46.57 | +16.4% | 12.8% |
| base | ideal 10% risk (unlimited leverage) | 173 | 7 | $0.96 | -97.6% | 98.6% |
| long only | cash, long only | 118 | 1 | $44.14 | +10.3% | 13.7% |
| long only | ideal 10% risk (unlimited leverage) | 118 | 1 | $39.09 | -2.3% | 84.6% |
| no FVG | cash, long only | 317 | 28 | $33.71 | -15.7% | 33.4% |
| no FVG | ideal 10% risk (unlimited leverage) | 306 | 127 | $0.92 | -97.7% | 98.7% |
| no BOS (reversal candle) | cash, long only | 208 | 7 | $43.69 | +9.2% | 9.3% |
| no BOS (reversal candle) | ideal 10% risk (unlimited leverage) | 117 | 16 | $0.95 | -97.6% | 99.1% |
| touch only (no FVG, no BOS) | cash, long only | 363 | 52 | $31.06 | -22.3% | 39.1% |
| touch only (no FVG, no BOS) | ideal 10% risk (unlimited leverage) | 119 | 56 | $0.96 | -97.6% | 99.2% |
| + volume climax | cash, long only | 29 | 0 | $39.23 | -1.9% | 8.7% |
| + volume climax | ideal 10% risk (unlimited leverage) | 58 | 0 | $23.06 | -42.3% | 59.0% |
| pullback entry | cash, long only | 53 | 0 | $39.97 | -0.1% | 5.1% |
| pullback entry | ideal 10% risk (unlimited leverage) | 117 | 0 | $4.88 | -87.8% | 93.9% |
| 2R target | cash, long only | 110 | 0 | $43.19 | +8.0% | 12.6% |
| 2R target | ideal 10% risk (unlimited leverage) | 166 | 7 | $0.90 | -97.7% | 98.8% |
| 50% retrace target | cash, long only | 3 | 0 | $40.25 | +0.6% | 1.6% |
| 50% retrace target | ideal 10% risk (unlimited leverage) | 8 | 0 | $27.60 | -31.0% | 40.6% |
| no big-day filter | cash, long only | 162 | 0 | $49.08 | +22.7% | 14.8% |
| no big-day filter | ideal 10% risk (unlimited leverage) | 163 | 9 | $0.93 | -97.7% | 99.0% |

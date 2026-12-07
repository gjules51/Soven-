# Swing validation: RSI(2) pullback + SPY filter

99 stocks, daily bars 2016-10-20 to 2026-12-04 (first ~200 days are warm-up for the 200-day average). Entry: close above the 50- and 200-day averages, RSI(2) under 10, SPY above its 200-day average. Fills at the next open; slippage 0.05% per side plus SEC fee.

Exit rules:
- `target-2r`: take profit at 2R, stop at -1R (2 ATR), time exit after 15 days
- `target-3r`: take profit at 3R, stop at -1R (2 ATR), time exit after 15 days
- `connors`: sell after a close above the 5-day average, no stop
- `connors-stop`: sell after a close above the 5-day average, stop at -1R (2 ATR)

## 1. Strategy vs buy-any-day baseline (trade level)

Edge = strategy's average R minus the baseline's under the same exit. t ≥ 2 for the edge means it is unlikely to be luck.

| exit | strategy | trades | win% | avg R | t | PF | avg days | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|---|---|---|---|
| target-2r | pullback+spy | 2435 | 49% | +0.165 | 6.5 | 1.35 | 9.8 | +0.106 | **+0.059** | 2.1 |
| target-2r | pullback | 2586 | 48% | +0.153 | 6.2 | 1.32 | 9.8 | +0.125 | **+0.028** | 1.1 |
| target-3r | pullback+spy | 2393 | 48% | +0.205 | 7.2 | 1.43 | 10.6 | +0.112 | **+0.093** | 3.0 |
| target-3r | pullback | 2539 | 47% | +0.191 | 7.0 | 1.40 | 10.6 | +0.133 | **+0.058** | 2.0 |
| connors | pullback+spy | 2826 | 64% | +0.063 | 4.5 | 1.27 | 4.1 | +0.016 | **+0.046** | 3.2 |
| connors | pullback | 3006 | 64% | +0.061 | 4.5 | 1.26 | 4.0 | +0.019 | **+0.041** | 3.0 |
| connors-stop | pullback+spy | 2856 | 62% | +0.034 | 2.6 | 1.13 | 3.0 | +0.006 | **+0.027** | 2.1 |
| connors-stop | pullback | 3038 | 61% | +0.030 | 2.4 | 1.12 | 3.0 | +0.008 | **+0.022** | 1.8 |

How strategy trades ended:

| exit | target | stop | sma | time | end of data |
|---|---|---|---|---|---|
| target-2r | 19% | 41% | 0% | 40% | 0% |
| target-3r | 8% | 41% | 0% | 51% | 0% |
| connors | 0% | 0% | 100% | 0% | 0% |
| connors-stop | 0% | 21% | 79% | 0% | 0% |

## 2. Consistency across market conditions

**target-2r** — strategy beat the baseline in 6 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 118 | +0.426 | 583 | +0.438 | -0.012 | -0.1 |
| 2018 | 207 | -0.058 | 1345 | -0.116 | +0.058 | 0.6 |
| 2019 | 230 | -0.043 | 1326 | +0.233 | -0.276 | -3.0 |
| 2020 | 278 | +0.450 | 1373 | +0.197 | +0.253 | 3.0 |
| 2021 | 383 | +0.107 | 1837 | +0.144 | -0.036 | -0.5 |
| 2022 | 29 | -0.389 | 641 | -0.556 | +0.167 | 0.8 |
| 2023 | 268 | +0.071 | 1944 | +0.223 | -0.152 | -1.9 |
| 2024 | 376 | +0.304 | 2099 | +0.174 | +0.130 | 1.8 |
| 2025 | 300 | +0.218 | 1809 | +0.106 | +0.112 | 1.4 |
| 2026 | 246 | +0.081 | 1871 | -0.003 | +0.084 | 1.1 |

**target-3r** — strategy beat the baseline in 7 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 115 | +0.575 | 533 | +0.515 | +0.060 | 0.4 |
| 2018 | 205 | -0.038 | 1288 | -0.143 | +0.105 | 1.1 |
| 2019 | 230 | +0.010 | 1264 | +0.239 | -0.229 | -2.3 |
| 2020 | 274 | +0.571 | 1271 | +0.234 | +0.336 | 3.4 |
| 2021 | 370 | +0.112 | 1718 | +0.154 | -0.043 | -0.6 |
| 2022 | 29 | -0.421 | 637 | -0.589 | +0.168 | 0.9 |
| 2023 | 263 | +0.108 | 1817 | +0.235 | -0.127 | -1.4 |
| 2024 | 365 | +0.371 | 1953 | +0.208 | +0.163 | 1.9 |
| 2025 | 298 | +0.202 | 1697 | +0.120 | +0.082 | 1.0 |
| 2026 | 244 | +0.078 | 1751 | -0.036 | +0.114 | 1.4 |

**connors** — strategy beat the baseline in 7 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 130 | +0.249 | 1610 | +0.078 | +0.170 | 3.3 |
| 2018 | 230 | -0.186 | 3302 | -0.039 | -0.147 | -2.3 |
| 2019 | 263 | -0.006 | 3781 | +0.029 | -0.035 | -0.7 |
| 2020 | 306 | +0.099 | 3633 | +0.027 | +0.073 | 1.7 |
| 2021 | 440 | +0.121 | 4982 | +0.056 | +0.065 | 2.1 |
| 2022 | 34 | -0.308 | 1235 | -0.204 | -0.104 | -0.7 |
| 2023 | 318 | +0.041 | 5252 | +0.029 | +0.012 | 0.3 |
| 2024 | 455 | +0.144 | 5457 | +0.045 | +0.100 | 2.8 |
| 2025 | 349 | +0.075 | 4723 | +0.020 | +0.055 | 1.5 |
| 2026 | 301 | +0.038 | 4673 | -0.019 | +0.057 | 1.3 |

**connors-stop** — strategy beat the baseline in 6 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 133 | +0.121 | 1760 | +0.051 | +0.070 | 1.1 |
| 2018 | 233 | -0.133 | 3791 | -0.045 | -0.088 | -1.7 |
| 2019 | 266 | -0.042 | 4230 | +0.012 | -0.055 | -1.2 |
| 2020 | 310 | +0.036 | 4043 | +0.036 | -0.000 | -0.0 |
| 2021 | 443 | +0.057 | 5614 | +0.029 | +0.027 | 0.9 |
| 2022 | 34 | -0.359 | 1411 | -0.166 | -0.193 | -1.7 |
| 2023 | 324 | +0.030 | 5826 | +0.023 | +0.006 | 0.2 |
| 2024 | 459 | +0.137 | 6121 | +0.032 | +0.105 | 3.1 |
| 2025 | 351 | +0.054 | 5291 | +0.007 | +0.047 | 1.4 |
| 2026 | 303 | +0.024 | 5354 | -0.025 | +0.048 | 1.3 |

By market regime (no SPY filter, so both regimes are traded):

| exit | regime | trades | pullback avg R | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | SPY above 200-day | 2419 | +0.167 | +0.123 | +0.043 | 1.6 |
| target-2r | SPY below 200-day | 167 | -0.045 | +0.132 | -0.177 | -1.8 |
| target-3r | SPY above 200-day | 2374 | +0.207 | +0.126 | +0.080 | 2.6 |
| target-3r | SPY below 200-day | 165 | -0.035 | +0.161 | -0.196 | -1.9 |
| connors | SPY above 200-day | 2820 | +0.063 | +0.019 | +0.044 | 3.0 |
| connors | SPY below 200-day | 186 | +0.034 | +0.021 | +0.013 | 0.3 |
| connors-stop | SPY above 200-day | 2850 | +0.034 | +0.007 | +0.027 | 2.1 |
| connors-stop | SPY below 200-day | 188 | -0.021 | +0.014 | -0.034 | -0.7 |

## 3. Transaction-cost stress test

| exit | slippage / side | avg R | PF | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | 0.05% | +0.165 | 1.35 | +0.106 | +0.059 | 2.1 |
| target-2r | 0.10% | +0.146 | 1.31 | +0.087 | +0.059 | 2.1 |
| target-2r | 0.20% | +0.107 | 1.21 | +0.049 | +0.058 | 2.1 |
| target-3r | 0.05% | +0.205 | 1.43 | +0.112 | +0.093 | 3.0 |
| target-3r | 0.10% | +0.185 | 1.38 | +0.093 | +0.092 | 3.0 |
| target-3r | 0.20% | +0.146 | 1.29 | +0.057 | +0.089 | 2.9 |
| connors | 0.05% | +0.063 | 1.27 | +0.016 | +0.046 | 3.2 |
| connors | 0.10% | +0.043 | 1.18 | -0.003 | +0.046 | 3.2 |
| connors | 0.20% | +0.003 | 1.01 | -0.041 | +0.044 | 3.0 |
| connors-stop | 0.05% | +0.034 | 1.13 | +0.006 | +0.027 | 2.1 |
| connors-stop | 0.10% | +0.014 | 1.05 | -0.013 | +0.026 | 2.0 |
| connors-stop | 0.20% | -0.026 | 0.90 | -0.051 | +0.024 | 1.8 |

## 4. Overnight gaps

Stops that gapped fill at the open, below the stop. With no stop (`connors`), losses are limited only by the exit rule.

| exit | stop exits | gapped through stop | avg R of gapped stops | worst trade (R) | trades worse than -1.5R |
|---|---|---|---|---|---|
| target-2r | 990 | 187 | -1.310 | -3.64 | 45 |
| target-3r | 980 | 185 | -1.309 | -3.64 | 44 |
| connors | 0 | 0 | - | -5.98 | 115 |
| connors-stop | 588 | 102 | -1.264 | -3.64 | 22 |

Worst strategy trades across all exits (check these for data errors such as unadjusted splits):

| exit day | stock | entry | exit | R | how it ended |
|---|---|---|---|---|---|
| 2020-03-05 | PANW | 39.49 | 30.31 | -5.98 | sma |
| 2019-05-17 | ANET | 19.34 | 15.60 | -4.33 | sma |
| 2025-08-14 | LI | 30.99 | 24.24 | -3.80 | sma |
| 2019-03-11 | BA | 413.61 | 362.52 | -3.64 | gap through stop |
| 2020-03-05 | CMG | 17.81 | 14.99 | -3.51 | sma |
| 2021-06-24 | C | 65.81 | 58.50 | -3.50 | sma |
| 2024-01-19 | BA | 248.44 | 210.78 | -3.47 | sma |
| 2019-03-21 | BA | 413.61 | 365.10 | -3.46 | sma |
| 2019-05-03 | ANET | 19.34 | 16.36 | -3.45 | gap through stop |
| 2018-02-15 | DVN | 30.14 | 24.98 | -3.43 | sma |

## 5. Portfolio simulation

$100,000 start, 2017-08-07 to 2026-12-04. Risk 1% of equity per trade, max 8 positions, max 20% per position, no margin, no new entries after a 3% down day. Deepest RSI(2) first. The live trader stops opening trades at a 20% drawdown until a human resets it; here trading continues so the whole period is measured, and the column shows when that halt would first have fired.

| exit | strategy | CAGR | total | max DD | Sharpe | trades | win% | avg R | PF | avg exposure | 20% halt would fire |
|---|---|---|---|---|---|---|---|---|---|---|---|
| target-2r | pullback+spy | 2.9% | 31% | 32.6% | 0.27 | 1145 | 44% | +0.062 | 1.05 | 61% | 2020-03-09 |
| target-2r | baseline+spy | 12.1% | 189% | 24.7% | 0.71 | 1474 | 48% | +0.133 | 1.18 | 75% | 2018-12-04 |
| target-3r | pullback+spy | 5.1% | 60% | 32.6% | 0.40 | 1083 | 44% | +0.076 | 1.11 | 63% | 2022-01-20 |
| target-3r | baseline+spy | 12.2% | 192% | 23.0% | 0.71 | 1378 | 47% | +0.132 | 1.19 | 76% | 2018-12-06 |
| connors | pullback+spy | 5.7% | 68% | 20.8% | 0.48 | 1618 | 62% | +0.043 | 1.17 | 38% | 2024-01-18 |
| connors | baseline+spy | 4.9% | 56% | 29.8% | 0.36 | 4555 | 58% | +0.014 | 1.07 | 58% | 2020-03-09 |
| connors-stop | pullback+spy | 2.0% | 20% | 19.1% | 0.22 | 1886 | 60% | +0.010 | 1.05 | 33% | - |
| connors-stop | baseline+spy | 2.6% | 27% | 29.8% | 0.24 | 5281 | 57% | +0.009 | 1.03 | 53% | 2018-09-17 |
| - | SPY buy & hold | 14.0% | 237% | 33.8% | - | - | - | - | - | 100% | - |

Yearly returns:

| portfolio | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| target-2r / pullback+spy | 3.0% | 5.4% | -0.6% | 29.9% | -6.6% | -7.5% | -11.6% | 19.4% | 0.9% | 1.5% |
| target-2r / baseline+spy | 15.0% | -6.1% | 14.5% | 8.9% | 44.7% | -15.9% | 43.3% | 18.3% | 24.2% | -16.3% |
| target-3r / pullback+spy | 7.3% | 1.9% | 2.9% | 33.1% | -5.6% | -9.0% | -7.8% | 21.6% | 5.3% | 5.3% |
| target-3r / baseline+spy | 16.0% | -14.2% | 24.5% | 16.0% | 55.8% | -18.8% | 25.8% | 25.0% | 12.4% | -9.0% |
| connors / pullback+spy | 11.2% | -13.9% | 10.1% | 25.3% | 8.0% | -6.6% | 6.7% | 15.7% | 3.7% | -1.6% |
| connors / baseline+spy | 3.9% | -7.7% | 7.2% | 5.4% | 25.9% | -14.0% | 18.7% | 2.1% | 11.0% | -1.2% |
| connors-stop / pullback+spy | 1.4% | -5.9% | 3.0% | 18.8% | -1.3% | -7.2% | 4.6% | 14.9% | 2.4% | -8.6% |
| connors-stop / baseline+spy | 5.9% | -19.1% | 2.2% | 18.5% | 14.1% | -12.5% | 7.8% | 2.5% | 15.4% | -4.1% |
| SPY buy & hold | 8.8% | -5.0% | 31.1% | 18.4% | 28.6% | -18.2% | 26.2% | 24.9% | 17.7% | 7.6% |

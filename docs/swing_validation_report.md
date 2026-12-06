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
| target-2r | pullback+spy | 2472 | 49% | +0.167 | 6.6 | 1.36 | 9.8 | +0.108 | **+0.059** | 2.2 |
| target-2r | pullback | 2625 | 48% | +0.156 | 6.3 | 1.33 | 9.8 | +0.127 | **+0.028** | 1.1 |
| target-3r | pullback+spy | 2429 | 48% | +0.208 | 7.4 | 1.44 | 10.6 | +0.115 | **+0.093** | 3.1 |
| target-3r | pullback | 2577 | 47% | +0.195 | 7.2 | 1.41 | 10.6 | +0.137 | **+0.058** | 2.0 |
| connors | pullback+spy | 2868 | 64% | +0.064 | 4.6 | 1.27 | 4.0 | +0.017 | **+0.047** | 3.3 |
| connors | pullback | 3051 | 64% | +0.061 | 4.6 | 1.26 | 4.0 | +0.020 | **+0.041** | 3.0 |
| connors-stop | pullback+spy | 2899 | 62% | +0.034 | 2.7 | 1.14 | 3.0 | +0.007 | **+0.028** | 2.1 |
| connors-stop | pullback | 3084 | 62% | +0.031 | 2.5 | 1.12 | 3.0 | +0.009 | **+0.022** | 1.7 |

How strategy trades ended:

| exit | target | stop | sma | time | end of data |
|---|---|---|---|---|---|
| target-2r | 19% | 40% | 0% | 40% | 0% |
| target-3r | 8% | 41% | 0% | 51% | 0% |
| connors | 0% | 0% | 100% | 0% | 0% |
| connors-stop | 0% | 20% | 79% | 0% | 0% |

## 2. Consistency across market conditions

**target-2r** — strategy beat the baseline in 7 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 129 | +0.466 | 627 | +0.434 | +0.032 | 0.3 |
| 2018 | 211 | -0.049 | 1394 | -0.110 | +0.061 | 0.7 |
| 2019 | 235 | -0.042 | 1400 | +0.229 | -0.272 | -3.0 |
| 2020 | 288 | +0.427 | 1421 | +0.211 | +0.215 | 2.6 |
| 2021 | 387 | +0.105 | 1857 | +0.143 | -0.038 | -0.6 |
| 2022 | 29 | -0.389 | 651 | -0.556 | +0.167 | 0.8 |
| 2023 | 270 | +0.077 | 1957 | +0.226 | -0.149 | -1.8 |
| 2024 | 376 | +0.304 | 2107 | +0.174 | +0.130 | 1.8 |
| 2025 | 301 | +0.221 | 1819 | +0.108 | +0.113 | 1.4 |
| 2026 | 246 | +0.081 | 1886 | -0.005 | +0.086 | 1.1 |

**target-3r** — strategy beat the baseline in 7 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 125 | +0.621 | 573 | +0.518 | +0.104 | 0.7 |
| 2018 | 209 | -0.031 | 1337 | -0.140 | +0.109 | 1.1 |
| 2019 | 235 | +0.014 | 1331 | +0.238 | -0.224 | -2.2 |
| 2020 | 284 | +0.547 | 1310 | +0.253 | +0.293 | 3.0 |
| 2021 | 374 | +0.109 | 1740 | +0.150 | -0.041 | -0.6 |
| 2022 | 29 | -0.421 | 647 | -0.587 | +0.167 | 0.9 |
| 2023 | 265 | +0.114 | 1830 | +0.238 | -0.124 | -1.4 |
| 2024 | 365 | +0.371 | 1961 | +0.210 | +0.161 | 1.9 |
| 2025 | 299 | +0.205 | 1704 | +0.122 | +0.082 | 1.0 |
| 2026 | 244 | +0.078 | 1765 | -0.038 | +0.116 | 1.4 |

**connors** — strategy beat the baseline in 7 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 144 | +0.256 | 1730 | +0.076 | +0.180 | 3.8 |
| 2018 | 233 | -0.184 | 3412 | -0.037 | -0.147 | -2.3 |
| 2019 | 269 | -0.007 | 3952 | +0.026 | -0.033 | -0.6 |
| 2020 | 317 | +0.098 | 3780 | +0.030 | +0.069 | 1.6 |
| 2021 | 445 | +0.119 | 5042 | +0.056 | +0.063 | 2.1 |
| 2022 | 34 | -0.308 | 1252 | -0.204 | -0.104 | -0.7 |
| 2023 | 320 | +0.042 | 5285 | +0.030 | +0.012 | 0.3 |
| 2024 | 455 | +0.144 | 5479 | +0.045 | +0.099 | 2.7 |
| 2025 | 350 | +0.075 | 4747 | +0.020 | +0.055 | 1.5 |
| 2026 | 301 | +0.038 | 4704 | -0.019 | +0.058 | 1.3 |

**connors-stop** — strategy beat the baseline in 6 of 10 years

| year | trades | avg R | baseline trades | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| 2017 | 147 | +0.140 | 1891 | +0.048 | +0.092 | 1.5 |
| 2018 | 237 | -0.131 | 3922 | -0.044 | -0.087 | -1.7 |
| 2019 | 272 | -0.047 | 4434 | +0.011 | -0.058 | -1.2 |
| 2020 | 321 | +0.036 | 4202 | +0.039 | -0.003 | -0.1 |
| 2021 | 448 | +0.054 | 5679 | +0.029 | +0.025 | 0.8 |
| 2022 | 34 | -0.359 | 1430 | -0.167 | -0.191 | -1.6 |
| 2023 | 326 | +0.030 | 5864 | +0.024 | +0.006 | 0.2 |
| 2024 | 459 | +0.137 | 6147 | +0.032 | +0.105 | 3.1 |
| 2025 | 352 | +0.054 | 5319 | +0.007 | +0.047 | 1.4 |
| 2026 | 303 | +0.024 | 5395 | -0.025 | +0.049 | 1.3 |

By market regime (no SPY filter, so both regimes are traded):

| exit | regime | trades | pullback avg R | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | SPY above 200-day | 2456 | +0.169 | +0.126 | +0.043 | 1.6 |
| target-2r | SPY below 200-day | 169 | -0.036 | +0.134 | -0.170 | -1.7 |
| target-3r | SPY above 200-day | 2410 | +0.210 | +0.131 | +0.079 | 2.6 |
| target-3r | SPY below 200-day | 167 | -0.020 | +0.162 | -0.182 | -1.7 |
| connors | SPY above 200-day | 2862 | +0.064 | +0.019 | +0.044 | 3.1 |
| connors | SPY below 200-day | 189 | +0.029 | +0.024 | +0.005 | 0.1 |
| connors-stop | SPY above 200-day | 2893 | +0.034 | +0.007 | +0.027 | 2.1 |
| connors-stop | SPY below 200-day | 191 | -0.025 | +0.017 | -0.041 | -0.9 |

## 3. Transaction-cost stress test

| exit | slippage / side | avg R | PF | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | 0.05% | +0.167 | 1.36 | +0.108 | +0.059 | 2.2 |
| target-2r | 0.10% | +0.148 | 1.31 | +0.090 | +0.058 | 2.1 |
| target-2r | 0.20% | +0.110 | 1.22 | +0.052 | +0.058 | 2.1 |
| target-3r | 0.05% | +0.208 | 1.44 | +0.115 | +0.093 | 3.1 |
| target-3r | 0.10% | +0.188 | 1.39 | +0.097 | +0.092 | 3.0 |
| target-3r | 0.20% | +0.149 | 1.30 | +0.061 | +0.088 | 2.9 |
| connors | 0.05% | +0.064 | 1.27 | +0.017 | +0.047 | 3.3 |
| connors | 0.10% | +0.044 | 1.18 | -0.002 | +0.046 | 3.3 |
| connors | 0.20% | +0.004 | 1.01 | -0.040 | +0.044 | 3.1 |
| connors-stop | 0.05% | +0.034 | 1.14 | +0.007 | +0.028 | 2.1 |
| connors-stop | 0.10% | +0.014 | 1.06 | -0.012 | +0.026 | 2.0 |
| connors-stop | 0.20% | -0.026 | 0.91 | -0.050 | +0.024 | 1.9 |

## 4. Overnight gaps

Stops that gapped fill at the open, below the stop. With no stop (`connors`), losses are limited only by the exit rule.

| exit | stop exits | gapped through stop | avg R of gapped stops | worst trade (R) | trades worse than -1.5R |
|---|---|---|---|---|---|
| target-2r | 1001 | 188 | -1.309 | -3.64 | 45 |
| target-3r | 991 | 186 | -1.308 | -3.64 | 44 |
| connors | 0 | 0 | - | -5.98 | 115 |
| connors-stop | 594 | 103 | -1.262 | -3.64 | 22 |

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
| target-2r | pullback+spy | 3.0% | 31% | 32.1% | 0.27 | 1154 | 44% | +0.064 | 1.05 | 61% | 2020-03-09 |
| target-2r | baseline+spy | 12.7% | 204% | 21.3% | 0.74 | 1489 | 47% | +0.120 | 1.17 | 75% | 2019-02-07 |
| target-3r | pullback+spy | 5.2% | 61% | 26.6% | 0.41 | 1085 | 44% | +0.078 | 1.11 | 63% | 2023-03-09 |
| target-3r | baseline+spy | 10.6% | 156% | 23.3% | 0.63 | 1376 | 46% | +0.114 | 1.17 | 76% | 2018-12-10 |
| connors | pullback+spy | 6.1% | 74% | 20.0% | 0.51 | 1636 | 63% | +0.049 | 1.18 | 38% | 2024-01-18 |
| connors | baseline+spy | 5.3% | 62% | 27.4% | 0.39 | 4460 | 58% | +0.016 | 1.08 | 59% | 2018-12-07 |
| connors-stop | pullback+spy | 2.7% | 29% | 19.0% | 0.28 | 1904 | 60% | +0.015 | 1.06 | 34% | - |
| connors-stop | baseline+spy | 1.9% | 19% | 30.6% | 0.20 | 5210 | 57% | +0.008 | 1.02 | 54% | 2018-10-08 |
| - | SPY buy & hold | 14.0% | 237% | 33.8% | - | - | - | - | - | 100% | - |

Yearly returns:

| portfolio | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| target-2r / pullback+spy | 4.4% | 4.8% | 2.0% | 27.3% | -6.3% | -7.5% | -11.2% | 15.1% | 2.5% | 1.7% |
| target-2r / baseline+spy | 13.1% | 0.4% | 24.5% | 10.0% | 38.2% | -13.3% | 46.2% | 9.7% | 15.0% | -11.5% |
| target-3r / pullback+spy | 6.0% | 3.2% | 2.8% | 27.3% | 2.2% | -8.0% | -7.3% | 21.1% | 4.6% | 1.7% |
| target-3r / baseline+spy | 11.0% | -12.1% | 16.5% | 31.0% | 54.6% | -20.7% | 17.9% | 12.1% | 10.1% | -3.6% |
| connors / pullback+spy | 11.0% | -12.6% | 10.3% | 27.8% | 6.3% | -6.6% | 7.9% | 16.1% | 5.3% | -3.0% |
| connors / baseline+spy | 4.1% | -12.8% | 9.3% | 17.3% | 23.7% | -15.4% | 21.6% | -1.8% | 12.0% | -0.7% |
| connors-stop / pullback+spy | 2.3% | -5.2% | 2.7% | 23.9% | -2.1% | -7.2% | 4.4% | 14.5% | 2.9% | -6.7% |
| connors-stop / baseline+spy | 6.6% | -18.7% | 0.3% | 30.7% | 14.8% | -12.3% | 6.9% | -2.6% | 9.1% | -8.2% |
| SPY buy & hold | 8.8% | -5.0% | 31.1% | 18.4% | 28.6% | -18.2% | 26.2% | 24.9% | 17.7% | 7.6% |


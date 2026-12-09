# Exit study: hard stop and take-profit on the noise-breakout paper rules

Long only, one entry per symbol per day, trailing exit at the half-hour checks, out at 15:55. Stops and targets are checked on every 1-minute bar (stop first if both in one minute). $0.01/share slippage each side. In-sample before 2023-01-01, out-of-sample after. `$` column: $40 put fully into each trade, out-of-sample.

## AMD

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 686 | 38.9 | 1.52 | -0.78 | -3.82 | 0.114 | 0.65 | 0.92 | 0.24 | 26.3 | $43.52 | close 210, trail 476 |
| stop 0.3% | 686 | 21.4 | 1.51 | -0.33 | -0.5 | 0.066 | 0.56 | 0.6 | 0.5 | 13.1 | $46.49 | close 108, stop 512, trail 66 |
| stop 0.5% | 686 | 29.3 | 1.49 | -0.49 | -0.7 | 0.09 | 0.65 | 0.83 | 0.37 | 20.2 | $45.07 | close 148, stop 417, trail 121 |
| stop 1.0% | 686 | 37.0 | 1.52 | -0.69 | -1.18 | 0.131 | 0.79 | 0.99 | 0.51 | 18.6 | $48.8 | close 193, stop 185, trail 308 |
| stop 1 x noise band | 686 | 37.5 | 1.52 | -0.73 | -2.47 | 0.11 | 0.65 | 0.81 | 0.42 | 21.6 | $47.14 | close 202, stop 139, trail 345 |
| target 0.5% | 686 | 65.5 | 0.46 | -0.85 | -3.82 | 0.004 | 0.04 | -0.34 | 0.58 | 18.0 | $45.55 | close 18, target 435, trail 233 |
| target 1.0% | 686 | 49.7 | 0.87 | -0.8 | -3.82 | 0.028 | 0.26 | 0.04 | 0.55 | 16.9 | $47.15 | close 42, target 293, trail 351 |
| target 2.0% | 686 | 40.8 | 1.32 | -0.78 | -3.82 | 0.079 | 0.56 | 0.59 | 0.52 | 19.2 | $48.56 | close 96, target 153, trail 437 |
| stop 0.5% + target 1.0% | 686 | 37.3 | 0.87 | -0.49 | -0.7 | 0.014 | 0.18 | -0.13 | 0.58 | 12.2 | $45.44 | close 27, stop 373, target 218, trail 68 |
| stop 0.5% + target 1.5% | 686 | 32.5 | 1.16 | -0.49 | -0.7 | 0.045 | 0.48 | 0.4 | 0.59 | 13.0 | $46.7 | close 42, stop 398, target 159, trail 87 |
| stop 1.0% + target 2.0% | 686 | 38.8 | 1.32 | -0.69 | -1.18 | 0.09 | 0.7 | 0.6 | 0.84 | 16.4 | $53.85 | close 84, stop 180, target 147, trail 275 |

## QQQ

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 692 | 43.8 | 0.48 | -0.27 | -1.62 | 0.056 | 0.9 | 1.24 | 0.37 | 6.5 | $42.26 | close 211, trail 481 |
| stop 0.3% | 692 | 40.2 | 0.46 | -0.21 | -0.31 | 0.059 | 1.1 | 1.45 | 0.53 | 5.4 | $42.9 | close 188, stop 221, trail 283 |
| stop 0.5% | 692 | 43.2 | 0.47 | -0.25 | -0.51 | 0.059 | 1.04 | 1.32 | 0.6 | 5.7 | $43.6 | close 203, stop 104, trail 385 |
| stop 1.0% | 692 | 43.6 | 0.47 | -0.27 | -1.01 | 0.055 | 0.91 | 1.22 | 0.41 | 6.5 | $42.52 | close 209, stop 21, trail 462 |
| stop 1 x noise band | 692 | 42.1 | 0.47 | -0.24 | -1.13 | 0.061 | 1.05 | 1.39 | 0.49 | 5.6 | $42.78 | close 200, stop 165, trail 327 |
| target 0.5% | 692 | 48.4 | 0.36 | -0.26 | -1.62 | 0.039 | 0.91 | 1.1 | 0.67 | 4.1 | $43.61 | close 69, target 210, trail 413 |
| target 1.0% | 692 | 44.4 | 0.46 | -0.27 | -1.62 | 0.055 | 1.01 | 1.38 | 0.48 | 6.2 | $43.01 | close 147, target 79, trail 466 |
| target 2.0% | 692 | 43.8 | 0.46 | -0.27 | -1.62 | 0.05 | 0.86 | 1.19 | 0.37 | 6.5 | $42.26 | close 204, target 7, trail 481 |
| stop 0.5% + target 1.0% | 692 | 43.8 | 0.46 | -0.25 | -0.51 | 0.061 | 1.19 | 1.53 | 0.72 | 5.2 | $44.3 | close 142, stop 101, target 76, trail 373 |
| stop 0.5% + target 1.5% | 692 | 43.2 | 0.47 | -0.25 | -0.51 | 0.06 | 1.1 | 1.4 | 0.67 | 5.1 | $44.19 | close 182, stop 104, target 24, trail 382 |
| stop 1.0% + target 2.0% | 692 | 43.8 | 0.46 | -0.27 | -1.01 | 0.053 | 0.93 | 1.27 | 0.41 | 6.5 | $42.52 | close 203, stop 20, target 7, trail 462 |

## SMH

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 660 | 39.4 | 0.71 | -0.43 | -3.18 | 0.016 | 0.17 | 0.19 | 0.14 | 16.0 | $41.25 | close 193, trail 467 |
| stop 0.3% | 660 | 30.6 | 0.67 | -0.27 | -0.35 | 0.015 | 0.23 | 0.33 | 0.1 | 13.9 | $40.56 | close 133, stop 343, trail 184 |
| stop 0.5% | 660 | 35.6 | 0.69 | -0.35 | -0.58 | 0.02 | 0.25 | 0.31 | 0.19 | 14.5 | $41.69 | close 167, stop 199, trail 294 |
| stop 1.0% | 660 | 39.1 | 0.7 | -0.42 | -1.05 | 0.018 | 0.2 | 0.16 | 0.25 | 15.1 | $42.54 | close 189, stop 57, trail 414 |
| stop 1 x noise band | 660 | 37.7 | 0.7 | -0.39 | -1.54 | 0.019 | 0.22 | 0.44 | -0.03 | 14.6 | $39.34 | close 179, stop 134, trail 347 |
| target 0.5% | 660 | 50.6 | 0.42 | -0.42 | -1.94 | 0.003 | 0.06 | 0.11 | -0.0 | 9.7 | $39.82 | close 42, target 280, trail 338 |
| target 1.0% | 660 | 41.5 | 0.62 | -0.43 | -1.94 | 0.008 | 0.11 | 0.25 | -0.06 | 12.0 | $39.21 | close 95, target 137, trail 428 |
| target 2.0% | 660 | 39.8 | 0.69 | -0.43 | -3.18 | 0.013 | 0.15 | 0.34 | -0.09 | 16.3 | $38.8 | close 170, target 28, trail 462 |
| stop 0.5% + target 1.0% | 660 | 37.4 | 0.63 | -0.35 | -0.58 | 0.015 | 0.23 | 0.51 | -0.11 | 12.0 | $38.98 | close 79, stop 194, target 126, trail 261 |
| stop 0.5% + target 1.5% | 660 | 36.4 | 0.66 | -0.35 | -0.58 | 0.017 | 0.24 | 0.44 | 0.0 | 13.4 | $39.8 | close 124, stop 195, target 52, trail 289 |
| stop 1.0% + target 2.0% | 660 | 39.7 | 0.69 | -0.42 | -1.05 | 0.021 | 0.26 | 0.44 | 0.03 | 15.3 | $40.01 | close 167, stop 54, target 28, trail 411 |

## SPY

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 725 | 43.6 | 0.33 | -0.2 | -1.65 | 0.034 | 0.75 | 1.1 | 0.15 | 4.2 | $40.61 | close 215, trail 510 |
| stop 0.3% | 725 | 41.8 | 0.31 | -0.17 | -0.31 | 0.033 | 0.86 | 1.21 | 0.33 | 4.2 | $41.37 | close 197, stop 140, trail 388 |
| stop 0.5% | 725 | 43.2 | 0.33 | -0.19 | -0.51 | 0.036 | 0.84 | 1.27 | 0.11 | 5.9 | $40.43 | close 209, stop 55, trail 461 |
| stop 1.0% | 725 | 43.4 | 0.33 | -0.2 | -1.01 | 0.032 | 0.71 | 1.08 | 0.05 | 5.6 | $40.19 | close 211, stop 11, trail 503 |
| stop 1 x noise band | 725 | 41.2 | 0.33 | -0.16 | -1.64 | 0.04 | 0.96 | 1.22 | 0.52 | 4.0 | $42.09 | close 200, stop 178, trail 347 |
| target 0.5% | 725 | 45.9 | 0.28 | -0.19 | -1.27 | 0.028 | 0.82 | 1.25 | 0.25 | 3.4 | $40.99 | close 109, target 144, trail 472 |
| target 1.0% | 725 | 44.0 | 0.34 | -0.19 | -1.27 | 0.041 | 0.98 | 1.34 | 0.46 | 3.8 | $42.24 | close 178, target 46, trail 501 |
| target 2.0% | 725 | 43.9 | 0.34 | -0.19 | -1.27 | 0.039 | 0.9 | 1.34 | 0.15 | 4.2 | $40.61 | close 211, target 5, trail 509 |
| stop 0.5% + target 1.0% | 725 | 43.6 | 0.34 | -0.19 | -0.51 | 0.042 | 1.04 | 1.46 | 0.44 | 5.6 | $42.06 | close 173, stop 53, target 46, trail 453 |
| stop 0.5% + target 1.5% | 725 | 43.4 | 0.34 | -0.19 | -0.51 | 0.041 | 0.97 | 1.45 | 0.21 | 5.7 | $40.93 | close 200, stop 53, target 12, trail 460 |
| stop 1.0% + target 2.0% | 725 | 43.7 | 0.34 | -0.2 | -1.01 | 0.037 | 0.84 | 1.32 | 0.05 | 5.6 | $40.19 | close 208, stop 9, target 5, trail 503 |

## TSLA

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 682 | 39.3 | 1.7 | -0.79 | -5.63 | 0.191 | 0.96 | 1.31 | 0.39 | 19.0 | $47.15 | close 213, trail 469 |
| stop 0.3% | 682 | 19.1 | 1.56 | -0.32 | -0.46 | 0.036 | 0.33 | 0.12 | 0.6 | 15.3 | $47.91 | close 95, stop 525, trail 62 |
| stop 0.5% | 682 | 28.0 | 1.51 | -0.48 | -0.66 | 0.075 | 0.55 | 0.53 | 0.58 | 12.0 | $49.02 | close 138, stop 416, trail 128 |
| stop 1.0% | 682 | 37.4 | 1.59 | -0.68 | -1.15 | 0.169 | 0.98 | 1.18 | 0.67 | 18.4 | $53.01 | close 196, stop 185, trail 301 |
| stop 1 x noise band | 682 | 38.3 | 1.65 | -0.73 | -3.22 | 0.182 | 0.99 | 1.38 | 0.36 | 22.1 | $46.05 | close 205, stop 130, trail 347 |
| target 0.5% | 682 | 68.0 | 0.46 | -0.82 | -4.41 | 0.052 | 0.65 | 0.18 | 1.24 | 16.0 | $53.5 | close 14, target 455, trail 213 |
| target 1.0% | 682 | 50.7 | 0.87 | -0.79 | -4.41 | 0.054 | 0.49 | 0.46 | 0.53 | 14.9 | $46.89 | close 39, target 300, trail 343 |
| target 2.0% | 682 | 40.9 | 1.31 | -0.79 | -5.63 | 0.073 | 0.51 | 0.66 | 0.31 | 20.2 | $44.62 | close 94, target 151, trail 437 |
| stop 0.5% + target 1.0% | 682 | 36.4 | 0.88 | -0.49 | -0.66 | 0.009 | 0.12 | -0.13 | 0.43 | 17.8 | $43.96 | close 21, stop 374, target 216, trail 71 |
| stop 0.5% + target 1.5% | 682 | 31.5 | 1.17 | -0.48 | -0.66 | 0.039 | 0.42 | 0.31 | 0.56 | 12.6 | $46.32 | close 42, stop 397, target 154, trail 89 |
| stop 1.0% + target 2.0% | 682 | 39.1 | 1.31 | -0.68 | -1.15 | 0.096 | 0.75 | 0.79 | 0.69 | 17.4 | $51.18 | close 85, stop 181, target 144, trail 272 |

## XLK

| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as traded (no stop, no target) | 674 | 38.3 | 0.51 | -0.32 | -2.9 | -0.001 | -0.02 | 0.22 | -0.36 | 15.8 | $37.36 | close 204, trail 470 |
| stop 0.3% | 674 | 34.3 | 0.49 | -0.24 | -0.37 | 0.01 | 0.19 | 0.28 | 0.06 | 13.5 | $40.26 | close 171, stop 244, trail 259 |
| stop 0.5% | 674 | 37.4 | 0.5 | -0.28 | -0.57 | 0.012 | 0.21 | 0.43 | -0.08 | 9.9 | $39.39 | close 191, stop 118, trail 365 |
| stop 1.0% | 674 | 38.3 | 0.51 | -0.3 | -1.06 | 0.008 | 0.13 | 0.36 | -0.2 | 13.2 | $38.56 | close 200, stop 22, trail 452 |
| stop 1 x noise band | 674 | 37.2 | 0.51 | -0.29 | -2.38 | 0.011 | 0.18 | 0.46 | -0.25 | 12.0 | $38.34 | close 194, stop 151, trail 329 |
| target 0.5% | 674 | 44.8 | 0.39 | -0.3 | -1.65 | 0.01 | 0.21 | 0.17 | 0.26 | 7.6 | $41.37 | close 62, target 225, trail 387 |
| target 1.0% | 674 | 39.3 | 0.51 | -0.3 | -2.9 | 0.019 | 0.33 | 0.74 | -0.18 | 14.4 | $38.61 | close 133, target 88, trail 453 |
| target 2.0% | 674 | 38.3 | 0.51 | -0.32 | -2.9 | -0.003 | -0.05 | 0.17 | -0.35 | 15.8 | $37.4 | close 197, target 7, trail 470 |
| stop 0.5% + target 1.0% | 674 | 38.3 | 0.51 | -0.28 | -0.57 | 0.025 | 0.47 | 0.74 | 0.1 | 9.0 | $40.52 | close 126, stop 113, target 83, trail 352 |
| stop 0.5% + target 1.5% | 674 | 37.5 | 0.51 | -0.28 | -0.57 | 0.017 | 0.31 | 0.53 | 0.0 | 8.9 | $39.88 | close 173, stop 117, target 22, trail 362 |
| stop 1.0% + target 2.0% | 674 | 38.3 | 0.51 | -0.3 | -1.06 | 0.006 | 0.11 | 0.32 | -0.19 | 13.2 | $38.59 | close 193, stop 22, target 7, trail 452 |

## All symbols together (budget split equally)

| exit rule | Sharpe | IS Sharpe | OOS Sharpe | max DD % | avg day bp |
|---|---|---|---|---|---|
| as traded (no stop, no target) | 1.03 | 1.48 | 0.35 | 8.4 | 2.09 |
| stop 0.3% | 0.86 | 0.98 | 0.68 | 5.2 | 1.12 |
| stop 0.5% | 0.97 | 1.21 | 0.61 | 5.7 | 1.51 |
| stop 1.0% | 1.11 | 1.42 | 0.66 | 6.3 | 2.12 |
| stop 1 x noise band | 1.15 | 1.58 | 0.46 | 7.6 | 2.17 |
| target 0.5% | 0.71 | 0.48 | 0.99 | 5.4 | 0.7 |
| target 1.0% | 0.79 | 0.96 | 0.57 | 4.3 | 1.06 |
| target 2.0% | 0.77 | 1.07 | 0.36 | 8.1 | 1.3 |
| stop 0.5% + target 1.0% | 0.8 | 0.93 | 0.63 | 4.3 | 0.86 |
| stop 0.5% + target 1.5% | 0.91 | 1.1 | 0.65 | 4.4 | 1.13 |
| stop 1.0% + target 2.0% | 1.0 | 1.2 | 0.71 | 5.6 | 1.56 |

# Prop-firm evaluation simulation (noise breakout on MNQ)

Signals from QQQ 1-minute bars; 1 MNQ = $82 per $1 QQQ move. Rules: target $3,000, trailing max loss $2,000 (end of day), daily loss cap $1,000, best day < 50% of profit, $2.50 per contract round trip, $50/month fee. Evaluations start every 5th trading day; IS starts before 2023-01-01, OOS after. Funded: 63 trading days with a fresh trailing limit, 90% split.

| strategy | MNQ | period | tries | pass % | days to pass | days to fail | fee per pass | funded blown % | funded 3-month kept $ |
|---|---|---|---|---|---|---|---|---|---|
| noise, both sides | 1 | all | 428 | 89.7 | 236.0 | 74.0 | $726 | 3.3 | $1,093 |
| noise, both sides | 1 | IS | 248 | 100.0 | 297.5 | None | $834 | 0.0 | $1,067 |
| noise, both sides | 1 | OOS | 180 | 75.6 | 137.5 | 74.0 | $529 | 10.7 | $1,151 |
| noise, both sides | 2 | all | 434 | 78.6 | 118 | 32 | $408 | 12.3 | $1,682 |
| noise, both sides | 2 | IS | 248 | 95.6 | 150 | 15 | $435 | 6.8 | $1,398 |
| noise, both sides | 2 | OOS | 186 | 55.9 | 57.0 | 34.5 | $346 | 26.0 | $2,381 |
| noise, both sides | 3 | all | 438 | 68.9 | 69.0 | 26.0 | $296 | 34.0 | $2,359 |
| noise, both sides | 3 | IS | 248 | 80.2 | 94 | 31 | $312 | 39.7 | $1,489 |
| noise, both sides | 3 | OOS | 190 | 54.2 | 41 | 23 | $264 | 22.1 | $4,182 |
| noise, both sides | 5 | all | 440 | 51.1 | 35 | 22 | $250 | 39.2 | $4,251 |
| noise, both sides | 5 | IS | 248 | 52.4 | 41.0 | 29.5 | $278 | 42.3 | $2,792 |
| noise, both sides | 5 | OOS | 192 | 49.5 | 30 | 15 | $211 | 34.5 | $6,432 |
| noise, both sides | 8 | all | 441 | 51.7 | 24.0 | 13 | $177 | 50.9 | $7,345 |
| noise, both sides | 8 | IS | 248 | 49.2 | 23.5 | 16.5 | $195 | 54.9 | $4,559 |
| noise, both sides | 8 | OOS | 193 | 54.9 | 24.0 | 10 | $155 | 45.8 | $10,884 |
| noise, long only | 1 | all | 374 | 85.8 | 489 | 243 | $1,274 | 12.5 | $378 |
| noise, long only | 1 | IS | 248 | 100.0 | 461.0 | None | $1,200 | 0.0 | $466 |
| noise, long only | 1 | OOS | 126 | 57.9 | 509 | 243 | $1,523 | 54.8 | $78 |
| noise, long only | 2 | all | 429 | 75.5 | 163.5 | 67 | $641 | 16.7 | $702 |
| noise, long only | 2 | IS | 248 | 91.5 | 258 | 63 | $715 | 0.9 | $808 |
| noise, long only | 2 | OOS | 181 | 53.6 | 84 | 67.5 | $466 | 53.6 | $454 |
| noise, long only | 3 | all | 436 | 65.1 | 82.0 | 65.5 | $445 | 24.6 | $1,475 |
| noise, long only | 3 | IS | 248 | 69.8 | 105 | 103 | $543 | 14.5 | $1,583 |
| noise, long only | 3 | OOS | 188 | 59.0 | 60 | 45 | $291 | 40.5 | $1,307 |
| noise, long only | 5 | all | 440 | 56.8 | 50.0 | 38.0 | $296 | 36.4 | $2,195 |
| noise, long only | 5 | IS | 248 | 54.0 | 61.0 | 63.0 | $350 | 23.1 | $2,289 |
| noise, long only | 5 | OOS | 192 | 60.4 | 41.0 | 26.0 | $234 | 51.7 | $2,086 |
| noise, long only | 8 | all | 435 | 56.8 | 37 | 24.0 | $219 | 30.8 | $4,674 |
| noise, long only | 8 | IS | 248 | 51.6 | 39.0 | 34.5 | $260 | 25.8 | $4,083 |
| noise, long only | 8 | OOS | 187 | 63.6 | 36 | 16.5 | $176 | 36.1 | $5,310 |
| paper rules + 1% stop | 1 | all | 405 | 63.2 | 355.0 | 435 | $1,717 | 0.0 | $411 |
| paper rules + 1% stop | 1 | IS | 248 | 100.0 | 364.5 | None | $1,108 | 0.0 | $424 |
| paper rules + 1% stop | 1 | OOS | 157 | 5.1 | 347.5 | 435 | $20,594 | 0.0 | $0 |
| paper rules + 1% stop | 2 | all | 440 | 63.6 | 185.0 | 77.0 | $707 | 4.3 | $926 |
| paper rules + 1% stop | 2 | IS | 248 | 100.0 | 192.5 | None | $616 | 0.0 | $1,008 |
| paper rules + 1% stop | 2 | OOS | 192 | 16.7 | 82.5 | 77.0 | $1,411 | 37.5 | $298 |
| paper rules + 1% stop | 3 | all | 440 | 49.5 | 81.0 | 63.0 | $526 | 21.1 | $1,273 |
| paper rules + 1% stop | 3 | IS | 248 | 64.5 | 96.5 | 140.5 | $523 | 5.6 | $1,530 |
| paper rules + 1% stop | 3 | OOS | 192 | 30.2 | 59.5 | 44.5 | $534 | 63.8 | $566 |
| paper rules + 1% stop | 5 | all | 436 | 50.7 | 52 | 34 | $349 | 33.9 | $1,774 |
| paper rules + 1% stop | 5 | IS | 248 | 55.6 | 68.0 | 56.5 | $401 | 13.0 | $2,234 |
| paper rules + 1% stop | 5 | OOS | 188 | 44.1 | 42 | 22 | $263 | 68.7 | $1,008 |
| paper rules + 1% stop | 8 | all | 435 | 48.5 | 39 | 26.0 | $267 | 34.6 | $2,889 |
| paper rules + 1% stop | 8 | IS | 248 | 51.2 | 44 | 36 | $294 | 20.5 | $3,366 |
| paper rules + 1% stop | 8 | OOS | 187 | 44.9 | 33.0 | 18 | $227 | 56.0 | $2,168 |
| confluence, both sides | 1 | all | 438 | 97.5 | 303 | 107 | $789 | 0.0 | $364 |
| confluence, both sides | 1 | IS | 248 | 100.0 | 377.0 | None | $885 | 0.0 | $419 |
| confluence, both sides | 1 | OOS | 190 | 94.2 | 243 | 107 | $656 | 0.0 | $202 |
| confluence, both sides | 2 | all | 438 | 70.5 | 113 | 56 | $478 | 16.0 | $724 |
| confluence, both sides | 2 | IS | 248 | 80.6 | 137.5 | 82.0 | $457 | 9.5 | $723 |
| confluence, both sides | 2 | OOS | 190 | 57.4 | 78 | 46 | $517 | 34.8 | $726 |
| confluence, both sides | 3 | all | 438 | 65.3 | 75.5 | 41.0 | $353 | 32.1 | $1,433 |
| confluence, both sides | 3 | IS | 248 | 73.0 | 83 | 66 | $331 | 30.9 | $1,127 |
| confluence, both sides | 3 | OOS | 190 | 55.3 | 49 | 32 | $390 | 34.6 | $2,118 |
| confluence, both sides | 5 | all | 439 | 61.7 | 46 | 23.5 | $254 | 42.6 | $2,515 |
| confluence, both sides | 5 | IS | 248 | 65.7 | 53 | 38 | $263 | 46.6 | $1,548 |
| confluence, both sides | 5 | OOS | 191 | 56.5 | 38.0 | 17 | $239 | 35.5 | $4,210 |
| confluence, both sides | 8 | all | 440 | 58.9 | 34 | 17 | $201 | 44.3 | $5,533 |
| confluence, both sides | 8 | IS | 248 | 60.9 | 38 | 21 | $210 | 53.0 | $2,852 |
| confluence, both sides | 8 | OOS | 192 | 56.2 | 31.0 | 13.0 | $190 | 30.5 | $9,794 |

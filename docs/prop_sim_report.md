# Prop-firm evaluation simulation (noise breakout on MNQ)

Signals from QQQ 1-minute bars; 1 MNQ = $82 per $1 QQQ move. Rules: target $3,000, trailing max loss $2,000 (end of day), daily loss cap $1,000, best day < 50% of profit, $2.50 per contract round trip, $50/month fee. Evaluations start every 5th trading day; IS starts before 2023-01-01, OOS after. Funded: 63 trading days with a fresh trailing limit, 90% split.

| strategy | MNQ | period | tries | pass % | days to pass | days to fail | fee per pass | funded blown % | funded 3-month kept $ |
|---|---|---|---|---|---|---|---|---|---|
| noise, both sides | 1 | all | 438 | 90.0 | 230.5 | 74.0 | $712 | 3.3 | $1,100 |
| noise, both sides | 1 | IS | 248 | 100.0 | 297.5 | None | $834 | 0.0 | $1,067 |
| noise, both sides | 1 | OOS | 190 | 76.8 | 131.0 | 74.0 | $506 | 10.6 | $1,172 |
| noise, both sides | 2 | all | 440 | 78.9 | 114 | 32 | $404 | 12.2 | $1,741 |
| noise, both sides | 2 | IS | 248 | 95.6 | 150 | 15 | $435 | 6.8 | $1,398 |
| noise, both sides | 2 | OOS | 192 | 57.3 | 56.0 | 34.5 | $335 | 25.3 | $2,561 |
| noise, both sides | 3 | all | 442 | 69.0 | 68 | 26 | $294 | 33.8 | $2,439 |
| noise, both sides | 3 | IS | 248 | 80.2 | 94 | 31 | $312 | 39.7 | $1,489 |
| noise, both sides | 3 | OOS | 194 | 54.6 | 41.0 | 23.0 | $260 | 21.6 | $4,388 |
| noise, both sides | 5 | all | 442 | 51.1 | 35.0 | 22.0 | $249 | 39.2 | $4,251 |
| noise, both sides | 5 | IS | 248 | 52.4 | 41.0 | 29.5 | $278 | 42.3 | $2,792 |
| noise, both sides | 5 | OOS | 194 | 49.5 | 29.5 | 14.5 | $210 | 34.5 | $6,432 |
| noise, both sides | 8 | all | 443 | 51.7 | 24 | 13.0 | $176 | 50.7 | $7,533 |
| noise, both sides | 8 | IS | 248 | 49.2 | 23.5 | 16.5 | $195 | 54.9 | $4,559 |
| noise, both sides | 8 | OOS | 195 | 54.9 | 24 | 10.0 | $155 | 45.4 | $11,272 |
| noise, both sides | 3, then 2 after -$500, 1 after -$1000 | all | 437 | 76.0 | 121.5 | 52 | $564 | 7.8 | $1,351 |
| noise, both sides | 3, then 2 after -$500, 1 after -$1000 | IS | 248 | 91.9 | 165.0 | 63.5 | $613 | 0.4 | $1,269 |
| noise, both sides | 3, then 2 after -$500, 1 after -$1000 | OOS | 189 | 55.0 | 58.5 | 47 | $455 | 26.4 | $1,559 |
| noise, both sides | 3, then 1 after -$1000 | all | 438 | 74.0 | 101.0 | 46.5 | $536 | 16.1 | $1,422 |
| noise, both sides | 3, then 1 after -$1000 | IS | 248 | 89.9 | 157 | 62 | $596 | 9.4 | $1,224 |
| noise, both sides | 3, then 1 after -$1000 | OOS | 190 | 53.2 | 58 | 41 | $405 | 34.1 | $1,961 |
| noise, both sides | 5, then 3 after -$500, 1 after -$1000 | all | 429 | 62.5 | 80.0 | 71 | $522 | 39.6 | $1,579 |
| noise, both sides | 5, then 3 after -$500, 1 after -$1000 | IS | 248 | 69.0 | 94 | 151 | $580 | 44.4 | $1,414 |
| noise, both sides | 5, then 3 after -$500, 1 after -$1000 | OOS | 181 | 53.6 | 57 | 40.0 | $420 | 30.3 | $1,896 |
| noise, long only | 1 | all | 377 | 85.1 | 489 | 245.5 | $1,281 | 12.5 | $378 |
| noise, long only | 1 | IS | 248 | 100.0 | 461.0 | None | $1,200 | 0.0 | $466 |
| noise, long only | 1 | OOS | 129 | 56.6 | 509 | 245.5 | $1,556 | 54.8 | $78 |
| noise, long only | 2 | all | 429 | 75.5 | 163.5 | 67 | $641 | 16.7 | $702 |
| noise, long only | 2 | IS | 248 | 91.5 | 258 | 63 | $715 | 0.9 | $808 |
| noise, long only | 2 | OOS | 181 | 53.6 | 84 | 67.5 | $466 | 53.6 | $454 |
| noise, long only | 3 | all | 436 | 65.1 | 82.0 | 65.5 | $445 | 24.6 | $1,475 |
| noise, long only | 3 | IS | 248 | 69.8 | 105 | 103 | $543 | 14.5 | $1,583 |
| noise, long only | 3 | OOS | 188 | 59.0 | 60 | 45 | $291 | 40.5 | $1,307 |
| noise, long only | 5 | all | 440 | 56.8 | 50.0 | 38.0 | $296 | 36.4 | $2,195 |
| noise, long only | 5 | IS | 248 | 54.0 | 61.0 | 63.0 | $350 | 23.1 | $2,289 |
| noise, long only | 5 | OOS | 192 | 60.4 | 41.0 | 26.0 | $234 | 51.7 | $2,086 |
| noise, long only | 8 | all | 442 | 57.2 | 38 | 24 | $219 | 30.8 | $4,674 |
| noise, long only | 8 | IS | 248 | 51.6 | 39.0 | 34.5 | $260 | 25.8 | $4,083 |
| noise, long only | 8 | OOS | 194 | 64.4 | 37 | 17 | $178 | 36.1 | $5,310 |
| noise, long only | 3, then 2 after -$500, 1 after -$1000 | all | 422 | 79.6 | 184.0 | 107.5 | $654 | 3.0 | $1,055 |
| noise, long only | 3, then 2 after -$500, 1 after -$1000 | IS | 248 | 100.0 | 241.5 | None | $698 | 0.0 | $1,110 |
| noise, long only | 3, then 2 after -$500, 1 after -$1000 | OOS | 174 | 50.6 | 58.0 | 107.5 | $528 | 11.4 | $898 |
| noise, long only | 3, then 1 after -$1000 | all | 421 | 84.3 | 181 | 68.0 | $653 | 5.9 | $1,363 |
| noise, long only | 3, then 1 after -$1000 | IS | 248 | 99.2 | 266.5 | 50.5 | $782 | 0.0 | $1,600 |
| noise, long only | 3, then 1 after -$1000 | OOS | 173 | 63.0 | 63 | 68.0 | $362 | 19.3 | $828 |
| noise, long only | 5, then 3 after -$500, 1 after -$1000 | all | 431 | 74.5 | 104 | 82.5 | $527 | 12.5 | $1,189 |
| noise, long only | 5, then 3 after -$500, 1 after -$1000 | IS | 248 | 93.5 | 175.5 | 60.5 | $528 | 0.0 | $1,361 |
| noise, long only | 5, then 3 after -$500, 1 after -$1000 | OOS | 183 | 48.6 | 44 | 94.0 | $523 | 44.9 | $743 |
| paper rules + 1% stop | 1 | all | 405 | 63.2 | 355.0 | 435 | $1,717 | 0.0 | $411 |
| paper rules + 1% stop | 1 | IS | 248 | 100.0 | 364.5 | None | $1,108 | 0.0 | $424 |
| paper rules + 1% stop | 1 | OOS | 157 | 5.1 | 347.5 | 435 | $20,594 | 0.0 | $0 |
| paper rules + 1% stop | 2 | all | 440 | 63.6 | 185.0 | 77.0 | $707 | 4.3 | $926 |
| paper rules + 1% stop | 2 | IS | 248 | 100.0 | 192.5 | None | $616 | 0.0 | $1,008 |
| paper rules + 1% stop | 2 | OOS | 192 | 16.7 | 82.5 | 77.0 | $1,411 | 37.5 | $298 |
| paper rules + 1% stop | 3 | all | 440 | 49.5 | 81.0 | 63.0 | $526 | 21.1 | $1,273 |
| paper rules + 1% stop | 3 | IS | 248 | 64.5 | 96.5 | 140.5 | $523 | 5.6 | $1,530 |
| paper rules + 1% stop | 3 | OOS | 192 | 30.2 | 59.5 | 44.5 | $534 | 63.8 | $566 |
| paper rules + 1% stop | 5 | all | 437 | 50.8 | 52.0 | 34 | $348 | 33.9 | $1,774 |
| paper rules + 1% stop | 5 | IS | 248 | 55.6 | 68.0 | 56.5 | $401 | 13.0 | $2,234 |
| paper rules + 1% stop | 5 | OOS | 189 | 44.4 | 42.5 | 22 | $262 | 68.7 | $1,008 |
| paper rules + 1% stop | 8 | all | 441 | 49.2 | 39 | 26.0 | $266 | 34.6 | $2,889 |
| paper rules + 1% stop | 8 | IS | 248 | 51.2 | 44 | 36 | $294 | 20.5 | $3,366 |
| paper rules + 1% stop | 8 | OOS | 193 | 46.6 | 34.5 | 18 | $226 | 56.0 | $2,168 |
| paper rules + 1% stop | 3, then 2 after -$500, 1 after -$1000 | all | 429 | 67.8 | 162 | 103.5 | $696 | 4.8 | $1,107 |
| paper rules + 1% stop | 3, then 2 after -$500, 1 after -$1000 | IS | 248 | 100.0 | 179.5 | None | $560 | 0.0 | $1,246 |
| paper rules + 1% stop | 3, then 2 after -$500, 1 after -$1000 | OOS | 181 | 23.8 | 68 | 103.5 | $1,480 | 32.6 | $308 |
| paper rules + 1% stop | 3, then 1 after -$1000 | all | 430 | 68.4 | 169.0 | 89.5 | $701 | 6.1 | $1,066 |
| paper rules + 1% stop | 3, then 1 after -$1000 | IS | 248 | 97.6 | 190.5 | 575.5 | $606 | 0.0 | $1,262 |
| paper rules + 1% stop | 3, then 1 after -$1000 | OOS | 182 | 28.6 | 63.0 | 84.5 | $1,145 | 34.6 | $152 |
| paper rules + 1% stop | 5, then 3 after -$500, 1 after -$1000 | all | 429 | 71.1 | 140 | 80.5 | $613 | 6.2 | $700 |
| paper rules + 1% stop | 5, then 3 after -$500, 1 after -$1000 | IS | 248 | 97.2 | 213 | 493 | $589 | 0.0 | $816 |
| paper rules + 1% stop | 5, then 3 after -$500, 1 after -$1000 | OOS | 181 | 35.4 | 43.5 | 70 | $703 | 29.7 | $265 |
| confluence, both sides | 1 | all | 438 | 97.5 | 303 | 107 | $789 | 0.0 | $364 |
| confluence, both sides | 1 | IS | 248 | 100.0 | 377.0 | None | $885 | 0.0 | $419 |
| confluence, both sides | 1 | OOS | 190 | 94.2 | 243 | 107 | $656 | 0.0 | $202 |
| confluence, both sides | 2 | all | 440 | 70.7 | 113 | 56 | $476 | 15.9 | $755 |
| confluence, both sides | 2 | IS | 248 | 80.6 | 137.5 | 82.0 | $457 | 9.5 | $723 |
| confluence, both sides | 2 | OOS | 192 | 57.8 | 75 | 46 | $509 | 34.3 | $845 |
| confluence, both sides | 3 | all | 442 | 65.4 | 75 | 41 | $350 | 31.7 | $1,581 |
| confluence, both sides | 3 | IS | 248 | 73.0 | 83 | 66 | $331 | 30.9 | $1,127 |
| confluence, both sides | 3 | OOS | 194 | 55.7 | 48.5 | 31.5 | $382 | 33.3 | $2,560 |
| confluence, both sides | 5 | all | 442 | 61.8 | 46 | 23 | $253 | 41.9 | $2,884 |
| confluence, both sides | 5 | IS | 248 | 65.7 | 53 | 38 | $263 | 46.6 | $1,548 |
| confluence, both sides | 5 | OOS | 194 | 56.7 | 37.0 | 17.0 | $237 | 34.0 | $5,127 |
| confluence, both sides | 8 | all | 441 | 59.0 | 34.0 | 17 | $201 | 44.0 | $5,855 |
| confluence, both sides | 8 | IS | 248 | 60.9 | 38 | 21 | $210 | 53.0 | $2,852 |
| confluence, both sides | 8 | OOS | 193 | 56.5 | 30 | 13.0 | $189 | 29.9 | $10,528 |
| confluence, both sides | 3, then 2 after -$500, 1 after -$1000 | all | 433 | 73.0 | 104.0 | 78 | $492 | 1.1 | $791 |
| confluence, both sides | 3, then 2 after -$500, 1 after -$1000 | IS | 248 | 77.4 | 112.0 | 127.0 | $471 | 0.0 | $730 |
| confluence, both sides | 3, then 2 after -$500, 1 after -$1000 | OOS | 185 | 67.0 | 87.5 | 57 | $525 | 3.9 | $944 |
| confluence, both sides | 3, then 1 after -$1000 | all | 428 | 74.8 | 100.0 | 67.5 | $444 | 3.6 | $745 |
| confluence, both sides | 3, then 1 after -$1000 | IS | 248 | 77.4 | 115.0 | 92.5 | $449 | 0.0 | $554 |
| confluence, both sides | 3, then 1 after -$1000 | OOS | 180 | 71.1 | 79.5 | 43.5 | $436 | 11.4 | $1,163 |
| confluence, both sides | 5, then 3 after -$500, 1 after -$1000 | all | 419 | 74.7 | 98 | 57.0 | $470 | 0.7 | $417 |
| confluence, both sides | 5, then 3 after -$500, 1 after -$1000 | IS | 248 | 81.5 | 118.0 | 115.0 | $504 | 0.5 | $404 |
| confluence, both sides | 5, then 3 after -$500, 1 after -$1000 | OOS | 171 | 64.9 | 74 | 45.5 | $407 | 1.3 | $450 |

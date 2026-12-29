# Luck bar: which results beat what luck alone would give

Bar = max(3.0, expected best t-score of N worthless ideas) (Harvey, Liu & Zhu 2016; Bailey &
Lopez de Prado 2014). Roughly 350 variants tried so far (lab 14 rules x 16 symbols, 66 exit cells,
prop-sim cells, reversal variants; swing tests not counted), so the bar is 3.0 (3.26 at 1,000).
t = Sharpe x sqrt(years), 2018-2026. Daily returns have fat tails, so read these as rough.

| result | t | beats 3.0 |
|---|---|---|
| QQQ noise, both sides (the MNQ rule) | 4.0 | yes |
| stock paper rules + 1% stop, 6 stocks together | 3.3 | barely |
| stock paper rules without stop, 6 stocks | 3.1 | barely |
| TSLA alone (paper rules) | 2.9 | no |
| QQQ alone | 2.7 | no |
| SPY alone | 2.2 | no |
| AMD alone | 1.9 | no |
| SMH alone | 0.5 | no |
| XLK alone | -0.1 | no |

The bar uses all years together. Passing it does not mean the edge is still as strong: the stock
rules scored far lower in 2023-2026 than in 2018-2022.

## Rule for changes (champion vs challenger)

A change replaces the current rules only if it does better in both periods by a clear margin and is
not much worse on drawdown. Every try counts toward N. The 3-trade cap was not backtested.

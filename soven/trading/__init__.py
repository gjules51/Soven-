"""
SOVEN Trading Desk (System 002) — day-trading research.

Backtest and paper-test intraday strategies before any real money is used.
Goal per strategy: take profit at 3x the risk (3R), 2R acceptable, never
below 1.5R, and win at least 60% of trades, proven on 100+ trades.

Orders only ever go to Alpaca's paper (fake-money) account. Going live is a
human decision and is not built in.
"""

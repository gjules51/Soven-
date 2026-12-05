"""
Position sizing and daily guard rails for paper (and, later, live) trading.
"""

import math
from dataclasses import dataclass


@dataclass
class RiskRules:
    account: float
    risk_per_trade: float = 0.01      # lose at most 1% of the account on one trade
    max_daily_loss: float = 0.03      # stop trading for the day after -3%
    max_trades_per_day: int = 3
    max_position_fraction: float = 0.25  # never put more than 25% of the account in one trade


def position_size(rules: RiskRules, entry: float, stop: float) -> int:
    """Shares to buy/sell so that hitting the stop loses at most risk_per_trade."""
    per_share = abs(entry - stop)
    if per_share <= 0 or entry <= 0:
        return 0
    by_risk = (rules.account * rules.risk_per_trade) / per_share
    by_cash = (rules.account * rules.max_position_fraction) / entry
    return max(0, math.floor(min(by_risk, by_cash)))


def can_trade(rules: RiskRules, trades_today: int, pnl_today: float) -> bool:
    if trades_today >= rules.max_trades_per_day:
        return False
    return pnl_today > -rules.account * rules.max_daily_loss

"""
QUANT: one rule, real prices, double costs, no peeking.

A signal after day t's close trades at day t+1's open. Size, stop and costs
are the same formulas the paper account uses. QUANT is only ever given the
oldest 70% of the bars, and every run is logged in desk/trials.csv.
"""

import math
from dataclasses import dataclass

from .data import Bars
from .rules import RULES, atr

TRAIN_SHARE = 0.70
WARMUP = 201          # every rule starts trading on the same day
COST_MULTIPLE = 2


@dataclass
class Result:
    returns: list        # one per day from WARMUP on
    trade_days: list     # index of each trade's entry
    profits: list        # each trade's profit, as a share of the account
    wants: bool          # after the last bar, does the rule want to own it?
    fresh: bool          # ... and is that a new entry signal?
    stop_share: float    # stop distance for an entry now, as a share of price


def size_share(limits, stop_share: float, cost: float) -> float:
    """Share of the account to buy so that hitting the stop, costs included,
    loses at most risk_per_trade."""

    return min(limits.max_position, limits.risk_per_trade / (stop_share + 2 * cost))


def simulate(bars: Bars, rule: str, setting, limits, cost: float) -> Result:
    signal, ranges = RULES[rule].signal(bars, setting), atr(bars)
    cash, units, stop, armed = 1.0, 0.0, 0.0, True
    before, equity_in = 1.0, 1.0
    returns, trade_days, profits = [], [], []

    def sell(price):
        nonlocal cash, units
        cash += units * price * (1 - cost)
        units = 0.0
        profits.append(cash / equity_in - 1)

    for i in range(WARMUP, len(bars)):
        wanted = signal[i - 1]
        armed = armed or not wanted      # after a stop, wait for a new signal
        if units and not wanted:
            sell(bars.open[i])
        elif not units and wanted and armed:
            stop_share = min(0.95, limits.stop_atr * ranges[i - 1] / bars.close[i - 1])
            equity_in = cash
            units = cash * size_share(limits, stop_share, cost) / bars.open[i]
            cash -= units * bars.open[i] * (1 + cost)
            stop, armed = bars.open[i] * (1 - stop_share), False
            trade_days.append(i)
        if units and bars.low[i] <= stop:
            sell(min(bars.open[i], stop))
        equity = cash + units * bars.close[i]
        returns.append(equity / before - 1)
        before = equity
    last = len(bars) - 1
    if units:
        profits.append(before / equity_in - 1)   # still open: valued at the last close
    wants = bool(len(bars) and signal[last])
    share = min(0.95, limits.stop_atr * ranges[last] / bars.close[last]) if last >= 19 else 0.95
    return Result(returns, trade_days, profits, wants,
                  wants and not units and (armed or not signal[last - 1]), share)


def split_point(bars: Bars) -> int:
    return int(len(bars) * TRAIN_SHARE)


def moments(returns: list) -> tuple:
    """mean, standard deviation, skewness, kurtosis (normal = 3)"""

    n = len(returns)
    if n < 2:
        return 0.0, 0.0, 0.0, 3.0
    mean = sum(returns) / n
    var = sum((r - mean) ** 2 for r in returns) / n
    if var <= 1e-18:
        return mean, 0.0, 0.0, 3.0
    sd = math.sqrt(var)
    return (mean, sd, sum((r - mean) ** 3 for r in returns) / n / sd ** 3,
            sum((r - mean) ** 4 for r in returns) / n / var ** 2)


def day_sharpe(returns: list) -> float:
    mean, sd, _, _ = moments(returns)
    return mean / sd if sd else 0.0


def total(returns: list) -> float:
    value = 1.0
    for r in returns:
        value *= 1 + r
    return value - 1


def days_a_year(kind: str) -> int:
    return 365 if kind == "crypto" else 252


def backtest(desk, limits, prices, card: dict) -> dict:
    """Test one idea card and log the run. Returns the trials.csv row."""

    kind = limits.kind(card["market"])
    bars = prices.get(card["market"], kind).research()
    split = split_point(bars)
    if split < WARMUP + 250:
        raise ValueError(f"{card['idea']}: only {len(bars)} days of prices, too few to test")
    old = bars.cut(split)
    cost = limits.cost(card["market"]) * COST_MULTIPLE
    result = simulate(old, card["rule"], card["setting"], limits, cost)
    sharpe = day_sharpe(result.returns)
    row = {
        "idea": card["idea"], "market": card["market"], "rule": card["rule"],
        "setting": card["setting"], "source": bars.source, "fetched": bars.fetched,
        "first_day": bars.dates[0], "last_day_seen": old.dates[-1], "days_in_file": len(bars),
        "cost_per_side": cost, "trades": len(result.profits),
        "net_return": round(total(result.returns), 6),
        "sharpe": round(sharpe * math.sqrt(days_a_year(kind)), 4),
        "day_sharpe": round(sharpe, 8), "prices_id": old.fingerprint(),
    }
    desk.append_csv("trials.csv", row)
    return row

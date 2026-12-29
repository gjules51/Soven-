"""
The rules an idea card can use. Each takes finished daily bars and returns
one True/False per day: "after this day's close, do we want to own it?"
A rule may only look at that day and earlier (tests check this).

Each has a few preset settings, tried one at a time. They are kept few on
purpose: every version tried raises SKEPTIC's bar for all of them.
"""

from dataclasses import dataclass
from typing import Callable

from .data import Bars


def _mean(values, i, n):
    return sum(values[i - n + 1:i + 1]) / n


def atr(bars: Bars, n=20) -> list:
    """Average true range; None until there are n days."""

    ranges = [bars.high[0] - bars.low[0]] if len(bars) else []
    for i in range(1, len(bars)):
        before = bars.close[i - 1]
        ranges.append(max(bars.high[i], before) - min(bars.low[i], before))
    return [None if i < n - 1 else _mean(ranges, i, n) for i in range(len(ranges))]


def moving_average(b, n):
    return [i >= n - 1 and b.close[i] > _mean(b.close, i, n) for i in range(len(b))]


def breakout(b, n):
    out, on = [], False
    for i in range(len(b)):
        if i >= n:
            if not on and b.close[i] > max(b.high[i - n:i]):
                on = True
            elif on and b.close[i] < min(b.low[i - n // 2:i]):
                on = False
        out.append(on)
    return out


def momentum(b, n):
    return [i >= n and b.close[i] > b.close[i - n] for i in range(len(b))]


def rsi2(b):
    """Wilder's RSI over 2 days."""

    out, up, down = [50.0] * len(b), 0.0, 0.0
    for i in range(1, len(b)):
        change = b.close[i] - b.close[i - 1]
        up, down = (up + max(change, 0)) / 2, (down + max(-change, 0)) / 2
        out[i] = 100 * up / (up + down) if up + down else 50.0
    return out


def dip(b, level):
    strength, out, on = rsi2(b), [], False
    for i in range(len(b)):
        if i >= 199:
            if not on:
                on = strength[i] < level and b.close[i] > _mean(b.close, i, 200)
            elif b.close[i] > _mean(b.close, i, 5):
                on = False
        out.append(on)
    return out


def selloff(b, size, hold=5):
    ranges, out, left = atr(b), [], 0
    for i in range(len(b)):
        left = max(0, left - 1)
        if i >= 20 and left == 0 and b.close[i] < b.close[i - 1] - size * ranges[i - 1]:
            left = hold
        out.append(left > 0)
    return out


def month_turn(b, first_day):
    return [int(d[8:]) >= first_day or int(d[8:]) <= 3 for d in b.dates]


@dataclass(frozen=True)
class Rule:
    name: str
    signal: Callable
    settings: tuple
    words: str          # the rule in plain words, {} = the setting
    payer: str          # who is on the other side, and why they lose
    hold_days: int      # rough holding time, for the cost filter
    kinds: tuple = ("crypto", "etf")


RULES = {r.name: r for r in (
    Rule("moving_average", moving_average, (100, 50, 200),
         "Own it while the close is above its {}-day average.",
         "Late readers: investors who react slowly to news and buy after the move has started.", 30),
    Rule("breakout", breakout, (55, 20, 100),
         "Buy a close above the highest high of the last {} days; sell a close below the low of "
         "the last half of that.",
         "Early profit-takers who sell at a new high because it feels expensive.", 30),
    Rule("momentum", momentum, (90, 30, 180),
         "Own it while it is higher than {} days ago.",
         "Slow money that adjusts its holdings over months, not days.", 30),
    Rule("dip", dip, (10, 5, 20),
         "Above the 200-day average, buy when the 2-day RSI falls below {}; sell on a close above "
         "the 5-day average.",
         "Forced and frightened sellers who need cash now, inside an uptrend.", 4),
    Rule("selloff", selloff, (2.0, 1.5, 2.5),
         "Buy after a one-day fall bigger than {} average daily ranges; hold 5 days.",
         "Margin calls and stop-losses that sell at any price.", 5),
    Rule("month_turn", month_turn, (26, 24, 28),
         "Own it from day {} of the month to day 3 of the next.",
         "Pension and salary money that buys on fixed dates, whatever the price.", 6, ("etf",)),
)}

# What SCOUT saw -> the rules it suggests, in the order ANALYST tries them.
FOR_LEAD = {
    "uptrend": ("moving_average", "momentum"),
    "new high": ("breakout", "momentum"),
    "sharp fall": ("selloff", "dip"),
    "pullback": ("dip", "selloff"),
    "month end": ("month_turn",),
    "heavy volume": ("breakout", "selloff"),
}


def idea_id(market: str, rule: str, setting) -> str:
    return f"{market}/{rule}/{setting:g}"

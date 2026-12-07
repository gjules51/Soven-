"""
SOVEN swing engine: the one set of rules shared by the research backtest, the
portfolio backtest and the end-of-day paper trader, so all three decide the
same way.

Timing (end-of-day): signals are read from a day's closing bar. Entries and
close-based exits are filled at the NEXT day's open. Protective stops and
take-profit targets fill during the day; if a day touches both, the stop is
assumed first. A gap through the stop fills at the (worse) open; a gap through
the target fills at the (better) open.

Entry (the strategy under test, "pullback"): close above the 50- and 200-day
averages and RSI(2) under 10. "+spy" adds a market filter: SPY above its
200-day average. "baseline" buys on any day with no signal; a strategy has an
edge only if it beats the baseline under identical exits, costs and filters.

Risk unit (R): 2 x ATR(14) below the signal close, fixed at the signal. Used
for sizing every trade, for the protective stop when an exit uses one, for
take-profit targets, and to express results in R even when the exit has no
stop (Connors' original rule). An entry that opens below the stop is skipped.
"""

import hashlib
import math
from dataclasses import dataclass

from soven.trading.bars import Bar
from soven.trading.swing import RULES, Indicators

STOP_ATR = 2.0
# Tradability, the same for the strategy and the baseline: skip stocks under $5,
# with under $10M a day traded (20-day average), or whose planned risk is under 1%
# of the price (frozen or broken data would make R meaningless).
MIN_PRICE = 5.0
MIN_DOLLAR_VOLUME = 10_000_000
MIN_RISK_PCT = 0.01
STRATEGY = "pullback+spy"
BASELINE = "baseline+spy"


# ---- exits ------------------------------------------------------------------

@dataclass(frozen=True)
class ExitRule:
    name: str
    reward_r: float | None = None   # take-profit at this many R; None = no target
    use_stop: bool = True           # protective stop at the risk unit
    sma_exit: int | None = None     # sell next open after a close above SMA(n)
    max_hold: int | None = None     # sell next open after this many trading days

    def describe(self) -> str:
        parts = []
        if self.reward_r:
            parts.append(f"take profit at {self.reward_r:g}R")
        if self.sma_exit:
            parts.append(f"sell after a close above the {self.sma_exit}-day average")
        parts.append(f"stop at -1R ({STOP_ATR:g} ATR)" if self.use_stop else "no stop")
        if self.max_hold:
            parts.append(f"time exit after {self.max_hold} days")
        return ", ".join(parts)


EXITS = {
    # the exits used in the earlier research
    "target-2r": ExitRule("target-2r", reward_r=2.0, use_stop=True, max_hold=15),
    "target-3r": ExitRule("target-3r", reward_r=3.0, use_stop=True, max_hold=15),
    # Larry Connors' original RSI(2) exit: sell when the close is above the 5-day
    # average. No stop, no time limit.
    "connors": ExitRule("connors", use_stop=False, sma_exit=5),
    # the same exit with a protective stop, for an account that needs one
    "connors-stop": ExitRule("connors-stop", use_stop=True, sma_exit=5),
}


def intraday_exit(bar: Bar, stop: float | None, target: float | None):
    """(fill price, reason) if the stop or target traded during this bar."""
    if stop is not None and bar.low <= stop:
        return min(bar.open, stop), "stop"
    if target is not None and bar.high >= target:
        return max(bar.open, target), "target"
    return None


def close_exit(rule: ExitRule, bars: list[Bar], ind: Indicators, i: int, held_days: int):
    """Reason to sell at the next open, judged on day i's close."""
    if rule.sma_exit:
        average = ind.sma5[i] if rule.sma_exit == 5 else _sma_at(bars, i, rule.sma_exit)
        if average is not None and bars[i].close > average:
            return "sma"
    if rule.max_hold and held_days >= rule.max_hold:
        return "time"
    return None


def _sma_at(bars, i, length):
    if i + 1 < length:
        return None
    return sum(bar.close for bar in bars[i + 1 - length: i + 1]) / length


# ---- costs ------------------------------------------------------------------

@dataclass(frozen=True)
class Costs:
    slippage: float = 0.0005        # fraction of price, each side (spread + market impact)
    commission: float = 0.0         # $ per share, each side (Alpaca stock trades: $0)
    sec_fee: float = 0.0000278      # SEC fee, fraction of sale value (sells only)

    def buy_price(self, price: float) -> float:
        return price * (1 + self.slippage)

    def sell_price(self, price: float) -> float:
        return price * (1 - self.slippage)

    def per_share_fees(self, sell_price: float) -> float:
        return 2 * self.commission + sell_price * self.sec_fee


# ---- entries ----------------------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    symbol: str
    day: str          # signal day (ISO date)
    close: float
    stop: float       # risk unit below the close; used as the stop if the exit has one
    rank: float       # lower is better

    @property
    def risk(self) -> float:
        """Planned risk per share (2 ATR). Sizes the trade and is the unit R is measured in,
        so an entry that gaps down near the stop can't inflate R."""
        return self.close - self.stop


def market_ok(spy_bars: list[Bar], spy_sma200: list, i: int) -> bool:
    return spy_sma200[i] is not None and spy_bars[i].close > spy_sma200[i]


def _random_rank(symbol: str, bars: list[Bar], i: int) -> float:
    """A fixed pseudo-random order, reproducible run to run."""
    return int(hashlib.sha256(f"{symbol}{bars[i].day}".encode()).hexdigest()[:8], 16) / 16 ** 8


def _relative_strength(bars, i, spy_return_126):
    if i < 126 or spy_return_126 is None:
        return None
    return bars[i].close / bars[i - 126].close - 1 - spy_return_126


# Selection methods for when there are more signals than open slots.
# Each returns a score where LOWER is picked first.
RANKERS = {
    # deepest RSI(2) first (stage 1 default)
    "rsi": lambda symbol, bars, ind, i, ctx: ind.rsi2[i] if ind.rsi2[i] is not None else 50.0,
    # no information: random order (separates the signal's value from the ranking's)
    "random": lambda symbol, bars, ind, i, ctx: _random_rank(symbol, bars, i),
    # furthest below the 5-day average, in ATRs (volatility-normalized dip depth)
    "distance": lambda symbol, bars, ind, i, ctx: (
        (bars[i].close - ind.sma5[i]) / ind.atr14[i] if ind.sma5[i] is not None else 0.0),
    # signal strength: strongest 6-month return relative to SPY first
    "strength": lambda symbol, bars, ind, i, ctx: -(
        _relative_strength(bars, i, (ctx or {}).get("spy_return_126")) or 0.0),
    # volatility-adjusted: calmest stock (smallest ATR as % of price) first
    "low-vol": lambda symbol, bars, ind, i, ctx: ind.atr14[i] / bars[i].close,
}


def tradable(bars: list[Bar], i: int, close: float, atr_value: float) -> bool:
    if close < MIN_PRICE or STOP_ATR * atr_value < MIN_RISK_PCT * close or i < 19:
        return False
    return sum(b.close * b.volume for b in bars[i - 19:i + 1]) / 20 >= MIN_DOLLAR_VOLUME


def entry_signal(strategy: str, symbol: str, bars: list[Bar], ind: Indicators, i: int,
                 market_is_ok: bool | None, ranker: str | None = None,
                 context: dict | None = None) -> Candidate | None:
    """ranker: a RANKERS name; None keeps the stage-1 default (random for the
    baseline, deepest RSI(2) otherwise). context: {"spy_return_126": ...}."""
    name = strategy.removesuffix("+spy")
    if strategy.endswith("+spy") and not market_is_ok:
        return None
    atr_value = ind.atr14[i]
    close = bars[i].close
    if not atr_value or not tradable(bars, i, close, atr_value) or not RULES[name](bars, ind, i):
        return None
    if ranker is None:
        ranker = "random" if name == "baseline" else "rsi"
    rank = RANKERS[ranker](symbol, bars, ind, i, context)
    return Candidate(symbol, bars[i].day.isoformat(), close, close - STOP_ATR * atr_value, rank)


# ---- sizing and protections --------------------------------------------------

@dataclass(frozen=True)
class PortfolioRules:
    risk_per_trade: float = 0.01        # lose at most ~1% of equity if the stop is hit
    max_positions: int = 8
    max_position_pct: float = 0.20      # no single position above 20% of equity
    max_gross_exposure: float = 1.0     # no margin: positions <= 100% of equity
    daily_loss_limit: float = 0.03      # no new entries after a day down 3% or more
    max_drawdown: float = 0.20          # no new entries once 20% below the peak (human reset)


def position_size(rules: PortfolioRules, equity: float, cash: float, gross_value: float,
                  price: float, risk_per_share: float) -> int:
    if price <= 0 or risk_per_share <= 0 or equity <= 0:
        return 0
    limits = (
        equity * rules.risk_per_trade / risk_per_share,
        equity * rules.max_position_pct / price,
        (equity * rules.max_gross_exposure - gross_value) / price,
        cash / price,
    )
    return max(0, math.floor(min(limits)))


def entry_block(rules: PortfolioRules, equity: float, previous_equity: float, peak: float) -> str | None:
    """Why new entries are not allowed right now, or None if they are."""
    if peak > 0 and equity <= peak * (1 - rules.max_drawdown):
        return f"drawdown {1 - equity / peak:.1%} is past the {rules.max_drawdown:.0%} limit"
    if previous_equity > 0 and equity <= previous_equity * (1 - rules.daily_loss_limit):
        return f"down {1 - equity / previous_equity:.1%} today (limit {rules.daily_loss_limit:.0%})"
    return None


# ---- one stock, one trade at a time (trade-level research) -------------------

@dataclass
class SwingTrade:
    symbol: str
    day: str            # entry day
    exit_day: str
    entry: float        # fill, after slippage
    stop: float         # risk-unit level (stop price when the exit uses one)
    target: float       # 0 when the exit has no target
    exit: float         # fill, after slippage
    exit_reason: str    # target, stop, sma, time or end
    r: float            # net result in R after all costs
    hold_days: int
    gap_stop: bool      # stop filled at an open below the stop
    regime: str         # "bull" if SPY was above its 200-day average at the signal, else "bear"
    side: str = "long"


def simulate_stock(symbol: str, bars: list[Bar], strategy: str, rule: ExitRule,
                   costs: Costs = Costs(), spy_ok_days: set | None = None,
                   eligible=None) -> list[SwingTrade]:
    """spy_ok_days: days SPY closed above its 200-day average (market filter and regime).
    eligible(symbol, day): only take signals on days the stock may be bought."""
    if strategy.endswith("+spy") and spy_ok_days is None:
        raise ValueError(f"{strategy} needs SPY daily bars")
    ind = Indicators.of(bars)
    trades, i = [], 0
    while i < len(bars) - 1:
        ok = bars[i].day in spy_ok_days if spy_ok_days is not None else None
        if eligible and not eligible(symbol, bars[i].day.isoformat()):
            i += 1
            continue
        candidate = entry_signal(strategy, symbol, bars, ind, i, ok)
        if candidate:
            trade, exit_index = _run_trade(symbol, bars, ind, i, candidate, rule, costs, ok)
            if trade:
                trades.append(trade)
                i = exit_index + 1        # flat again: look for the next signal after the exit day
                continue
        i += 1
    return trades


def _run_trade(symbol, bars, ind, signal, candidate, rule, costs, market_was_ok):
    entry = costs.buy_price(bars[signal + 1].open)
    if entry <= candidate.stop:
        return None, signal            # opened below the stop: no trade
    risk = candidate.risk
    stop = candidate.stop if rule.use_stop else None
    target = entry + rule.reward_r * risk if rule.reward_r else None

    price, reason, exit_index = bars[-1].close, "end", len(bars) - 1
    for j in range(signal + 1, len(bars)):
        hit = intraday_exit(bars[j], stop, target)
        if hit:
            (price, reason), exit_index = hit, j
            break
        why = close_exit(rule, bars, ind, j, held_days=j - signal)
        if why and j + 1 < len(bars):
            price, reason, exit_index = bars[j + 1].open, why, j + 1
            break

    sell = costs.sell_price(price)
    net = sell - entry - costs.per_share_fees(sell)
    return SwingTrade(
        symbol=symbol, day=bars[signal + 1].day.isoformat(), exit_day=bars[exit_index].day.isoformat(),
        entry=round(entry, 4), stop=round(candidate.stop, 4), target=round(target or 0.0, 4),
        exit=round(sell, 4), exit_reason=reason, r=round(net / risk, 4),
        hold_days=exit_index - signal - 1, gap_stop=reason == "stop" and price < candidate.stop,
        regime="bull" if market_was_ok else "bear",
    ), exit_index

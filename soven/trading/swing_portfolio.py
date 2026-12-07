"""
Portfolio backtest for the swing engine: one account, many stocks, day by day.

Each trading day (SPY's calendar):
  open   - fill exits decided last night, then entries decided last night
           (skipped if the stock opens below its stop; size cut to available cash)
  day    - protective stops and take-profit targets
  close  - mark to market, update peak and drawdown
  night  - decide exits (close-based rules), then entries: if not blocked by
           the daily-loss or drawdown protection, rank today's signals and size
           each one by risk, position cap, gross-exposure cap, cash and free slots

Positions are held overnight. Positions still open at the end stay open and
are reported as unrealized P&L.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field

from soven.trading.bars import Bar
from soven.trading.swing import Indicators, sma
from soven.trading.swing_engine import (Costs, ExitRule, PortfolioRules, close_exit, entry_block,
                                        entry_signal, intraday_exit, market_ok, position_size)

# Stocks the account may still hold when they leave the index: exits keep working,
# only new entries need eligibility.


@dataclass
class Position:
    symbol: str
    qty: int
    entry: float            # fill after slippage
    entry_day: str
    entry_index: int        # index into this symbol's bars
    stop: float             # risk-unit level
    target: float | None
    risk: float             # per share
    last_price: float


@dataclass
class ClosedTrade:
    symbol: str
    entry_day: str
    exit_day: str
    qty: int
    entry: float
    exit: float
    pnl: float              # dollars, after slippage and fees
    r: float
    exit_reason: str
    hold_days: int
    gap_stop: bool


@dataclass
class PortfolioResult:
    strategy: str
    exit_rule: str
    start_day: str
    end_day: str
    start_equity: float
    equity: list = field(default_factory=list)       # (day, equity, gross exposure)
    trades: list = field(default_factory=list)       # ClosedTrade
    open_positions: list = field(default_factory=list)
    blocked_days: dict = field(default_factory=lambda: defaultdict(int))
    halted_on: str | None = None
    skipped_gap_entries: int = 0
    signals_seen: int = 0            # eligible signals while not blocked
    signals_taken: int = 0           # of those, how many got an order
    skipped_correlated: int = 0      # passed over by the correlation cap

    def stats_between(self, start: str, end: str) -> dict:
        """Account statistics for one stretch (e.g. in-sample vs out-of-sample).
        The stretch starts from the equity at the close before `start`."""
        before = [e for d, e, _ in self.equity if d < start]
        base = before[-1] if before else self.start_equity
        curve = [(d, e) for d, e, _ in self.equity if start <= d <= end]
        stats = curve_stats(curve, base)
        trades = [t for t in self.trades if start <= t.entry_day <= end]
        wins = [t.pnl for t in trades if t.pnl > 0]
        losses = [-t.pnl for t in trades if t.pnl < 0]
        stats.update({
            "trades": len(trades),
            "expectancy_r": round(sum(t.r for t in trades) / len(trades), 4) if trades else 0.0,
            "profit_factor": round(sum(wins) / sum(losses), 3) if losses else (999.0 if wins else 0.0),
            "win_rate": round(len(wins) / len(trades), 4) if trades else 0.0,
            "avg_exposure": round(sum(g / e for d, e, g in self.equity if start <= d <= end and e)
                                  / max(1, len(curve)), 3),
        })
        return stats

    # ---- statistics ----

    @property
    def end_equity(self) -> float:
        return self.equity[-1][1] if self.equity else self.start_equity

    def stats(self) -> dict:
        values = [e for _, e, _ in self.equity]
        days = len(values)
        total = self.end_equity / self.start_equity - 1
        cagr = (self.end_equity / self.start_equity) ** (252 / days) - 1 if days > 1 else 0.0
        max_dd, dd_day = max_drawdown([(d, e) for d, e, _ in self.equity])
        wins = [t.pnl for t in self.trades if t.pnl > 0]
        losses = [-t.pnl for t in self.trades if t.pnl < 0]
        rs = [t.r for t in self.trades]
        daily = [b / a - 1 for a, b in zip(values, values[1:])]
        mean = sum(daily) / len(daily) if daily else 0.0
        sd = math.sqrt(sum((x - mean) ** 2 for x in daily) / (len(daily) - 1)) if len(daily) > 1 else 0.0
        return {
            "strategy": self.strategy, "exit": self.exit_rule,
            "period": f"{self.start_day} to {self.end_day}",
            "start_equity": round(self.start_equity, 2), "end_equity": round(self.end_equity, 2),
            "total_return": round(total, 4), "cagr": round(cagr, 4),
            "max_drawdown": round(max_dd, 4), "max_drawdown_day": dd_day,
            "sharpe": round(mean / sd * math.sqrt(252), 2) if sd else 0.0,
            "trades": len(self.trades),
            "win_rate": round(len(wins) / len(self.trades), 4) if self.trades else 0.0,
            "target_hits": sum(1 for t in self.trades if t.exit_reason == "target"),
            "expectancy_r": round(sum(rs) / len(rs), 4) if rs else 0.0,
            "expectancy_usd": round(sum(t.pnl for t in self.trades) / len(self.trades), 2) if self.trades else 0.0,
            "profit_factor": round(sum(wins) / sum(losses), 3) if losses else (999.0 if wins else 0.0),
            "realized_pnl": round(sum(t.pnl for t in self.trades), 2),
            "unrealized_pnl": round(sum((p.last_price - p.entry) * p.qty for p in self.open_positions), 2),
            "avg_hold_days": round(sum(t.hold_days for t in self.trades) / len(self.trades), 1) if self.trades else 0.0,
            "avg_exposure": round(sum(g / e for _, e, g in self.equity if e) / days, 3) if days else 0.0,
            "gap_stops": sum(1 for t in self.trades if t.gap_stop),
            "skipped_gap_entries": self.skipped_gap_entries,
            "days_blocked": dict(self.blocked_days),
            "halted_on": self.halted_on,
            "signals_seen": self.signals_seen, "signals_taken": self.signals_taken,
            "skipped_correlated": self.skipped_correlated,
            "volatility": curve_stats([(d, e) for d, e, _ in self.equity], self.start_equity)["volatility"],
            "yearly_returns": yearly_returns([(d, e) for d, e, _ in self.equity], self.start_equity),
        }


def curve_stats(curve: list[tuple[str, float]], base: float) -> dict:
    """Return, CAGR, max drawdown, Sharpe (no risk-free rate), volatility and
    Calmar for an equity curve that starts from `base`."""
    values = [base] + [v for _, v in curve]
    if len(values) < 2 or base <= 0:
        return {"total_return": 0.0, "cagr": 0.0, "max_drawdown": 0.0, "sharpe": 0.0,
                "volatility": 0.0, "calmar": 0.0}
    total = values[-1] / base - 1
    cagr = (values[-1] / base) ** (252 / (len(values) - 1)) - 1
    dd, _ = max_drawdown([("", v) for v in values])
    daily = [b / a - 1 for a, b in zip(values, values[1:])]
    mean = sum(daily) / len(daily)
    sd = math.sqrt(sum((x - mean) ** 2 for x in daily) / (len(daily) - 1)) if len(daily) > 1 else 0.0
    return {"total_return": round(total, 4), "cagr": round(cagr, 4), "max_drawdown": round(dd, 4),
            "sharpe": round(mean / sd * math.sqrt(252), 2) if sd else 0.0,
            "volatility": round(sd * math.sqrt(252), 4), "calmar": round(cagr / dd, 2) if dd else 0.0}


def max_drawdown(curve: list[tuple[str, float]]) -> tuple[float, str | None]:
    peak, worst, worst_day = 0.0, 0.0, None
    for day, value in curve:
        peak = max(peak, value)
        if peak and 1 - value / peak > worst:
            worst, worst_day = 1 - value / peak, day
    return worst, worst_day


def yearly_returns(curve: list[tuple[str, float]], start_value: float) -> dict:
    result, previous, year_end = {}, start_value, {}
    for day, value in curve:
        year_end[day[:4]] = value
    for year in sorted(year_end):
        result[year] = round(year_end[year] / previous - 1, 4)
        previous = year_end[year]
    return result


def buy_and_hold(bars: list[Bar], start_day: str, end_day: str) -> dict:
    curve = [(b.day.isoformat(), b.close) for b in bars if start_day <= b.day.isoformat() <= end_day]
    if len(curve) < 2:
        return {}
    first, last = curve[0][1], curve[-1][1]
    dd, dd_day = max_drawdown(curve)
    extra = curve_stats(curve[1:], first)
    return {"sharpe": extra["sharpe"], "volatility": extra["volatility"], "calmar": extra["calmar"],
            "total_return": round(last / first - 1, 4),
            "cagr": round((last / first) ** (252 / len(curve)) - 1, 4),
            "max_drawdown": round(dd, 4), "max_drawdown_day": dd_day,
            "yearly_returns": yearly_returns(curve, first)}


def precompute_candidates(stocks: dict[str, list[Bar]], spy: list[Bar], strategy: str,
                          ranker: str | None = None, eligible=None,
                          indicators: dict | None = None) -> dict[str, list]:
    """Every day's entry signals (they don't depend on the account), so several
    portfolio runs can share them. eligible(symbol, day) limits entries to, e.g.,
    stocks that were index members that day."""
    indicators = indicators or {s: Indicators.of(b) for s, b in stocks.items()}
    spy_sma = sma([b.close for b in spy], 200)
    spy_index = {b.day.isoformat(): i for i, b in enumerate(spy)}
    by_day = defaultdict(list)
    for symbol, bars in stocks.items():
        ind = indicators[symbol]
        for i, bar in enumerate(bars):
            day = bar.day.isoformat()
            k = spy_index.get(day)
            if k is None or (eligible and not eligible(symbol, day)):
                continue
            context = {"spy_return_126": spy[k].close / spy[k - 126].close - 1 if k >= 126 else None}
            candidate = entry_signal(strategy, symbol, bars, ind, i, market_ok(spy, spy_sma, k),
                                     ranker, context)
            if candidate:
                by_day[day].append(candidate)
    return by_day


def daily_returns(stocks: dict[str, list[Bar]]) -> dict[str, dict[str, float]]:
    return {s: {b.day.isoformat(): b.close / a.close - 1 for a, b in zip(bars, bars[1:]) if a.close}
            for s, bars in stocks.items()}


def correlation(a: dict, b: dict, days: list[str], minimum: int = 40) -> float | None:
    pairs = [(a[d], b[d]) for d in days if d in a and d in b]
    if len(pairs) < minimum:
        return None
    n = len(pairs)
    ma = sum(x for x, _ in pairs) / n
    mb = sum(y for _, y in pairs) / n
    cov = sum((x - ma) * (y - mb) for x, y in pairs)
    va = sum((x - ma) ** 2 for x, _ in pairs)
    vb = sum((y - mb) ** 2 for _, y in pairs)
    return cov / math.sqrt(va * vb) if va and vb else None


def run_portfolio(stocks: dict[str, list[Bar]], spy: list[Bar], strategy: str, rule: ExitRule,
                  rules: PortfolioRules = PortfolioRules(), costs: Costs = Costs(),
                  start_equity: float = 100_000.0, enforce_halt: bool = True,
                  ranker: str | None = None, max_correlation: float | None = None,
                  correlation_days: int = 60, eligible=None,
                  candidates_by_day: dict | None = None) -> PortfolioResult:
    """enforce_halt=False keeps trading through the drawdown halt (for research over long
    periods); the day it would have fired is still recorded in halted_on.

    ranker: selection method when there are more signals than slots (see RANKERS).
    max_correlation: skip a signal whose 60-day return correlation with any held or
    already-chosen stock is above this. eligible(symbol, day): who may be bought that day.
    candidates_by_day: precomputed signals (precompute_candidates) to share across runs."""
    indicators = {s: Indicators.of(b) for s, b in stocks.items()}
    if candidates_by_day is None:
        candidates_by_day = precompute_candidates(stocks, spy, strategy, ranker, eligible, indicators)
    returns = daily_returns(stocks) if max_correlation is not None else {}
    index = {s: {bar.day.isoformat(): i for i, bar in enumerate(b)} for s, b in stocks.items()}
    spy_sma = sma([b.close for b in spy], 200)
    start = next((i for i, v in enumerate(spy_sma) if v is not None), len(spy))
    calendar = spy[start:]
    result = PortfolioResult(strategy, rule.name, calendar[0].day.isoformat() if calendar else "",
                             calendar[-1].day.isoformat() if calendar else "", start_equity)

    cash, peak, previous_equity = start_equity, start_equity, start_equity
    positions: dict[str, Position] = {}
    pending_exits: dict[str, str] = {}
    pending_entries: list = []
    halted = False

    def close(position: Position, price: float, reason: str, day: str, exit_index: int):
        nonlocal cash
        sell = costs.sell_price(price)
        per_share = sell - position.entry - costs.per_share_fees(sell)
        cash += position.qty * (sell - costs.per_share_fees(sell))
        result.trades.append(ClosedTrade(
            position.symbol, position.entry_day, day, position.qty, round(position.entry, 4),
            round(sell, 4), round(per_share * position.qty, 2), round(per_share / position.risk, 4),
            reason, exit_index - position.entry_index, reason == "stop" and price < position.stop))
        del positions[position.symbol]
        pending_exits.pop(position.symbol, None)

    for offset, spy_bar in enumerate(calendar):
        day = spy_bar.day.isoformat()

        # open: exits, then entries
        for symbol, reason in list(pending_exits.items()):
            i = index[symbol].get(day)
            if i is not None and symbol in positions:
                close(positions[symbol], stocks[symbol][i].open, reason, day, i)
        for candidate, qty in pending_entries:
            i = index[candidate.symbol].get(day)
            if i is None:
                continue
            entry = costs.buy_price(stocks[candidate.symbol][i].open)
            risk = candidate.risk
            if entry <= candidate.stop:
                result.skipped_gap_entries += 1
                continue
            qty = min(qty, math.floor(cash / entry))
            if qty < 1:
                continue
            cash -= qty * entry
            positions[candidate.symbol] = Position(
                candidate.symbol, qty, entry, day, i, candidate.stop,
                entry + rule.reward_r * risk if rule.reward_r else None, risk, stocks[candidate.symbol][i].close)
        pending_entries = []

        # during the day: stops and targets
        for symbol, position in list(positions.items()):
            i = index[symbol].get(day)
            if i is None:
                continue
            hit = intraday_exit(stocks[symbol][i], position.stop if rule.use_stop else None, position.target)
            if hit:
                close(position, hit[0], hit[1], day, i)

        # a stock whose data has ended (acquired, delisted): sold at its last close
        for symbol, position in list(positions.items()):
            if index[symbol].get(day) is None and stocks[symbol][-1].day.isoformat() < day:
                close(position, stocks[symbol][-1].close, "data end", stocks[symbol][-1].day.isoformat(),
                      len(stocks[symbol]) - 1)

        # close: mark to market
        for symbol, position in positions.items():
            i = index[symbol].get(day)
            if i is not None:
                position.last_price = stocks[symbol][i].close
        gross = sum(p.qty * p.last_price for p in positions.values())
        equity = cash + gross
        peak = max(peak, equity)
        result.equity.append((day, round(equity, 2), round(gross, 2)))

        # night: exits for tomorrow's open
        for symbol, position in positions.items():
            i = index[symbol].get(day)
            if i is None or symbol in pending_exits:
                continue
            why = close_exit(rule, stocks[symbol], indicators[symbol], i, held_days=i - position.entry_index + 1)
            if why:
                pending_exits[symbol] = why

        # night: entries for tomorrow's open
        block = "drawdown halt" if halted else entry_block(rules, equity, previous_equity, peak)
        if block and block.startswith("drawdown"):
            if result.halted_on is None:
                result.halted_on = day
            if enforce_halt:
                halted, block = True, "drawdown halt"
            else:
                block = entry_block(PortfolioRules(daily_loss_limit=rules.daily_loss_limit, max_drawdown=1.0),
                                    equity, previous_equity, peak)
        if block:
            result.blocked_days["drawdown halt" if halted else "daily loss"] += 1
        elif offset + 1 < len(calendar):
            candidates = sorted((c for c in candidates_by_day.get(day, ()) if c.symbol not in positions),
                                key=lambda c: (c.rank, c.symbol))
            result.signals_seen += len(candidates)
            # the window reaches back into the warm-up period, so the cap works from day one
            k = start + offset
            window = [b.day.isoformat() for b in spy[max(0, k - correlation_days + 1): k + 1]]
            chosen = list(positions)
            slots = rules.max_positions - len(positions)
            planned_gross, planned_cash = gross, cash
            for candidate in candidates:
                if slots <= 0:
                    break
                if max_correlation is not None and any(
                        (c := correlation(returns[candidate.symbol], returns[other], window)) is not None
                        and c > max_correlation for other in chosen):
                    result.skipped_correlated += 1
                    continue
                qty = position_size(rules, equity, planned_cash, planned_gross, candidate.close,
                                    candidate.close - candidate.stop)
                if qty < 1:
                    continue
                pending_entries.append((candidate, qty))
                chosen.append(candidate.symbol)
                result.signals_taken += 1
                slots -= 1
                planned_gross += qty * candidate.close
                planned_cash -= qty * costs.buy_price(candidate.close)
        previous_equity = equity

    result.open_positions = list(positions.values())
    return result

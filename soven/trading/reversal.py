"""
Morning reversal day-trading research (1-minute bars, research only, no orders).

The setup follows the checklist Riley Coleman describes in his videos, written
as objective rules so a computer can test it:

1. Levels, marked before the open: yesterday's high and low, the premarket high
   and low, and swing highs/lows on the 15-minute chart of the last 5 sessions.
2. Price runs into a level fast: a fair value gap (FVG) on the 5-minute chart in
   the 30 minutes before it reaches the level.
3. Not a runaway day: the market is less than 2% from yesterday's close.
4. 1-minute trigger: a break of structure. After the low (high) is made, a
   1-minute close above the last lower high (below the last higher low).
5. Optional: volume climax into the extreme.

Entry at the next bar's open, stop just past the extreme, fixed 3R target (his
beginner rule), out by 15:55 at the latest. Only signals from 9:35 to 11:00 ET;
at most one trade a day. A stop and target in the same bar count as the stop.

The account simulation sizes trades for a small account ($40 by default):
- cash: whole account at most, fractional shares, long only (shorting needs a
  margin account), at most 3 day trades in 5 sessions (pattern day trader rule)
- ideal 10% risk: what the same trades would do if leverage were unlimited
- MNQ: one micro Nasdaq futures contract (about 2 x 41 dollars per QQQ dollar),
  skipped when its risk is more than a quarter of the account

    python -m soven.trading.reversal fetch QQQ SPY --start 2018-01-01 --out data/minute
    python -m soven.trading.reversal backtest data/minute/QQQ.csv data/minute/SPY.csv \
        --account 40 --out reversal.md --json reversal.json

Nothing here talks to the trading API: it only reads market data.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

OPEN, LAST_BAR = time(9, 30), time(16, 0)
PREMARKET = time(4, 0)
SPLIT = "2023-01-01"            # out-of-sample starts here; rules were fixed before any run
ATR_DAYS = 14
SWING_SESSIONS = 5
MNQ_PER_QQQ_DOLLAR = 2 * 41      # MNQ is $2 per point; NQ is roughly 41 x QQQ
MNQ_FEES = 1.50                  # round trip, per contract, approximate


@dataclass(frozen=True, slots=True)
class Minute:
    t: datetime
    o: float
    h: float
    l: float
    c: float
    v: float


@dataclass
class Day:
    day: date
    pre: list[Minute]
    reg: list[Minute]


@dataclass(frozen=True)
class Rules:
    name: str = "base"
    sides: tuple = ("long", "short")
    tol_atr: float = 0.10          # a level is a zone this wide either side
    break_atr: float = 0.25        # the zone has failed once price goes this far through
    need_fvg: bool = True
    fvg_lookback: int = 6          # 5-minute bars before the touch
    need_bos: bool = True          # False: any candle closing back in the trade's direction
    need_volume: bool = False
    entry: str = "next_open"       # or "pullback": limit halfway back to the extreme
    target: str = "3R"             # "2R", "3R" or "fib50"
    window_start: time = time(9, 35)
    window_end: time = time(11, 0)
    exit_time: time = time(15, 55)
    max_day_move: float = 0.02     # skip when the market is this far from yesterday's close
    max_armed_bars: int = 45
    min_risk_atr: float = 0.03
    max_risk_atr: float = 0.5
    slippage: float = 0.01         # per side, in dollars


VARIANTS = [
    Rules(),
    Rules(name="long only", sides=("long",)),
    Rules(name="no FVG", need_fvg=False),
    Rules(name="no BOS (reversal candle)", need_bos=False),
    Rules(name="touch only (no FVG, no BOS)", need_fvg=False, need_bos=False),
    Rules(name="+ volume climax", need_volume=True),
    Rules(name="pullback entry", entry="pullback"),
    Rules(name="2R target", target="2R"),
    Rules(name="50% retrace target", target="fib50"),
    Rules(name="no big-day filter", max_day_move=1.0),
]


@dataclass
class Trade:
    day: str
    side: str
    level: str
    entry_time: str
    exit_time: str
    entry: float
    stop: float
    target: float
    exit: float
    reason: str        # target, stop, time
    r: float           # after slippage
    risk_pct: float    # stop distance as a fraction of the entry price
    risk_atr: float


# ---------------------------------------------------------------- data

def iter_days(path: str | Path):
    """Yield one Day at a time from a 1-minute CSV (premarket kept, after-hours dropped)."""
    with open(path, newline="") as handle:
        reader = csv.reader(handle)
        header = [h.strip().lower() for h in next(reader)]
        col = {name: header.index(name) for name in ("time", "open", "high", "low", "close", "volume")}
        current, pre, reg = None, [], []
        for row in reader:
            when = datetime.fromisoformat(row[col["time"]].replace("Z", "+00:00"))
            clock = when.time()
            if clock < PREMARKET or clock >= LAST_BAR:
                continue
            if when.date() != current:
                if current is not None and reg:
                    yield Day(current, pre, reg)
                current, pre, reg = when.date(), [], []
            bar = Minute(when, float(row[col["open"]]), float(row[col["high"]]), float(row[col["low"]]),
                         float(row[col["close"]]), float(row[col["volume"]]))
            (pre if clock < OPEN else reg).append(bar)
        if current is not None and reg:
            yield Day(current, pre, reg)


def aggregate(bars: list[Minute], minutes: int) -> list[tuple[int, Minute]]:
    """Group regular-session bars into N-minute bars: (index of the last 1-minute bar, bar)."""
    groups: dict[int, list[int]] = {}
    for i, bar in enumerate(bars):
        slot = ((bar.t.hour * 60 + bar.t.minute) - (9 * 60 + 30)) // minutes
        groups.setdefault(slot, []).append(i)
    out = []
    for slot in sorted(groups):
        idx = groups[slot]
        chunk = [bars[i] for i in idx]
        out.append((idx[-1], Minute(chunk[0].t, chunk[0].o, max(b.h for b in chunk), min(b.l for b in chunk),
                                    chunk[-1].c, sum(b.v for b in chunk))))
    return out


def swing_points(bars: list[Minute], width: int = 2) -> tuple[list[float], list[float]]:
    highs, lows = [], []
    for k in range(width, len(bars) - width):
        around = bars[k - width:k] + bars[k + 1:k + width + 1]
        if all(bars[k].h > b.h for b in around):
            highs.append(bars[k].h)
        if all(bars[k].l < b.l for b in around):
            lows.append(bars[k].l)
    return highs, lows


@dataclass
class History:
    """What is known before today's open."""
    daily: deque = field(default_factory=lambda: deque(maxlen=ATR_DAYS + 1))   # (high, low, close)
    fifteen: deque = field(default_factory=lambda: deque(maxlen=SWING_SESSIONS))

    def ready(self) -> bool:
        return len(self.daily) > ATR_DAYS

    def atr(self) -> float:
        rows = list(self.daily)
        ranges = [max(h, pc) - min(l, pc) for (h, l, _), (_, _, pc) in zip(rows[1:], rows[:-1])]
        return sum(ranges) / len(ranges)

    def add(self, day: Day):
        self.daily.append((max(b.h for b in day.reg), min(b.l for b in day.reg), day.reg[-1].c))
        self.fifteen.append([bar for _, bar in aggregate(day.reg, 15)])


def levels_for(history: History, day: Day) -> list[tuple[str, float]]:
    high, low, _ = history.daily[-1]
    levels = [("prior day high", high), ("prior day low", low)]
    if day.pre:
        levels += [("premarket high", max(b.h for b in day.pre)), ("premarket low", min(b.l for b in day.pre))]
    bars15 = [bar for session in history.fifteen for bar in session]
    highs, lows = swing_points(bars15)
    levels += [("15m swing high", h) for h in highs] + [("15m swing low", l) for l in lows]
    return levels


# ---------------------------------------------------------------- the setup

def has_fvg(five: list[tuple[int, Minute]], i: int, lookback: int, side: str) -> bool:
    """A 5-minute fair value gap among the last `lookback` 5-minute bars finished by minute i."""
    done = [bar for last, bar in five if last <= i]
    recent = range(max(2, len(done) - lookback), len(done))
    if side == "long":       # fast drop: a bar's high is below the low two bars earlier
        return any(done[k].h < done[k - 2].l for k in recent)
    return any(done[k].l > done[k - 2].h for k in recent)


def structure_level(bars: list[Minute], extreme: int, side: str) -> float | None:
    """The last lower high before a low (or higher low before a high) on the 1-minute chart."""
    for j in range(extreme - 1, max(1, extreme - 30), -1):
        if j + 2 > len(bars) - 1:
            continue
        around = bars[j - 2:j] + bars[j + 1:j + 3]
        if side == "long" and all(bars[j].h > b.h for b in around):
            return bars[j].h
        if side == "short" and all(bars[j].l < b.l for b in around):
            return bars[j].l
    if extreme < 1:
        return None
    window = bars[max(0, extreme - 3):extreme]
    return max(b.h for b in window) if side == "long" else min(b.l for b in window)


def volume_climax(bars: list[Minute], extreme: int) -> bool:
    if extreme < 20:
        return False
    recent = max(b.v for b in bars[extreme - 9:extreme + 1])
    before = statistics.median(b.v for b in bars[max(0, extreme - 60):extreme - 9])
    return before > 0 and recent >= 2 * before


@dataclass
class Setup:
    level_name: str
    level: float
    side: str
    armed: int
    extreme: int
    dead: bool = False


def find_trade(day: Day, history: History, rules: Rules) -> Trade | None:
    bars = day.reg
    atr = history.atr()
    prior_close = history.daily[-1][2]
    tol, through = rules.tol_atr * atr, rules.break_atr * atr
    five = aggregate(bars, 5)
    levels = levels_for(history, day)
    # sides each level can be traded from: price must come into it from the other side
    seen_above = {name_value: False for name_value in levels}
    seen_below = {name_value: False for name_value in levels}
    setups: list[Setup] = []
    used: set = set()

    for i, bar in enumerate(bars):
        if bar.t.time() > rules.window_end:
            break
        # 1. update open setups (extremes, failure, trigger)
        for s in setups:
            if s.dead:
                continue
            long = s.side == "long"
            if (bar.l < bars[s.extreme].l) if long else (bar.h > bars[s.extreme].h):
                s.extreme = i
            failed = bars[s.extreme].l < s.level - through if long else bars[s.extreme].h > s.level + through
            if failed or i - s.armed > rules.max_armed_bars:
                s.dead = True
                continue
            if i <= s.extreme or bar.t.time() < rules.window_start:
                continue
            if rules.need_bos:
                ref = structure_level(bars[:i + 1], s.extreme, s.side)
                trigger = ref is not None and (bar.c > ref if long else bar.c < ref)
            else:
                trigger = bar.c > bar.o if long else bar.c < bar.o
            if not trigger:
                continue
            if rules.need_volume and not volume_climax(bars, s.extreme):
                continue
            if abs(bar.c / prior_close - 1) > rules.max_day_move:
                s.dead = True           # runaway day: stay out of its way
                continue
            trade = enter(day, bars, i, s, atr, rules)
            if trade:
                return trade
            s.dead = True
        # 2. arm new setups when price reaches a level from the other side
        for key in levels:
            name, level = key
            if i > 0:
                seen_above[key] |= bars[i - 1].l > level + tol
                seen_below[key] |= bars[i - 1].h < level - tol
            for side in rules.sides:
                if (key, side) in used:
                    continue
                reached = (seen_above[key] and bar.l <= level + tol) if side == "long" else \
                          (seen_below[key] and bar.h >= level - tol)
                if not reached:
                    continue
                used.add((key, side))
                if rules.need_fvg and not has_fvg(five, i, rules.fvg_lookback, side):
                    continue
                setups.append(Setup(name, level, side, i, i))
    return None


def enter(day: Day, bars: list[Minute], i: int, s: Setup, atr: float, rules: Rules) -> Trade | None:
    long = s.side == "long"
    sign = 1 if long else -1
    extreme = bars[s.extreme].l if long else bars[s.extreme].h
    buffer = max(0.02, 0.02 * atr)
    stop = extreme - sign * buffer
    if i + 1 >= len(bars):
        return None
    if rules.entry == "pullback":
        limit = (bars[i].c + extreme) / 2
        fill = None
        for k in range(i + 1, min(i + 16, len(bars))):
            if (bars[k].l <= stop) if long else (bars[k].h >= stop):
                return None             # stopped before the pullback filled: no trade
            if (bars[k].l < limit) if long else (bars[k].h > limit):
                fill = k
                break
        if fill is None:
            return None
        start, entry = fill, limit
    else:
        start, entry = i + 1, bars[i + 1].o + sign * rules.slippage
    risk = (entry - stop) * sign
    if not (rules.min_risk_atr * atr <= risk <= rules.max_risk_atr * atr):
        return None
    if rules.target == "fib50":
        lookback = bars[max(0, s.extreme - 60):s.extreme + 1]
        swing = max(b.h for b in lookback) if long else min(b.l for b in lookback)
        target = extreme + 0.5 * (swing - extreme)
        if (target - entry) * sign < 1.5 * risk:
            return None
    else:
        target = entry + sign * risk * float(rules.target.rstrip("R"))

    exit_price, reason, when = None, "time", bars[-1].t
    for k in range(start, len(bars)):
        bar = bars[k]
        if (bar.l <= stop) if long else (bar.h >= stop):
            gapped = (bar.o < stop) if long else (bar.o > stop)
            exit_price, reason, when = (bar.o if gapped and k > start else stop), "stop", bar.t
            break
        # a pullback fill bar can stop us out but cannot also reach the target
        if (k > start or rules.entry != "pullback") and ((bar.h >= target) if long else (bar.l <= target)):
            exit_price, reason, when = target, "target", bar.t
            break
        if bar.t.time() >= rules.exit_time:
            exit_price, when = bar.c, bar.t
            break
    if exit_price is None:
        exit_price = bars[-1].c
    exit_price -= sign * rules.slippage
    r = (exit_price - entry) * sign / risk
    return Trade(day.day.isoformat(), s.side, s.level_name, bars[start].t.strftime("%H:%M"),
                 when.strftime("%H:%M"), round(entry, 4), round(stop, 4), round(target, 4),
                 round(exit_price, 4), reason, round(r, 4), round(risk / entry, 6), round(risk / atr, 4))


def random_trades(day: Day, history: History, rng: random.Random, sides: tuple, risk_atr: float,
                  rules: Rules) -> Trade | None:
    """Baseline: a random minute in the same window, random side, the same typical stop and 3R."""
    bars = day.reg
    atr = history.atr()
    window = [i for i, b in enumerate(bars) if rules.window_start <= b.t.time() <= rules.window_end]
    if len(window) < 2:
        return None
    i = rng.choice(window[:-1])
    side = rng.choice(sides)
    sign = 1 if side == "long" else -1
    entry = bars[i + 1].o + sign * rules.slippage
    risk = risk_atr * atr
    fake = Setup("random", entry, side, i, i)
    stop = entry - sign * risk
    target = entry + sign * 3 * risk
    exit_price, reason, when = None, "time", bars[-1].t
    for bar in bars[i + 1:]:
        if (bar.l <= stop) if side == "long" else (bar.h >= stop):
            exit_price, reason, when = stop, "stop", bar.t
            break
        if (bar.h >= target) if side == "long" else (bar.l <= target):
            exit_price, reason, when = target, "target", bar.t
            break
        if bar.t.time() >= rules.exit_time:
            exit_price, when = bar.c, bar.t
            break
    if exit_price is None:
        exit_price = bars[-1].c
    exit_price -= sign * rules.slippage
    return Trade(day.day.isoformat(), side, fake.level_name, bars[i + 1].t.strftime("%H:%M"),
                 when.strftime("%H:%M"), round(entry, 4), round(stop, 4), round(target, 4),
                 round(exit_price, 4), reason, round((exit_price - entry) * sign / risk, 4),
                 round(risk / entry, 6), round(risk_atr, 4))


# ---------------------------------------------------------------- results

def stats(trades: list[Trade]) -> dict:
    n = len(trades)
    if not n:
        return {"trades": 0, "win_rate": 0.0, "target_rate": 0.0, "avg_r": 0.0, "t": 0.0,
                "profit_factor": 0.0, "total_r": 0.0, "max_dd_r": 0.0}
    rs = [t.r for t in trades]
    mean = sum(rs) / n
    sd = statistics.stdev(rs) if n > 1 else 0.0
    gains, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    equity = peak = dd = 0.0
    for r in rs:
        equity += r
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    return {"trades": n, "win_rate": round(sum(r > 0 for r in rs) / n, 4),
            "target_rate": round(sum(t.reason == "target" for t in trades) / n, 4),
            "avg_r": round(mean, 4), "t": round(mean / (sd / math.sqrt(n)), 2) if sd else 0.0,
            "profit_factor": round(gains / losses, 3) if losses else 999.0,
            "total_r": round(sum(rs), 2), "max_dd_r": round(dd, 2)}


def account(trades: list[Trade], days: list[str], start: float = 40.0, mode: str = "cash",
            risk_pct: float = 0.10, pdt: bool = True) -> dict:
    """Replay trades on a small account. mode: cash, ideal or mnq."""
    equity, peak, max_dd = start, start, 0.0
    taken, skipped_pdt, skipped_other = 0, 0, 0
    position = {d: n for n, d in enumerate(days)}
    recent: deque = deque()
    for t in trades:
        if equity <= 1:
            skipped_other += 1
            continue
        if mode == "cash" and t.side == "short":
            skipped_other += 1          # a cash account cannot short
            continue
        n = position.get(t.day, 0)
        while recent and recent[0] <= n - 5:
            recent.popleft()
        if pdt and len(recent) >= 3:
            skipped_pdt += 1
            continue
        if mode == "mnq":
            risk_dollars = t.risk_pct * t.entry * MNQ_PER_QQQ_DOLLAR + MNQ_FEES
            if risk_dollars > 0.25 * equity:
                skipped_other += 1
                continue
            pnl = t.r * t.risk_pct * t.entry * MNQ_PER_QQQ_DOLLAR - MNQ_FEES
        else:
            notional = risk_pct * equity / t.risk_pct
            if mode == "cash":
                notional = min(notional, equity)
            pnl = notional * t.risk_pct * t.r
        equity += pnl
        taken += 1
        recent.append(n)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak else 0.0)
    return {"mode": mode, "start": start, "end": round(equity, 2), "return_pct": round(100 * (equity / start - 1), 1),
            "trades_taken": taken, "skipped_pdt": skipped_pdt, "skipped_other": skipped_other,
            "max_drawdown_pct": round(100 * max_dd, 1)}


def run_symbol(path: str | Path, variants=VARIANTS, seeds: int = 20) -> dict:
    history = History()
    trades: dict[str, list[Trade]] = {r.name: [] for r in variants}
    days_seen: list[Day] = []
    all_days: list[str] = []
    for day in iter_days(path):
        if len(day.reg) < 300:          # half days and broken sessions
            history.add(day)
            continue
        if history.ready():
            all_days.append(day.day.isoformat())
            for rules in variants:
                trade = find_trade(day, history, rules)
                if trade:
                    trades[rules.name].append(trade)
            days_seen.append((day, (list(history.daily), list(history.fifteen))))
        history.add(day)

    base = trades[variants[0].name]
    risk_atr = statistics.median(t.risk_atr for t in base) if base else 0.15
    rng = random.Random(7)
    randoms: list[Trade] = []
    for _ in range(seeds):
        for day, (daily, fifteen) in days_seen:
            h = History()
            h.daily.extend(daily)
            h.fifteen.extend(fifteen)
            trade = random_trades(day, h, rng, ("long", "short"), risk_atr, variants[0])
            if trade:
                randoms.append(trade)

    def split(ts):
        return {"all": stats(ts), "in_sample": stats([t for t in ts if t.day < SPLIT]),
                "out_of_sample": stats([t for t in ts if t.day >= SPLIT])}

    result = {"symbol": Path(path).stem, "days": len(all_days),
              "first_day": all_days[0] if all_days else "", "last_day": all_days[-1] if all_days else "",
              "random_baseline": split(randoms) | {"seeds": seeds, "risk_atr": round(risk_atr, 3)},
              "variants": {}}
    for rules in variants:
        ts = trades[rules.name]
        years = sorted({t.day[:4] for t in ts})
        result["variants"][rules.name] = split(ts) | {
            "by_year": {y: stats([t for t in ts if t.day[:4] == y]) for y in years},
            "by_side": {s: stats([t for t in ts if t.side == s]) for s in ("long", "short")},
            "median_risk_pct": round(statistics.median(t.risk_pct for t in ts) * 100, 3) if ts else 0.0,
            "trades_list": [asdict(t) for t in ts],
        }
    result["_days"] = all_days
    result["_trades"] = trades
    return result


def accounts_for(result: dict, start: float) -> dict:
    out = {}
    for name, ts in result["_trades"].items():
        oos = [t for t in ts if t.day >= SPLIT]
        oos_days = [d for d in result["_days"] if d >= SPLIT]
        out[name] = {
            "cash, long only": account(oos, oos_days, start, "cash"),
            "ideal 10% risk (unlimited leverage)": account(oos, oos_days, start, "ideal"),
        }
        if result["symbol"].upper() == "QQQ":
            out[name]["1 MNQ contract"] = account(oos, oos_days, start, "mnq")
    return out


def markdown(results: list[dict], start: float) -> str:
    lines = ["# Morning reversal research (Riley Coleman style)", "",
             f"Rules fixed before the first run. In-sample before {SPLIT}, out-of-sample from {SPLIT}.",
             "R = result in multiples of the planned risk, after $0.01 slippage each side. "
             "At a 3R target the setup needs to win more than 25% of trades to make money.", ""]
    for res in results:
        lines += [f"## {res['symbol']}  ({res['days']} sessions, {res['first_day']} to {res['last_day']})", "",
                  "| rules | trades | win % | hit target % | avg R | t | PF | IS avg R | OOS trades | OOS avg R | OOS t |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        rows = list(res["variants"].items()) + [("random entries (baseline)", res["random_baseline"])]
        for name, v in rows:
            a, i, o = v["all"], v["in_sample"], v["out_of_sample"]
            lines.append(f"| {name} | {a['trades']} | {a['win_rate']:.0%} | {a['target_rate']:.0%} | "
                         f"{a['avg_r']:+.3f} | {a['t']:.1f} | {a['profit_factor']:.2f} | {i['avg_r']:+.3f} | "
                         f"{o['trades']} | {o['avg_r']:+.3f} | {o['t']:.1f} |")
        base = res["variants"][VARIANTS[0].name]
        lines += ["", f"Base rules by year (avg R / trades): " + ", ".join(
            f"{y} {s['avg_r']:+.2f}/{s['trades']}" for y, s in base["by_year"].items()),
            f"Base rules by side: " + ", ".join(f"{s} {v['avg_r']:+.3f}R over {v['trades']}"
                                                 for s, v in base["by_side"].items()),
            f"Median stop distance: {base['median_risk_pct']:.2f}% of price.", ""]
        lines += [f"### ${start:.0f} account, out-of-sample only", "",
                  "| rules | account | trades | skipped (3 per 5 days) | end | return | worst drawdown |",
                  "|---|---|---|---|---|---|---|"]
        for name, modes in res["accounts"].items():
            for mode, a in modes.items():
                lines.append(f"| {name} | {mode} | {a['trades_taken']} | {a['skipped_pdt']} | "
                             f"${a['end']:.2f} | {a['return_pct']:+.1f}% | {a['max_drawdown_pct']:.1f}% |")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- fetching

def fetch(symbols: list[str], start: date, out: str, end: datetime | None = None) -> None:
    from soven.trading.alpaca import Alpaca   # only needed here; keeps the backtest offline
    client = Alpaca()
    end = end or datetime.now(timezone.utc) - timedelta(minutes=20)
    for symbol in symbols:
        path = Path(out) / f"{symbol}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with open(path, "w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time", "open", "high", "low", "close", "volume"])
            cursor = datetime.combine(start, time(0), timezone.utc)
            while cursor < end:
                stop = min(cursor + timedelta(days=60), end)
                for bar in client.bars(symbol, cursor, stop, timeframe="1Min", regular_hours_only=False):
                    if PREMARKET <= bar.time.time() < LAST_BAR:
                        writer.writerow([bar.time.isoformat(), bar.open, bar.high, bar.low, bar.close, bar.volume])
                        count += 1
                cursor = stop
        print(f"{symbol}: {count} one-minute bars -> {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Morning reversal research on 1-minute bars (no orders).")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("symbols", nargs="+")
    f.add_argument("--start", default="2018-01-01")
    f.add_argument("--out", default="data/minute")
    b = sub.add_parser("backtest")
    b.add_argument("csv", nargs="+")
    b.add_argument("--account", type=float, default=40.0)
    b.add_argument("--seeds", type=int, default=20)
    b.add_argument("--out", help="Markdown report")
    b.add_argument("--json", help="Full results")
    args = parser.parse_args(argv)

    if args.command == "fetch":
        fetch([s.upper() for s in args.symbols], date.fromisoformat(args.start), args.out)
        return
    results = []
    for path in args.csv:
        res = run_symbol(path, seeds=args.seeds)
        res["accounts"] = accounts_for(res, args.account)
        results.append(res)
        print(f"{res['symbol']}: done")
    report = markdown(results, args.account)
    print(report)
    if args.out:
        Path(args.out).write_text(report)
    if args.json:
        clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]
        Path(args.json).write_text(json.dumps(clean, indent=1))


if __name__ == "__main__":
    main()

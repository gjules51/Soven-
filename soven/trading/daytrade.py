"""
Day-trading strategy lab on 1-minute bars (research only, no orders).

Tests published day-trading rules one by one and combined, on the same data,
costs and out-of-sample split, then replays them on a small cash account.

Strategies (rules fixed before the first run):
- orb:        5-minute opening range breakout (Zarattini & Aziz 2023). The first
              5-minute candle's direction is the trade; stop at its other end,
              target 10R, otherwise out at the close.
- vwap:       VWAP trend (Zarattini & Aziz 2023). Long while the 1-minute close is
              above the session VWAP, short below; flat at the close.
- noise:      noise-area momentum (Zarattini, Aziz & Barbon 2024). Checked every
              half hour from 10:00: enter when price leaves the band
              open/prior close +- the average move to that minute over 14 days;
              exit when price falls back past max(band, VWAP); out at the close.
- reversal:   the Riley Coleman style morning reversal (soven/trading/reversal.py).
- confluence: noise-area entry only when the ORB direction and VWAP agree; same exit.
- blend:      a third of the money in each of orb, vwap and noise.
Baselines: hold from 9:31 to the close (long), and a coin-flip direction at 9:35
with the ORB stop and target.

Each strategy also runs long-only: a cash account under $2,000 cannot short.
The small-account replay uses the whole account in each trade with fractional
shares, long only, and at most one round trip a day (sale proceeds settle the
next business day, so a second same-day trade would use unsettled cash).

    python -m soven.trading.daytrade data/minute/QQQ.csv data/minute/SPY.csv --account 40 \
        --out daytrade.md --json daytrade.json
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from soven.trading import reversal

MINUTES = 390
SPLIT = reversal.SPLIT
NOISE_DAYS = 14
SLIPPAGE = 0.01          # dollars per share per side


@dataclass
class Arrays:
    """One session on a fixed 390-minute grid (missing minutes carry the last close)."""
    day: str
    o: list
    h: list
    l: list
    c: list
    v: list


def to_arrays(day: reversal.Day) -> Arrays:
    o, h, l, c, v = ([None] * MINUTES for _ in range(5))
    for bar in day.reg:
        k = bar.t.hour * 60 + bar.t.minute - 570
        if 0 <= k < MINUTES:
            o[k], h[k], l[k], c[k], v[k] = bar.o, bar.h, bar.l, bar.c, bar.v
    last = day.reg[0].o
    for k in range(MINUTES):
        if c[k] is None:
            o[k] = h[k] = l[k] = c[k] = last
            v[k] = 0.0
        last = c[k]
    return Arrays(day.day.isoformat(), o, h, l, c, v)


def vwap_path(a: Arrays) -> list[float]:
    out, pv, vol = [], 0.0, 0.0
    for k in range(MINUTES):
        typical = (a.h[k] + a.l[k] + a.c[k]) / 3
        pv += typical * a.v[k]
        vol += a.v[k]
        out.append(pv / vol if vol else typical)
    return out


@dataclass
class Context:
    prior_close: float
    sigma: list | None              # average |close/open - 1| to each minute, last 14 days
    rev_history: reversal.History
    day: reversal.Day


# a trade: (side, entry price, exit price, entry minute, exit minute)

def stop_target_exit(a: Arrays, side: int, start: int, stop: float, target: float | None):
    for k in range(start, MINUTES):
        if (a.l[k] <= stop) if side > 0 else (a.h[k] >= stop):
            gapped = (a.o[k] < stop) if side > 0 else (a.o[k] > stop)
            return (a.o[k] if gapped and k > start else stop), k
        if target is not None and ((a.h[k] >= target) if side > 0 else (a.l[k] <= target)):
            return target, k
    return a.c[-1], MINUTES - 1


def orb(a: Arrays, ctx: Context, long_only=False, side_override=None):
    first_open, first_close = a.o[0], a.c[4]
    if side_override is None and first_close == first_open:
        return []
    side = side_override or (1 if first_close > first_open else -1)
    if long_only and side < 0:
        return []
    entry = a.o[5]
    stop = min(a.l[:5]) if side > 0 else max(a.h[:5])
    risk = (entry - stop) * side
    if risk <= 0:
        return []
    exit_price, k = stop_target_exit(a, side, 5, stop, entry + side * 10 * risk)
    return [(side, entry, exit_price, 5, k)]


def vwap_trend(a: Arrays, ctx: Context, long_only=False):
    vw = vwap_path(a)
    trades, pos, entry, since = [], 0, 0.0, 0
    for k in range(MINUTES - 1):
        want = 1 if a.c[k] > vw[k] else (0 if long_only else -1)
        if want != pos:
            price = a.o[k + 1]
            if pos:
                trades.append((pos, entry, price, since, k + 1))
            pos, entry, since = want, price, k + 1
    if pos:
        trades.append((pos, entry, a.c[-1], since, MINUTES - 1))
    return trades


def decision_minutes():
    return [k for k in range(30, MINUTES) if (570 + k) % 30 == 0]


def noise(a: Arrays, ctx: Context, long_only=False, require=None):
    if ctx.sigma is None:
        return []
    vw = vwap_path(a)
    upper_base, lower_base = max(a.o[0], ctx.prior_close), min(a.o[0], ctx.prior_close)
    trades, pos, entry, since = [], 0, 0.0, 0
    for k in decision_minutes():
        j = k - 1                              # the last finished minute
        price = a.c[j]
        ub, lb = upper_base * (1 + ctx.sigma[j]), lower_base * (1 - ctx.sigma[j])
        if pos > 0 and price < max(ub, vw[j]) or pos < 0 and price > min(lb, vw[j]):
            trades.append((pos, entry, a.o[k], since, k))
            pos = 0
        if pos == 0:
            want = 1 if price > ub else (-1 if price < lb else 0)
            if want and require is not None and not require(want, j, price, vw[j]):
                want = 0
            if want and not (long_only and want < 0):
                pos, entry, since = want, a.o[k], k
    if pos:
        trades.append((pos, entry, a.c[-1], since, MINUTES - 1))
    return trades


def confluence(a: Arrays, ctx: Context, long_only=False):
    orb_side = 0 if a.c[4] == a.o[0] else (1 if a.c[4] > a.o[0] else -1)
    agree = lambda side, j, price, vwap: side == orb_side and (price > vwap if side > 0 else price < vwap)
    return noise(a, ctx, long_only, require=agree)


def riley(a: Arrays, ctx: Context, long_only=False):
    rules = reversal.Rules(sides=("long",) if long_only else ("long", "short"))
    t = reversal.find_trade(ctx.day, ctx.rev_history, rules)
    if t is None:
        return []
    side = 1 if t.side == "long" else -1
    # find_trade already took slippage off; add it back so costs are charged once, here
    return [(side, t.entry - side * SLIPPAGE, t.exit + side * SLIPPAGE, 0, 0)]


def hold(a: Arrays, ctx: Context, long_only=False):
    return [(1, a.o[1], a.c[-1], 1, MINUTES - 1)]


STRATEGIES = {
    "orb": orb, "vwap": vwap_trend, "noise": noise, "reversal": riley, "confluence": confluence,
}


def trade_return(trade) -> float:
    side, entry, exit_price = trade[0], trade[1], trade[2]
    return side * (exit_price - entry) / entry - 2 * SLIPPAGE / entry


# ---------------------------------------------------------------- running

@dataclass
class DayResult:
    day: str
    ret: float                 # whole day, 1x money, after costs
    trades: int
    first: float | None        # the first trade alone (what a cash account can do)


def run_symbol(path, seeds: int = 5) -> dict:
    rev_history = reversal.History()
    moves: deque = deque(maxlen=NOISE_DAYS)
    prior_close = None
    names = [f"{n}{suffix}" for n in list(STRATEGIES) + ["blend"] for suffix in ("", " long only")]
    results: dict[str, list[DayResult]] = {n: [] for n in names}
    results["hold (long, 9:31 to close)"] = []
    results["coin-flip ORB"] = []
    rng = random.Random(11)

    for day in reversal.iter_days(path):
        if len(day.reg) < 300:
            rev_history.add(day)
            prior_close = day.reg[-1].c
            continue
        a = to_arrays(day)
        if rev_history.ready() and prior_close and len(moves) == NOISE_DAYS:
            sigma = [sum(m[k] for m in moves) / NOISE_DAYS for k in range(MINUTES)]
            ctx = Context(prior_close, sigma, rev_history, day)
            per = {}
            for name, fn in STRATEGIES.items():
                for long_only, suffix in ((False, ""), (True, " long only")):
                    trades = fn(a, ctx, long_only)
                    per[name + suffix] = trades
                    results[name + suffix].append(summarise(a.day, trades))
            for suffix in ("", " long only"):
                parts = [results[n + suffix][-1] for n in ("orb", "vwap", "noise")]
                results["blend" + suffix].append(DayResult(
                    a.day, sum(p.ret for p in parts) / 3, sum(p.trades for p in parts), None))
            results["hold (long, 9:31 to close)"].append(summarise(a.day, hold(a, ctx)))
            flips = [orb(a, ctx, side_override=rng.choice((1, -1))) for _ in range(seeds)]
            results["coin-flip ORB"].append(DayResult(
                a.day, sum(summarise(a.day, f).ret for f in flips) / seeds,
                sum(len(f) for f in flips) / seeds, None))
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(MINUTES)])
        rev_history.add(day)
        prior_close = day.reg[-1].c

    return {"symbol": Path(path).stem, "results": results}


def summarise(day: str, trades) -> DayResult:
    rets = [trade_return(t) for t in trades]
    return DayResult(day, sum(rets), len(trades), rets[0] if rets else None)


def metrics(days: list[DayResult]) -> dict:
    n = len(days)
    if not n:
        return {}
    rets = [d.ret for d in days]
    mean = sum(rets) / n
    sd = statistics.pstdev(rets)
    equity = peak = 1.0
    max_dd = 0.0
    for r in rets:
        equity *= 1 + r
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
    traded = [d for d in days if d.trades]
    years = n / 252
    return {
        "days": n, "days_traded": len(traded),
        "trades_per_day": round(sum(d.trades for d in days) / n, 2),
        "avg_day_bp": round(mean * 1e4, 2),
        "annual_pct": round(100 * (equity ** (1 / years) - 1), 1) if equity > 0 else -100.0,
        "sharpe": round(mean / sd * math.sqrt(252), 2) if sd else 0.0,
        "t": round(mean / (sd / math.sqrt(n)), 2) if sd else 0.0,
        "win_days_pct": round(100 * sum(d.ret > 0 for d in traded) / len(traded), 1) if traded else 0.0,
        "max_dd_pct": round(100 * max_dd, 1),
    }


def small_account(days: list[DayResult], start: float) -> dict:
    """Whole cash account in the first long trade of each day (short trades are skipped by the strategy)."""
    equity, peak, max_dd, trades = start, start, 0.0, 0
    for d in days:
        if d.first is None:
            continue
        equity *= 1 + d.first
        trades += 1
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
    return {"start": start, "end": round(equity, 2), "trades": trades,
            "avg_trade_dollars": round((equity - start) / trades, 3) if trades else 0.0,
            "max_dd_pct": round(100 * max_dd, 1)}


def report(res: dict, start: float) -> dict:
    out = {}
    for name, days in res["results"].items():
        oos = [d for d in days if d.day >= SPLIT]
        out[name] = {
            "all": metrics(days),
            "in_sample": metrics([d for d in days if d.day < SPLIT]),
            "out_of_sample": metrics(oos),
            "by_year": {y: metrics([d for d in days if d.day[:4] == y])
                        for y in sorted({d.day[:4] for d in days})},
        }
        if (name.endswith("long only") and not name.startswith("blend")) or name.startswith("hold"):
            out[name]["account_oos"] = small_account(oos, start)
    return out


def markdown(reports: dict[str, dict], start: float) -> str:
    lines = ["# Day-trading strategy lab", "",
             f"1-minute bars, $0.01 per share slippage each side. In-sample before {SPLIT}, "
             f"out-of-sample from {SPLIT}. Returns at 1x money (no leverage). "
             "Sharpe and t use every session, including days with no trade.", ""]
    for symbol, rep in reports.items():
        lines += [f"## {symbol}", "",
                  "| strategy | trades/day | avg day (bp) | annual % | Sharpe | t | max DD % | IS Sharpe | OOS Sharpe | OOS annual % |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for name, r in rep.items():
            a, i, o = r["all"], r["in_sample"], r["out_of_sample"]
            if not a:
                continue
            lines.append(f"| {name} | {a['trades_per_day']} | {a['avg_day_bp']:+.2f} | {a['annual_pct']:+.1f} | "
                         f"{a['sharpe']:.2f} | {a['t']:.1f} | {a['max_dd_pct']:.1f} | {i.get('sharpe', 0):.2f} | "
                         f"{o.get('sharpe', 0):.2f} | {o.get('annual_pct', 0):+.1f} |")
        lines += ["", "Sharpe by year: " + "; ".join(
            f"{name}: " + ", ".join(f"{y[2:]} {m['sharpe']:+.1f}" for y, m in r["by_year"].items())
            for name, r in rep.items() if name in ("orb", "vwap", "noise", "confluence", "blend")), ""]
        lines += [f"### ${start:.0f} cash account, out-of-sample (long only, first trade of the day)", "",
                  "| strategy | trades | end | average per trade | worst drawdown |", "|---|---|---|---|---|"]
        for name, r in rep.items():
            acc = r.get("account_oos")
            if acc:
                lines.append(f"| {name} | {acc['trades']} | ${acc['end']:.2f} | ${acc['avg_trade_dollars']:+.3f} | "
                             f"{acc['max_dd_pct']:.1f}% |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Day-trading strategy lab (no orders).")
    parser.add_argument("csv", nargs="+")
    parser.add_argument("--account", type=float, default=40.0)
    parser.add_argument("--out")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    reports = {}
    for path in args.csv:
        res = run_symbol(path)
        reports[res["symbol"]] = report(res, args.account)
        print(f"{res['symbol']}: done")
    text = markdown(reports, args.account)
    print(text)
    if args.out:
        Path(args.out).write_text(text)
    if args.json:
        Path(args.json).write_text(json.dumps(reports, indent=1))


if __name__ == "__main__":
    main()

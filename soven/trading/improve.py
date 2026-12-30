"""Champion vs challengers for the stock paper rules (research only, no orders).

Champion: the paper trader's rules (long only, one entry per symbol per day, at most 3 a day,
1% hard stop, trailing exit, out at 15:55). Each challenger changes ONE thing, fixed in advance.
A challenger wins only if its Sharpe is higher by 0.1 or more both before and after the split
and its worst drawdown is no more than 1.2 times the champion's.

    python -m soven.trading.improve data/minute/TSLA.csv ... data/minute/QQQ.csv --out improve.md
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from soven.trading import daytrade, reversal
from soven.trading.daytrade import MINUTES, NOISE_DAYS, SPLIT, DayResult, metrics, trade_return
from soven.trading.exit_study import CLOSE_OUT

CAP = 3


@dataclass(frozen=True)
class Rules:
    step: int = 30                  # minutes between checks
    last_entry: int = CLOSE_OUT     # no entries at or after this minute after 9:30
    band: float = 1.0               # multiple of the noise band needed to enter and to stay
    above_vwap: bool = False        # entry also needs price above VWAP
    market: bool = False            # entry also needs QQQ above its own VWAP
    vol_size: float | None = None   # shrink a trade when the usual daily move exceeds this
    stop: float = 0.01


VARIANTS = {
    "current rules": Rules(),
    "check every 15 minutes": Rules(step=15),
    "check every 60 minutes": Rules(step=60),
    "no new buys after 1:00 pm": Rules(last_entry=210),
    "no new buys after 3:00 pm": Rules(last_entry=330),
    "easier breakout (0.8 x band)": Rules(band=0.8),
    "harder breakout (1.25 x band)": Rules(band=1.25),
    "buy only above VWAP": Rules(above_vwap=True),
    "buy only when QQQ is above VWAP": Rules(market=True),
    "smaller size on wild stocks": Rules(vol_size=0.015),
}


def trade(a, vw, sigma, prior_close, rules: Rules, market_up):
    """At most one long trade: (1, entry, exit, entry minute, exit minute)."""
    base = max(a.o[0], prior_close)
    checks = list(range(30, CLOSE_OUT, rules.step))
    entry_k = None
    for k in checks:
        j = k - 1
        if (k < rules.last_entry and a.c[j] > base * (1 + rules.band * sigma[j])
                and not (rules.above_vwap and a.c[j] <= vw[j]) and not (rules.market and not market_up[j])):
            entry_k = k
            break
    if entry_k is None:
        return None
    entry, later = a.o[entry_k], set(checks)
    stop = entry * (1 - rules.stop)
    for m in range(entry_k, CLOSE_OUT):
        if m > entry_k and m in later and a.c[m - 1] < max(base * (1 + rules.band * sigma[m - 1]), vw[m - 1]):
            return (1, entry, a.o[m], entry_k, m)
        if a.l[m] <= stop:
            return (1, entry, a.o[m] if a.o[m] < stop and m > entry_k else stop, entry_k, m)
    return (1, entry, a.o[CLOSE_OUT], entry_k, CLOSE_OUT)


def prepare(path) -> dict:
    """day -> (arrays, vwap, sigma, prior close) for every testable day."""
    moves: deque = deque(maxlen=NOISE_DAYS)
    prior_close, out = None, {}
    for day in reversal.iter_days(path):
        if len(day.reg) < 300:
            prior_close = day.reg[-1].c
            continue
        a = daytrade.to_arrays(day)
        if prior_close and len(moves) == NOISE_DAYS:
            sigma = [sum(m[k] for m in moves) / NOISE_DAYS for k in range(MINUTES)]
            out[a.day] = (a, daytrade.vwap_path(a), sigma, prior_close)
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(MINUTES)])
        prior_close = day.reg[-1].c
    return out


def portfolio(data: dict[str, dict], rules: Rules, qqq: dict) -> list[DayResult]:
    order = list(data)
    out = []
    for day in sorted({d for days in data.values() for d in days}):
        market_up = [False] * MINUTES
        if day in qqq:
            a, vw = qqq[day][0], qqq[day][1]
            market_up = [c > v for c, v in zip(a.c, vw)]
        found = []
        for i, symbol in enumerate(order):
            if day not in data[symbol]:
                continue
            a, vw, sigma, prior = data[symbol][day]
            t = trade(a, vw, sigma, prior, rules, market_up)
            if t:
                weight = 1.0 if rules.vol_size is None else min(1.0, rules.vol_size / max(sigma[-1], 1e-9))
                found.append((t[3], i, weight * trade_return(t)))
        picked = sorted(found)[:CAP]
        out.append(DayResult(day, sum(p[2] for p in picked) / CAP, len(picked), None))
    return out


def markdown(results: dict[str, list[DayResult]]) -> str:
    def stats(days):
        return (metrics(days), metrics([d for d in days if d.day < SPLIT]), metrics([d for d in days if d.day >= SPLIT]))

    base = stats(results["current rules"])
    lines = ["# Champion vs challengers (stock paper rules)", "",
             f"One change at a time. Split {SPLIT}. Wins only with Sharpe +0.1 in both periods and "
             "drawdown within 1.2x.", "",
             "| rules | trades | yearly % | Sharpe | before | after | max DD % | verdict |",
             "|---|---|---|---|---|---|---|---|"]
    for name, days in results.items():
        m, i, o = stats(days)
        wins = (i["sharpe"] >= base[1]["sharpe"] + 0.1 and o["sharpe"] >= base[2]["sharpe"] + 0.1
                and m["max_dd_pct"] <= 1.2 * base[0]["max_dd_pct"])
        verdict = "-" if name == "current rules" else "WINS" if wins else "no"
        lines.append(f"| {name} | {sum(d.trades for d in days)} | {m['annual_pct']} | {m['sharpe']} | "
                     f"{i['sharpe']} | {o['sharpe']} | {m['max_dd_pct']} | {verdict} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+")
    p.add_argument("--out", default="improve.md")
    args = p.parse_args(argv)
    data = {Path(f).stem: prepare(f) for f in args.files}
    qqq = data.get("QQQ", {})
    text = markdown({name: portfolio(data, rules, qqq) for name, rules in VARIANTS.items()})
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()

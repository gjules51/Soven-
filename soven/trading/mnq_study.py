"""Champion vs challengers for the MNQ signal rule (research only, no orders).

Champion: what the alerts do now: noise breakout both sides on QQQ, checks every 30 minutes,
at most 3 entries a day, no stop, out at 15:55. Each challenger changes ONE thing, fixed in
advance. It wins only with Sharpe +0.1 in both periods and drawdown within 1.2x. The prop
columns use the 3 MNQ evaluation of soven/trading/prop_sim.py.

    python -m soven.trading.mnq_study data/minute/QQQ.csv --out mnq.md
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from soven.trading import daytrade, improve, prop_sim
from soven.trading.daytrade import SPLIT, DayResult, metrics, trade_return
from soven.trading.exit_study import CLOSE_OUT


@dataclass(frozen=True)
class Rules:
    step: int = 30
    band: float = 1.0
    max_entries: int = 3
    last_entry: int = CLOSE_OUT
    stop: float | None = None
    vwap_entry: bool = False


VARIANTS = {
    "current alerts": Rules(),
    "check every 15 minutes": Rules(step=15),
    "check every 60 minutes": Rules(step=60),
    "harder breakout (1.25 x band)": Rules(band=1.25),
    "one entry a day": Rules(max_entries=1),
    "no new entries after 1:00 pm": Rules(last_entry=210),
    "0.5% stop": Rules(stop=0.005),
    "1% stop": Rules(stop=0.01),
    "entry must be on the VWAP side": Rules(vwap_entry=True),
}


def trades(a, vw, sigma, prior_close, rules: Rules) -> list[tuple]:
    """(side, entry, exit, entry minute, exit minute) for one day."""
    up, down = max(a.o[0], prior_close), min(a.o[0], prior_close)
    checks = set(range(30, CLOSE_OUT, rules.step))
    out, side, entry, since, entries = [], 0, 0.0, 0, 0
    for m in range(30, CLOSE_OUT):
        if m in checks:
            j = m - 1
            price = a.c[j]
            ub, lb = up * (1 + rules.band * sigma[j]), down * (1 - rules.band * sigma[j])
            if side > 0 and price < max(ub, vw[j]) or side < 0 and price > min(lb, vw[j]):
                out.append((side, entry, a.o[m], since, m))
                side = 0
            if side == 0 and entries < rules.max_entries and m < rules.last_entry:
                want = 1 if price > ub else (-1 if price < lb else 0)
                if rules.vwap_entry and want and (price - vw[j]) * want <= 0:
                    want = 0
                if want:
                    side, entry, since, entries = want, a.o[m], m, entries + 1
        if side and rules.stop is not None:
            level = entry * (1 - side * rules.stop)
            if (a.l[m] <= level) if side > 0 else (a.h[m] >= level):
                gapped = (a.o[m] - level) * side < 0 and m > since
                out.append((side, entry, a.o[m] if gapped else level, since, m))
                side = 0
    if side:
        out.append((side, entry, a.o[CLOSE_OUT], since, CLOSE_OUT))
    return out


def markdown(data: dict) -> str:
    rows, base = [], None
    for name, rules in VARIANTS.items():
        days, points = [], []
        for day, (a, vw, sigma, prior) in sorted(data.items()):
            found = trades(a, vw, sigma, prior, rules)
            days.append(DayResult(day, sum(trade_return(t) for t in found), len(found), None))
            points.append((day, sum(t[0] * (t[2] - t[1]) for t in found), len(found)))
        m = metrics(days)
        i = metrics([d for d in days if d.day < SPLIT])
        o = metrics([d for d in days if d.day >= SPLIT])
        prop = prop_sim.simulate(prop_sim.dollars(points, 3, prop_sim.Rules()), prop_sim.Rules())
        if base is None:
            base = (i["sharpe"], o["sharpe"], m["max_dd_pct"])
            verdict = "-"
        else:
            verdict = "WINS" if (i["sharpe"] >= base[0] + 0.1 and o["sharpe"] >= base[1] + 0.1
                                 and m["max_dd_pct"] <= 1.2 * base[2]) else "no"
        a, b = prop["all"], prop["OOS"]
        rows.append(f"| {name} | {sum(d.trades for d in days)} | {m['sharpe']} | {i['sharpe']} | {o['sharpe']} | "
                    f"{m['max_dd_pct']} | {a['pass_pct']} / {b['pass_pct']} | "
                    f"{a['funded_blown_pct']} / {b['funded_blown_pct']} | {verdict} |")
    head = ["# MNQ rule: champion vs challengers", "",
            f"QQQ signals, split {SPLIT}. Prop columns are all years / {SPLIT[:4]} on, 3 MNQ.", "",
            "| rules | trades | Sharpe | before | after | max DD % | pass % | funded blown % | verdict |",
            "|---|---|---|---|---|---|---|---|---|"]
    return "\n".join(head + rows) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+")
    p.add_argument("--out", default="mnq.md")
    args = p.parse_args(argv)
    text = markdown(improve.prepare(args.files[0]))
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()

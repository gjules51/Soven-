"""Replay the stock paper trader's current rules on past data (research only, no orders).

Long only, one entry per symbol per day, at most --max-trades entries a day (earliest first,
ties in the order the files are given), 1% hard stop, trailing exit, out at 15:55.
Each trade gets budget / max-trades. Loss limits and the kill switch are not modelled.

    python -m soven.trading.replay data/minute/TSLA.csv data/minute/AMD.csv --since 2026-12-01
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

from soven.trading import daytrade, exit_study, reversal
from soven.trading.daytrade import MINUTES, NOISE_DAYS, SPLIT, DayResult, metrics, trade_return


def symbol_trades(path) -> dict[str, list]:
    """day -> this symbol's trade (empty list when none), for every testable day."""
    moves: deque = deque(maxlen=NOISE_DAYS)
    prior_close, out = None, {}
    for day in reversal.iter_days(path):
        if len(day.reg) < 300:
            prior_close = day.reg[-1].c
            continue
        a = daytrade.to_arrays(day)
        if prior_close and len(moves) == NOISE_DAYS:
            sigma = [sum(m[k] for m in moves) / NOISE_DAYS for k in range(MINUTES)]
            out[a.day] = exit_study.trade(a, daytrade.Context(prior_close, sigma, None, day), stop=0.01)
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(MINUTES)])
        prior_close = day.reg[-1].c
    return out


def capped(by_symbol: dict[str, dict], cap: int) -> dict[str, list]:
    """day -> [(symbol, trade)] after the daily cap."""
    order = list(by_symbol)
    out = {}
    for day in sorted({d for trades in by_symbol.values() for d in trades}):
        found = [(t[3], i, s, t) for i, s in enumerate(order) for t in by_symbol[s].get(day, [])]
        out[day] = [(s, t) for _, _, s, t in sorted(found, key=lambda x: x[:2])[:cap]]
    return out


def day_results(picked: dict[str, list], slots: int) -> list[DayResult]:
    return [DayResult(day, sum(trade_return(t) for _, t in trades) / slots, len(trades), None)
            for day, trades in picked.items()]


def clock(k: int) -> str:
    return f"{(570 + k) // 60}:{(570 + k) % 60:02d}"


def markdown(by_symbol: dict[str, dict], cap: int, budget: float, since: str) -> str:
    picked = capped(by_symbol, cap)
    size = budget / cap
    lines = [f"# Replay of the paper rules since {since}", "",
             f"Simulated, not real orders. ${budget:g} budget, ${size:.2f} a trade, at most {cap} a day.", "",
             "| day | symbol | in | out | why | return | P&L |", "|---|---|---|---|---|---|---|"]
    total = n = wins = 0
    for day, trades in picked.items():
        if day < since:
            continue
        for symbol, t in trades:
            r = trade_return(t)
            total, n, wins = total + r * size, n + 1, wins + (r > 0)
            lines.append(f"| {day} | {symbol} | {clock(t[3])} | {clock(t[4])} | {t[5]} | {100 * r:+.2f}% | ${r * size:+.3f} |")
    last = max(picked) if picked else "-"
    lines += ["", f"Trades: {n}, winners: {wins}, total ${total:+.2f} on ${budget:g}. Data through {last}.", "",
              "## Does the daily cap matter? (all years)", "",
              "| rules | trades | Sharpe | IS Sharpe | OOS Sharpe | max DD % |", "|---|---|---|---|---|---|"]
    for name, c in ((f"cap {cap}", cap), ("no cap", len(by_symbol))):
        days = day_results(capped(by_symbol, c), c)
        m, i, o = metrics(days), metrics([d for d in days if d.day < SPLIT]), metrics([d for d in days if d.day >= SPLIT])
        lines.append(f"| {name} | {sum(d.trades for d in days)} | {m['sharpe']} | {i.get('sharpe')} | "
                     f"{o.get('sharpe')} | {m['max_dd_pct']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+")
    p.add_argument("--max-trades", type=int, default=3)
    p.add_argument("--budget", type=float, default=40.0)
    p.add_argument("--since", default="2026-12-01")
    p.add_argument("--out", default="replay.md")
    args = p.parse_args(argv)
    by_symbol = {Path(f).stem: symbol_trades(f) for f in args.files}
    text = markdown(by_symbol, args.max_trades, args.budget, args.since)
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()

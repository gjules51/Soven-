"""Exit study for the noise-breakout paper trader: does a hard stop or a take-profit help?

Research only, no orders. Uses the paper trader's own rules (soven/trading/noise_paper.py):
long only, at most one entry per symbol per day, decisions every :00/:30 from 10:00, trailing
exit when price is below max(upper band, VWAP) at a decision, everything out at 15:55.

Variants add, checked on every 1-minute bar after entry:
  - a hard stop at entry * (1 - stop)   (fills at the stop, or at the open if it gapped through)
  - a take-profit at entry * (1 + target)
If both are touched in the same minute, the stop is assumed first (the conservative choice).

    python -m soven.trading.exit_study data/minute/QQQ.csv data/minute/SPY.csv --out exits.md
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

from soven.trading import daytrade, reversal
from soven.trading.daytrade import MINUTES, NOISE_DAYS, SPLIT, DayResult, metrics, summarise

CLOSE_OUT = MINUTES - 5          # 15:55, as the paper trader

# name -> (stop fraction or None, target fraction or None, stop in units of sigma or None)
VARIANTS = {
    "as traded (no stop, no target)": (None, None, None),
    "stop 0.3%": (0.003, None, None),
    "stop 0.5%": (0.005, None, None),
    "stop 1.0%": (0.010, None, None),
    "stop 1 x noise band": (None, None, 1.0),
    "target 0.5%": (None, 0.005, None),
    "target 1.0%": (None, 0.010, None),
    "target 2.0%": (None, 0.020, None),
    "stop 0.5% + target 1.0%": (0.005, 0.010, None),
    "stop 0.5% + target 1.5%": (0.005, 0.015, None),
    "stop 1.0% + target 2.0%": (0.010, 0.020, None),
    "4:1 stop 1.0% + target 4.0%": (0.010, 0.040, None),
    "4:1 stop 0.5% + target 2.0%": (0.005, 0.020, None),
    "4:1 stop 0.25% + target 1.0%": (0.0025, 0.010, None),
}


def trade(a: daytrade.Arrays, ctx: daytrade.Context, stop=None, target=None, stop_sigma=None):
    """At most one long trade: (side, entry, exit, entry minute, exit minute, reason)."""
    if ctx.sigma is None:
        return []
    vw = daytrade.vwap_path(a)
    base = max(a.o[0], ctx.prior_close)
    decisions = [k for k in daytrade.decision_minutes() if k < CLOSE_OUT]
    entry_k = None
    for k in decisions:
        j = k - 1
        if a.c[j] > base * (1 + ctx.sigma[j]):
            entry_k = k
            break
    if entry_k is None:
        return []
    entry = a.o[entry_k]
    stop_price = None
    if stop is not None:
        stop_price = entry * (1 - stop)
    elif stop_sigma is not None:
        stop_price = entry * (1 - stop_sigma * ctx.sigma[entry_k - 1])
    target_price = entry * (1 + target) if target is not None else None
    later = set(decisions)
    for m in range(entry_k, CLOSE_OUT):
        if m in later and m > entry_k:
            j = m - 1
            if a.c[j] < max(base * (1 + ctx.sigma[j]), vw[j]):
                return [(1, entry, a.o[m], entry_k, m, "trail")]
        if stop_price is not None and a.l[m] <= stop_price:
            fill = a.o[m] if a.o[m] < stop_price and m > entry_k else stop_price
            return [(1, entry, fill, entry_k, m, "stop")]
        if target_price is not None and a.h[m] >= target_price:
            fill = a.o[m] if a.o[m] > target_price and m > entry_k else target_price
            return [(1, entry, fill, entry_k, m, "target")]
    return [(1, entry, a.o[CLOSE_OUT], entry_k, CLOSE_OUT, "close")]


def run_symbol(path) -> dict:
    moves: deque = deque(maxlen=NOISE_DAYS)
    prior_close = None
    results = {name: [] for name in VARIANTS}
    reasons = {name: {} for name in VARIANTS}
    for day in reversal.iter_days(path):
        if len(day.reg) < 300:
            prior_close = day.reg[-1].c
            continue
        a = daytrade.to_arrays(day)
        if prior_close and len(moves) == NOISE_DAYS:
            sigma = [sum(m[k] for m in moves) / NOISE_DAYS for k in range(MINUTES)]
            ctx = daytrade.Context(prior_close, sigma, None, day)
            for name, (stop, target, stop_sigma) in VARIANTS.items():
                trades = trade(a, ctx, stop, target, stop_sigma)
                results[name].append(summarise(a.day, [t[:5] for t in trades]))
                for t in trades:
                    reasons[name][t[5]] = reasons[name].get(t[5], 0) + 1
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(MINUTES)])
        prior_close = day.reg[-1].c
    return {"symbol": Path(path).stem, "results": results, "reasons": reasons}


def trade_stats(days: list[DayResult]) -> dict:
    rets = [d.first for d in days if d.first is not None]
    if not rets:
        return {"trades": 0}
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    return {
        "trades": len(rets),
        "win_pct": round(100 * len(wins) / len(rets), 1),
        "avg_win_pct": round(100 * sum(wins) / len(wins), 2) if wins else 0.0,
        "avg_loss_pct": round(100 * sum(losses) / len(losses), 2) if losses else 0.0,
        "worst_pct": round(100 * min(rets), 2),
        "avg_trade_pct": round(100 * sum(rets) / len(rets), 3),
    }


def account(days: list[DayResult], start: float) -> float:
    equity = start
    for d in days:
        if d.first is not None:
            equity *= 1 + d.first
    return round(equity, 2)


def markdown(runs: list[dict], start: float) -> str:
    lines = ["# Exit study: hard stop and take-profit on the noise-breakout paper rules", "",
             "Long only, one entry per symbol per day, trailing exit at the half-hour checks, out at 15:55. "
             "Stops and targets are checked on every 1-minute bar (stop first if both in one minute). "
             f"$0.01/share slippage each side. In-sample before {SPLIT}, out-of-sample after. "
             f"`$` column: ${start:g} put fully into each trade, out-of-sample.", ""]
    for run in runs:
        lines += [f"## {run['symbol']}", "",
                  "| exit rule | trades | win % | avg win % | avg loss % | worst % | avg trade % | "
                  "Sharpe | IS Sharpe | OOS Sharpe | max DD % | $ OOS | exits |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, days in run["results"].items():
            ts = trade_stats(days)
            m, ins = metrics(days), metrics([d for d in days if d.day < SPLIT])
            oos = [d for d in days if d.day >= SPLIT]
            mo = metrics(oos)
            why = ", ".join(f"{k} {v}" for k, v in sorted(run["reasons"][name].items()))
            lines.append(
                f"| {name} | {ts['trades']} | {ts.get('win_pct', 0)} | {ts.get('avg_win_pct', 0)} | "
                f"{ts.get('avg_loss_pct', 0)} | {ts.get('worst_pct', 0)} | {ts.get('avg_trade_pct', 0)} | "
                f"{m.get('sharpe', 0)} | {ins.get('sharpe', 0)} | {mo.get('sharpe', 0)} | "
                f"{m.get('max_dd_pct', 0)} | ${account(oos, start)} | {why} |")
        lines.append("")
    # equal-weight portfolio across symbols, day by day (what the split budget does)
    lines += ["## All symbols together (budget split equally)", "",
              "| exit rule | Sharpe | IS Sharpe | OOS Sharpe | max DD % | avg day bp |", "|---|---|---|---|---|---|"]
    for name in VARIANTS:
        by_day: dict[str, list[float]] = {}
        for run in runs:
            for d in run["results"][name]:
                by_day.setdefault(d.day, []).append(d.ret)
        n = len(runs)
        days = [DayResult(day, sum(r) / n, 1, None) for day, r in sorted(by_day.items())]
        m = metrics(days)
        ins = metrics([d for d in days if d.day < SPLIT])
        mo = metrics([d for d in days if d.day >= SPLIT])
        lines.append(f"| {name} | {m['sharpe']} | {ins['sharpe']} | {mo['sharpe']} | "
                     f"{m['max_dd_pct']} | {m['avg_day_bp']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+")
    p.add_argument("--account", type=float, default=40.0)
    p.add_argument("--out", default="exit_study.md")
    args = p.parse_args(argv)
    runs = [run_symbol(f) for f in args.files]
    text = markdown(runs, args.account)
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()

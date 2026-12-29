"""Prop-firm evaluation simulator for the noise-breakout strategy (research only, no orders).

Question: would the strategy have passed a typical $50k futures evaluation, traded with
MNQ (micro Nasdaq-100 futures), and what happens on the funded account afterwards?

Model
- Signals and fills come from QQQ 1-minute bars (soven/trading/daytrade.py rules). MNQ
  tracks the Nasdaq-100, about 41 x QQQ, at $2 per index point, so one MNQ contract
  moves about $82 per $1 move in QQQ (NQ_PER_QQQ * MNQ_DOLLARS).
- Costs per contract per round trip: commission + 1 tick slippage each side (default $2.50).
- Evaluation rules (typical $50k account, all adjustable): profit target $3,000; maximum
  loss limit $2,000 trailing the best end-of-day balance until it reaches the starting
  balance, then fixed; daily loss limit $1,000 (the day's loss is capped there, which
  flatters a little); best day must be under 50% of the total profit (consistency);
  at least 2 trading days. Intraday dips are not checked (only end-of-day balances),
  so real accounts fail a bit more often than this shows.
- An evaluation is started on every 5th trading day 2018-2026 and run until it passes,
  fails, or the data ends (unresolved). Fees: a monthly subscription per 21 trading days.
- Funded phase after a pass: a fresh $2,000 trailing limit, traded for 63 trading days
  (about 3 months). Reported: how often it is blown, and the profit kept (the trader's
  split) if it survives.

    python -m soven.trading.prop_sim data/minute/QQQ.csv --out prop.md
"""
from __future__ import annotations

import argparse
import statistics
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from soven.trading import daytrade, exit_study, reversal
from soven.trading.daytrade import MINUTES, NOISE_DAYS, SPLIT

NQ_PER_QQQ = 41.0
MNQ_DOLLARS = 2.0


@dataclass
class Rules:
    target: float = 3000.0
    max_loss: float = 2000.0
    daily_loss: float = 1000.0
    consistency: float = 0.5        # best day must be below this share of total profit (0 = off)
    min_days: int = 2
    monthly_fee: float = 50.0
    cost_per_contract: float = 2.50
    funded_days: int = 63
    split: float = 0.9


STRATEGIES = {
    # name -> function(a, ctx) returning trades (side, entry, exit, k0, k1, ...)
    "noise, both sides": lambda a, ctx: daytrade.noise(a, ctx),
    "noise, long only": lambda a, ctx: daytrade.noise(a, ctx, long_only=True),
    "paper rules + 1% stop": lambda a, ctx: exit_study.trade(a, ctx, stop=0.01),
    "confluence, both sides": lambda a, ctx: daytrade.confluence(a, ctx),
}


def daily_points(path) -> dict[str, list[tuple[str, float, int]]]:
    """Per strategy, per day: (day, QQQ-dollar P&L per share summed over trades, trades)."""
    moves: deque = deque(maxlen=NOISE_DAYS)
    prior_close = None
    out = {name: [] for name in STRATEGIES}
    for day in reversal.iter_days(path):
        if len(day.reg) < 300:
            prior_close = day.reg[-1].c
            continue
        a = daytrade.to_arrays(day)
        if prior_close and len(moves) == NOISE_DAYS:
            sigma = [sum(m[k] for m in moves) / NOISE_DAYS for k in range(MINUTES)]
            ctx = daytrade.Context(prior_close, sigma, None, day)
            for name, fn in STRATEGIES.items():
                trades = fn(a, ctx)
                out[name].append((a.day, sum(t[0] * (t[2] - t[1]) for t in trades), len(trades)))
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(MINUTES)])
        prior_close = day.reg[-1].c
    return out


def dollars(days, contracts: int, rules: Rules) -> list[tuple[str, float]]:
    per_point = NQ_PER_QQQ * MNQ_DOLLARS * contracts
    out = []
    for day, pts, n in days:
        pnl = pts * per_point - n * contracts * rules.cost_per_contract
        out.append((day, max(pnl, -rules.daily_loss)))
    return out


# Size that shrinks as the account falls from its best end-of-day balance:
# name -> contracts for a given drawdown in dollars
BRAKES = {
    "3, then 2 after -$500, 1 after -$1000": lambda dd: 1 if dd >= 1000 else 2 if dd >= 500 else 3,
    "3, then 1 after -$1000": lambda dd: 1 if dd >= 1000 else 3,
    "5, then 3 after -$500, 1 after -$1000": lambda dd: 1 if dd >= 1000 else 3 if dd >= 500 else 5,
}


def day_pnl(row, size, drawdown: float, rules: Rules) -> float:
    """row is (day, dollars), or (day, points, trades) when `size` picks the contracts."""
    return row[1] if size is None else dollars([row], size(drawdown), rules)[0][1]


def evaluate(pnl: list, start: int, rules: Rules, size=None):
    """Run one evaluation from index start: ('pass'|'fail'|'open', trading days used, end index)."""
    balance = peak = 0.0
    best = 0.0
    for i in range(start, len(pnl)):
        p = day_pnl(pnl[i], size, peak - balance, rules)
        balance += p
        best = max(best, p)
        used = i - start + 1
        if balance <= min(peak - rules.max_loss, 0.0):
            return "fail", used, i
        peak = max(peak, balance)
        consistent = rules.consistency <= 0 or best < rules.consistency * balance
        if balance >= rules.target and used >= rules.min_days and consistent:
            return "pass", used, i
    return "open", len(pnl) - start, len(pnl) - 1


def funded(pnl, start: int, rules: Rules, size=None):
    """After a pass: ('blown'|'alive'|'short', profit kept)."""
    balance = peak = 0.0
    end = min(len(pnl), start + rules.funded_days)
    for i in range(start, end):
        balance += day_pnl(pnl[i], size, peak - balance, rules)
        if balance <= min(peak - rules.max_loss, 0.0):
            return "blown", 0.0
        peak = max(peak, balance)
    if end - start < rules.funded_days:
        return "short", 0.0
    return "alive", max(balance, 0.0) * rules.split


def simulate(pnl, rules: Rules, step: int = 5, size=None) -> dict:
    rows = []
    for s in range(0, len(pnl) - 21, step):
        result, used, end = evaluate(pnl, s, rules, size)
        f = funded(pnl, end + 1, rules, size) if result == "pass" else None
        rows.append((pnl[s][0], result, used, f))
    out = {}
    for label, sel in (("all", rows), ("IS", [r for r in rows if r[0] < SPLIT]),
                       ("OOS", [r for r in rows if r[0] >= SPLIT])):
        done = [r for r in sel if r[1] != "open"]
        passes = [r for r in done if r[1] == "pass"]
        fails = [r for r in done if r[1] == "fail"]
        fund = [r[3] for r in passes if r[3][0] != "short"]
        fees = [rules.monthly_fee * (r[2] // 21 + 1) for r in done]
        out[label] = {
            "attempts": len(sel), "resolved": len(done),
            "pass_pct": round(100 * len(passes) / len(done), 1) if done else 0.0,
            "median_days_pass": statistics.median([r[2] for r in passes]) if passes else None,
            "median_days_fail": statistics.median([r[2] for r in fails]) if fails else None,
            "avg_fee": round(sum(fees) / len(fees), 0) if fees else 0.0,
            "fee_per_pass": round(sum(fees) / len(passes), 0) if passes else None,
            "funded_blown_pct": round(100 * sum(f[0] == "blown" for f in fund) / len(fund), 1) if fund else None,
            "funded_avg_kept": round(sum(f[1] for f in fund) / len(fund), 0) if fund else None,
        }
    return out


def markdown(path_name: str, results: dict, rules: Rules, contract_list) -> str:
    lines = ["# Prop-firm evaluation simulation (noise breakout on MNQ)", "",
             f"Signals from {path_name} 1-minute bars; 1 MNQ = ${NQ_PER_QQQ * MNQ_DOLLARS:.0f} per $1 QQQ move. "
             f"Rules: target ${rules.target:,.0f}, trailing max loss ${rules.max_loss:,.0f} (end of day), "
             f"daily loss cap ${rules.daily_loss:,.0f}, best day < {rules.consistency:.0%} of profit, "
             f"${rules.cost_per_contract:.2f} per contract round trip, ${rules.monthly_fee:.0f}/month fee. "
             f"Evaluations start every 5th trading day; IS starts before {SPLIT}, OOS after. "
             f"Funded: {rules.funded_days} trading days with a fresh trailing limit, {rules.split:.0%} split.", "",
             "| strategy | MNQ | period | tries | pass % | days to pass | days to fail | fee per pass | "
             "funded blown % | funded 3-month kept $ |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, by_size in results.items():
        for contracts in contract_list:
            for period in ("all", "IS", "OOS"):
                r = by_size[contracts][period]
                lines.append(
                    f"| {name} | {contracts} | {period} | {r['resolved']} | {r['pass_pct']} | "
                    f"{r['median_days_pass']} | {r['median_days_fail']} | "
                    f"{'' if r['fee_per_pass'] is None else '$' + format(r['fee_per_pass'], ',.0f')} | "
                    f"{'' if r['funded_blown_pct'] is None else r['funded_blown_pct']} | "
                    f"{'' if r['funded_avg_kept'] is None else '$' + format(r['funded_avg_kept'], ',.0f')} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv")
    p.add_argument("--contracts", default="1,2,3,5,8")
    p.add_argument("--out", default="prop_sim.md")
    args = p.parse_args(argv)
    rules = Rules()
    contract_list = [int(c) for c in args.contracts.split(",")]
    points = daily_points(args.csv)
    results = {name: {c: simulate(dollars(days, c, rules), rules) for c in contract_list}
               for name, days in points.items()}
    for name, days in points.items():
        for label, size in BRAKES.items():
            results[name][label] = simulate(days, rules, size=size)
    text = markdown(Path(args.csv).stem, results, rules, contract_list + list(BRAKES))
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()

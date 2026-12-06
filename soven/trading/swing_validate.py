"""
Swing validation report: is the RSI(2) pullback + SPY filter a repeatable edge?

Everything is compared under identical conditions (same stocks, dates, entry
timing, costs and exits) against the buy-any-day baseline:

  1. Trade level: strategy vs baseline for each exit rule, with the difference
     and a t-statistic for it.
  2. By year, and by market regime (SPY above / below its 200-day average).
  3. Cost stress: slippage 0.05%, 0.10% and 0.20% per side.
  4. Overnight gaps: stops filled below the stop, entries skipped.
  5. Portfolio: one $100k account with position sizing and exposure limits,
     against buying and holding SPY.

Run:  python -m soven.trading.swing_validate data/daily --out swing_report.md
"""

import argparse
import json
import math
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from soven.trading.bars import load_csv
from soven.trading.swing import market_ok_days
from soven.trading.swing_engine import (BASELINE, EXITS, STRATEGY, Costs, PortfolioRules,
                                        simulate_stock)
from soven.trading.swing_portfolio import buy_and_hold, run_portfolio

SLIPPAGES = (0.0005, 0.001, 0.002)


def summarize(trades) -> dict:
    n = len(trades)
    rs = [t.r for t in trades]
    mean = sum(rs) / n if n else 0.0
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    gains = sum(r for r in rs if r > 0)
    losses = -sum(r for r in rs if r < 0)
    return {
        "trades": n, "mean_r": mean, "se": sd / math.sqrt(n) if n else 0.0,
        "t": mean / (sd / math.sqrt(n)) if n > 1 and sd else 0.0,
        "win_rate": sum(1 for r in rs if r > 0) / n if n else 0.0,
        "pf": gains / losses if losses else 0.0,
        "avg_hold": sum(t.hold_days for t in trades) / n if n else 0.0,
        "exits": {reason: sum(1 for t in trades if t.exit_reason == reason) / n
                  for reason in sorted({t.exit_reason for t in trades})} if n else {},
    }


def edge(a: dict, b: dict) -> tuple[float, float]:
    """Difference in mean R (a - b) and its Welch t-statistic."""
    diff = a["mean_r"] - b["mean_r"]
    se = math.sqrt(a["se"] ** 2 + b["se"] ** 2)
    return diff, diff / se if se else 0.0


def run_all(stocks, spy_ok, strategy, rule, costs):
    trades = []
    for symbol, bars in stocks.items():
        trades += simulate_stock(symbol, bars, strategy, rule, costs, spy_ok)
    return trades


def fmt_r(x):
    return f"{x:+.3f}"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def validate(data_dir: Path, exits=tuple(EXITS), rules: PortfolioRules = PortfolioRules()) -> tuple[str, dict]:
    files = sorted(data_dir.glob("*.csv"))
    spy = load_csv(data_dir / "SPY.csv")
    stocks = {f.stem: load_csv(f) for f in files if f.stem != "SPY"}
    stocks = {s: b for s, b in stocks.items() if len(b) > 210}
    spy_ok = market_ok_days(spy)
    base_costs = Costs()
    out, data = [], {"stocks": len(stocks)}

    first = spy[0].day.isoformat()
    last = spy[-1].day.isoformat()
    out.append(f"# Swing validation: RSI(2) pullback + SPY filter\n")
    out.append(f"{len(stocks)} stocks, daily bars {first} to {last} (first ~200 days are warm-up "
               f"for the 200-day average). Entry: close above the 50- and 200-day averages, RSI(2) "
               f"under 10, SPY above its 200-day average. Fills at the next open; slippage "
               f"{base_costs.slippage:.2%} per side plus SEC fee.\n")
    out.append("Exit rules:\n" + "\n".join(f"- `{name}`: {EXITS[name].describe()}" for name in exits) + "\n")

    # 1. trade level -------------------------------------------------------
    results = {}
    for name in exits:
        for strategy in (STRATEGY, BASELINE, "pullback", "baseline"):
            results[(strategy, name)] = run_all(stocks, spy_ok, strategy, EXITS[name], base_costs)
    rows = []
    for name in exits:
        for strategy, base in ((STRATEGY, BASELINE), ("pullback", "baseline")):
            s, b = summarize(results[(strategy, name)]), summarize(results[(base, name)])
            diff, t = edge(s, b)
            rows.append([name, strategy, s["trades"], f"{s['win_rate']:.0%}", fmt_r(s["mean_r"]),
                         f"{s['t']:.1f}", f"{s['pf']:.2f}", f"{s['avg_hold']:.1f}",
                         fmt_r(b["mean_r"]), f"**{fmt_r(diff)}**", f"{t:.1f}"])
            data.setdefault("trade_level", []).append(
                {"exit": name, "strategy": strategy, "baseline": base, "strategy_stats": s,
                 "baseline_stats": b, "edge_r": diff, "edge_t": t})
    out.append("## 1. Strategy vs buy-any-day baseline (trade level)\n")
    out.append("Edge = strategy's average R minus the baseline's under the same exit. "
               "t ≥ 2 for the edge means it is unlikely to be luck.\n")
    out.append(table(["exit", "strategy", "trades", "win%", "avg R", "t", "PF", "avg days",
                      "baseline avg R", "edge", "edge t"], rows) + "\n")

    exit_rows = []
    for name in exits:
        mix = summarize(results[(STRATEGY, name)])["exits"]
        exit_rows.append([name] + [f"{mix.get(k, 0):.0%}" for k in ("target", "stop", "sma", "time", "end")])
    out.append("How strategy trades ended:\n")
    out.append(table(["exit", "target", "stop", "sma", "time", "end of data"], exit_rows) + "\n")

    # 2. by year and by regime --------------------------------------------
    out.append("## 2. Consistency across market conditions\n")
    years = sorted({t.day[:4] for t in results[(STRATEGY, exits[0])]} |
                   {t.day[:4] for t in results[(BASELINE, exits[0])]})
    for name in exits:
        rows, beat = [], 0
        for year in years:
            s = summarize([t for t in results[(STRATEGY, name)] if t.day[:4] == year])
            b = summarize([t for t in results[(BASELINE, name)] if t.day[:4] == year])
            diff, t = edge(s, b)
            beat += diff > 0 and s["trades"] > 0
            rows.append([year, s["trades"], fmt_r(s["mean_r"]), b["trades"], fmt_r(b["mean_r"]),
                         fmt_r(diff), f"{t:.1f}"])
            data.setdefault("by_year", []).append({"exit": name, "year": year, "strategy": s, "baseline": b,
                                                   "edge_r": diff, "edge_t": t})
        out.append(f"**{name}** — strategy beat the baseline in {beat} of {len(years)} years\n")
        out.append(table(["year", "trades", "avg R", "baseline trades", "baseline avg R", "edge", "edge t"],
                         rows) + "\n")

    rows = []
    for name in exits:
        for regime in ("bull", "bear"):
            s = summarize([t for t in results[("pullback", name)] if t.regime == regime])
            b = summarize([t for t in results[("baseline", name)] if t.regime == regime])
            diff, t = edge(s, b)
            rows.append([name, "SPY above 200-day" if regime == "bull" else "SPY below 200-day",
                         s["trades"], fmt_r(s["mean_r"]), fmt_r(b["mean_r"]), fmt_r(diff), f"{t:.1f}"])
    out.append("By market regime (no SPY filter, so both regimes are traded):\n")
    out.append(table(["exit", "regime", "trades", "pullback avg R", "baseline avg R", "edge", "edge t"],
                     rows) + "\n")

    # 3. costs -------------------------------------------------------------
    rows = []
    for name in exits:
        for slip in SLIPPAGES:
            costs = Costs(slippage=slip)
            s = summarize(run_all(stocks, spy_ok, STRATEGY, EXITS[name], costs))
            b = summarize(run_all(stocks, spy_ok, BASELINE, EXITS[name], costs))
            diff, t = edge(s, b)
            rows.append([name, f"{slip:.2%}", fmt_r(s["mean_r"]), f"{s['pf']:.2f}",
                         fmt_r(b["mean_r"]), fmt_r(diff), f"{t:.1f}"])
            data.setdefault("costs", []).append({"exit": name, "slippage": slip, "strategy": s,
                                                 "baseline": b, "edge_r": diff})
    out.append("## 3. Transaction-cost stress test\n")
    out.append(table(["exit", "slippage / side", "avg R", "PF", "baseline avg R", "edge", "edge t"], rows) + "\n")

    # 4. gaps --------------------------------------------------------------
    rows = []
    for name in exits:
        trades = results[(STRATEGY, name)]
        gaps = [t for t in trades if t.gap_stop]
        stops = [t for t in trades if t.exit_reason == "stop"]
        worst = min((t.r for t in trades), default=0.0)
        rows.append([name, len(stops), len(gaps), fmt_r(sum(t.r for t in gaps) / len(gaps)) if gaps else "-",
                     f"{worst:+.2f}", sum(1 for t in trades if t.r < -1.5)])
    out.append("## 4. Overnight gaps\n")
    out.append("Stops that gapped fill at the open, below the stop. With no stop (`connors`), "
               "losses are limited only by the exit rule.\n")
    out.append(table(["exit", "stop exits", "gapped through stop", "avg R of gapped stops",
                      "worst trade (R)", "trades worse than -1.5R"], rows) + "\n")
    unique = {}
    for name in exits:
        for t in results[(STRATEGY, name)]:
            key = (t.symbol, t.day, t.exit_day)
            if key not in unique or t.r < unique[key].r:
                unique[key] = t
    worst = sorted(unique.values(), key=lambda t: t.r)[:10]
    out.append("Worst strategy trades across all exits (check these for data errors such as unadjusted splits):\n")
    out.append(table(["exit day", "stock", "entry", "exit", "R", "how it ended"],
                     [[t.exit_day, t.symbol, f"{t.entry:.2f}", f"{t.exit:.2f}", f"{t.r:+.2f}",
                       ("gap through stop" if t.gap_stop else t.exit_reason)] for t in worst]) + "\n")

    # 5. portfolio ----------------------------------------------------------
    rows, yearly = [], {}
    for name in exits:
        for strategy in (STRATEGY, BASELINE):
            stats = run_portfolio(stocks, spy, strategy, EXITS[name], rules, base_costs,
                                  enforce_halt=False).stats()
            data.setdefault("portfolio", []).append(stats)
            rows.append([name, strategy, f"{stats['cagr']:.1%}", f"{stats['total_return']:.0%}",
                         f"{stats['max_drawdown']:.1%}", f"{stats['sharpe']:.2f}", stats["trades"],
                         f"{stats['win_rate']:.0%}", fmt_r(stats["expectancy_r"]), f"{stats['profit_factor']:.2f}",
                         f"{stats['avg_exposure']:.0%}", stats["halted_on"] or "-"])
            yearly[(name, strategy)] = stats["yearly_returns"]
            period = stats["period"]
    spy_hold = buy_and_hold(spy, *period.split(" to "))
    data["spy_buy_and_hold"] = spy_hold
    rows.append(["-", "SPY buy & hold", f"{spy_hold['cagr']:.1%}", f"{spy_hold['total_return']:.0%}",
                 f"{spy_hold['max_drawdown']:.1%}", "-", "-", "-", "-", "-", "100%", "-"])
    out.append("## 5. Portfolio simulation\n")
    out.append(f"$100,000 start, {period}. Risk {rules.risk_per_trade:.0%} of equity per trade, "
               f"max {rules.max_positions} positions, max {rules.max_position_pct:.0%} per position, "
               f"no margin, no new entries after a {rules.daily_loss_limit:.0%} down day. Deepest "
               f"RSI(2) first. The live trader stops opening trades at a {rules.max_drawdown:.0%} "
               f"drawdown until a human resets it; here trading continues so the whole period is "
               f"measured, and the column shows when that halt would first have fired.\n")
    out.append(table(["exit", "strategy", "CAGR", "total", "max DD", "Sharpe", "trades", "win%",
                      "avg R", "PF", "avg exposure", f"{rules.max_drawdown:.0%} halt would fire"], rows) + "\n")
    all_years = sorted({y for v in yearly.values() for y in v})
    year_rows = [[f"{name} / {strategy}"] + [f"{yearly[(name, strategy)].get(y, 0):.1%}" for y in all_years]
                 for name, strategy in yearly]
    year_rows.append(["SPY buy & hold"] + [f"{spy_hold['yearly_returns'].get(y, 0):.1%}" for y in all_years])
    out.append("Yearly returns:\n")
    out.append(table(["portfolio"] + all_years, year_rows) + "\n")
    return "\n".join(out), data


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate the swing strategy against the baseline.")
    parser.add_argument("data_dir", help="Folder of daily CSVs, including SPY.csv")
    parser.add_argument("--exits", nargs="+", default=list(EXITS), choices=list(EXITS))
    parser.add_argument("--out", help="Write the markdown report here")
    parser.add_argument("--json", help="Write the raw numbers here")
    args = parser.parse_args(argv)
    report, data = validate(Path(args.data_dir), tuple(args.exits))
    print(report)
    if args.out:
        Path(args.out).write_text(report)
    if args.json:
        Path(args.json).write_text(json.dumps(data, indent=2, default=lambda o: asdict(o) if hasattr(o, "__dataclass_fields__") else str(o)))


if __name__ == "__main__":
    main()

"""
Swing portfolio research: why does a positive per-trade edge not make a
portfolio that beats SPY, and does the edge survive outside the hand-picked list?

Phase 1 — selection (the stock list in --data):
  Every selection method, with and without a correlation cap, is run as a
  $100k portfolio under every exit rule, next to the buy-any-day baseline under
  identical conditions. Results are split in-sample (to IS_END) and
  out-of-sample (from OOS_START).

  Pre-registered choice of "best method", fixed before any results were seen:
    1. use in-sample results only;
    2. a method qualifies if its in-sample Sharpe beats the baseline's under
       at least 3 of the 4 exit rules;
    3. among those, the highest average in-sample Sharpe across the 4 exits wins
       (if none qualifies, the highest average in-sample Sharpe is reported as
       "best of a failing field").
  Its out-of-sample numbers are then reported as they come out.

  Diagnostics: how many signals each portfolio could take (capacity), average
  R per quintile of each ranking score (is "deepest first" actually best?),
  and beta/alpha against SPY (how much is market exposure).

Phase 2 — universe (--sp500-data with --membership):
  The chosen method, the stage-1 RSI ranking and random selection are rerun on
  the S&P 500 using point-in-time membership (a stock can only be bought while
  it was in the index), and on the same stocks using today's members for the
  whole period (the survivorship-biased version), to measure the bias.

Run:
  python -m soven.trading.swing_research --data data/daily \\
      --sp500-data data/sp500 --membership soven/trading/universes/sp500_membership.csv \\
      --out research.md --json research.json
"""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from soven.trading.bars import Bar, load_csv
from soven.trading.swing import Indicators, market_ok_days, sma
from soven.trading.swing_engine import (BASELINE, EXITS, MIN_DOLLAR_VOLUME, MIN_PRICE, MIN_RISK_PCT,
                                        RANKERS, STRATEGY, Costs, PortfolioRules,
                                        simulate_stock)
from soven.trading.swing_portfolio import (buy_and_hold, curve_stats, precompute_candidates,
                                           run_portfolio)

IS_END = "2022-12-31"
OOS_START = "2023-01-01"
MAX_CORRELATION = 0.7
SIGNAL_RANKERS = ("rsi", "distance", "strength", "low-vol", "random")
METHODS = [(r, None) for r in SIGNAL_RANKERS] + [(r, MAX_CORRELATION) for r in SIGNAL_RANKERS]


def method_name(ranker: str, max_corr: float | None) -> str:
    return f"{ranker}+corr" if max_corr is not None else ranker


# ---- data and membership ------------------------------------------------------

def load_folder(folder: Path, minimum_bars: int = 210):
    spy = load_csv(folder / "SPY.csv")
    stocks = {}
    for path in sorted(folder.glob("*.csv")):
        if path.stem == "SPY":
            continue
        bars = load_csv(path)
        if len(bars) >= minimum_bars:
            stocks[path.stem] = bars
    return stocks, spy


def load_membership(path: Path) -> dict[str, list[tuple[str, str]]]:
    spells = defaultdict(list)
    with open(path, newline="") as handle:
        rows = csv.DictReader(line for line in handle if not line.startswith("#"))
        for row in rows:
            spells[row["symbol"]].append((row["start"], row["end"] or "9999-12-31"))
    return dict(spells)


def point_in_time(spells: dict):
    def eligible(symbol: str, day: str) -> bool:
        return any(start <= day < end for start, end in spells.get(symbol, ()))
    return eligible


def todays_members(spells: dict):
    current = {s for s, spans in spells.items() if any(end == "9999-12-31" for _, end in spans)}
    return lambda symbol, day: symbol in current


def coverage(stocks: dict, spells: dict, calendar: list[str]) -> dict:
    """How much of the point-in-time index the downloaded data covers.
    calendar: the trading days to measure over (SPY's)."""
    member_days = covered = 0
    missing = []
    for symbol, spans in spells.items():
        if symbol not in stocks:
            missing.append(symbol)
        have = {b.day.isoformat() for b in stocks.get(symbol, [])}
        for start, end in spans:
            days = [d for d in calendar if start <= d < end]
            member_days += len(days)
            covered += sum(1 for d in days if d in have)
    return {"symbols_in_index": len(spells), "symbols_with_data": len(spells) - len(missing),
            "member_days_covered": round(covered / member_days, 3) if member_days else 0.0,
            "missing_examples": sorted(missing)[:40], "missing_count": len(missing)}


# ---- statistics ------------------------------------------------------------------

def mean_se(values):
    n = len(values)
    if n < 2:
        return (values[0] if values else 0.0), 0.0
    m = sum(values) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))
    return m, sd / math.sqrt(n)


def alpha_beta(equity: list, spy: list[Bar], start: str, end: str) -> dict:
    """Daily-return regression of the portfolio on SPY: beta (market exposure) and
    annualized alpha (return not explained by that exposure)."""
    spy_close = {b.day.isoformat(): b.close for b in spy}
    days = [(d, e) for d, e, _ in equity if start <= d <= end and d in spy_close]
    pairs = [(b[1] / a[1] - 1, spy_close[b[0]] / spy_close[a[0]] - 1) for a, b in zip(days, days[1:])]
    if len(pairs) < 30:
        return {"beta": 0.0, "alpha": 0.0}
    n = len(pairs)
    mp = sum(p for p, _ in pairs) / n
    ms = sum(s for _, s in pairs) / n
    var = sum((s - ms) ** 2 for _, s in pairs)
    beta = sum((p - mp) * (s - ms) for p, s in pairs) / var if var else 0.0
    return {"beta": round(beta, 3), "alpha": round((mp - beta * ms) * 252, 4)}


def segment(result, spy, start, end) -> dict:
    stats = result.stats_between(start, end)
    stats.update(alpha_beta(result.equity, spy, start, end))
    return stats


def spy_segment(spy, start, end) -> dict:
    before = [b.close for b in spy if b.day.isoformat() < start]
    curve = [(b.day.isoformat(), b.close) for b in spy if start <= b.day.isoformat() <= end]
    return curve_stats(curve, before[-1] if before else curve[0][1])


# ---- phase 1 -------------------------------------------------------------------------

def run_methods(stocks, spy, exits, methods=METHODS, eligible=None, include_baseline=True,
                rules=PortfolioRules(), costs=Costs(), log=print):
    indicators = {s: Indicators.of(b) for s, b in stocks.items()}
    candidates = {}
    runs = {}
    plan = [(method_name(r, c), STRATEGY, r, c) for r, c in methods]
    if include_baseline:
        plan.append(("baseline", BASELINE, "random", None))
    for name, strategy, ranker, max_corr in plan:
        key = (strategy, ranker)
        if key not in candidates:
            candidates[key] = precompute_candidates(stocks, spy, strategy, ranker, eligible, indicators)
        for exit_name in exits:
            result = run_portfolio(stocks, spy, strategy, EXITS[exit_name], rules, costs,
                                   enforce_halt=False, ranker=ranker, max_correlation=max_corr,
                                   eligible=eligible, candidates_by_day=candidates[key])
            first = result.equity[0][0] if result.equity else ""
            last = result.equity[-1][0] if result.equity else ""
            runs[(name, exit_name)] = {
                "method": name, "exit": exit_name,
                "full": segment(result, spy, first, last),
                "in_sample": segment(result, spy, first, IS_END),
                "out_of_sample": segment(result, spy, OOS_START, last),
                "signals_seen": result.signals_seen, "signals_taken": result.signals_taken,
                "skipped_correlated": result.skipped_correlated,
                "period": (first, last),
            }
            log(f"  {name:<16} {exit_name:<13} IS Sharpe {runs[(name, exit_name)]['in_sample']['sharpe']:+.2f}"
                f"  OOS Sharpe {runs[(name, exit_name)]['out_of_sample']['sharpe']:+.2f}")
    return runs


def choose_best(runs: dict, methods: list[str], exits: list[str]) -> tuple[str, bool, list]:
    """The pre-registered rule (see module docstring). Returns (method, qualified, ranking)."""
    table = []
    for name in methods:
        sharpes = [runs[(name, e)]["in_sample"]["sharpe"] for e in exits]
        beats = sum(runs[(name, e)]["in_sample"]["sharpe"] > runs[("baseline", e)]["in_sample"]["sharpe"]
                    for e in exits)
        table.append((name, sum(sharpes) / len(sharpes), beats))
    table.sort(key=lambda row: row[1], reverse=True)
    qualified = [row for row in table if row[2] >= 3]
    best = (qualified or table)[0][0]
    return best, bool(qualified), table


def quintiles(stocks, spy, exit_name, ranker, eligible=None, costs=Costs()):
    """Average R of every strategy trade, grouped by quintile of a ranking score at the
    signal (quintile 1 = picked first by that ranker)."""
    spy_ok = market_ok_days(spy)
    spy_index = {b.day.isoformat(): i for i, b in enumerate(spy)}
    scored = {"in": [], "out": []}
    for symbol, bars in stocks.items():
        ind = Indicators.of(bars)
        index = {b.day.isoformat(): i for i, b in enumerate(bars)}
        for trade in simulate_stock(symbol, bars, STRATEGY, EXITS[exit_name], costs, spy_ok, eligible):
            i = index[trade.day] - 1
            k = spy_index.get(bars[i].day.isoformat())
            context = {"spy_return_126": spy[k].close / spy[k - 126].close - 1 if k and k >= 126 else None}
            score = RANKERS[ranker](symbol, bars, ind, i, context)
            scored["in" if trade.day <= IS_END else "out"].append((score, trade.r))
    result = {}
    for part, rows in scored.items():
        rows.sort(key=lambda row: row[0])
        n = len(rows)
        buckets = []
        for q in range(5):
            chunk = [r for _, r in rows[q * n // 5:(q + 1) * n // 5]]
            m, se = mean_se(chunk)
            buckets.append({"n": len(chunk), "mean_r": round(m, 4), "se": round(se, 4)})
        result[part] = buckets
    return result


# ---- phase 2 -------------------------------------------------------------------------

def clean_series(bars: list[Bar], spans: list[tuple[str, str]], max_move: float = 0.5,
                 max_gap_days: int = 10) -> list[Bar]:
    """Alpaca serves a ticker's current owner: an old S&P member's file can continue
    (or start) with another company's prices. Split the series at one-day moves above
    max_move and at gaps over max_gap_days calendar days, and keep the piece that
    covers most of the symbol's index membership (empty if none does)."""
    pieces, start = [], 0
    for k in range(1, len(bars)):
        a, b = bars[k - 1], bars[k]
        if (a.close > 0 and abs(b.close / a.close - 1) > max_move) or (b.day - a.day).days > max_gap_days:
            pieces.append(bars[start:k])
            start = k
    pieces.append(bars[start:])
    if len(pieces) == 1:
        return bars

    def member_days(piece):
        return sum(1 for bar in piece if any(s <= bar.day.isoformat() < e for s, e in spans))
    best = max(pieces, key=member_days)
    return best if member_days(best) else []


def clean_universe(stocks: dict, spells: dict, minimum_bars: int = 210) -> tuple[dict, dict]:
    cleaned, report = {}, {"cut": [], "dropped": []}
    for symbol, bars in stocks.items():
        kept = clean_series(bars, spells.get(symbol, []))
        if len(kept) < minimum_bars:
            report["dropped"].append(symbol)
            continue
        if len(kept) < len(bars):
            report["cut"].append(symbol)
        cleaned[symbol] = kept
    return cleaned, report


def audit(stocks: dict, max_move: float = 0.5) -> list[tuple[str, float, str]]:
    """Symbols with a one-day close-to-close move above max_move: a real event, or bad
    data such as a ticker reused by another company. Listed, not removed."""
    flagged = []
    for symbol, bars in stocks.items():
        moves = [(abs(b.close / a.close - 1), b.day.isoformat()) for a, b in zip(bars, bars[1:]) if a.close > 0]
        if moves:
            worst = max(moves)
            if worst[0] > max_move:
                flagged.append((symbol, round(worst[0], 2), worst[1]))
    return sorted(flagged, key=lambda row: -row[1])


def trade_edge(stocks, spy, exit_name, eligible=None, costs=Costs()):
    spy_ok = market_ok_days(spy)
    out = {}
    for strategy in (STRATEGY, BASELINE):
        trades = []
        for symbol, bars in stocks.items():
            trades += simulate_stock(symbol, bars, strategy, EXITS[exit_name], costs, spy_ok, eligible)
        out[strategy] = {part: mean_se([t.r for t in trades if (t.day <= IS_END) == (part == "in")])
                         for part in ("in", "out")}
        out[strategy]["n"] = len(trades)
        out[strategy]["extreme"] = [(t.symbol, t.day, round(t.r, 2)) for t in
                                    sorted(trades, key=lambda t: -abs(t.r))[:3]]
    edges = {}
    for part in ("in", "out"):
        (ms, ses), (mb, seb) = out[STRATEGY][part], out[BASELINE][part]
        se = math.sqrt(ses ** 2 + seb ** 2)
        edges[part] = {"strategy_r": round(ms, 4), "baseline_r": round(mb, 4), "edge": round(ms - mb, 4),
                       "t": round((ms - mb) / se, 2) if se else 0.0}
    return {"n_strategy": out[STRATEGY]["n"], "n_baseline": out[BASELINE]["n"],
            "extreme": out[STRATEGY]["extreme"] + out[BASELINE]["extreme"], **edges}


# ---- report ---------------------------------------------------------------------------

def pct(x):
    return f"{x:.1%}"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def portfolio_rows(runs, names, exit_name, part):
    rows = []
    for name in names:
        s = runs[(name, exit_name)][part]
        rows.append([name, pct(s["cagr"]), pct(s["max_drawdown"]), f"{s['sharpe']:.2f}", f"{s['calmar']:.2f}",
                     f"{s['beta']:.2f}", pct(s["alpha"]), s["trades"], f"{s['expectancy_r']:+.3f}",
                     pct(s["avg_exposure"])])
    return rows


PORTFOLIO_HEADER = ["method", "CAGR", "max DD", "Sharpe", "Calmar", "beta", "alpha / yr", "trades",
                    "avg R", "exposure"]


def research(data: Path, exits: list[str], sp500: Path | None = None, membership: Path | None = None,
             log=print) -> tuple[str, dict]:
    out, data_json = [], {}
    stocks, spy = load_folder(data)
    log(f"Phase 1: {len(stocks)} stocks")
    runs = run_methods(stocks, spy, exits, log=log)
    first, last = next(iter(runs.values()))["period"]
    names = [method_name(r, c) for r, c in METHODS]
    best, qualified, ranking = choose_best(runs, names, exits)
    spy_full, spy_in, spy_out = (spy_segment(spy, first, last), spy_segment(spy, first, IS_END),
                                 spy_segment(spy, OOS_START, last))
    data_json["phase1"] = {"runs": {f"{k[0]}|{k[1]}": v for k, v in runs.items()}, "best": best,
                           "qualified": qualified, "ranking": ranking,
                           "spy": {"full": spy_full, "in_sample": spy_in, "out_of_sample": spy_out}}

    out.append("# Swing portfolio research\n")
    out.append(f"Period {first} to {last}. In-sample to {IS_END}, out-of-sample from {OOS_START}. "
               f"$100k, 1% risk per trade, max 8 positions, 20% per position, no margin, no new entries "
               f"after a 3% down day. Correlation cap: skip a signal whose 60-day correlation with a held "
               f"or chosen stock is above {MAX_CORRELATION}. Sharpe has no risk-free rate; alpha and beta "
               f"are from daily returns against SPY.\n")

    out.append("## Phase 1: selection methods (stock list in `--data`)\n")
    out.append("Pre-registered rule: qualify by beating the baseline's in-sample Sharpe under at least 3 "
               "of 4 exits; best = highest average in-sample Sharpe. Out-of-sample is reported, not used.\n")
    out.append(table(["method", "avg in-sample Sharpe", "exits where it beats baseline (IS)"],
                     [[n, f"{s:.2f}", f"{b}/4"] for n, s, b in ranking]) + "\n")
    out.append(f"**Best method: `{best}`**" + ("" if qualified else
               " — no method qualified; this is only the best of a failing field") + "\n")

    for part, label, spy_stats in (("in_sample", "In-sample", spy_in), ("out_of_sample", "Out-of-sample", spy_out)):
        out.append(f"### {label}\n")
        for exit_name in exits:
            rows = portfolio_rows(runs, names + ["baseline"], exit_name, part)
            rows.append(["SPY buy & hold", pct(spy_stats["cagr"]), pct(spy_stats["max_drawdown"]),
                         f"{spy_stats['sharpe']:.2f}", f"{spy_stats['calmar']:.2f}", "1.00", "0.0%", "-", "-", "100%"])
            out.append(f"**{exit_name}**\n")
            out.append(table(PORTFOLIO_HEADER, rows) + "\n")

    out.append("### Capacity: how many signals each portfolio could act on (full period)\n")
    cap_rows = []
    for exit_name in exits:
        for name in ("rsi", "random", best, "baseline"):
            r = runs[(name, exit_name)]
            cap_rows.append([exit_name, name, r["signals_seen"], r["signals_taken"],
                             pct(r["signals_taken"] / r["signals_seen"]) if r["signals_seen"] else "-",
                             pct(r["full"]["avg_exposure"])])
    out.append(table(["exit", "method", "signals available", "taken", "share taken", "avg exposure"],
                     cap_rows) + "\n")

    out.append("### Does the ranking score predict the trade? (all strategy trades, by quintile)\n")
    out.append("Quintile 1 is what the ranker picks first. If quintile 1 is not better than quintile 5, "
               "the ranking adds nothing.\n")
    q_rows, data_json["quintiles"] = [], {}
    for exit_name in ("connors", "target-2r"):
        for ranker in ("rsi", "distance", "strength", "low-vol"):
            q = quintiles(stocks, spy, exit_name, ranker)
            data_json["quintiles"][f"{exit_name}|{ranker}"] = q
            for part in ("in", "out"):
                q_rows.append([exit_name, ranker, "IS" if part == "in" else "OOS"] +
                              [f"{b['mean_r']:+.3f}" for b in q[part]] + [q[part][0]["n"]])
    out.append(table(["exit", "ranker", "period", "Q1 (first)", "Q2", "Q3", "Q4", "Q5 (last)", "trades / quintile"],
                     q_rows) + "\n")

    # phase 2 ---------------------------------------------------------------------------
    if sp500 and membership:
        spells = load_membership(membership)
        big, big_spy = load_folder(sp500)
        flagged = audit(big)
        big, cleaning = clean_universe(big, spells)
        cov = coverage(big, spells, [b.day.isoformat() for b in big_spy if first <= b.day.isoformat() <= last])
        data_json["coverage"] = cov
        log(f"Phase 2: {len(big)} S&P stocks with data, coverage {cov['member_days_covered']:.0%}")
        pit, biased = point_in_time(spells), todays_members(spells)
        methods = [("rsi", None), ("random", None)]
        best_ranker, best_corr = (best.removesuffix("+corr"), MAX_CORRELATION if best.endswith("+corr") else None)
        if (best_ranker, best_corr) not in methods:
            methods.insert(0, (best_ranker, best_corr))
        names2 = [method_name(r, c) for r, c in methods] + ["baseline"]
        runs_pit = run_methods(big, big_spy, exits, methods, eligible=pit, log=log)
        runs_now = run_methods(big, big_spy, exits, methods, eligible=biased, log=log)
        data_json["phase2"] = {"point_in_time": {f"{k[0]}|{k[1]}": v for k, v in runs_pit.items()},
                               "todays_members": {f"{k[0]}|{k[1]}": v for k, v in runs_now.items()}}

        out.append("## Phase 2: S&P 500 with point-in-time membership\n")
        out.append(f"Membership: {cov['symbols_in_index']} symbols were in the index at some point; "
                   f"{cov['symbols_with_data']} have Alpaca data, covering {pct(cov['member_days_covered'])} "
                   f"of member-days. Missing ({cov['missing_count']}), mostly delisted or renamed: "
                   f"{', '.join(cov['missing_examples'])}{' …' if cov['missing_count'] > 40 else ''}\n")
        out.append("A stock can only be bought on days it was in the index (it can still be sold after it "
                   "leaves). The 'today's members' version lets the 2026 members trade over the whole "
                   "period, the usual survivorship-biased setup; the gap between the two is the bias.\n")

        data_json["phase2"]["audit"] = flagged
        data_json["phase2"]["cleaning"] = cleaning
        out.append(f"Data check: Alpaca serves a ticker's current owner, so an old member's file can contain "
                   f"another company's prices (e.g. a reused ticker). {len(flagged)} raw files had a one-day "
                   f"move above 50%: " + ", ".join(f"{s} {m:.0%} {d}" for s, m, d in flagged[:25])
                   + (" …" if len(flagged) > 25 else "") + ". Each series is split at such moves and at gaps "
                   f"over 10 days, keeping the piece that covers the stock's index membership: "
                   f"{len(cleaning['cut'])} cut, {len(cleaning['dropped'])} dropped "
                   f"({', '.join(cleaning['dropped'][:20])}). A position whose data ends is sold at the last close.\n")
        out.append(f"Tradability (strategy and baseline alike): price ≥ ${MIN_PRICE:.0f}, 20-day average "
                   f"dollar volume ≥ ${MIN_DOLLAR_VOLUME / 1e6:.0f}M, planned risk ≥ {MIN_RISK_PCT:.0%} of price.\n")
        edge_rows, data_json["phase2"]["trade_edge"] = [], {}
        for exit_name in exits:
            for label, eligible in (("point-in-time", pit), ("today's members", biased)):
                e = trade_edge(big, big_spy, exit_name, eligible)
                data_json["phase2"]["trade_edge"][f"{exit_name}|{label}"] = e
                for part in ("in", "out"):
                    p = e[part]
                    edge_rows.append([exit_name, label, "IS" if part == "in" else "OOS", f"{p['strategy_r']:+.3f}",
                                      f"{p['baseline_r']:+.3f}", f"**{p['edge']:+.3f}**", f"{p['t']:.1f}"])
        out.append("### Per-trade edge over the baseline\n")
        out.append(table(["exit", "universe", "period", "strategy avg R", "baseline avg R", "edge", "edge t"],
                         edge_rows) + "\n")
        extremes = sorted({x for e in data_json["phase2"]["trade_edge"].values() for x in e["extreme"]},
                          key=lambda x: -abs(x[2]))[:8]
        out.append("Largest single trades (R), to spot data problems: "
                   + ", ".join(f"{s} {d} {r:+.1f}R" for s, d, r in extremes) + "\n")

        spy2_in, spy2_out = spy_segment(big_spy, first, IS_END), spy_segment(big_spy, OOS_START, last)
        for label, runs2 in (("point-in-time", runs_pit), ("today's members (biased)", runs_now)):
            out.append(f"### Portfolio, {label}\n")
            for part, spy_stats, plabel in (("in_sample", spy2_in, "in-sample"), ("out_of_sample", spy2_out, "out-of-sample")):
                for exit_name in exits:
                    rows = portfolio_rows(runs2, names2, exit_name, part)
                    rows.append(["SPY buy & hold", pct(spy_stats["cagr"]), pct(spy_stats["max_drawdown"]),
                                 f"{spy_stats['sharpe']:.2f}", f"{spy_stats['calmar']:.2f}", "1.00", "0.0%",
                                 "-", "-", "100%"])
                    out.append(f"**{exit_name}, {plabel}**\n")
                    out.append(table(PORTFOLIO_HEADER, rows) + "\n")
    return "\n".join(out), data_json


def main(argv=None):
    parser = argparse.ArgumentParser(description="Swing portfolio selection and universe research.")
    parser.add_argument("--data", required=True, help="Folder of daily CSVs incl. SPY.csv (phase 1)")
    parser.add_argument("--sp500-data", help="Folder of daily CSVs for S&P 500 symbols incl. SPY.csv")
    parser.add_argument("--membership", help="sp500_membership.csv")
    parser.add_argument("--exits", nargs="+", default=list(EXITS), choices=list(EXITS))
    parser.add_argument("--out")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    report, data = research(Path(args.data), args.exits,
                            Path(args.sp500_data) if args.sp500_data else None,
                            Path(args.membership) if args.membership else None)
    print(report)
    if args.out:
        Path(args.out).write_text(report)
    if args.json:
        Path(args.json).write_text(json.dumps(data, indent=1, default=str))


if __name__ == "__main__":
    main()

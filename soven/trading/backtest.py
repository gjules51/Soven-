"""
Backtester: replays sessions bar by bar and grades strategies against the goal.

Fill rules are deliberately pessimistic so results are not flattering:
- Entry at the open of the bar after the signal, plus slippage.
- If a bar touches both stop and target, the stop is assumed hit first.
- A gap through the stop fills at the bar's open (worse than the stop).
- Any open trade is closed at the session's last close (no overnight holds).
- Commission is charged on both sides.

"Hit" means the take-profit was actually reached. Trades closed at the end of
the day with a small gain are counted separately, not as hits.

Run:  python -m soven.trading.backtest data/bars/*.csv --market data/bars/SPY.csv
"""

import argparse
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from soven.trading.bars import Bar, by_day, load_csv
from soven.trading.strategy import (DEFAULT_REWARD_R, MIN_REWARD_R, STRATEGIES, Context,
                                    OpeningRangeBreakout, build)

GOAL_REWARD_R = MIN_REWARD_R
GOAL_HIT_RATE = 0.60
GOAL_WIN_RATE = GOAL_HIT_RATE      # kept for older callers
COMPARE_REWARDS = (1.5, 2.0, 3.0)
MIN_TRADES_FOR_VERDICT = 100
EDGE_T_STAT = 2.0                  # average R at least 2 standard errors above zero
PRIOR_SESSIONS = 20


@dataclass
class Trade:
    day: str
    side: str
    entry: float
    stop: float
    target: float
    exit: float
    exit_reason: str   # "target", "stop" or "close"
    r: float           # result in multiples of risk, after costs


@dataclass
class Report:
    reward_r: float
    trades: int
    hits: int            # take-profit reached
    hit_rate: float
    stop_rate: float
    close_rate: float    # closed at end of day
    wins: int            # any trade with r > 0
    win_rate: float
    avg_r: float
    expectancy_r: float
    t_stat: float
    profit_factor: float
    max_drawdown_r: float
    breakeven_win_rate: float
    meets_goal: bool
    label: str
    verdict: str


def simulate_session(session: list[Bar], strategy, slippage: float = 0.0,
                     commission: float = 0.0, context: Context | None = None) -> Trade | None:
    signal = strategy.signal(session, context)
    if signal is None or signal.index + 1 >= len(session):
        return None

    long = signal.side == "long"
    direction = 1 if long else -1
    entry = session[signal.index + 1].open + direction * slippage
    risk = (entry - signal.stop) * direction
    if risk <= 0:
        return None  # price already gapped past the stop
    target = entry + direction * risk * signal.reward_r

    exit_price, reason = None, "close"
    for bar in session[signal.index + 1:]:
        stop_hit = bar.low <= signal.stop if long else bar.high >= signal.stop
        target_hit = bar.high >= target if long else bar.low <= target
        if stop_hit:
            gapped = bar.open < signal.stop if long else bar.open > signal.stop
            exit_price, reason = (bar.open if gapped else signal.stop), "stop"
            break
        if target_hit:
            exit_price, reason = target, "target"
            break
    if exit_price is None:
        exit_price = session[-1].close

    exit_price -= direction * slippage
    pnl = (exit_price - entry) * direction - 2 * commission
    return Trade(
        day=session[0].day.isoformat(), side=signal.side, entry=round(entry, 4),
        stop=round(signal.stop, 4), target=round(target, 4),
        exit=round(exit_price, 4), exit_reason=reason, r=round(pnl / risk, 4),
    )


def simulate(bars: list[Bar], strategy, market: list[Bar] | None = None,
             slippage: float = 0.0, commission: float = 0.0) -> list[Trade]:
    sessions = by_day(bars)
    market_by_day = {s[0].day: s for s in by_day(market)} if market else {}
    trades = []
    for number, session in enumerate(sessions):
        context = Context(prior=sessions[max(0, number - PRIOR_SESSIONS):number],
                          market=market_by_day.get(session[0].day))
        trade = simulate_session(session, strategy, slippage, commission, context)
        if trade:
            trades.append(trade)
    return trades


def run(bars: list[Bar], strategy=None, slippage: float = 0.0, commission: float = 0.0,
        market: list[Bar] | None = None) -> tuple[list[Trade], Report]:
    strategy = strategy or OpeningRangeBreakout()
    trades = simulate(bars, strategy, market, slippage, commission)
    return trades, grade(trades, getattr(strategy, "reward_r", DEFAULT_REWARD_R))


def split_day(bars: list[Bar], train_fraction: float = 0.7) -> str:
    """First day of the out-of-sample part."""
    days = [session[0].day.isoformat() for session in by_day(bars)]
    return days[min(len(days) - 1, int(len(days) * train_fraction))] if days else ""


def grade(trades: list[Trade], reward_r: float = DEFAULT_REWARD_R,
          goal_hit_rate: float = GOAL_HIT_RATE, goal_win_rate: float | None = None) -> Report:
    goal = goal_win_rate if goal_win_rate is not None else goal_hit_rate
    count = len(trades)
    results = [trade.r for trade in trades]
    hits = sum(1 for trade in trades if trade.exit_reason == "target")
    stops = sum(1 for trade in trades if trade.exit_reason == "stop")
    closes = count - hits - stops
    wins = sum(1 for r in results if r > 0)
    gains = sum(r for r in results if r > 0)
    losses = -sum(r for r in results if r < 0)
    expectancy = sum(results) / count if count else 0.0

    if count > 1:
        variance = sum((r - expectancy) ** 2 for r in results) / (count - 1)
        t_stat = expectancy / math.sqrt(variance / count) if variance > 0 else 0.0
    else:
        t_stat = 0.0

    equity = peak = drawdown = 0.0
    for r in results:
        equity += r
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)

    hit_rate = hits / count if count else 0.0
    breakeven = 1 / (1 + reward_r)

    if count < MIN_TRADES_FOR_VERDICT:
        meets, label, verdict = False, "TOO FEW", (
            f"Not enough trades ({count}). Need at least {MIN_TRADES_FOR_VERDICT}.")
    elif hit_rate >= goal and reward_r >= GOAL_REWARD_R and expectancy > 0:
        meets, label, verdict = True, "MEETS GOAL", (
            f"{hit_rate:.0%} of trades hit {reward_r}R. Check out-of-sample, then paper trade.")
    elif expectancy > 0 and t_stat >= EDGE_T_STAT:
        meets, label, verdict = False, "EDGE", (
            f"Real-looking edge (+{expectancy:.2f}R/trade, t={t_stat:.1f}) "
            f"but only {hit_rate:.0%} hit {reward_r}R.")
    elif expectancy > 0:
        meets, label, verdict = False, "MAYBE", (
            f"Slightly profitable (+{expectancy:.2f}R/trade) but t={t_stat:.1f}: could be luck.")
    else:
        meets, label, verdict = False, "LOSING", (
            f"Losing ({expectancy:+.2f}R/trade); {hit_rate:.0%} hit {reward_r}R.")

    return Report(
        reward_r=reward_r, trades=count, hits=hits, hit_rate=round(hit_rate, 4),
        stop_rate=round(stops / count, 4) if count else 0.0,
        close_rate=round(closes / count, 4) if count else 0.0,
        wins=wins, win_rate=round(wins / count, 4) if count else 0.0,
        avg_r=round(expectancy, 4), expectancy_r=round(expectancy, 4), t_stat=round(t_stat, 2),
        profit_factor=round(gains / losses, 3) if losses else (999.0 if gains else 0.0),
        max_drawdown_r=round(drawdown, 3), breakeven_win_rate=round(breakeven, 4),
        meets_goal=meets, label=label, verdict=verdict,
    )


def walk_forward(bars: list[Bar], strategy=None, train_fraction: float = 0.7,
                 market: list[Bar] | None = None, **costs):
    """Grade the first part (in-sample) and the last part (out-of-sample) separately."""
    strategy = strategy or OpeningRangeBreakout()
    trades = simulate(bars, strategy, market, **costs)
    cut = split_day(bars, train_fraction)
    reward = strategy.reward_r
    return (grade([t for t in trades if t.day < cut], reward),
            grade([t for t in trades if t.day >= cut], reward))


def compare(bars: list[Bar], rewards=COMPARE_REWARDS, range_bars: int = 6,
            strategies=("orb",), market: list[Bar] | None = None, **costs) -> list[dict]:
    """Backtest strategies at several reward:risk targets. Returns rows with their trades."""
    cut = split_day(bars)
    rows = []
    for name in strategies:
        for reward in rewards:
            strategy = build(name, reward)
            if hasattr(strategy, "range_bars"):
                strategy.range_bars = range_bars
            trades = simulate(bars, strategy, market, **costs)
            out = [t for t in trades if t.day >= cut]
            rows.append({
                "strategy": name, "reward_r": reward,
                "all": asdict(grade(trades, reward)),
                "in_sample": asdict(grade([t for t in trades if t.day < cut], reward)),
                "out_of_sample": asdict(grade(out, reward)),
                "_trades": trades, "_out": out,
            })
    return rows


HEADER = (f"{'strategy':<18} {'target':>6} {'trades':>6} {'hit%':>6} {'stop%':>6} {'eod%':>6} "
          f"{'avgR':>7} {'t':>5} {'PF':>6} {'OOS avgR':>9} {'OOS hit%':>9}  verdict")


def summary_table(rows: list[dict]) -> str:
    lines = [HEADER]
    for row in rows:
        a, o = row["all"], row["out_of_sample"]
        lines.append(
            f"{row.get('strategy', 'orb'):<18} {row['reward_r']:>5}R {a['trades']:>6} "
            f"{a['hit_rate']:>6.1%} {a['stop_rate']:>6.1%} {a['close_rate']:>6.1%} "
            f"{a['expectancy_r']:>+7.3f} {a['t_stat']:>5.1f} {a['profit_factor']:>6.2f} "
            f"{o['expectancy_r']:>+9.3f} {o['hit_rate']:>9.1%}  {a['label']}: {a['verdict']}"
        )
    return "\n".join(lines)


def combined(per_stock: dict[str, list[dict]]) -> list[dict]:
    """Pool every stock's trades per strategy and target."""
    pooled: dict = {}
    for rows in per_stock.values():
        for row in rows:
            key = (row["strategy"], row["reward_r"])
            entry = pooled.setdefault(key, {"trades": [], "out": []})
            entry["trades"] += row["_trades"]
            entry["out"] += row["_out"]
    result = [
        {"strategy": name, "reward_r": reward,
         "all": asdict(grade(data["trades"], reward)),
         "out_of_sample": asdict(grade(data["out"], reward))}
        for (name, reward), data in pooled.items()
    ]
    return sorted(result, key=lambda row: (row["all"]["trades"] >= MIN_TRADES_FOR_VERDICT,
                                           row["all"]["expectancy_r"]), reverse=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backtest intraday strategies.")
    parser.add_argument("csv", nargs="+", help="Intraday bars: time,open,high,low,close,volume")
    parser.add_argument("--strategy", nargs="+", default=list(STRATEGIES), choices=list(STRATEGIES))
    parser.add_argument("--market", help="SPY bars CSV for the +spy strategies")
    parser.add_argument("--range-bars", type=int, default=6)
    parser.add_argument("--reward-r", type=float, nargs="+", default=list(COMPARE_REWARDS),
                        help=f"Targets to test (minimum {MIN_REWARD_R})")
    parser.add_argument("--slippage", type=float, default=0.01, help="Per side, in price units")
    parser.add_argument("--commission", type=float, default=0.0, help="Per share, per side")
    parser.add_argument("--json", help="Also write full results to this JSON file")
    args = parser.parse_args(argv)

    market = load_csv(args.market) if args.market else None
    names = [n for n in args.strategy if market or not n.endswith("+spy")]
    if len(names) < len(args.strategy):
        print("No --market file: skipping the +spy strategies.")
    costs = {"slippage": args.slippage, "commission": args.commission}

    per_stock = {}
    for path in args.csv:
        bars = load_csv(path)
        per_stock[Path(path).stem] = compare(bars, args.reward_r, args.range_bars, names, market, **costs)

    pooled = combined(per_stock)
    print(f"\n== ALL STOCKS COMBINED ({', '.join(per_stock)}) — best first ==")
    print(summary_table(pooled))
    for stock, rows in per_stock.items():
        print(f"\n== {stock} ==")
        print(summary_table(rows))

    if args.json:
        clean = {stock: [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
                 for stock, rows in per_stock.items()}
        Path(args.json).write_text(json.dumps({"combined": pooled, "per_stock": clean}, indent=2))


if __name__ == "__main__":
    main()

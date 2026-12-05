"""
Backtester: replays sessions bar by bar and grades a strategy against the goal.

Fill rules are deliberately pessimistic so results are not flattering:
- Entry at the open of the bar after the signal, plus slippage.
- If a bar touches both stop and target, the stop is assumed hit first.
- A gap through the stop fills at the bar's open (worse than the stop).
- Any open trade is closed at the session's last close (no overnight holds).
- Commission is charged on both sides.

Run:  python -m soven.trading.backtest path/to/bars.csv
      (tests 1.5R, 2R and 3R side by side)
"""

import argparse
import json
from dataclasses import asdict, dataclass

from soven.trading.bars import Bar, by_day, load_csv
from soven.trading.strategy import DEFAULT_REWARD_R, MIN_REWARD_R, OpeningRangeBreakout

GOAL_REWARD_R = MIN_REWARD_R
GOAL_WIN_RATE = 0.60
COMPARE_REWARDS = (1.5, 2.0, 3.0)
MIN_TRADES_FOR_VERDICT = 100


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
    wins: int
    win_rate: float
    avg_r: float
    expectancy_r: float
    profit_factor: float
    max_drawdown_r: float
    breakeven_win_rate: float
    meets_goal: bool
    verdict: str


def simulate_session(session: list[Bar], strategy, slippage: float = 0.0,
                     commission: float = 0.0) -> Trade | None:
    signal = strategy.signal(session)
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


def run(bars: list[Bar], strategy=None, slippage: float = 0.0,
        commission: float = 0.0) -> tuple[list[Trade], Report]:
    strategy = strategy or OpeningRangeBreakout()
    trades = [
        trade for session in by_day(bars)
        if (trade := simulate_session(session, strategy, slippage, commission))
    ]
    return trades, grade(trades, getattr(strategy, "reward_r", DEFAULT_REWARD_R))


def grade(trades: list[Trade], reward_r: float = DEFAULT_REWARD_R,
          goal_win_rate: float = GOAL_WIN_RATE) -> Report:
    count = len(trades)
    wins = sum(1 for trade in trades if trade.r > 0)
    gains = sum(trade.r for trade in trades if trade.r > 0)
    losses = -sum(trade.r for trade in trades if trade.r < 0)
    total = sum(trade.r for trade in trades)

    equity = peak = drawdown = 0.0
    for trade in trades:
        equity += trade.r
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)

    win_rate = wins / count if count else 0.0
    breakeven = 1 / (1 + reward_r)
    expectancy = total / count if count else 0.0

    if count < MIN_TRADES_FOR_VERDICT:
        meets, verdict = False, (
            f"Not enough trades ({count}). Need at least {MIN_TRADES_FOR_VERDICT} "
            "before trusting any win rate."
        )
    elif win_rate >= goal_win_rate and reward_r >= GOAL_REWARD_R and expectancy > 0:
        meets, verdict = True, (
            "Meets the goal on this data. Next: check the out-of-sample part, "
            "then paper trade for at least a month."
        )
    elif expectancy > 0:
        meets, verdict = False, (
            f"Profitable (+{expectancy:.2f}R per trade) but {win_rate:.0%} wins at "
            f"{reward_r}R is under the {goal_win_rate:.0%} win-rate goal."
        )
    else:
        meets, verdict = False, (
            f"Losing: {win_rate:.0%} wins at {reward_r}R "
            f"(breakeven is {breakeven:.1%}, goal is {goal_win_rate:.0%})."
        )

    return Report(
        reward_r=reward_r, trades=count, wins=wins, win_rate=round(win_rate, 4),
        avg_r=round(expectancy, 4), expectancy_r=round(expectancy, 4),
        profit_factor=round(gains / losses, 3) if losses else float("inf") if gains else 0.0,
        max_drawdown_r=round(drawdown, 3), breakeven_win_rate=round(breakeven, 4),
        meets_goal=meets, verdict=verdict,
    )


def walk_forward(bars: list[Bar], strategy=None, train_fraction: float = 0.7, **costs):
    """Grade the first part (in-sample) and the last part (out-of-sample) separately.

    A strategy is only believable if the out-of-sample numbers hold up.
    """
    sessions = by_day(bars)
    cut = int(len(sessions) * train_fraction)
    flat = lambda group: [bar for session in group for bar in session]  # noqa: E731
    return run(flat(sessions[:cut]), strategy, **costs)[1], run(flat(sessions[cut:]), strategy, **costs)[1]


def compare(bars: list[Bar], rewards=COMPARE_REWARDS, range_bars: int = 6, **costs) -> list[dict]:
    """Backtest the same entries at several reward:risk targets."""
    rows = []
    for reward in rewards:
        strategy = OpeningRangeBreakout(range_bars=range_bars, reward_r=reward)
        _, everything = run(bars, strategy, **costs)
        in_sample, out_sample = walk_forward(bars, strategy, **costs)
        rows.append({"reward_r": reward, "all": asdict(everything),
                     "in_sample": asdict(in_sample), "out_of_sample": asdict(out_sample)})
    return rows


def summary_table(rows: list[dict]) -> str:
    lines = ["target  trades  win%   breakeven  avg R/trade  profit factor  out-of-sample win%  verdict"]
    for row in rows:
        a, o = row["all"], row["out_of_sample"]
        lines.append(
            f"{row['reward_r']:>4}R  {a['trades']:>6}  {a['win_rate']:>5.1%}  {a['breakeven_win_rate']:>8.1%}"
            f"  {a['expectancy_r']:>+11.3f}  {a['profit_factor']:>13}  {o['win_rate']:>17.1%}  {a['verdict']}"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backtest the opening-range breakout.")
    parser.add_argument("csv", nargs="+", help="Intraday bars: time,open,high,low,close,volume")
    parser.add_argument("--range-bars", type=int, default=6)
    parser.add_argument("--reward-r", type=float, nargs="+", default=list(COMPARE_REWARDS),
                        help=f"Targets to test (minimum {MIN_REWARD_R})")
    parser.add_argument("--slippage", type=float, default=0.01, help="Per side, in price units")
    parser.add_argument("--commission", type=float, default=0.0, help="Per share, per side")
    parser.add_argument("--json", action="store_true", help="Print full JSON results")
    parser.add_argument("--trades", action="store_true", help="Print every trade (first target)")
    args = parser.parse_args(argv)

    costs = {"slippage": args.slippage, "commission": args.commission}
    for path in args.csv:
        bars = load_csv(path)
        rows = compare(bars, args.reward_r, args.range_bars, **costs)
        print(f"\n== {path} ({len(bars)} bars) ==")
        print(summary_table(rows))
        if args.json:
            print(json.dumps(rows, indent=2))
        if args.trades:
            strategy = OpeningRangeBreakout(range_bars=args.range_bars, reward_r=args.reward_r[0])
            for trade in run(bars, strategy, **costs)[0]:
                print(json.dumps(asdict(trade)))


if __name__ == "__main__":
    main()

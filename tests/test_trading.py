"""Tests for the day-trading backtester."""

import random
from datetime import datetime, timedelta

from soven.trading.backtest import MIN_TRADES_FOR_VERDICT, grade, run, simulate_session, Trade
from soven.trading.bars import Bar, load_csv
from soven.trading.risk import RiskRules, can_trade, position_size
from soven.trading.strategy import OpeningRangeBreakout


def session(day, prices, volume=1000, start=None):
    """Build 5-minute bars from (open, high, low, close) tuples."""
    start = start or datetime(2026, 1, 1, 9, 30) + timedelta(days=day)
    return [
        Bar(start + timedelta(minutes=5 * i), o, h, l, c, volume)
        for i, (o, h, l, c) in enumerate(prices)
    ]


OPENING = [(100, 101, 99, 100)] * 6  # range 99-101


def test_long_breakout_hits_target_at_1_2r():
    bars = session(0, OPENING + [
        (100.5, 101.6, 100.4, 101.5),   # breaks out, signal
        (101.5, 101.6, 101.4, 101.5),   # entry at 101.5
        (101.5, 103.0, 101.4, 102.9),   # target reached
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.side == "long"
    assert trade.exit_reason == "target"
    assert abs(trade.r - 1.2) < 1e-6


def test_stop_wins_when_bar_touches_both():
    bars = session(0, OPENING + [
        (100.5, 101.6, 100.4, 101.5),
        (101.5, 101.6, 101.4, 101.5),
        (101.5, 104.0, 98.0, 100.0),    # touches both: assume stop
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.exit_reason == "stop"
    assert trade.r == -1


def test_open_trade_closes_at_end_of_session():
    bars = session(0, OPENING + [
        (100.5, 101.6, 100.4, 101.5),
        (101.5, 101.7, 101.4, 101.6),
        (101.6, 101.8, 101.5, 101.7),
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.exit_reason == "close"
    assert 0 < trade.r < 1.2


def test_short_breakdown():
    bars = session(0, OPENING + [
        (99.5, 99.6, 98.4, 98.5),
        (98.5, 98.6, 98.4, 98.5),
        (98.5, 98.6, 96.0, 96.5),
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.side == "short"
    assert trade.exit_reason == "target"


def test_small_samples_never_pass_the_goal():
    trades = [Trade("d", "long", 1, 0, 1.2, 1.2, "target", 1.2)] * 20
    report = grade(trades)
    assert report.win_rate == 1.0
    assert not report.meets_goal


def test_goal_needs_60_percent_wins_at_1_2r():
    win = Trade("d", "long", 1, 0, 1.2, 1.2, "target", 1.2)
    loss = Trade("d", "long", 1, 0, 1.2, 0, "stop", -1.0)
    passing = grade([win] * 60 + [loss] * 40)
    failing = grade([win] * 55 + [loss] * 45)
    assert passing.meets_goal and round(passing.expectancy_r, 2) == 0.32
    assert not failing.meets_goal
    assert round(passing.breakeven_win_rate, 3) == 0.455
    assert MIN_TRADES_FOR_VERDICT == 100


def test_random_walk_does_not_look_like_an_edge():
    rng = random.Random(7)
    bars = []
    for day in range(300):
        price, prices = 100.0, []
        for _ in range(78):
            step = rng.gauss(0, 0.15)
            o, c = price, price + step
            prices.append((o, max(o, c) + 0.05, min(o, c) - 0.05, c))
            price = c
        bars += session(day, prices, volume=rng.randint(500, 1500))
    _, report = run(bars, slippage=0.01)
    assert report.trades >= MIN_TRADES_FOR_VERDICT
    assert not report.meets_goal


def test_load_csv(tmp_path):
    path = tmp_path / "bars.csv"
    path.write_text(
        "Timestamp,Open,High,Low,Close,Volume\n"
        "2026-01-02T09:35:00,2,3,1,2.5,10\n"
        "2026-01-02T09:30:00,1,2,0.5,1.5,20\n"
    )
    bars = load_csv(path)
    assert [bar.close for bar in bars] == [1.5, 2.5]


def test_position_size_caps_risk_and_cash():
    rules = RiskRules(account=10_000)
    assert position_size(rules, entry=50, stop=49) == 50       # cash cap: 2500/50
    assert position_size(rules, entry=50, stop=45) == 20       # risk cap: 100/5
    assert position_size(rules, entry=50, stop=50) == 0


def test_daily_guard_rails():
    rules = RiskRules(account=10_000)
    assert can_trade(rules, trades_today=0, pnl_today=0)
    assert not can_trade(rules, trades_today=3, pnl_today=0)
    assert not can_trade(rules, trades_today=1, pnl_today=-300)

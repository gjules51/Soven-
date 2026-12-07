"""Tests for the swing-trading backtester."""

import random
from datetime import datetime, timedelta

import pytest

from soven.trading.bars import Bar
from soven.trading.swing import (Indicators, _trade, compare, ema, market_ok_days, rsi, simulate,
                                 sma)


def daily(prices, start=datetime(2020, 1, 1), volume=1000):
    """Daily bars from (open, high, low, close) tuples; one per calendar day."""
    return [Bar(start + timedelta(days=i), o, h, l, c, volume) for i, (o, h, l, c) in enumerate(prices)]


def test_indicators():
    assert sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    assert ema([1, 1, 1, 4], 3)[2:] == [1.0, 2.5]
    values = rsi([10, 11, 12, 11, 10, 9])
    assert values[2] == 100.0
    assert values[3] == 50.0 and values[-1] == 12.5


def test_trade_hits_target():
    bars = daily([(100, 101, 99, 100), (100, 101, 99.5, 100.5), (100.5, 110, 100, 109)])
    trade, exit_index = _trade(bars, 0, atr_value=1.0, reward_r=2.0, max_hold=15, slippage=0)
    # stop = 100 - 2*1 = 98, entry 100, risk 2, target 104
    assert trade.exit_reason == "target" and trade.r == 2.0 and exit_index == 2


def test_trade_stop_first_and_gap_through_stop():
    both = daily([(100, 101, 99, 100), (100, 101, 99.5, 100.5), (100.5, 110, 90, 100)])
    trade, _ = _trade(both, 0, 1.0, 2.0, 15, 0)
    assert trade.exit_reason == "stop" and trade.r == -1.0

    gap = daily([(100, 101, 99, 100), (100, 101, 99.5, 100.5), (95, 96, 94, 95)])
    trade, _ = _trade(gap, 0, 1.0, 2.0, 15, 0)
    assert trade.exit_reason == "stop" and trade.exit == 95 and trade.r == -2.5


def test_trade_times_out():
    bars = daily([(100, 101, 99, 100)] + [(100, 101, 99.5, 101)] * 5)
    trade, exit_index = _trade(bars, 0, 1.0, 3.0, max_hold=3, slippage=0)
    assert trade.exit_reason == "time" and exit_index == 3 and trade.r == 0.5


def uptrend_with_dips(days=400, seed=3):
    rng, price, prices = random.Random(seed), 50.0, []
    for i in range(days):
        change = -1.5 if i % 10 < 2 else 0.5  # steady climb with a sharp 2-day dip every 10 days
        change += rng.gauss(0, 0.2)
        o, c = price, price + change
        prices.append((o, max(o, c) + 0.3, min(o, c) - 0.3, c))
        price = c
    return daily(prices)


def test_pullback_trades_one_at_a_time_after_200_days():
    bars = uptrend_with_dips()
    trades = simulate(bars, "pullback", 2.0, max_hold=15)
    assert trades
    assert all(t.day >= bars[200].day.isoformat() for t in trades)
    days = [t.day for t in trades]
    assert days == sorted(days) and len(set(days)) == len(days)


def test_spy_filter_blocks_trades_when_market_is_down():
    bars = uptrend_with_dips()
    falling = daily([(200 - i * 0.3,) * 4 for i in range(400)])
    rising = daily([(50 + i * 0.3,) * 4 for i in range(400)])
    assert simulate(bars, "pullback+spy", 2.0, market_days=market_ok_days(falling)) == []
    assert simulate(bars, "pullback+spy", 2.0, market_days=market_ok_days(rising))
    with pytest.raises(ValueError):
        simulate(bars, "pullback+spy", 2.0)
    with pytest.raises(ValueError):
        simulate(bars, "pullback", 1.2)


def test_breakout_needs_new_high_and_volume():
    prices = [(100 + i * 0.05,) * 4 for i in range(230)]
    bars = daily(prices)
    jump = Bar(bars[-1].time + timedelta(days=1), 112, 115, 111.5, 114.5, 5000)
    after = [Bar(jump.time + timedelta(days=d), 114.5, 125, 114, 124, 1000) for d in range(1, 4)]
    ind_bars = bars + [jump] + after
    trades = simulate(ind_bars, "breakout", 1.5)
    assert len(trades) == 1 and trades[0].day == after[0].day.isoformat()
    assert Indicators.of(ind_bars).high20[230] < 115


def test_random_walk_finds_no_edge():
    rows = {}
    for seed in range(20):
        rng, price, prices = random.Random(seed), 100.0, []
        for _ in range(1500):
            c = price * (1 + rng.gauss(0, 0.015))
            prices.append((price, max(price, c) * 1.005, min(price, c) * 0.995, c))
            price = c
        rows[f"S{seed}"] = daily(prices, volume=1000 + seed)
    combined, per_stock, cut = compare(rows, strategies=["pullback", "breakout", "ema-bounce"])
    assert cut and len(per_stock) == 20
    for row in combined:
        assert row["all"]["label"] in ("LOSING", "MAYBE", "TOO FEW"), row


def test_baseline_trades_back_to_back():
    bars = uptrend_with_dips()
    trades = simulate(bars, "baseline", 1.5, max_hold=5)
    assert len(trades) > 20
    assert trades[0].day == bars[200].day.isoformat()   # first 200-day average is on bar 199

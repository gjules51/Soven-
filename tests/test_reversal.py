"""Morning reversal research module (synthetic 1-minute data, no network)."""

import csv
import math
from datetime import date, datetime, timedelta

from soven.trading import reversal
from soven.trading.alpaca import NEW_YORK
from soven.trading.reversal import Day, History, Minute, Rules, Trade


def minute(day, k, o, c, v=1000.0):
    t = datetime(day.year, day.month, day.day, 9, 30, tzinfo=NEW_YORK) + timedelta(minutes=k)
    return Minute(t, o, max(o, c) + 0.01, min(o, c) - 0.01, c, v)


def flat_day(day):
    """Swings between about 99.5 and 101 so yesterday's low is 99.5 and the ATR about 1.5."""
    bars, price = [], 100.25
    for k in range(390):
        nxt = 100.25 + 0.75 * math.sin(2 * math.pi * (k + 1) / 130)
        bars.append(minute(day, k, price, nxt))
        price = nxt
    return Day(day, [], bars)


def history(n=16):
    h = History()
    start = date(2024, 1, 1)
    for i in range(n):
        h.add(flat_day(start + timedelta(days=i)))
    return h


def path_day(day, prices):
    bars = [minute(day, k, a, b) for k, (a, b) in enumerate(zip(prices, prices[1:]))]
    while len(bars) < 390:
        bars.append(minute(day, len(bars), prices[-1], prices[-1]))
    return Day(day, [], bars)


def drop_and_reverse(fast=True):
    """Hover at 100.5, drop into yesterday's low (fast or slow), bounce through the target."""
    prices = [100.5] * 11
    p, k = 100.5, 0
    while p > 99.6:
        # fast: straight down; slow: two steps down, most of one back (5-minute bars overlap)
        p = round(p - 0.06 if fast else p + (-0.15 if k % 2 == 0 else 0.13), 4)
        prices.append(p)
        k += 1
    prices += [99.57, 99.62, 99.70, 99.78, 99.85]
    p = 99.85
    while p < 101.2:
        p = round(p + 0.05, 4)
        prices.append(p)
    return path_day(date(2024, 2, 1), prices)


def test_levels_include_prior_day_low():
    h = history()
    names = dict(reversal.levels_for(h, drop_and_reverse()))
    assert abs(names["prior day low"] - h.daily[-1][1]) < 1e-9
    assert 1.2 < h.atr() < 1.8


def test_fvg_detection():
    day = drop_and_reverse(fast=True)
    five = reversal.aggregate(day.reg, 5)
    assert reversal.has_fvg(five, 30, 6, "long")
    assert not reversal.has_fvg(five, 30, 6, "short")
    slow = drop_and_reverse(fast=False)
    assert not reversal.has_fvg(reversal.aggregate(slow.reg, 5), 60, 6, "long")


def test_base_rules_take_the_reversal_and_hit_3r():
    trade = reversal.find_trade(drop_and_reverse(), history(), Rules())
    assert trade is not None
    assert trade.side == "long" and trade.level in ("prior day low", "15m swing low")
    assert trade.reason == "target"
    assert trade.stop < 99.56 and trade.entry > trade.stop
    assert 2.8 < trade.r < 3.0               # 3R less a cent of slippage on the way out
    assert abs(trade.target - (trade.entry + 3 * (trade.entry - trade.stop))) < 1e-3


def test_slow_drop_needs_no_fvg_variant():
    slow = drop_and_reverse(fast=False)
    assert reversal.find_trade(slow, history(), Rules()) is None
    assert reversal.find_trade(slow, history(), Rules(need_fvg=False)) is not None


def test_stop_is_assumed_before_target_in_the_same_bar():
    day = drop_and_reverse()
    trade = reversal.find_trade(day, history(), Rules())
    k = next(i for i, b in enumerate(day.reg) if b.t.strftime("%H:%M") == trade.entry_time)
    wild = Minute(day.reg[k + 1].t, trade.entry, trade.target + 1, trade.stop - 1, trade.entry, 1)
    day.reg[k + 1] = wild
    again = reversal.find_trade(day, history(), Rules())
    assert again.reason == "stop" and again.r < -1


def test_big_day_filter():
    assert reversal.find_trade(drop_and_reverse(), history(), Rules(max_day_move=0.0)) is None


def make_trade(day, side="long", r=3.0, risk_pct=0.002, entry=400.0):
    return Trade(day, side, "x", "10:00", "10:30", entry, entry * (1 - risk_pct), 0, 0, "target",
                 r, risk_pct, 0.1)


def test_cash_account_is_capped_long_only_and_pdt_limited():
    days = [f"2024-03-{d:02d}" for d in range(1, 11)]
    trades = [make_trade(d) for d in days[:5]] + [make_trade(days[6], side="short")]
    result = reversal.account(trades, days, 40.0, "cash")
    assert result["trades_taken"] == 3 and result["skipped_pdt"] == 2
    assert result["skipped_other"] == 1          # the short
    # whole $40 in a trade with a 0.2% stop that makes 3R: +0.6% each time
    assert abs(result["end"] - 40 * 1.006 ** 3) < 0.01
    ideal = reversal.account(trades, days, 40.0, "ideal", pdt=False)
    assert ideal["trades_taken"] == 6 and abs(ideal["end"] - 40 * 1.3 ** 6) < 0.05


def test_mnq_skips_trades_too_big_for_the_account():
    result = reversal.account([make_trade("2024-03-01")], ["2024-03-01"], 40.0, "mnq")
    assert result["trades_taken"] == 0 and result["skipped_other"] == 1


def test_run_symbol_end_to_end(tmp_path):
    path = tmp_path / "QQQ.csv"
    start = date(2024, 1, 1)
    days = [flat_day(start + timedelta(days=i)) for i in range(16)] + [drop_and_reverse()]
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "open", "high", "low", "close", "volume"])
        for day in days:
            for b in day.reg:
                writer.writerow([b.t.isoformat(), b.o, b.h, b.l, b.c, b.v])
    res = reversal.run_symbol(path, seeds=2)
    assert res["days"] == 2 or res["days"] == 1
    assert res["variants"]["base"]["all"]["trades"] >= 1
    res["accounts"] = reversal.accounts_for(res, 40.0)
    text = reversal.markdown([res], 40.0)
    assert "random entries" in text and "1 MNQ contract" in text

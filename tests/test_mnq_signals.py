"""MNQ signal alerts (synthetic data, no network)."""

import math
from datetime import date

from soven.trading import daytrade, mnq_signals
from soven.trading.mnq_signals import CLOSE_OUT
from tests.test_reversal import path_day

DAY = date(2024, 2, 1)


def wave(up=True):
    """Rises (or falls) steadily with a wobble, then reverses after 13:00."""
    s = 1 if up else -1
    prices = [100 + s * 0.004 * k + 0.05 * math.sin(k / 7) for k in range(210)]
    prices += [prices[-1] - s * 0.01 * k for k in range(1, 182)]
    return path_day(DAY, [round(p, 4) for p in prices])


def same_as_backtest(day, sigma=0.001, prior=100.0):
    events, pos, _ = mnq_signals.replay(day.reg, CLOSE_OUT, [sigma] * 390, prior, 3)
    a = daytrade.to_arrays(day)
    ctx = daytrade.Context(prior, [sigma] * 390, None, day)
    trades = daytrade.noise(a, ctx)
    opens = [e for e in events if e.action in ("BUY", "SELL SHORT")]
    assert [e.k for e in opens] == [t[3] for t in trades]
    assert [1 if e.action == "BUY" else -1 for e in opens] == [t[0] for t in trades]
    assert pos == 0
    return events


def test_long_day_matches_backtest_entries_and_exits():
    events = same_as_backtest(wave(True))
    assert events[0].action == "BUY" and events[0].k == 60
    assert any(e.action == "EXIT LONG" for e in events)


def test_short_day_sells_short():
    events = same_as_backtest(wave(False))
    assert events[0].action == "SELL SHORT"


def test_partial_day_replay_keeps_position_and_pnl_scale():
    day = wave(True)
    events, pos, pnl = mnq_signals.replay(day.reg, 61, [0.001] * 390, 100.0, 3)
    assert [e.action for e in events] == ["BUY"] and pos == 1 and pnl == 0
    # a round trip of +$1 QQQ with 3 MNQ is about 3 * 82 = $246, less costs
    assert mnq_signals.NQ_PER_QQQ * mnq_signals.MNQ_DOLLARS * 3 == 246


def test_daily_cap_blocks_new_entries():
    day = wave(True)
    events, _, _ = mnq_signals.replay(day.reg, CLOSE_OUT, [0.001] * 390, 100.0, 3, daily_cap=-1e9)
    assert events == []


def test_describe_and_alerts_without_github(capsys):
    e = mnq_signals.Event(30, "BUY", 100.0, {})
    assert "10:00 ET" in mnq_signals.describe(e, 3) and "BUY 3 MNQ" in mnq_signals.describe(e, 3)
    alerts = mnq_signals.Alerts(repo="", token="")
    alerts.send("hello")
    assert alerts.log == ["hello"] and "hello" in capsys.readouterr().out


def test_max_entries_per_day():
    events, _, _ = mnq_signals.replay(wave(True).reg, CLOSE_OUT, [0.001] * 390, 100.0, 3, max_entries=1)
    assert [e.action for e in events if e.action in ("BUY", "SELL SHORT")] == ["BUY"]

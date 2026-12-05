"""Tests for the day-trading backtester."""

import random
from datetime import datetime, time, timedelta

import pytest

from soven.trading.alpaca import NEW_YORK, Alpaca
from soven.trading.backtest import (MIN_TRADES_FOR_VERDICT, Trade, combined, compare, grade,
                                    run, simulate_session, summary_table)
from soven.trading.bars import Bar, load_csv
from soven.trading.paper_trader import PaperTrader, should_start
from soven.trading.risk import RiskRules, can_trade, position_size
from soven.trading.strategy import (Context, GapFilter, MarketTrendFilter, OpeningRangeBreakout,
                                    Signal, VwapPullback, build)


def session(day, prices, volume=1000, start=None):
    """Build 5-minute bars from (open, high, low, close) tuples."""
    start = start or datetime(2026, 1, 1, 9, 30) + timedelta(days=day)
    return [
        Bar(start + timedelta(minutes=5 * i), o, h, l, c, volume)
        for i, (o, h, l, c) in enumerate(prices)
    ]


OPENING = [(100, 101, 99, 100)] * 6  # range 99-101


def test_long_breakout_hits_target_at_2r():
    bars = session(0, OPENING + [
        (100.5, 101.6, 100.4, 101.5),   # breaks out, signal
        (101.5, 101.6, 101.4, 101.5),   # entry 101.5, stop 100.3 (risk 1.2)
        (101.5, 104.0, 101.4, 103.9),   # target 103.9 reached
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.side == "long"
    assert trade.exit_reason == "target"
    assert abs(trade.r - 2.0) < 1e-6


def test_targets_below_1_5r_are_refused():
    OpeningRangeBreakout(reward_r=1.5)
    with pytest.raises(ValueError):
        OpeningRangeBreakout(reward_r=1.2)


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
    assert 0 < trade.r < 2


def test_short_breakdown():
    bars = session(0, OPENING + [
        (99.5, 99.6, 98.4, 98.5),
        (98.5, 98.6, 98.4, 98.5),
        (98.5, 98.6, 95.0, 95.5),
    ])
    trade = simulate_session(bars, OpeningRangeBreakout(volume_filter=False))
    assert trade.side == "short"
    assert trade.exit_reason == "target"


def test_small_samples_never_pass_the_goal():
    trades = [Trade("d", "long", 1, 0, 1.2, 1.2, "target", 1.2)] * 20
    report = grade(trades)
    assert report.win_rate == 1.0
    assert not report.meets_goal


def test_goal_needs_60_percent_wins():
    win = Trade("d", "long", 1, 0, 3, 3, "target", 3.0)
    loss = Trade("d", "long", 1, 0, 3, 0, "stop", -1.0)
    passing = grade([win] * 60 + [loss] * 40, reward_r=3.0)
    profitable = grade([win] * 35 + [loss] * 65, reward_r=3.0)
    losing = grade([win] * 20 + [loss] * 80, reward_r=3.0)
    assert passing.meets_goal and passing.expectancy_r == 1.4
    assert not profitable.meets_goal and profitable.label == "EDGE"
    assert losing.label == "LOSING"
    lucky = grade([win] * 26 + [loss] * 74, reward_r=3.0)
    assert lucky.expectancy_r > 0 and lucky.label == "MAYBE"
    assert passing.breakeven_win_rate == 0.25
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
    rows = compare(bars, strategies=("orb", "vwap-pullback"), slippage=0.01)
    assert [(row["strategy"], row["reward_r"]) for row in rows][:3] == [
        ("orb", 1.5), ("orb", 2.0), ("orb", 3.0)]
    for row in rows:
        assert row["all"]["trades"] >= MIN_TRADES_FOR_VERDICT
        assert not row["all"]["meets_goal"]
        assert row["all"]["label"] in ("LOSING", "MAYBE")
    # bigger targets are hit less often
    assert rows[0]["all"]["hit_rate"] > rows[2]["all"]["hit_rate"]
    assert "3.0R" in summary_table(rows)
    pooled = combined({"A": rows, "B": rows})
    assert len(pooled) == 6
    by_key = {(row["strategy"], row["reward_r"]): row["all"]["trades"] for row in rows}
    for row in pooled:
        assert row["all"]["trades"] == 2 * by_key[(row["strategy"], row["reward_r"])]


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


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status
        self.content, self.text = b"x", str(payload)

    def json(self):
        return self.payload


class FakeHttp:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = list(pages), {}, []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return FakeResponse(self.pages.pop(0))


def test_alpaca_bars_pages_and_keeps_regular_hours():
    http = FakeHttp([
        {"bars": [{"t": "2026-03-02T14:30:00Z", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 9},
                  {"t": "2026-03-02T13:00:00Z", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 9}],
         "next_page_token": "abc"},
        {"bars": [{"t": "2026-03-02T20:55:00Z", "o": 2, "h": 3, "l": 1, "c": 2, "v": 5}],
         "next_page_token": None},
    ])
    client = Alpaca("id", "secret", session=http)
    bars = client.bars("SPY", datetime(2026, 3, 2), datetime(2026, 3, 3))
    assert [bar.time.time() for bar in bars] == [time(9, 30), time(15, 55)]
    assert http.calls[1][2]["params"]["page_token"] == "abc"
    assert http.headers["APCA-API-KEY-ID"] == "id"


def test_alpaca_trades_only_on_paper():
    http = FakeHttp([{"id": "o1"}])
    Alpaca("id", "secret", session=http).bracket_order("SPY", "long", 10, 99.0, 104.0)
    method, url, kwargs = http.calls[0]
    assert url.startswith("https://paper-api.alpaca.markets/")
    assert kwargs["json"]["order_class"] == "bracket"
    assert kwargs["json"]["take_profit"]["limit_price"] == "104.00"


def test_should_start_only_near_the_open():
    assert should_start({"is_open": False, "timestamp": "2026-03-02T09:20:00-05:00",
                         "next_open": "2026-03-02T09:30:00-05:00"})
    assert not should_start({"is_open": False, "timestamp": "2026-03-02T08:20:00-05:00",
                             "next_open": "2026-03-02T09:30:00-05:00"})
    assert should_start({"is_open": True, "timestamp": "2026-03-02T09:40:00-05:00"})
    assert not should_start({"is_open": True, "timestamp": "2026-03-02T10:20:00-05:00"})


class FakeAlpaca:
    def __init__(self, bars):
        self._bars, self.orders = bars, []

    def account(self):
        return {"equity": "100000"}

    def positions(self):
        return []

    def bars(self, symbol, start, end):
        return self._bars

    def bracket_order(self, symbol, side, qty, stop, target):
        self.orders.append((symbol, side, qty, stop, target))
        return {"id": "o1"}


def test_paper_trader_orders_on_fresh_breakout_once(tmp_path, monkeypatch):
    monkeypatch.setattr("soven.trading.paper_trader.LOG", tmp_path / "log.jsonl")
    start = datetime(2026, 3, 2, 9, 30, tzinfo=NEW_YORK)
    bars = session(0, OPENING + [(100.5, 101.6, 100.4, 101.5)], start=start)
    client = FakeAlpaca(bars)
    trader = PaperTrader(client, ["spy"], OpeningRangeBreakout(volume_filter=False),
                         RiskRules(account=100_000))
    now = start + timedelta(minutes=35, seconds=20)
    trader.tick(now)
    trader.tick(now)
    assert len(client.orders) == 1
    symbol, side, qty, stop, target = client.orders[0]
    assert (symbol, side) == ("SPY", "long")
    assert abs(target - (101.5 + 2 * (101.5 - stop))) < 1e-9
    assert qty == position_size(RiskRules(account=100_000), 101.5, stop)


def test_end_of_day_gain_is_not_a_hit():
    trade = Trade("d", "long", 1, 0, 3, 1.1, "close", 0.1)
    report = grade([trade] * 120, reward_r=3.0)
    assert report.win_rate == 1.0
    assert report.hit_rate == 0.0 and report.close_rate == 1.0


def test_vwap_pullback_buys_dip_to_rising_vwap():
    climb = [(100 + i * 0.5, 100.6 + i * 0.5, 99.9 + i * 0.5, 100.5 + i * 0.5) for i in range(10)]
    # price far above VWAP; next bar dips down to VWAP and closes back up, green
    bars = session(0, climb)
    vwap_now = sum(((b.high + b.low + b.close) / 3) for b in bars) / len(bars)
    dip = (vwap_now + 0.3, vwap_now + 1.0, vwap_now - 0.05, vwap_now + 0.9)
    bars = session(0, climb + [dip])
    signal = VwapPullback().signal(bars)
    assert signal is not None and signal.side == "long" and signal.index == 10
    assert signal.stop < dip[2]


def gap_context(prev_close, opening_volume=1000):
    prior = [session(d, [(prev_close, prev_close, prev_close, prev_close)] * 6, volume=opening_volume)
             for d in range(5)]
    return Context(prior=prior)


def test_gap_filter_needs_gap_volume_and_direction():
    gap = GapFilter()
    long = Signal(6, "long", 99, 2.0)
    short = Signal(6, "short", 101, 2.0)
    up_gap_heavy = session(10, [(102, 103, 101, 102)] * 8, volume=2000)
    up_gap_light = session(10, [(102, 103, 101, 102)] * 8, volume=1000)
    flat_heavy = session(10, [(100.2, 101, 99, 100)] * 8, volume=2000)
    assert gap(long, up_gap_heavy, gap_context(100))
    assert not gap(short, up_gap_heavy, gap_context(100))
    assert not gap(long, up_gap_light, gap_context(100))
    assert not gap(long, flat_heavy, gap_context(100))
    assert not gap(long, up_gap_heavy, Context())


def test_market_filter_follows_spy_vs_vwap():
    market_up = session(0, [(100, 101, 99, 100)] * 6 + [(100, 103, 100, 103)])
    market_down = session(0, [(100, 101, 99, 100)] * 6 + [(100, 100, 97, 97)])
    stock = session(0, [(50, 51, 49, 50)] * 7)
    long = Signal(6, "long", 49, 2.0)
    check = MarketTrendFilter()
    assert check(long, stock, Context(market=market_up))
    assert not check(long, stock, Context(market=market_down))
    assert check(Signal(6, "short", 51, 2.0), stock, Context(market=market_down))
    assert not check(long, stock, Context())


def test_filters_skip_to_next_candidate():
    strategy = build("orb", 2.0)
    strategy.volume_filter = False
    seen = []
    strategy.filters = (lambda sig, sess, ctx: seen.append(sig.index) or sig.index >= 7,)
    bars = session(0, OPENING + [(100.5, 101.6, 100.4, 101.5)] * 3)
    assert strategy.signal(bars).index == 7
    assert seen == [6, 7]


def test_universe_list_has_100_unique_symbols():
    from soven.trading.fetch import universe
    symbols = universe("active100")
    assert len(symbols) == len(set(symbols)) == 100
    assert "SPY" in symbols


def test_alpaca_retries_when_rate_limited(monkeypatch):
    monkeypatch.setattr("soven.trading.alpaca.time_module.sleep", lambda seconds: None)
    http = FakeHttp([{"bars": [], "next_page_token": None}])
    responses = [FakeResponse({}, status=429), FakeResponse({"bars": [], "next_page_token": None})]
    http.request = lambda method, url, **kw: responses.pop(0)
    assert Alpaca("id", "secret", session=http).bars("SPY", datetime(2026, 1, 1), datetime(2026, 1, 2)) == []

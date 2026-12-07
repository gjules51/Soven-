"""Tests for the swing engine, portfolio backtest, validation report and EOD paper trader."""

import csv
import json
import random
from datetime import date, datetime, timedelta

import pytest

from soven.trading.alpaca import NEW_YORK, Alpaca, AlpacaError
from soven.trading.bars import Bar
from soven.trading.swing import Indicators
from soven.trading.swing_engine import (EXITS, Candidate, Costs, ExitRule, PortfolioRules, close_exit,
                                        entry_block, entry_signal, intraday_exit, position_size,
                                        simulate_stock)
from soven.trading.swing_paper import (SwingPaperTrader, entry_id, markdown, parse_entry_id,
                                       round_trips)
from soven.trading.swing_portfolio import buy_and_hold, max_drawdown, run_portfolio, yearly_returns
from soven.trading.swing_validate import edge, summarize, validate


def trading_days(n, start=date(2019, 1, 1)):
    days, day = [], start
    while len(days) < n:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def daily(prices, start=date(2019, 1, 1), volume=200_000):
    return [Bar(datetime.combine(d, datetime.min.time()), o, h, l, c, volume)
            for d, (o, h, l, c) in zip(trading_days(len(prices), start), prices)]


def flat_then(n_flat, tail, level=100.0):
    """A long gentle uptrend (so price is above its averages), then a scripted tail."""
    rising = [(level + i * 0.05,) * 3 + (level + i * 0.05,) for i in range(n_flat)]
    rising = [(o, o + 0.5, o - 0.5, c) for o, _, _, c in rising]
    return rising + tail


# ---- exits ---------------------------------------------------------------------

def test_intraday_exit_stop_first_and_gaps():
    bar = Bar(datetime(2020, 1, 2), 100, 110, 90, 105, 1)
    assert intraday_exit(bar, 95, 108) == (95, "stop")
    gap_down = Bar(datetime(2020, 1, 2), 90, 92, 88, 91, 1)
    assert intraday_exit(gap_down, 95, None) == (90, "stop")
    gap_up = Bar(datetime(2020, 1, 2), 112, 115, 111, 114, 1)
    assert intraday_exit(gap_up, 95, 108) == (112, "target")
    assert intraday_exit(bar, None, None) is None


def test_connors_exit_fires_on_close_above_5_day_average():
    bars = daily([(10, 10, 10, c) for c in (10, 9, 8, 7, 6, 9)])
    ind = Indicators.of(bars)
    rule = EXITS["connors"]
    assert close_exit(rule, bars, ind, 4, held_days=1) is None       # 6 below avg 8
    assert close_exit(rule, bars, ind, 5, held_days=2) == "sma"      # 9 above avg 7.8
    assert close_exit(EXITS["target-2r"], bars, ind, 5, held_days=15) == "time"
    assert close_exit(EXITS["target-2r"], bars, ind, 5, held_days=14) is None


def pullback_setup(tail):
    """Uptrend, then a one-day drop that pushes RSI(2) under 10 (still above the 50-day
    average, so it is a signal), then `tail`."""
    base = flat_then(260, [])
    last = base[-1][3]
    drop = [(last, last + 0.2, last - 1.2, last - 1.0)]
    return daily(base + drop + tail)


def first_signal(bars):
    ind = Indicators.of(bars)
    return next(i for i in range(len(bars)) if entry_signal("pullback", "X", bars, ind, i, None))


def test_connors_and_target_exits_on_same_entry():
    tail = [(110.0, 111.0, 109.6, 110.8), (110.8, 113.5, 110.5, 113.4), (113.4, 118, 113, 117.5),
            (117.5, 118, 117, 117.6)]
    bars = pullback_setup(tail)
    signal = first_signal(bars)
    free = Costs(slippage=0, sec_fee=0)
    connors = simulate_stock("X", bars, "pullback", EXITS["connors"], free)
    target = simulate_stock("X", bars, "pullback", EXITS["target-2r"], free)
    # identical entry: the open after the signal close
    assert connors[0].entry == target[0].entry == bars[signal + 1].open
    assert connors[0].day == target[0].day == bars[signal + 1].day.isoformat()
    # Connors sells at the open after the first close above the 5-day average
    ind = Indicators.of(bars)
    first_above = next(j for j in range(signal + 1, len(bars)) if bars[j].close > ind.sma5[j])
    assert connors[0].exit_reason == "sma"
    assert connors[0].exit == bars[first_above + 1].open
    assert target[0].exit_reason in ("target", "stop", "time", "end")


def test_costs_reduce_r():
    bars = pullback_setup([(110.0, 111.0, 109.6, 110.8), (110.8, 113.5, 110.5, 113.4), (113.4, 114, 113, 113.5)])
    free = simulate_stock("X", bars, "pullback", EXITS["connors"], Costs(slippage=0, sec_fee=0))[0]
    paid = simulate_stock("X", bars, "pullback", EXITS["connors"], Costs(slippage=0.002))[0]
    assert paid.r < free.r


def test_entry_skipped_when_open_gaps_below_stop():
    bars = pullback_setup([(80.0, 81, 79, 80), (80, 81, 79, 80)])
    assert simulate_stock("X", bars, "pullback", EXITS["connors-stop"]) == []


def test_spy_filter_required_and_respected():
    bars = pullback_setup([(110.0, 111.0, 109.6, 110.8), (110.8, 113.5, 110.5, 113.4)])
    with pytest.raises(ValueError):
        simulate_stock("X", bars, "pullback+spy", EXITS["connors"])
    assert simulate_stock("X", bars, "pullback+spy", EXITS["connors"], spy_ok_days=set()) == []
    everything = {b.day for b in bars}
    trades = simulate_stock("X", bars, "pullback+spy", EXITS["connors"], spy_ok_days=everything)
    assert len(trades) == 1 and trades[0].regime == "bull"


def test_entry_signal_ranks_by_rsi_and_baseline_is_reproducible():
    bars = pullback_setup([])
    ind = Indicators.of(bars)
    candidate = entry_signal("pullback", "X", bars, ind, len(bars) - 1, None)
    assert candidate and candidate.rank < 10
    assert abs(candidate.close - candidate.stop - 2 * ind.atr14[-1]) < 1e-9
    a = entry_signal("baseline", "X", bars, ind, 250, None)
    assert a.rank == entry_signal("baseline", "X", bars, ind, 250, None).rank


# ---- sizing and protections ------------------------------------------------------

def test_position_size_respects_every_cap():
    rules = PortfolioRules()
    assert position_size(rules, 100_000, 100_000, 0, 100, 2) == 200        # 20% position cap
    assert position_size(rules, 100_000, 100_000, 0, 100, 10) == 100       # 1% risk = $1000 / $10
    assert position_size(rules, 100_000, 5_000, 0, 100, 2) == 50           # cash
    assert position_size(rules, 100_000, 100_000, 95_000, 100, 2) == 50    # gross exposure
    assert position_size(rules, 100_000, 100_000, 0, 100, 0) == 0


def test_entry_block_daily_loss_and_drawdown():
    rules = PortfolioRules()
    assert entry_block(rules, 100_000, 100_000, 100_000) is None
    assert "today" in entry_block(rules, 96_900, 100_000, 100_000)
    assert "drawdown" in entry_block(rules, 79_000, 79_500, 100_000)


# ---- portfolio --------------------------------------------------------------------

def random_market(n_stocks=6, days=700, seed=1):
    stocks = {}
    for k in range(n_stocks + 1):
        rng, price, prices = random.Random(seed * 100 + k), 100.0, []
        for _ in range(days):
            o = price * (1 + rng.gauss(0, 0.005))
            c = o * (1 + rng.gauss(0.0004, 0.015))
            prices.append((o, max(o, c) * 1.005, min(o, c) * 0.995, c))
            price = c
        stocks["SPY" if k == 0 else f"S{k}"] = daily(prices, volume=1_000_000)
    spy = stocks.pop("SPY")
    return stocks, spy


def test_portfolio_accounting_is_consistent():
    stocks, spy = random_market()
    rules = PortfolioRules(max_positions=3)
    result = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], rules)
    stats = result.stats()
    assert stats["trades"] > 20
    assert max(len(result.open_positions), 0) <= 3
    # equity = start + realized + unrealized (cash accounting)
    total = result.start_equity + stats["realized_pnl"] + stats["unrealized_pnl"]
    assert abs(total - result.end_equity) < 1.0
    assert all(g <= e * 1.0001 for _, e, g in result.equity)          # never above 100% exposure
    assert all(t.r >= -3 for t in result.trades)


def test_portfolio_halts_after_drawdown():
    stocks, spy = random_market()
    rules = PortfolioRules(max_drawdown=0.001, max_positions=3)
    result = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], rules)
    assert result.halted_on is not None
    # entries decided before the halt can still fill the next morning; nothing after that
    cutoff = (datetime.fromisoformat(result.halted_on) + timedelta(days=4)).date().isoformat()
    assert [t for t in result.trades if t.entry_day > cutoff] == []
    assert result.stats()["days_blocked"]["drawdown halt"] > 0


def test_drawdown_and_yearly_helpers():
    curve = [("2020-01-02", 100), ("2020-06-01", 120), ("2020-12-31", 90), ("2021-12-31", 99)]
    assert max_drawdown(curve) == (0.25, "2020-12-31")
    assert yearly_returns(curve, 100) == {"2020": -0.1, "2021": 0.1}
    bars = daily([(100, 100, 100, 100), (110,) * 4, (99,) * 4])
    assert buy_and_hold(bars, "2019-01-01", "2019-12-31")["total_return"] == -0.01


# ---- validation report ---------------------------------------------------------------

def write_csv(path, bars):
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "open", "high", "low", "close", "volume"])
        for b in bars:
            writer.writerow([b.time.date().isoformat(), b.open, b.high, b.low, b.close, b.volume])


def test_validation_report_runs_and_has_every_section(tmp_path):
    stocks, spy = random_market(n_stocks=4, days=500)
    write_csv(tmp_path / "SPY.csv", spy)
    for symbol, bars in stocks.items():
        write_csv(tmp_path / f"{symbol}.csv", bars)
    text, data = validate(tmp_path)
    for heading in ("## 1.", "## 2.", "## 3.", "## 4.", "## 5.", "SPY buy & hold", "connors-stop"):
        assert heading in text
    assert data["stocks"] == 4 and data["portfolio"]


def test_edge_statistics():
    class T:
        def __init__(self, r):
            self.r, self.hold_days, self.exit_reason = r, 1, "sma"
    a = summarize([T(1), T(-1), T(1), T(1)])
    b = summarize([T(1), T(-1), T(-1), T(-1)])
    diff, t = edge(a, b)
    assert diff == 1.0 and t > 0


# ---- paper trader -------------------------------------------------------------------

class FakeAlpaca:
    def __init__(self, now, bars, positions=(), history=(), open_orders=(), equity=100_000.0,
                 last_equity=100_000.0, curve=None):
        self.now, self._bars = now, bars
        self._positions, self._history, self._open = list(positions), list(history), list(open_orders)
        self.equity, self.last_equity = equity, last_equity
        self.curve = curve or [100_000.0]
        self.submitted, self.cancelled = [], []

    def clock(self):
        return {"timestamp": self.now.isoformat(), "is_open": False}

    def account(self):
        return {"equity": str(self.equity), "last_equity": str(self.last_equity), "cash": str(self.equity)}

    def positions(self):
        return self._positions

    def orders(self, status="open", after=None, limit=500):
        return self._open if status == "open" else self._history

    def all_orders(self, status="closed", after=None):
        return self.orders(status, after)

    def order(self, order_id):
        return {"id": order_id, "status": "canceled"}

    def order_by_client_id(self, client_order_id):
        return next(({"id": "dup", "status": "accepted", **p} for p in self.submitted
                     if p["client_order_id"] == client_order_id), None)

    def cancel_order(self, order_id):
        self.cancelled.append(order_id)

    def submit_order(self, payload):
        if any(p["client_order_id"] == payload["client_order_id"] for p in self.submitted):
            raise AlpacaError("422 client_order_id must be unique")
        self.submitted.append(payload)
        return {"id": f"o{len(self.submitted)}"}

    def portfolio_history(self, period="1A", timeframe="1D"):
        return {"equity": self.curve}

    def bars(self, symbol, start, end, timeframe="1Day", regular_hours_only=False):
        return self._bars.get(symbol, [])


def market_for_paper():
    """SPY trending up; PB pulls back hard on the last day (signal); UP keeps rising (no signal)."""
    pb = pullback_setup([])
    spy = daily(flat_then(len(pb), []))
    up = daily(flat_then(len(pb), []))
    return {"SPY": spy, "PB": pb, "UP": up}


def evening_of(bars):
    return datetime.combine(bars["SPY"][-1].day, datetime.min.time()).replace(hour=20, minute=20, tzinfo=NEW_YORK)


def test_paper_evening_enters_signal_at_next_open(tmp_path):
    bars = market_for_paper()
    client = FakeAlpaca(evening_of(bars), bars)
    trader = SwingPaperTrader(client, ["PB", "UP", "SPY"], EXITS["connors-stop"], log_path=tmp_path / "l")
    summary = trader.run()
    assert [o["symbol"] for o in client.submitted] == ["PB"]
    order = client.submitted[0]
    assert order["side"] == "buy" and order["time_in_force"] == "opg" and order["type"] == "market"
    symbol, day, stop, risk = parse_entry_id(order["client_order_id"])
    assert symbol == "PB" and day == bars["SPY"][-1].day and stop < bars["PB"][-1].close
    assert abs(risk - (bars["PB"][-1].close - stop)) < 0.011
    assert int(order["qty"]) >= 1
    assert "PB" in markdown(summary)
    # a second run the same evening does not double up
    trader.run()
    assert len(client.submitted) == 1


def test_paper_morning_only_protects(tmp_path):
    bars = market_for_paper()
    morning = evening_of(bars).replace(hour=9, minute=50)
    client = FakeAlpaca(morning, bars)
    SwingPaperTrader(client, ["PB"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    assert client.submitted == []


def held(symbol, qty, entry, stop, day, price):
    position = {"symbol": symbol, "qty": str(qty), "avg_entry_price": str(entry), "current_price": str(price),
                "unrealized_pl": str((price - entry) * qty), "market_value": str(price * qty), "side": "long"}
    fill = {"id": "f1", "symbol": symbol, "side": "buy", "status": "filled", "filled_qty": str(qty),
            "filled_avg_price": str(entry), "filled_at": f"{day.isoformat()}T13:30:00Z",
            "client_order_id": entry_id(symbol, day - timedelta(days=1), stop, risk=6.0)}
    return position, fill


def test_paper_places_protective_stop_or_oco(tmp_path):
    bars = market_for_paper()
    position, fill = held("UP", 10, 100.0, 95.0, date(2019, 6, 3), 101.0)
    client = FakeAlpaca(evening_of(bars).replace(hour=10), bars, [position], [fill])
    SwingPaperTrader(client, ["UP"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    assert client.submitted[0]["type"] == "stop" and client.submitted[0]["stop_price"] == "95.00"
    client = FakeAlpaca(evening_of(bars).replace(hour=10), bars, [position], [fill])
    SwingPaperTrader(client, ["UP"], EXITS["target-2r"], log_path=tmp_path / "l").run()
    oco = client.submitted[0]
    # target = fill + 2 x planned risk (6.00), not 2 x (fill - stop)
    assert oco["order_class"] == "oco" and oco["take_profit"]["limit_price"] == "112.00"
    client = FakeAlpaca(evening_of(bars).replace(hour=10), bars, [position], [fill])
    SwingPaperTrader(client, ["UP"], EXITS["connors"], log_path=tmp_path / "l").run()
    assert client.submitted == []


def test_paper_exit_cancels_stop_then_sells_at_open(tmp_path):
    bars = market_for_paper()     # UP closes above its 5-day average every day
    position, fill = held("UP", 10, 100.0, 95.0, bars["UP"][-3].day, bars["UP"][-1].close)
    stop_order = {"id": "s1", "symbol": "UP", "side": "sell", "client_order_id": "sv-p-UP-1"}
    client = FakeAlpaca(evening_of(bars), bars, [position], [fill], open_orders=[stop_order])
    SwingPaperTrader(client, ["UP"], EXITS["connors-stop"], log_path=tmp_path / "l", cancel_wait=0).run()
    assert client.cancelled == ["s1"]
    sells = [o for o in client.submitted if o["side"] == "sell"]
    assert sells and sells[0]["time_in_force"] == "opg" and sells[0]["client_order_id"].startswith("sv-x-UP-")


def test_paper_blocks_entries_after_bad_day_or_drawdown(tmp_path):
    bars = market_for_paper()
    client = FakeAlpaca(evening_of(bars), bars, equity=96_000, last_equity=100_000)
    SwingPaperTrader(client, ["PB"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    assert client.submitted == []
    client = FakeAlpaca(evening_of(bars), bars, equity=79_000, last_equity=79_100, curve=[100_000, 90_000])
    SwingPaperTrader(client, ["PB"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    assert client.submitted == []


def test_paper_ignores_positions_it_did_not_open(tmp_path):
    bars = market_for_paper()
    manual = {"symbol": "UP", "qty": "5", "avg_entry_price": "100", "current_price": "90",
              "unrealized_pl": "-50", "market_value": "450", "side": "long"}
    client = FakeAlpaca(evening_of(bars).replace(hour=10), bars, [manual], [])
    trader = SwingPaperTrader(client, ["UP"], EXITS["connors-stop"], log_path=tmp_path / "l")
    trader.run()
    assert client.submitted == []
    assert any(a["event"] == "unmanaged_positions_ignored" for a in trader.actions)


def test_paper_dry_run_sends_nothing(tmp_path):
    bars = market_for_paper()
    client = FakeAlpaca(evening_of(bars), bars)
    trader = SwingPaperTrader(client, ["PB"], EXITS["connors-stop"], dry_run=True, log_path=tmp_path / "l")
    trader.run()
    assert client.submitted == []
    assert any(a["event"] == "would_submit" for a in trader.actions)
    logged = [json.loads(line) for line in (tmp_path / "l").read_text().splitlines()]
    assert logged and all(entry["dry_run"] for entry in logged)


def test_round_trips_pair_entries_with_any_closing_sell():
    day = date(2026, 3, 2)
    buy = {"symbol": "A", "side": "buy", "status": "filled", "filled_qty": "10", "filled_avg_price": "100",
           "filled_at": "2026-03-03T14:30:00Z", "client_order_id": entry_id("A", day, 95.0, 5.0)}
    stop_leg = {"symbol": "A", "side": "sell", "status": "filled", "filled_qty": "10", "filled_avg_price": "95",
                "filled_at": "2026-03-05T15:00:00Z", "client_order_id": "random"}
    oco = {"symbol": "A", "side": "sell", "status": "filled", "client_order_id": "sv-p-A-1", "legs": [stop_leg]}
    trades = round_trips([buy, oco])
    assert trades == [{"symbol": "A", "entry_day": "2026-03-03", "exit_day": "2026-03-05", "qty": 10,
                       "entry": 100.0, "exit": 95.0, "pnl": -50.0, "r": -1.0}]


def test_paper_orders_only_go_to_the_paper_endpoint():
    calls = []

    class Http:
        headers = {}

        def request(self, method, url, **kwargs):
            calls.append(url)

            class R:
                status_code, content, text = 200, b"{}", "{}"

                def json(self):
                    return {}
            return R()
    client = Alpaca("id", "secret", session=Http())
    client.submit_order({"symbol": "A"})
    client.cancel_order("x")
    client.orders()
    client.portfolio_history()
    assert all(url.startswith("https://paper-api.alpaca.markets/") for url in calls)


def test_sip_falls_back_to_iex(monkeypatch):
    responses = [(403, {"message": "subscription does not permit querying recent SIP data"}),
                 (200, {"bars": [], "next_page_token": None})]
    seen = []

    class Http:
        headers = {}

        def request(self, method, url, **kwargs):
            seen.append(kwargs["params"]["feed"])
            status, body = responses.pop(0)

            class R:
                status_code, content, text = status, b"x", json.dumps(body)

                def json(self):
                    return body
            return R()
    client = Alpaca("id", "secret", feed="sip", session=Http())
    assert client.bars("SPY", datetime(2020, 1, 1), datetime(2020, 2, 1), timeframe="1Day") == []
    assert seen == ["sip", "iex"] and client.feed == "iex"


def test_r_uses_planned_risk_even_when_entry_gaps_near_the_stop():
    # signal close ~111.95, stop = close - 2 ATR; next open gaps down to just above the stop
    bars = pullback_setup([])
    ind = Indicators.of(bars)
    candidate = entry_signal("pullback", "X", bars, ind, len(bars) - 1, None)
    near_stop = candidate.stop + 0.05
    tail = [(near_stop, near_stop + 0.1, candidate.stop - 1.0, candidate.stop - 1.0)]
    trade = simulate_stock("X", daily([(b.open, b.high, b.low, b.close) for b in bars] + tail),
                           "pullback", EXITS["connors-stop"], Costs(slippage=0, sec_fee=0))[0]
    assert trade.exit_reason == "stop"
    assert -0.1 < trade.r < 0      # lost ~0.05 of a 2-ATR unit, not -1R or worse


def test_portfolio_can_trade_through_the_halt_for_research():
    stocks, spy = random_market()
    rules = PortfolioRules(max_drawdown=0.001, max_positions=3)
    research = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], rules, enforce_halt=False)
    live_like = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], rules)
    assert research.halted_on == live_like.halted_on is not None
    assert len(research.trades) > len(live_like.trades)

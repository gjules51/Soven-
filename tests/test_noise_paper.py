"""Noise-breakout paper trader: decisions match the backtest; dry run sends nothing (no network)."""

from datetime import date, datetime, time, timedelta

from soven.trading import daytrade, noise_paper, reversal
from soven.trading.alpaca import NEW_YORK
from soven.trading.bars import Bar
from tests.test_reversal import flat_day, minute

TODAY = date(2024, 2, 1)


def history_days():
    return [flat_day(date(2024, 1, 1) + timedelta(days=i)) for i in range(16)]


def breakout_day():
    """Flat at 100.25 until 10:15, then a steady climb, giving back at 14:00."""
    bars, price = [], 100.25
    for k in range(390):
        nxt = price + (0.03 if 45 <= k < 270 else (-0.05 if k >= 270 else 0.0))
        bars.append(minute(TODAY, k, price, round(nxt, 4)))
        price = round(nxt, 4)
    return bars


def test_decide_matches_backtest_first_long_entry():
    hist = [d.reg for d in history_days()]
    sigma, prior_close = noise_paper.band_inputs(hist)
    today = breakout_day()
    # backtest
    ctx = daytrade.Context(prior_close, sigma, None, None)
    a = daytrade.to_arrays(reversal.Day(TODAY, [], today))
    trades = daytrade.noise(a, ctx, long_only=True)
    assert trades, "the synthetic day should trigger a long"
    first_entry, first_exit = trades[0][3], trades[0][4]
    # live decisions at the same half hours
    holding, entered, buys, sells = False, False, [], []
    for t in noise_paper.DECISIONS:
        k = t.hour * 60 + t.minute - 570
        action, _ = noise_paper.decide(today, k, sigma, prior_close, holding, entered)
        if action == "buy":
            holding = entered = True
            buys.append(k)
        elif action == "sell":
            holding = False
            sells.append(k)
    assert buys[0] == first_entry
    assert (sells[0] if sells else 389) == first_exit


class Clock:
    def __init__(self, start):
        self.t = start

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += timedelta(seconds=seconds)


class FakeAlpaca:
    def __init__(self, clock, days):
        self.clock_ = clock
        self.bars_by_symbol = [Bar(m.t, m.o, m.h, m.l, m.c, m.v) for d in days for m in d]
        self.sent = []

    def clock(self):
        return {"is_open": True, "next_close": datetime.combine(TODAY, time(16), NEW_YORK).isoformat()}

    def bars(self, symbol, start, end, timeframe="1Min", regular_hours_only=True):
        return [b for b in self.bars_by_symbol
                if start <= b.time and b.time + timedelta(minutes=1) <= min(end, self.clock_.now())]

    def orders(self, status="open", after=None, limit=500):
        return []

    def positions(self):
        return []

    def submit_order(self, payload):
        self.sent.append(payload)
        return {"status": "accepted"}


def test_dry_run_buys_then_closes_and_sends_nothing(monkeypatch):
    clock = Clock(datetime.combine(TODAY, time(9, 50), NEW_YORK))
    monkeypatch.setattr(noise_paper.time_module, "sleep", clock.sleep)
    data = FakeAlpaca(clock, [d.reg for d in history_days()] + [breakout_day()])
    trader = noise_paper.Trader(["QQQ", "SPY"], 40.0, send=False, client=data, live_data=data, now=clock.now)
    trader.run()
    text = "\n".join(trader.log)
    assert data.sent == []
    assert "DRY RUN would buy QQQ $20.00" in text
    assert "DRY RUN would sell QQQ" in text
    assert text.count("would buy QQQ") == 1              # one entry per symbol a day


def test_max_trades_caps_entries_in_symbol_order(monkeypatch):
    clock = Clock(datetime.combine(TODAY, time(9, 50), NEW_YORK))
    monkeypatch.setattr(noise_paper.time_module, "sleep", clock.sleep)
    data = FakeAlpaca(clock, [d.reg for d in history_days()] + [breakout_day()])
    trader = noise_paper.Trader(["TSLA", "QQQ", "SPY"], 40.0, send=False, client=data, live_data=data,
                                now=clock.now, max_trades=2)
    trader.run()
    text = "\n".join(trader.log)
    assert "would buy TSLA $20.00" in text and "would buy QQQ $20.00" in text
    assert "would buy SPY" not in text and "SPY buy skipped: 2 trades already today" in text


def test_until_stops_before_the_afternoon(monkeypatch):
    clock = Clock(datetime.combine(TODAY, time(9, 50), NEW_YORK))
    monkeypatch.setattr(noise_paper.time_module, "sleep", clock.sleep)
    data = FakeAlpaca(clock, [d.reg for d in history_days()] + [breakout_day()])
    trader = noise_paper.Trader(["QQQ"], 40.0, send=False, client=data, live_data=data, now=clock.now)
    trader.run(until=time(12, 50))
    assert clock.now() < datetime.combine(TODAY, time(12, 51), NEW_YORK)
    assert "closing at end of day" not in "\n".join(trader.log)


def test_ledger_pairs_buys_and_sells():
    class Orders:
        def all_orders(self, status, after=None):
            return [
                {"client_order_id": "noise-2024-02-01-QQQ-buy-30", "symbol": "QQQ", "side": "buy",
                 "filled_qty": "0.05", "filled_avg_price": "400", "filled_at": "2024-02-01T15:00:20Z",
                 "submitted_at": "2024-02-01T15:00:20Z"},
                {"client_order_id": "noise-2024-02-01-QQQ-sell-120", "symbol": "QQQ", "side": "sell",
                 "filled_qty": "0.05", "filled_avg_price": "404", "filled_at": "2024-02-01T16:30:20Z",
                 "submitted_at": "2024-02-01T16:30:20Z"},
                {"client_order_id": "swing-x", "symbol": "AAPL", "side": "buy", "filled_qty": "1",
                 "filled_avg_price": "1", "filled_at": "x", "submitted_at": "x"},
            ]
    text = noise_paper.ledger(Orders(), 40.0)
    assert "Round trips: 1, winners: 1, total P&L $+0.20" in text and "AAPL" not in text


class Book(FakeAlpaca):
    """A fake that keeps orders and positions, filling at the last price."""

    def __init__(self, clock, days):
        super().__init__(clock, days)
        self.book, self.pos = [], {}

    def orders(self, status="open", after=None, limit=500):
        return self.book

    def all_orders(self, status="closed", after=None, page=500):
        return self.book

    def positions(self):
        return [{"symbol": s, "qty": str(q), "avg_entry_price": str(p)} for s, (q, p) in self.pos.items()]

    def submit_order(self, payload):
        price = self.bars("x", datetime.combine(TODAY, time(9, 30), NEW_YORK), self.clock_.now())[-1].close
        symbol, side = payload["symbol"], payload["side"]
        if side == "buy":
            qty = float(payload["notional"]) / price
            self.pos[symbol] = (qty, price)
        else:
            qty = self.pos.pop(symbol)[0]
        self.book.append(dict(payload, status="filled", filled_qty=str(qty), filled_avg_price=str(price),
                              submitted_at=self.clock_.now().isoformat()))
        return {"status": "filled"}


def crash_day():
    """Breaks out, then falls 2% from 10:40."""
    bars = []
    for m in breakout_day():
        k = m.t.hour * 60 + m.t.minute - 570
        if k >= 70:
            price = bars[59].c * 0.98
            m = type(m)(m.t, price, price, price, price, m.v)
        bars.append(m)
    return bars


def book_trader(monkeypatch, day, kill=None, budget=40.0):
    clock = Clock(datetime.combine(TODAY, time(9, 50), NEW_YORK))
    monkeypatch.setattr(noise_paper.time_module, "sleep", clock.sleep)
    data = Book(clock, [d.reg for d in history_days()] + [day])
    trader = noise_paper.Trader(["QQQ"], budget, send=True, client=data, live_data=data, now=clock.now,
                                kill=kill or (lambda: False))
    return trader, data, clock


def test_hard_stop_sells_between_checks(monkeypatch):
    trader, data, _ = book_trader(monkeypatch, crash_day())
    trader.run()
    assert [o["side"] for o in data.book] == ["buy", "sell"]
    assert "stop hit" in "\n".join(trader.log)
    assert data.book[1]["submitted_at"][11:16] < "10:45"            # not waiting for 11:00
    trips, open_buys = noise_paper.round_trips(data.book)
    assert len(trips) == 1 and not open_buys and trips[0]["slip"] is not None


def test_kill_switch_closes_and_blocks(monkeypatch):
    clock_box = {}
    trader, data, clock = book_trader(monkeypatch, breakout_day(),
                                      kill=lambda: clock_box["c"].now().time() >= time(10, 35))
    clock_box["c"] = clock
    trader.run()
    assert [o["side"] for o in data.book] == ["buy", "sell"]
    assert "STOP TRADING" in "\n".join(trader.log)


def test_daily_loss_limit_blocks_new_entries(monkeypatch):
    trader, data, _ = book_trader(monkeypatch, breakout_day())
    day = TODAY.isoformat()
    data.book += [{"symbol": "SPY", "side": side, "status": "filled", "filled_qty": "1",
                   "filled_avg_price": price, "submitted_at": f"{day}T09:3{i}:00",
                   "client_order_id": f"noise-{day}-SPY-{side}-{i}"}
                  for i, (side, price) in enumerate([("buy", "100"), ("sell", "99")])]
    trader.run()
    assert len(data.book) == 2 and "daily loss limit" in "\n".join(trader.log)


def test_one_failed_request_does_not_end_the_day(monkeypatch):
    trader, data, _ = book_trader(monkeypatch, breakout_day())
    real, calls = data.positions, []

    def flaky():
        calls.append(1)
        if len(calls) == 20:
            raise RuntimeError("boom")
        return real()

    data.positions = flaky
    trader.run()
    assert trader.errors == 1 and [o["side"] for o in data.book][-1] == "sell" and not data.pos

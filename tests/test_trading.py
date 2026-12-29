"""The trading desk, on made-up prices: no network, nothing written to desk/."""

import math
import random
import shutil
from datetime import date, datetime, timedelta, timezone

import pytest

from soven.trading import analyst, auditor, chief, data, executor, quant, risk, skeptic
from soven.trading.account import load
from soven.trading.data import Bars, DataError
from soven.trading.desk import PROJECT_ROOT, Desk, LimitsError, load_limits
from soven.trading.rules import RULES

NOW = datetime(2026, 12, 29, 0, 20, tzinfo=timezone.utc)


def make_bars(changes, market="SPY", end=NOW.date(), spread=0.004):
    """Bars whose closes follow `changes`; the last one is still trading."""

    closes, opens, price = [], [], 100.0
    for change in changes:
        opens.append(price)
        price *= 1 + change
        closes.append(price)
    n = len(closes)
    days = [(end - timedelta(days=n - 1 - i)).isoformat() for i in range(n)]
    return Bars(market, "made up", "now", days, opens,
                [max(o, c) * (1 + spread) for o, c in zip(opens, closes)],
                [min(o, c) * (1 - spread) for o, c in zip(opens, closes)],
                closes, [1000.0] * n, [], n - 1)


def noise(seed, n=3000, drift=0.0, size=0.01):
    r = random.Random(seed)
    return [r.gauss(drift, size) for _ in range(n)]


class FakePrices:
    def __init__(self, **bars):
        self.bars, self.fresh = bars, 0

    def get(self, market, kind, days=None, fresh=False):
        self.fresh += fresh
        if market not in self.bars:
            raise DataError(f"{market}: no prices")
        return self.bars[market]


@pytest.fixture
def desk(tmp_path):
    shutil.copy(PROJECT_ROOT / "desk" / "risk.yaml", tmp_path / "risk.yaml")
    return Desk(tmp_path, now=NOW)


def pass_idea(desk, idea="SPY/momentum/90"):
    market, rule, setting = idea.split("/")
    desk.append("ledger.jsonl", {"idea": idea, "market": market, "rule": rule,
                                 "setting": int(setting), "verdict": "PASS"})


# ---------- rules and backtest ----------

@pytest.mark.parametrize("name", list(RULES))
def test_a_rule_never_sees_later_days(name):
    bars = make_bars(noise(1, 700, 0.0004, 0.015))
    for setting in RULES[name].settings:
        whole = RULES[name].signal(bars, setting)
        assert any(whole), "the rule never fires, so this proves nothing"
        for n in range(230, 700, 13):
            assert RULES[name].signal(bars.cut(n), setting) == whole[:n]


def test_trades_at_the_next_open_with_costs(desk, monkeypatch):
    limits = desk.limits()
    bars = make_bars([0.0] * 230)
    bars.open[211], bars.open[215] = 100.0, 110.0
    bars.high[215] = 110.0
    signal = [210 <= i < 214 for i in range(230)]
    monkeypatch.setitem(RULES, "momentum", type("R", (), {"signal": staticmethod(lambda b, s: signal)}))
    result = quant.simulate(bars, "momentum", 1, limits, cost=0.001)
    assert result.trade_days == [211]
    stop_share = limits.stop_atr * 0.008
    size = min(limits.max_position, limits.risk_per_trade / (stop_share + 0.002))
    assert result.profits[0] == pytest.approx(size * (1.10 * 0.999 - 1.001), rel=1e-6)


def test_a_gap_through_the_stop_fills_at_the_open_and_waits_for_a_new_signal(desk, monkeypatch):
    bars = make_bars([0.0] * 240)
    for i in range(215, 240):
        bars.open[i] = bars.close[i] = 80.0
        bars.high[i], bars.low[i] = 80.3, 79.7
    monkeypatch.setitem(RULES, "momentum",
                        type("R", (), {"signal": staticmethod(lambda b, s: [i >= 210 for i in range(240)])}))
    result = quant.simulate(bars, "momentum", 1, desk.limits(), cost=0.0)
    assert len(result.profits) == 1                       # never bought again
    assert result.profits[0] == pytest.approx(-0.2 * quant.size_share(desk.limits(), 0.024, 0.0), rel=1e-3)


def test_a_stopped_trade_loses_no_more_than_the_limit(desk):
    limits = desk.limits()
    for stop_share in (0.01, 0.05, 0.3):
        for cost in (0.0003, 0.01):
            assert quant.size_share(limits, stop_share, cost) * (stop_share + 2 * cost) <= 0.005 + 1e-12


def test_quant_is_blind_to_the_newest_30_percent(desk):
    card = {"idea": "SPY/momentum/90", "market": "SPY", "rule": "momentum", "setting": 90}
    a = make_bars(noise(2))
    b = make_bars(noise(2)[:2200] + noise(99, 800, 0.05))     # only the locked part differs
    first = quant.backtest(desk, desk.limits(), FakePrices(SPY=a), card)
    second = quant.backtest(desk, desk.limits(), FakePrices(SPY=b), card)
    assert first == second
    assert len(desk.read_csv("trials.csv")) == 2              # every run is counted


# ---------- skeptic ----------

def exam(desk, bars, idea="SPY/momentum/30"):
    market, rule, setting = idea.split("/")
    prices = FakePrices(**{market: bars})
    trial = quant.backtest(desk, desk.limits(), prices,
                           {"idea": idea, "market": market, "rule": rule, "setting": int(setting)})
    return skeptic.examine(desk, desk.limits(), prices, trial), prices, trial


def test_luck_is_killed(desk):
    limits, passed = desk.limits(), 0
    for seed in range(40):
        folder = desk.folder / str(seed)
        folder.mkdir()
        shutil.copy(desk.folder / "risk.yaml", folder)
        passed += exam(Desk(folder, now=NOW), make_bars(noise(seed, 2500)))[0]["verdict"] == "PASS"
    assert passed == 0 and limits


def test_a_real_edge_passes(desk):
    # long runs up and down: exactly what a trend rule should earn from
    r = random.Random(5)
    changes = [(0.004 if (i // 45) % 2 else -0.004) + r.gauss(0, 0.004) for i in range(9000)]
    verdict, prices, _ = exam(desk, make_bars(changes))
    assert verdict["verdict"] == "PASS", verdict["failed"]
    assert prices.fresh == 1                                  # downloaded again


def test_one_exam_only(desk):
    _, prices, trial = exam(desk, make_bars(noise(3)))
    with pytest.raises(ValueError, match="already had its exam"):
        skeptic.examine(desk, desk.limits(), prices, trial)


def test_a_loser_on_old_data_leaves_the_locked_data_shut(desk):
    verdict, _, _ = exam(desk, make_bars(noise(4, 3000, -0.002)))
    assert verdict["verdict"] == "KILL" and not verdict["locked_data_opened"]


def test_changed_prices_fail_the_rerun(desk):
    _, _, trial = exam(desk, make_bars(noise(3)))
    trial = {**trial, "idea": "other", "net_return": float(trial["net_return"]) + 0.05}
    verdict = skeptic.examine(desk, desk.limits(), FakePrices(SPY=make_bars(noise(3))), trial)
    assert verdict["reason"].startswith("RERUN")


def test_the_bar_rises_with_every_idea():
    assert skeptic.luck_bar(1) == 3.0
    assert skeptic.luck_bar(1000) > skeptic.luck_bar(100) > 3.0
    returns = noise(6, 2000, 0.0008)
    few = skeptic.deflated_sharpe(returns, [0.0, 0.01])
    many = skeptic.deflated_sharpe(returns, [0.0, 0.01] * 100)
    assert 0 < many < few < 1


def test_a_slice_of_the_market_is_not_skill():
    market = noise(11, 4000, 0.0006)
    r = random.Random(12)
    slice_of_it = [0.2 * m + r.gauss(0, 0.0005) for m in market]
    skilled = [x + 0.0001 for x in slice_of_it]
    assert abs(skeptic.beyond_holding(slice_of_it, market)) < 3 < skeptic.beyond_holding(skilled, market)


# ---------- the risk wall ----------

def buy(**changes):
    return {"side": "buy", "idea": "SPY/momentum/90", "market": "SPY", "units": 10.0, "planned": 100.0,
            "stop_share": 0.03, **changes}


@pytest.mark.parametrize("changes, expected", [
    ({}, None),
    ({"units": 26.0, "stop_share": 0.001}, "max_position"),
    ({"stop_share": 0.10}, "risk_per_trade"),
    ({"stop_share": None}, "no stop"),
    ({"units": -1.0}, "not above zero"),
    ({"market": "DOGE-USD"}, "markets list"),
    ({"side": "short"}, "only buy and sell"),
    ({"side": "sell"}, "nothing that size"),
])
def test_the_wall(desk, changes, expected):
    executor.open_account(desk, desk.limits())
    problems = risk.check(buy(**changes), load(desk), desk.limits(), False, "2026-12-29")
    assert (problems == []) if expected is None else any(expected in p for p in problems)


def test_kill_daily_loss_and_drawdown_stop_buying(desk):
    limits = desk.limits()
    executor.open_account(desk, limits)
    account = load(desk)
    assert risk.check(buy(), account, limits, True, "d") == ["desk/KILL exists"]
    account.day_start["d"] = 10_300
    assert "daily loss stop reached" in risk.check(buy(), account, limits, False, "d")
    account.day_start, account.peak = {}, 12_000
    assert "maximum drawdown reached" in risk.check(buy(), account, limits, False, "d")


@pytest.mark.parametrize("old, new", [
    ("risk_per_trade: 0.005", "risk_per_trade: 0.5"), ("max_exposure: 0.95", "max_exposure: 3"),
    ("max_drawdown: 0.15", "max_drawdown: no"), ("stop_atr: 3.0", "stop: 3.0")])
def test_bad_limits_are_refused(desk, old, new):
    path = desk.folder / "risk.yaml"
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(LimitsError):
        load_limits(path)


def test_no_code_writes_the_limits_or_reaches_a_broker():
    code = "".join(p.read_text() for p in (PROJECT_ROOT / "soven" / "trading").glob("*.py"))
    assert "session.post" not in code and "requests.post" not in code
    assert code.count("write_text") == 2          # the KILL file and the brief


# ---------- paper account ----------

def fresh_signal():
    bars = make_bars([-0.001] * 400 + [0.10, 0.0])      # jump yesterday, today still trading
    assert quant.simulate(bars.research(), "momentum", 90, load_limits(PROJECT_ROOT / "desk/risk.yaml"),
                          0.0003).fresh
    return bars


def test_buy_is_sized_filled_at_the_open_then_stopped(desk):
    limits, bars = desk.limits(), fresh_signal()
    pass_idea(desk)
    prices = FakePrices(SPY=bars)
    executor.work(desk, limits, prices)
    orders, notes = risk.write_orders(desk, limits, prices)
    assert len(orders) == 1 and not notes
    assert risk.write_orders(desk, limits, prices) == ([], [])       # not ordered twice

    fills, _ = executor.work(desk, limits, prices)
    assert fills[0]["price"] == bars.open[-1] and fills[0]["units"] == orders[0]["units"]
    held = load(desk).positions["SPY/momentum/90"]
    loss = held["units"] * (held["entry"] - held["stop"])
    assert 0 < loss <= 50.01                                          # 0.5% of $10,000
    assert executor.work(desk, limits, prices)[0] == []               # nothing filled twice

    bars.low[-1] = held["stop"] * 0.99
    fills, _ = executor.work(desk, limits, prices)
    assert fills[0]["why"] == "stop" and not load(desk).positions
    assert 9_940 < load(desk).equity < 10_000


def test_kill_blocks_a_waiting_order(desk):
    limits, prices = desk.limits(), FakePrices(SPY=fresh_signal())
    pass_idea(desk)
    executor.work(desk, limits, prices)
    risk.write_orders(desk, limits, prices)
    desk.kill("test")
    fills, notes = executor.work(desk, limits, prices)
    assert fills == [] and "desk/KILL exists" in notes[0] and not load(desk).pending


def test_an_order_written_late_does_not_get_the_morning_price(desk):
    bars = fresh_signal()
    bars.close[-1] = bars.open[-1] * 1.02
    bars.high[-1] = bars.close[-1]
    pass_idea(desk)
    late = Desk(desk.folder, now=NOW.replace(hour=20))
    executor.work(late, late.limits(), FakePrices(SPY=bars))
    risk.write_orders(late, late.limits(), FakePrices(SPY=bars))
    fills, _ = executor.work(late, late.limits(), FakePrices(SPY=bars))
    assert fills[0]["price"] == bars.close[-1]


def test_drawdown_trips_the_kill_switch(desk):
    desk.append("journal.jsonl", {"event": "open", "cash": 10_000})
    desk.append("journal.jsonl", {"event": "mark", "equity": 8_400, "cash": 8_400, "prices": {}})
    assert "16.0% below its peak" in auditor.health(desk, desk.limits())[0]
    assert desk.killed()


def test_sunday_lesson_asks_for_a_test_and_changes_nothing(desk):
    sunday = Desk(desk.folder, now=datetime(2026, 12, 27, 0, 20, tzinfo=timezone.utc))
    base = {"event": "fill", "idea": "SPY/momentum/90", "market": "SPY", "units": 10, "planned": 100,
            "fee": 1, "day": "2026-12-24"}
    sunday.append("journal.jsonl", {"event": "open", "cash": 10_000})
    sunday.append("journal.jsonl", {**base, "side": "buy", "price": 100, "stop": 95})
    sunday.append("journal.jsonl", {**base, "side": "sell", "price": 95})
    sunday.append("ideas.jsonl", {"idea": "SPY/momentum/90"})
    found = auditor.lesson(sunday)
    assert found["try_next"] == {"market": "SPY", "rule": "momentum", "setting": 30.0}
    assert "-$52.00" in found["lesson"]
    prices = FakePrices(SPY=make_bars(noise(7)))
    keep, dropped = analyst.write_cards(sunday, sunday.limits(), prices, [])
    assert [c["idea"] for c in keep + dropped] == ["SPY/momentum/30"]
    assert analyst.write_cards(sunday, sunday.limits(), prices, []) == ([], [])
    assert auditor.lesson(sunday) == {}                               # one a week
    assert auditor.lesson(desk) == {}                                 # not on a Tuesday


# ---------- a whole night ----------

def test_a_night_with_a_dead_market_still_writes_the_brief(desk):
    before = (desk.folder / "risk.yaml").read_bytes()
    prices = FakePrices(SPY=make_bars(noise(7, 3000, 0.001)),
                        **{"BTC-USD": make_bars(noise(8, 3000, 0.002, 0.03), "BTC-USD")})
    text = chief.night(desk, prices)
    ideas = desk.read("ideas.jsonl")
    assert 1 <= len(ideas) <= 10 and len({i["idea"] for i in ideas}) == len(ideas)
    assert "QQQ: NOT VERIFIED" in text and "News: NOT VERIFIED" in text
    assert len(desk.read("ledger.jsonl")) == len(desk.read_csv("trials.csv")) >= 1
    chief.night(desk, prices)
    again = desk.read("ideas.jsonl")
    assert len({i["idea"] for i in again}) == len(again)              # never repeats an idea
    assert "Paper account $10,000.00" in chief.check(desk, prices)
    assert (desk.folder / "risk.yaml").read_bytes() == before


# ---------- price sources ----------

class Reply:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


class Session:
    def __init__(self, answer):
        self.answer = answer

    def get(self, url, params=None, **_):
        return self.answer(url, params)


def stamp(day):
    return int(datetime.combine(day, datetime.min.time(), timezone.utc).timestamp())


def test_coinbase_pages_and_leaves_out_today(monkeypatch):
    monkeypatch.setattr(data.time, "sleep", lambda s: None)

    def answer(url, params):
        day, end, out = date.fromisoformat(params["start"][:10]), date.fromisoformat(params["end"][:10]), []
        while day <= min(end, NOW.date()):
            out.insert(0, [stamp(day), 9.0, 12.0, 10.0, 11.0, 5.0])     # low, high, open, close
            day += timedelta(days=1)
        assert len(out) <= 300
        return Reply(out)
    bars = data.PriceData(NOW, Session(answer)).get("BTC-USD", "crypto", days=700)
    assert len(bars) == 701 and bars.dates[-1] == "2026-12-29"
    assert (bars.open[0], bars.high[0], bars.low[0], bars.close[0]) == (10.0, 12.0, 9.0, 11.0)
    assert bars.research().dates[-1] == "2026-12-28"


def test_binance_steps_in_when_coinbase_is_down(monkeypatch):
    monkeypatch.setattr(data.time, "sleep", lambda s: None)

    def answer(url, params):
        if "coinbase" in url:
            return Reply({}, 503)
        assert params["symbol"] == "BTCUSDT"
        return Reply([[stamp(NOW.date() - timedelta(days=d)) * 1000, "10", "12", "9", "11", "5"]
                      for d in (1, 0)])
    bars = data.PriceData(NOW, Session(answer)).get("BTC-USD", "crypto", days=30)
    assert bars.source.startswith("Binance") and bars.complete == 1


def yahoo_reply(days, closes, adjusted):
    quote = {k: list(closes) for k in ("open", "high", "low", "close")} | {"volume": [1] * len(days)}
    return Reply({"chart": {"result": [{
        "timestamp": [stamp(d) + 52200 for d in days],
        "indicators": {"quote": [quote], "adjclose": [{"adjclose": adjusted}]}}]}})


def test_yahoo_adjusts_for_dividends_and_skips_blanks():
    days = [date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 28)]
    bars = data.PriceData(NOW, Session(lambda u, p: yahoo_reply(
        days, [100.0, None, 101.0], [99.0, None, 101.0]))).get("SPY", "etf")
    assert bars.close == [100.0, 101.0]
    assert bars.research().close == pytest.approx([99.0, 101.0]) and bars.complete == 2


@pytest.mark.parametrize("days, closes, message", [
    ([date(2026, 12, 1)], [100.0], "days old"),
    ([date(2026, 12, 28)], [-1.0], "bad price"),
    ([date(2026, 12, 28)], [math.nan], "bad price")])
def test_wrong_prices_are_refused(days, closes, message):
    with pytest.raises(DataError, match=message):
        data.PriceData(NOW, Session(lambda u, p: yahoo_reply(days, closes, closes))).get("SPY", "etf")

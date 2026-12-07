"""Restart safety and Alpaca API compatibility of the swing paper trader (no network)."""

from datetime import date, datetime, timedelta

import pytest
import requests

from soven.trading import swing_api_check, swing_paper
from soven.trading.alpaca import NEW_YORK, Alpaca, AlpacaError
from soven.trading.bars import Bar
from soven.trading.swing_engine import EXITS
from soven.trading.swing_paper import SwingPaperTrader
from tests.test_swing_engine import FakeAlpaca, evening_of, held, market_for_paper


class Response:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.content = b"x"
        self.text = str(body)

    def json(self):
        return self._body


class Session:
    """Answers GET /v2/orders from a list, honouring limit and the exclusive 'after'."""

    def __init__(self, orders):
        self.headers, self.all, self.calls = {}, orders, []

    def request(self, method, url, timeout=None, params=None, json=None):
        self.calls.append((method, url, params))
        after = params.get("after")
        rows = [o for o in self.all if not after or o["submitted_at"] > after]
        return Response(200, rows[:params["limit"]])


def iso(n):
    return (datetime(2026, 1, 1, tzinfo=NEW_YORK) + timedelta(seconds=n)).isoformat()


def test_order_history_pages_past_the_limit():
    orders = [{"id": f"o{i}", "submitted_at": iso(i // 2)} for i in range(1203)]   # pairs share a time
    client = Alpaca("k", "s", session=Session(orders))
    got = client.all_orders("closed", after=datetime(2025, 1, 1, tzinfo=NEW_YORK), page=500)
    assert [o["id"] for o in got] == [o["id"] for o in orders]
    assert len(client.http.calls) >= 3


class Flaky:
    def __init__(self, failures):
        self.headers, self.failures, self.calls = {}, failures, 0

    def request(self, method, url, timeout=None, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise requests.ConnectionError("reset")
        return Response(200, {"id": "ok"})


def test_dropped_connection_retried_only_when_safe(monkeypatch):
    monkeypatch.setattr("soven.trading.alpaca.time_module.sleep", lambda s: None)
    keyed = Alpaca("k", "s", session=Flaky(2))
    assert keyed.submit_order({"symbol": "X", "client_order_id": "sv-e-X"})["id"] == "ok"
    assert keyed.http.calls == 3
    bare = Alpaca("k", "s", session=Flaky(1))       # e.g. the intraday bracket order: no ID, no retry
    with pytest.raises(AlpacaError):
        bare.bracket_order("X", "long", 1, 9.0, 12.0)
    assert bare.http.calls == 1


def test_repeat_submit_is_treated_as_already_done(tmp_path):
    bars = market_for_paper()
    client = FakeAlpaca(evening_of(bars), bars)
    trader = SwingPaperTrader(client, ["PB"], EXITS["connors-stop"], log_path=tmp_path / "l")
    payload = {"symbol": "PB", "qty": "1", "client_order_id": "sv-e-PB-x"}
    assert trader.submit(payload, "test")
    again = trader.submit(dict(payload), "test")         # a retried run: Alpaca refuses the duplicate
    assert again and again["id"] == "dup"
    assert trader.actions[-1]["event"] == "already_submitted"


class RefusesExits(FakeAlpaca):
    def submit_order(self, payload):
        if payload["client_order_id"].startswith("sv-x-"):
            raise AlpacaError("403 opg orders not accepted now")
        return super().submit_order(payload)


def test_failed_exit_puts_the_stop_back(tmp_path):
    bars = market_for_paper()     # UP closes above its 5-day average: connors-stop exit fires
    position, fill = held("UP", 10, 100.0, 95.0, bars["UP"][-3].day, bars["UP"][-1].close)
    stop_order = {"id": "s1", "symbol": "UP", "side": "sell", "client_order_id": "sv-p-UP-1"}
    client = RefusesExits(evening_of(bars), bars, [position], [fill], open_orders=[stop_order])
    trader = SwingPaperTrader(client, ["UP"], EXITS["connors-stop"], log_path=tmp_path / "l", cancel_wait=0)
    trader.run()
    assert client.cancelled == ["s1"]
    assert [o["type"] for o in client.submitted] == ["stop"]
    assert client.submitted[0]["stop_price"] == "95.00"
    assert any(a["event"] == "exit_failed_reprotecting" for a in trader.actions)


def test_restart_after_entries_changes_nothing(tmp_path):
    bars = market_for_paper()
    client = FakeAlpaca(evening_of(bars), bars)
    SwingPaperTrader(client, ["PB", "UP"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    sent = list(client.submitted)
    # the crashed run's orders are now open at Alpaca; a fresh process starts over
    client._open = [{"id": "o1", "side": "buy", **o} for o in sent]
    SwingPaperTrader(client, ["PB", "UP"], EXITS["connors-stop"], log_path=tmp_path / "l").run()
    assert client.submitted == sent


def test_cli_is_dry_run_unless_orders_are_switched_on(monkeypatch, tmp_path):
    seen = {}

    class Recorder(SwingPaperTrader):
        def __init__(self, *args, **kwargs):
            seen["dry_run"] = kwargs["dry_run"]

        def run(self, mode="auto"):
            return None

    monkeypatch.setattr(swing_paper, "SwingPaperTrader", Recorder)
    monkeypatch.setattr(swing_paper, "Alpaca", lambda: None)
    monkeypatch.setattr(swing_paper, "markdown", lambda summary: "")
    swing_paper.main([])
    assert seen["dry_run"] is True
    swing_paper.main(["--send-orders"])
    assert seen["dry_run"] is False
    swing_paper.main(["--send-orders", "--dry-run"])
    assert seen["dry_run"] is True


# ---- API check against a simulated paper API ------------------------------------------

class PaperSim(FakeAlpaca):
    feed = "sip"

    def __init__(self, now, bars, accept_duplicates=False):
        super().__init__(now, bars)
        self.orders_by_id, self.accept_duplicates = {}, accept_duplicates

    def clock(self):
        return {"timestamp": self.now.isoformat(), "is_open": False, "next_open": "tomorrow"}

    def account(self):
        return {"status": "ACTIVE", "equity": "100000", "cash": "100000", "multiplier": "2",
                "buying_power": "200000"}

    def calendar(self, start, end):
        return [{"date": start, "open": "09:30", "close": "16:00"}]

    def asset(self, symbol):
        return {"tradable": symbol != "GONE", "status": "active" if symbol != "GONE" else "inactive"}

    def submit_order(self, payload):
        if not self.accept_duplicates:
            super().submit_order(payload)
        order = {"id": f"p{len(self.orders_by_id)}", "status": "accepted", "type": payload["type"],
                 "time_in_force": payload["time_in_force"], **payload}
        if payload.get("order_class") == "oto":
            order["legs"] = [{"type": "stop", "stop_price": payload["stop_loss"]["stop_price"]}]
        self.orders_by_id[order["id"]] = order
        return order

    def cancel_order(self, order_id):
        self.orders_by_id[order_id]["status"] = "canceled"

    def order(self, order_id):
        return self.orders_by_id[order_id]

    def order_by_client_id(self, cid):
        return next((o for o in self.orders_by_id.values() if o["client_order_id"] == cid), None)


def run_checks(client, now):
    checks = swing_api_check.Checks()
    swing_api_check.read_only_checks(client, ["PB", "UP"], checks, now)
    swing_api_check.order_probes(client, checks, now)
    return {r["check"]: r["status"] for r in checks.results}, client


def test_api_check_passes_and_cleans_up():
    bars = market_for_paper()
    bars["SPY"] = bars["SPY"]
    now = evening_of(bars)
    results, client = run_checks(PaperSim(now, bars), now)
    assert all(v == "pass" for v in results.values()), results
    assert all(o["status"] == "canceled" for o in client.orders_by_id.values())
    limits = {float(o["limit_price"]) for o in client.orders_by_id.values()}
    assert max(limits) <= bars["SPY"][-1].close * 0.5 + 0.01     # nothing that could fill


def test_api_check_flags_accepted_duplicates_and_bad_assets():
    bars = market_for_paper()
    now = evening_of(bars).replace(hour=12)          # midday: opg not testable, reported as info
    client = PaperSim(now, bars, accept_duplicates=True)
    checks = swing_api_check.Checks()
    swing_api_check.read_only_checks(client, ["PB", "GONE"], checks, now)
    swing_api_check.order_probes(client, checks, now)
    results = {r["check"]: r["status"] for r in checks.results}
    assert results["universe tradable"] == "FAIL"
    assert results["duplicate client_order_id refused + lookup"] == "FAIL"
    assert results["opg (market-on-open) accepted 7pm-9:28am"] == "info"
    assert results["probe orders cleaned up"] == "pass"


class SipRecentRefused:
    """Free plan: SIP refuses an end time within the last 15 minutes."""

    def __init__(self):
        self.headers, self.feeds = {}, []

    def request(self, method, url, timeout=None, params=None, **kwargs):
        self.feeds.append(params["feed"])
        end = datetime.fromisoformat(params["end"])
        if params["feed"] == "sip" and end > datetime.now(NEW_YORK) - timedelta(minutes=15):
            return Response(403, {"message": "subscription does not permit querying recent SIP data"})
        return Response(200, {"bars": [{"t": "2026-12-04T05:00:00Z", "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]})


def test_sip_trims_the_end_instead_of_falling_back_to_iex():
    client = Alpaca("k", "s", feed="sip", session=SipRecentRefused())
    now = datetime.now(NEW_YORK)
    for symbol in ("SPY", "PB"):       # every call trims, not just the first
        assert client.bars(symbol, now - timedelta(days=5), now + timedelta(days=1), timeframe="1Day",
                           regular_hours_only=False)
    assert client.feed == "sip" and "iex" not in client.http.feeds

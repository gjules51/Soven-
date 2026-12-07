"""
Check that Alpaca's PAPER API accepts what the swing paper trader sends.

    python -m soven.trading.swing_api_check                 # read-only checks
    python -m soven.trading.swing_api_check --probe-orders  # + orders that cannot fill

Read-only checks: account, clock and calendar, every universe symbol is a
tradable asset, today's daily bars exist after the close, order history pages
past 500, positions and open orders can be reconciled from client order IDs.

Order probes (--probe-orders) use only orders that cannot fill: buy limits at
half the last price, cancelled straight away and confirmed cancelled. They test
the same order shapes the trader uses:

  - market-on-open time in force (opg), as a far-below limit
  - GTC orders, and cancelling them
  - a protective stop attached to an entry (OTO: entry + stop leg)
  - a repeated client_order_id is refused (restart safety)
  - looking an order up by client_order_id

What cannot be checked without a fill (and is left to a deliberate, human-run
test): an OCO or stop on a real position, opening-auction fill prices, and how
quickly a cancelled stop frees the shares for the exit order.
"""

import argparse
import json
import os
import time as clock_time
from datetime import datetime, time, timedelta

from soven.trading.alpaca import NEW_YORK, PAPER_URL, Alpaca, AlpacaError

PROBE_SYMBOL = "SPY"


class Checks:
    def __init__(self):
        self.results: list[dict] = []

    def record(self, name: str, ok: bool | None, detail: str = ""):
        status = {True: "pass", False: "FAIL", None: "info"}[ok]
        self.results.append({"check": name, "status": status, "detail": detail})
        print(f"[{status}] {name}: {detail}")

    def run(self, name: str, fn):
        try:
            ok, detail = fn()
        except AlpacaError as error:
            ok, detail = False, str(error)[:300]
        self.record(name, ok, detail)
        return ok

    @property
    def failed(self) -> int:
        return sum(r["status"] == "FAIL" for r in self.results)


def read_only_checks(client, symbols: list[str], checks: Checks, now: datetime):
    assert PAPER_URL.startswith("https://paper-api."), "trading URL must be the paper endpoint"
    checks.record("paper endpoint", True, PAPER_URL)

    def account():
        a = client.account()
        flags = [k for k in ("trading_blocked", "account_blocked", "trade_suspended_by_user") if a.get(k)]
        detail = (f"status {a.get('status')}, equity {float(a['equity']):,.0f}, cash {float(a['cash']):,.0f}, "
                  f"multiplier {a.get('multiplier')}, PDT flag {a.get('pattern_day_trader')}, "
                  f"day trades {a.get('daytrade_count')}")
        return a.get("status") == "ACTIVE" and not flags, detail + (f", blocked: {flags}" if flags else "")
    checks.run("account active", account)

    def account_size():
        from soven.trading.swing_engine import PortfolioRules
        rules = PortfolioRules()
        equity = float(client.account()["equity"])
        cap = equity * rules.max_position_pct
        detail = (f"equity {equity:,.0f}: positions capped at {cap:,.0f} ({rules.max_position_pct:.0%}), "
                  f"{rules.risk_per_trade:.0%} risk = {equity * rules.risk_per_trade:,.2f} per trade")
        return cap >= 1_000, detail + ("" if cap >= 1_000 else
                                       " — too small: most stocks cost more than one position may hold. "
                                       "Reset the paper account (e.g. to $100,000) before testing with orders.")
    checks.run("account size fits the sizing rules", account_size)

    def clock():
        c = client.clock()
        return True, f"now {c['timestamp']}, open {c['is_open']}, next open {c['next_open']}"
    checks.run("clock", clock)

    def calendar():
        days = client.calendar(now.date().isoformat(), (now.date() + timedelta(days=10)).isoformat())
        early = [d["date"] for d in days if d.get("close") and d["close"] < "16:00"]
        return bool(days), f"{len(days)} sessions next 10 days" + (f", early closes {early}" if early else "")
    checks.run("trading calendar", calendar)

    def assets():
        bad = []
        for symbol in symbols:
            try:
                a = client.asset(symbol)
                if not (a.get("tradable") and a.get("status") == "active"):
                    bad.append(f"{symbol} ({a.get('status')}, tradable {a.get('tradable')})")
            except AlpacaError as error:
                bad.append(f"{symbol} ({str(error)[-60:]})")
        return not bad, f"{len(symbols) - len(bad)}/{len(symbols)} tradable" + (f"; problems: {bad}" if bad else "")
    checks.run("universe tradable", assets)

    def daily_bar():
        start = now - timedelta(days=10)
        bars = client.bars(PROBE_SYMBOL, start, now, timeframe="1Day", regular_hours_only=False)
        last = bars[-1].day if bars else None
        detail = f"latest SPY daily bar {last} (feed {client.feed}); run time {now:%Y-%m-%d %H:%M} ET"
        after_close = now.time() >= time(16, 30)
        if after_close and client.calendar(now.date().isoformat(), now.date().isoformat()):
            return last == now.date(), detail + " — today's bar must exist for the evening run"
        return None if last else False, detail
    checks.run("daily bar after the close", daily_bar)

    def history():
        after = now - timedelta(days=400)
        orders = client.all_orders("closed", after=after)
        first_page = client.orders("closed", after=after, limit=500) or []
        sv = [o for o in orders if (o.get("client_order_id") or "").startswith("sv-")]
        return len(orders) >= len(first_page), (f"{len(orders)} closed orders in 400 days "
                                                f"(first page {len(first_page)}), {len(sv)} from the swing trader")
    checks.run("order history pagination", history)

    def reconcile():
        from soven.trading.swing_paper import SwingPaperTrader
        from soven.trading.swing_engine import EXITS
        positions = [p for p in client.positions() if p.get("side", "long") == "long"]
        trader = SwingPaperTrader(client, symbols, EXITS["connors-stop"], dry_run=True, log_path=os.devnull)
        managed, unmanaged = trader.managed_positions(positions, client.all_orders("closed", after=now - timedelta(days=400)))
        open_orders = client.orders("open") or []
        return True, (f"{len(positions)} long positions: {len(managed)} swing-managed "
                      f"{[m.symbol for m in managed]}, {len(unmanaged)} not ours {unmanaged}; "
                      f"{len(open_orders)} open orders")
    checks.run("position reconciliation", reconcile)


def _wait_status(client, order_id: str, wanted: tuple[str, ...], seconds: float = 15.0) -> str:
    deadline = clock_time.monotonic() + seconds
    while True:
        status = client.order(order_id).get("status")
        if status in wanted or clock_time.monotonic() >= deadline:
            return status
        clock_time.sleep(0.5)


def order_probes(client, checks: Checks, now: datetime):
    """Orders that cannot fill: buy limits at half the last price, cancelled at once."""
    start = now - timedelta(days=10)
    last = client.bars(PROBE_SYMBOL, start, now, timeframe="1Day", regular_hours_only=False)[-1].close
    # half the price, and never more than half the buying power (cost must be allowed)
    buying_power = float(client.account().get("buying_power") or 0)
    far = round(min(last * 0.5, buying_power * 0.5), 2)
    if far < 1:
        checks.record("order probes", False, f"buying power {buying_power:,.2f} too small to probe")
        return
    stamp = now.strftime("%Y%m%d%H%M%S")
    placed = []

    def submit_and_cancel(name, payload, expect_legs=False):
        order = client.submit_order(payload)
        placed.append(order["id"])
        detail = f"accepted as {order.get('status')}, type {order.get('type')}, tif {order.get('time_in_force')}"
        legs = order.get("legs") or []
        if expect_legs:
            detail += f", legs {[(l.get('type'), l.get('stop_price')) for l in legs]}"
        client.cancel_order(order["id"])
        status = _wait_status(client, order["id"], ("canceled",))
        detail += f"; after cancel: {status}"
        return status == "canceled" and (bool(legs) or not expect_legs), detail

    base = {"symbol": PROBE_SYMBOL, "qty": "1", "side": "buy", "type": "limit", "limit_price": f"{far:.2f}"}
    in_window = now.time() >= time(19, 0) or now.time() < time(9, 28)
    if in_window:
        checks.run("opg (market-on-open) accepted 7pm-9:28am",
                   lambda: submit_and_cancel("opg", {**base, "time_in_force": "opg",
                                                      "client_order_id": f"sv-probe-opg-{stamp}"}))
    else:
        checks.record("opg (market-on-open) accepted 7pm-9:28am", None,
                      f"not tested: run between 7pm and 9:28am ET (now {now:%H:%M})")

    checks.run("GTC order + cancel",
               lambda: submit_and_cancel("gtc", {**base, "time_in_force": "gtc",
                                                  "client_order_id": f"sv-probe-gtc-{stamp}"}))

    checks.run("entry with attached stop (OTO)",
               lambda: submit_and_cancel("oto", {**base, "time_in_force": "gtc", "order_class": "oto",
                                                  "stop_loss": {"stop_price": f"{far * 0.9:.2f}"},
                                                  "client_order_id": f"sv-probe-oto-{stamp}"},
                                         expect_legs=True))

    def duplicate():
        cid = f"sv-probe-dup-{stamp}"
        payload = {**base, "time_in_force": "gtc", "client_order_id": cid}
        first = client.submit_order(payload)
        placed.append(first["id"])
        try:
            second = client.submit_order(payload)
            placed.append(second["id"])
            refused, detail = False, "second order with the same ID was ACCEPTED"
        except AlpacaError as error:
            refused, detail = True, f"second refused: {str(error)[-120:]}"
        found = client.order_by_client_id(cid)
        detail += f"; lookup by client_order_id -> {found and found.get('id') == first['id']}"
        for order_id in placed[-2:] if not refused else placed[-1:]:
            client.cancel_order(order_id)
            _wait_status(client, order_id, ("canceled",))
        return refused and found and found.get("id") == first["id"], detail
    checks.run("duplicate client_order_id refused + lookup", duplicate)

    # never leave a probe behind
    done = ("canceled", "expired", "rejected")
    leftovers = []
    for order_id in placed:
        try:
            if client.order(order_id).get("status") not in done:
                client.cancel_order(order_id)
                if _wait_status(client, order_id, done) not in done:
                    leftovers.append(order_id)
        except AlpacaError:
            leftovers.append(order_id)
    checks.record("probe orders cleaned up", not leftovers, f"{len(placed)} placed, leftovers {leftovers}")


def markdown(checks: Checks, probed: bool) -> str:
    lines = ["## Alpaca paper API check", "",
             "Order probes: " + ("buy limits at half the last price, cancelled at once." if probed else "not run."),
             "", "| check | result | detail |", "|---|---|---|"]
    lines += [f"| {r['check']} | {r['status']} | {r['detail'].replace('|', '/')} |" for r in checks.results]
    return "\n".join(lines) + "\n"


def main(argv=None):
    from soven.trading.fetch import universe

    parser = argparse.ArgumentParser(description="Check the Alpaca PAPER API against the swing trader's needs.")
    parser.add_argument("--universe", default="active100")
    parser.add_argument("--probe-orders", action="store_true", help="Also place (and cancel) orders that cannot fill")
    parser.add_argument("--json")
    args = parser.parse_args(argv)

    client = Alpaca()
    now = datetime.fromisoformat(client.clock()["timestamp"]).astimezone(NEW_YORK)
    checks = Checks()
    read_only_checks(client, [s for s in universe(args.universe) if s != "SPY"], checks, now)
    if args.probe_orders:
        try:
            order_probes(client, checks, now)
        except AlpacaError as error:
            checks.record("order probes", False, str(error)[:300])
    text = markdown(checks, args.probe_orders)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as handle:
            handle.write(text)
    if args.json:
        with open(args.json, "w") as handle:
            json.dump(checks.results, handle, indent=2)
    raise SystemExit(1 if checks.failed else 0)


if __name__ == "__main__":
    main()

"""
EXECUTOR: fills orders on the paper account exactly as sized, and logs the
planned price next to the filled one. An order written after day t's close
fills at the next day's open, plus or minus costs, as in the backtest.
There is no real broker here, on purpose.
"""

from datetime import date, datetime

from .account import load
from .data import DataError
from .risk import check

ORDER_LIFE_DAYS = 6
OPEN_HOUR_UTC = {"crypto": 0, "etf": 14.5}
LATE_HOURS = 2   # an order written later than this after the open can't have its price


def _missed_open(order, kind, bar_day) -> bool:
    written = datetime.strptime(order["time"], "%Y-%m-%dT%H:%M:%SZ")
    if written.date().isoformat() != bar_day:
        return written.date().isoformat() > bar_day
    return written.hour + written.minute / 60 > OPEN_HOUR_UTC[kind] + LATE_HOURS


def _kind(market) -> str:
    # not from risk.yaml: a market taken off the list must still be closable
    return "crypto" if market.endswith("-USD") else "etf"


def open_account(desk, limits) -> None:
    if not load(desk).opened:
        desk.append("journal.jsonl", {"event": "open", "cash": limits.account_size, "paper": True})


def _fill(desk, order, price, cost, day, **more):
    # the whole cost is booked as the fee, so "price" stays the market's price
    return desk.append("journal.jsonl", {
        "event": "fill", "paper": True, "order": order.get("order"), "idea": order["idea"],
        "market": order["market"], "side": order["side"], "units": order["units"],
        "planned": order["planned"], "price": price, "fee": order["units"] * price * cost,
        "day": day, **more})


def work(desk, limits, prices) -> tuple:
    """Fill waiting orders, trigger stops, value the account.
    Returns (fills, notes)."""

    open_account(desk, limits)
    fills, notes, today = [], [], desk.stamp()[:10]
    account = load(desk)

    def recent(market):
        return prices.get(market, _kind(market), days=40)

    # exits first: they free the cash that buys may need
    for order in sorted(account.pending.values(), key=lambda o: o["side"] == "buy"):
        try:
            bars = recent(order["market"])
        except DataError as error:
            notes.append(f"{order['idea']}: order waiting, prices NOT VERIFIED ({error})")
            continue
        i = next((i for i, d in enumerate(bars.dates) if d > order["signal_day"]), None)
        if i is None:
            if (desk.now().date() - date.fromisoformat(order["signal_day"])).days > ORDER_LIFE_DAYS:
                desk.append("journal.jsonl", {"event": "cancel", "order": order["order"],
                                              "idea": order["idea"], "why": "no market open in time"})
            continue
        account = load(desk)
        late = _missed_open(order, _kind(order["market"]), bars.dates[i])
        if late:
            i = len(bars) - 1
        price = bars.close[i] if late else bars.open[i]
        problems = check(order, account, limits, desk.killed(), today)
        if order["side"] == "buy" and not problems:
            fee = 1 + limits.cost(order["market"])
            if order["units"] * price * fee > account.cash:
                problems = ["not enough cash at the opening price"]
        if problems:
            desk.append("journal.jsonl", {"event": "reject", "order": order["order"],
                                          "idea": order["idea"], "problems": problems})
            notes.append(f"{order['idea']}: {order['side']} rejected, {'; '.join(problems)}")
            continue
        more = {"stop": price * (1 - order["stop_share"])} if order["side"] == "buy" else {}
        fills.append(_fill(desk, order, price, _cost(limits, order["market"]), bars.dates[i],
                           late=late, **more))

    valued = {}
    for idea, held in load(desk).positions.items():
        try:
            bars = recent(held["market"])
        except DataError as error:
            notes.append(f"{idea}: stop NOT CHECKED, no prices ({error})")
            continue
        hit = next((i for i, d in enumerate(bars.dates)
                    if (d > held["day"] or d == held["day"] and not held["late"])
                    and bars.low[i] <= held["stop"]), None)
        if hit is None:
            valued[idea] = bars.close[-1]
        elif desk.killed():
            valued[idea] = bars.close[-1]
            notes.append(f"{idea}: STOP HIT but desk/KILL blocks every order; the position is still open")
        else:
            first_day = bars.dates[hit] == held["day"]
            price = held["stop"] if first_day else min(bars.open[hit], held["stop"])
            order = {"idea": idea, "market": held["market"], "side": "sell",
                     "units": held["units"], "planned": held["stop"]}
            fills.append(_fill(desk, order, price, _cost(limits, held["market"]),
                               bars.dates[hit], why="stop"))
    account = load(desk)
    for idea, price in valued.items():
        account.positions[idea]["price"] = price
    desk.append("journal.jsonl", {"event": "mark", "equity": round(account.value(), 2),
                                  "cash": round(account.cash, 2), "prices": valued})
    return fills, notes


def _cost(limits, market) -> float:
    return limits.cost_per_side[_kind(market)]

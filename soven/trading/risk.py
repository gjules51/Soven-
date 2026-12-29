"""
RISK: the wall. Plain arithmetic against desk/risk.yaml, no AI. Every order
passes check() when it is written and again just before it is filled. It can
shrink or reject an order, never enlarge one.
"""

from .account import load
from .data import DataError
from .quant import simulate, size_share
from .rules import RULES

SLACK = 1.0001   # rounding only


def check(order: dict, account, limits, killed: bool, day: str) -> list:
    """Every reason this order may not go ahead; empty means it may."""

    if killed:
        return ["desk/KILL exists"]
    if order["units"] <= 0 or order["planned"] <= 0:
        return ["size or price is not above zero"]
    if order["side"] == "sell":
        held = account.positions.get(order["idea"])
        return [] if held and order["units"] <= held["units"] * SLACK else ["nothing that size to sell"]
    if order["side"] != "buy":
        return ["only buy and sell exist"]
    problems, value = [], account.value()
    if value <= 0:
        return ["the account is empty"]
    if order["market"] not in limits.all_markets():
        return [f"{order['market']} is not on the markets list"]
    if order["idea"] in account.positions:
        problems.append("already holding this idea")
    cost = order["units"] * order["planned"]
    share = order.get("stop_share") or 0
    if not 0 < share < 1:
        problems.append("no stop")
    fees = 2 * limits.cost(order["market"])
    if cost * (share + fees) > limits.risk_per_trade * value * SLACK:
        problems.append("risks more than risk_per_trade")
    if account.exposure(order["market"]) + cost > limits.max_position * value * SLACK:
        problems.append("position above max_position")
    if account.exposure() + cost > limits.max_exposure * value * SLACK:
        problems.append("total above max_exposure")
    if cost * (1 + fees) > account.cash * SLACK:
        problems.append("not enough cash")
    if value <= account.started_today(day) * (1 - limits.daily_loss_stop):
        problems.append("daily loss stop reached")
    if value <= account.peak * (1 - limits.max_drawdown):
        problems.append("maximum drawdown reached")
    return problems


def write_orders(desk, limits, prices) -> tuple:
    """New orders for every PASS idea. Returns (orders, notes)."""

    orders, notes = [], []
    passed = [v for v in desk.read("ledger.jsonl") if v["verdict"] == "PASS"]
    today = desk.stamp()[:10]
    for idea in passed:
        name, market = idea["idea"], idea["market"]
        account = load(desk)
        held = account.positions.get(name)
        if any(o["idea"] == name for o in account.pending.values()):
            continue
        if market not in limits.all_markets():
            notes.append(f"{name}: {market} was removed from risk.yaml, no new orders"
                         + (", and a position is still open" if held else ""))
            continue
        try:
            bars = prices.get(market, limits.kind(market))
        except DataError as error:
            notes.append(f"{name}: no order, prices NOT VERIFIED ({error})")
            continue
        finished = bars.research()
        now = simulate(finished, idea["rule"], idea["setting"], limits, limits.cost(market))
        planned, signal_day = bars.close[bars.complete - 1], finished.dates[-1]
        order = {"event": "order", "order": f"P{account.orders + 1:05d}", "idea": name,
                 "market": market, "planned": planned, "signal_day": signal_day}
        if held:
            if now.wants:
                continue
            order.update(side="sell", units=held["units"], why="the rule's exit signal")
        else:
            if not now.fresh:
                continue
            cost = limits.cost(market)
            value = account.value()
            dollars = min(value * size_share(limits, now.stop_share, cost),
                          value * limits.max_position - account.exposure(market)
                          - _waiting(account, market),
                          value * limits.max_exposure - account.exposure() - _waiting(account))
            order.update(side="buy", units=max(0.0, dollars / planned), stop_share=now.stop_share,
                         why=RULES[idea["rule"]].words.format(idea["setting"]))
        problems = check(order, account, limits, desk.killed(), today)
        if problems:
            desk.append("journal.jsonl", {**order, "event": "reject", "problems": problems})
            notes.append(f"{name}: {order['side']} rejected, {'; '.join(problems)}")
        else:
            orders.append(desk.append("journal.jsonl", order))
    return orders, notes


def _waiting(account, market=None) -> float:
    return sum(o["units"] * o["planned"] for o in account.pending.values()
               if o["side"] == "buy" and market in (None, o["market"]))

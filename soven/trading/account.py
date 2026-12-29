"""The paper account, rebuilt from desk/journal.jsonl every time, so the
append-only journal is the only record there is to trust."""

from dataclasses import dataclass, field


@dataclass
class Account:
    cash: float = 0.0
    opened: bool = False
    positions: dict = field(default_factory=dict)   # idea -> {market, units, entry, stop, day, price, late}
    pending: dict = field(default_factory=dict)     # order id -> order
    orders: int = 0
    equity: float = 0.0                             # at the last mark
    peak: float = 0.0
    day_start: dict = field(default_factory=dict)   # UTC day -> equity when it began
    fills: list = field(default_factory=list)

    def value(self) -> float:
        return self.cash + sum(p["units"] * p["price"] for p in self.positions.values())

    def exposure(self, market=None) -> float:
        return sum(p["units"] * p["price"] for p in self.positions.values()
                   if market in (None, p["market"]))

    def started_today(self, day: str) -> float:
        return self.day_start.get(day, self.equity)


def load(desk) -> Account:
    a = Account()
    for e in desk.read("journal.jsonl"):
        kind = e["event"]
        if kind == "open":
            a.opened, a.cash = True, e["cash"]
            a.equity = a.peak = e["cash"]
        elif kind == "order":
            a.pending[e["order"]] = e
            a.orders += 1
        elif kind in ("reject", "cancel"):
            a.pending.pop(e.get("order"), None)
        elif kind == "fill":
            a.pending.pop(e.get("order"), None)
            a.fills.append(e)
            if e["side"] == "buy":
                a.cash -= e["units"] * e["price"] + e["fee"]
                a.positions[e["idea"]] = {"market": e["market"], "units": e["units"],
                                          "entry": e["price"], "stop": e["stop"],
                                          "day": e["day"], "price": e["price"],
                                          "late": e.get("late", False)}
            else:
                a.cash += e["units"] * e["price"] - e["fee"]
                a.positions.pop(e["idea"], None)
        elif kind == "mark":
            day = e["time"][:10]
            a.day_start.setdefault(day, a.equity)
            a.equity, a.peak = e["equity"], max(a.peak, e["equity"])
            for idea, price in e["prices"].items():
                if idea in a.positions:
                    a.positions[idea]["price"] = price
    return a

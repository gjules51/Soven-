"""
ANALYST: one lead becomes at most one idea card: MARKET | RULE | WHO PAYS |
DATA | COSTS. An idea is tested once, ever, so it picks the first version
that has not been tried. Ideas without room above their costs are logged as
dropped, never deleted.
"""

from .quant import COST_MULTIPLE, moments, split_point
from .rules import FOR_LEAD, RULES, idea_id

ROOM = 3   # the usual move over the holding time must be 3x the round-trip cost


def usual_move(bars, days: int) -> float:
    """Typical size of a move over that many days, from the oldest 70% only."""

    c = bars.close[:split_point(bars)]
    return moments([b / a - 1 for a, b in zip(c, c[1:])])[1] * days ** 0.5


def from_lessons(desk, limits) -> list:
    """Sunday's lessons that asked for a test, as leads that go first."""

    tested = {card["idea"] for card in desk.read("ideas.jsonl")}
    asked = [r["try_next"] for r in desk.read("lessons.jsonl") if r["try_next"]]
    return [{"market": a["market"], "lead": "lesson", "seen": "asked for by Sunday's lesson", "try": a}
            for a in asked if a["market"] in limits.all_markets()
            and idea_id(a["market"], a["rule"], a["setting"]) not in tested]


def _versions(lead):
    if "try" in lead:
        rule = RULES[lead["try"]["rule"]]
        return [(rule, s) for s in rule.settings if s == lead["try"]["setting"]]
    return [(RULES[name], s) for name in FOR_LEAD[lead["lead"]] for s in RULES[name].settings]


def write_cards(desk, limits, prices, leads: list) -> tuple:
    """Returns (cards to test, cards dropped). Goes down the ranked leads
    until max_leads_per_night have a new idea."""

    seen = {card["idea"] for card in desk.read("ideas.jsonl")}
    keep, dropped = [], []
    for lead in from_lessons(desk, limits) + leads:
        if len(keep) + len(dropped) >= limits.max_leads_per_night:
            break
        market, kind = lead["market"], limits.kind(lead["market"])
        choice = next(((rule, s) for rule, s in _versions(lead)
                       if kind in rule.kinds and idea_id(market, rule.name, s) not in seen), None)
        if choice is None:
            continue
        rule, setting = choice
        bars = prices.get(market, kind).research()
        costs = 2 * limits.cost(market) * COST_MULTIPLE
        move = usual_move(bars, rule.hold_days)
        card = {
            "idea": idea_id(market, rule.name, setting), "market": market, "rule": rule.name,
            "setting": setting, "in_words": rule.words.format(f"{setting:g}"),
            "who_pays": rule.payer, "lead": lead["seen"], "data": bars.source,
            "fetched": bars.fetched, "round_trip_cost": costs, "usual_move": round(move, 5),
            "status": "test" if move >= ROOM * costs else "dropped: no room above costs",
        }
        seen.add(card["idea"])
        desk.append("leads.jsonl", lead)
        desk.append("ideas.jsonl", card)
        (keep if card["status"] == "test" else dropped).append(card)
    return keep, dropped

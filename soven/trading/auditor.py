"""
AUDITOR: checks the desk every 4 hours, writes desk/KILL when a limit breaks,
and on Sundays turns the week's fills into one lesson. A lesson changes
nothing by itself: at most it asks for one more idea, which QUANT and SKEPTIC
test like any other.
"""

from datetime import datetime, timedelta, timezone

from .account import load
from .rules import RULES, idea_id

NIGHT_HOURS = 27   # a night older than this was missed


def health(desk, limits) -> list:
    """Problems found; breaking a limit also writes desk/KILL."""

    problems, account = [], load(desk)
    if account.peak and account.equity <= account.peak * (1 - limits.max_drawdown):
        fall = 1 - account.equity / account.peak
        desk.kill(f"account is {fall:.1%} below its peak (limit {limits.max_drawdown:.0%})")
    if account.opened and account.cash < -0.01:
        desk.kill("cash is below zero")
    for idea, held in account.positions.items():
        if not 0 < held["stop"] < held["entry"]:
            desk.kill(f"{idea} is held without a valid stop")
    if desk.killed():
        problems.append(f"KILL: {desk.kill_file.read_text(encoding='utf-8').strip()}")
    nights = [r for r in desk.read("runs.jsonl") if r["run"] == "night"]
    if nights:
        last = datetime.strptime(nights[-1]["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if desk.now() - last > timedelta(hours=NIGHT_HOURS):
            problems.append(f"the last night run was {nights[-1]['time']}")
    return problems


def round_trips(account) -> list:
    """Finished trades: idea, profit in dollars, day closed, slippage."""

    entries, done = {}, []
    for f in account.fills:
        if f["side"] == "buy":
            entries[f["idea"]] = f
        elif f["idea"] in entries:
            b = entries.pop(f["idea"])
            done.append({"idea": f["idea"], "closed": f["time"],
                         "profit": f["units"] * f["price"] - f["fee"] - b["units"] * b["price"] - b["fee"]})
    return done


def dollars(amount: float) -> str:
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def lesson(desk) -> dict:
    """One lesson a week, from finished paper trades only."""

    now, records = desk.now(), desk.read("lessons.jsonl")
    if now.weekday() != 6 or any(r["time"][:10] == desk.stamp()[:10] for r in records):
        return {}
    since = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    week = [t for t in round_trips(load(desk)) if t["closed"] >= since]
    if not week:
        return desk.append("lessons.jsonl", {"lesson": "No paper trade closed this week, so there is "
                                                       "nothing to learn from.", "try_next": None})
    totals = {}
    for t in week:
        totals[t["idea"]] = totals.get(t["idea"], 0) + t["profit"]
    worst = min(totals, key=totals.get)
    market, rule, _ = worst.split("/")
    known = {c["idea"] for c in desk.read("ideas.jsonl")}
    other = next((idea_id(market, rule, s) for s in RULES[rule].settings
                  if idea_id(market, rule, s) not in known), None)
    text = f"{len(week)} trades closed for {dollars(sum(totals.values()))}. " \
           f"{worst} did worst ({dollars(totals[worst])})."
    if totals[worst] < 0 and other:
        return desk.append("lessons.jsonl", {
            "lesson": text + f" Test {other} as a new idea; {worst} keeps its settings.",
            "try_next": {"market": market, "rule": rule, "setting": float(other.split('/')[2])}})
    return desk.append("lessons.jsonl", {"lesson": text + " No change to test.", "try_next": None})

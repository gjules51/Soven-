"""
CHIEF: runs the night in order and writes one brief, desk/brief.md. It never
trades. A failing stage is recorded and shown, and no idea reaches the paper
account without a PASS in the ledger.
"""

import io

from . import analyst, auditor, executor, quant, risk, scout, skeptic
from .account import load
from .data import DataError, PriceData
from .desk import LimitsError


def night(desk, prices=None, researcher=None) -> str:
    limits = desk.limits()
    prices = prices or PriceData(now=desk.now())
    notes = []
    executor.open_account(desk, limits)

    leads, problems = scout.scan(desk, limits, prices)
    notes += problems
    cards, dropped = analyst.write_cards(desk, limits, prices, leads)

    trials = []
    for card in cards:
        try:
            trials.append(quant.backtest(desk, limits, prices, card))
        except (ValueError, DataError) as error:
            notes.append(f"{card['idea']}: not tested ({error})")

    verdicts = []
    # every test is logged first, so tonight's whole batch counts toward luck;
    # tests left over from a night that broke off get their exam too
    done = {v["idea"] for v in desk.read("ledger.jsonl")}
    for trial in desk.read_csv("trials.csv"):
        if trial["idea"] in done:
            continue
        done.add(trial["idea"])
        try:
            verdicts.append(skeptic.examine(desk, limits, prices, trial))
        except (DataError, LimitsError) as error:
            notes.append(f"{trial['idea']}: no exam yet ({error})")

    fills, more = executor.work(desk, limits, prices)
    notes += more
    orders, more = risk.write_orders(desk, limits, prices)
    notes += more
    lesson = auditor.lesson(desk)
    desk.append("runs.jsonl", {
        "run": "night", "leads": len(leads), "ideas": len(cards) + len(dropped),
        "tested": len(trials), "passed": sum(v["verdict"] == "PASS" for v in verdicts),
        "orders": len(orders), "fills": len(fills), "problems": notes})
    health = auditor.health(desk, limits)
    text = brief(desk, limits, leads, dropped, verdicts, orders, fills, notes, health, lesson,
                 scout.news(limits, researcher))
    (desk.folder / "brief.md").write_text(text, encoding="utf-8")
    return text


def check(desk, prices=None) -> str:
    """The 4-hour check: fills, stops, limits. No research."""

    limits = desk.limits()
    fills, notes = executor.work(desk, limits, prices or PriceData(now=desk.now()))
    desk.append("runs.jsonl", {"run": "check", "fills": len(fills), "problems": notes})
    problems = auditor.health(desk, limits) + notes
    account = load(desk)
    return "\n".join([f"Paper account ${account.equity:,.2f}, {len(account.positions)} open, "
                      f"{len(fills)} fills."] + [f"- {p}" for p in problems])


def brief(desk, limits, leads, dropped, verdicts, orders, fills, notes, health, lesson, news) -> str:
    account, passed = load(desk), [v for v in verdicts if v["verdict"] == "PASS"]
    ledger = desk.read("ledger.jsonl")
    alive = [v["idea"] for v in ledger if v["verdict"] == "PASS"]
    out = io.StringIO()

    def line(text=""):
        out.write(text + "\n")

    line(f"# Morning brief, {desk.stamp()[:10]}")
    line()
    line(f"**Paper account:** ${account.equity:,.2f} "
         f"({account.equity / limits.account_size - 1:+.2%} since it opened at "
         f"${limits.account_size:,.0f}), {len(account.positions)} open positions.")
    line()
    line("## Needs you")
    line()
    asks = list(health)
    for v in passed:
        n = v["numbers"]
        asks.append(f"{v['idea']} passed all six gates and will now trade on paper. On the locked 30% it "
                    f"made {n['locked_yearly']:.1%} a year on the whole account at the desk's position "
                    f"sizes; buying and holding {v['market']} with all of it made {n['holding_yearly']:.1%}. "
                    f"Its t-score beyond holding is {n['beyond_holding_t']} (3 is good, below 2 is weak).")
    asks += notes
    for ask in asks or ["Nothing."]:
        line(f"- {ask}")
    line()
    line("## Tested last night")
    line()
    if verdicts:
        line("| Idea | Verdict | Why | Trades | Locked 30%: a year | Sharpe | Holding: a year | Sharpe |")
        line("|---|---|---|---|---|---|---|---|")
        for v in verdicts:
            n = v["numbers"]
            line(f"| {v['idea']} | {v['verdict']} | {'; '.join(v['failed']) or v['reason']} | {n['trades']} "
                 + (f"| {n['locked_yearly']:.1%} | {n['locked_sharpe']} | {n['holding_yearly']:.1%} "
                    f"| {n['holding_sharpe']} |" if v["locked_data_opened"] else "| not opened | | | |"))
    else:
        line("No new idea was tested.")
    for card in dropped:
        line(f"- {card['idea']}: {card['status']}")
    line()
    line(f"So far: {len(ledger)} ideas judged, {len(alive)} passed"
         + (f" ({', '.join(alive)})." if alive else "."))
    line()
    line("## Paper trades")
    line()
    for f in fills:
        line(f"- Filled: {f['side']} {f['units']:.6g} {f['market']} at {f['price']:,.2f} "
             f"(planned {f['planned']:,.2f}) for {f['idea']}")
    for o in orders:
        line(f"- Waiting for the next open: {o['side']} {o['units']:.6g} {o['market']} "
             f"near {o['planned']:,.2f} for {o['idea']}")
    for idea, p in account.positions.items():
        line(f"- Holding {p['units']:.6g} {p['market']} from {p['entry']:,.2f}, now {p['price']:,.2f}, "
             f"stop {p['stop']:,.2f} ({idea})")
    if not (fills or orders or account.positions):
        line("None.")
    line()
    line("## What the markets did")
    line()
    for lead in leads[:limits.max_leads_per_night]:
        line(f"- {lead['market']} {lead['seen']} (close {lead['close']:,.2f} on {lead['day']}; "
             f"{lead['source']}, {lead['fetched']})")
    if not leads:
        line("- No leads.")
    line()
    if news["verified"]:
        line("News, for context only:")
        line()
        line(news["text"].strip())
        line()
        for link in news["links"][:8]:
            line(f"- {link}")
    else:
        line(f"News: NOT VERIFIED ({news['text']}).")
    line()
    line("X posts and funding rates: NOT VERIFIED, not connected.")
    if lesson:
        line()
        line("## Sunday's lesson")
        line()
        line(lesson["lesson"])
    line()
    line("Paper money only. Past results don't promise future ones; this is not financial advice.")
    return out.getvalue()

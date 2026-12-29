"""
SCOUT: reads every market and saves at most 10 leads, each with a source
and a time. Price and volume come from the exchange data. News comes from
SOVEN's web search when ANTHROPIC_API_KEY is set, and is context for the
brief only: it never creates or changes a trade. X and funding rates are not
connected, and the brief says so.
"""

import calendar
import math
from datetime import date

from .data import DataError
from .rules import atr


def look(bars) -> list:
    """(kind, strength, what was seen) for one market, from finished days."""

    if len(bars) < 260:
        return []
    c, i, found = bars.close, len(bars) - 1, []
    ranges = atr(bars)
    unit = ranges[i - 1]
    month = c[i] / c[i - 20] - 1
    average = sum(c[i - 199:]) / 200
    if c[i] > average and month > 0:
        found.append(("uptrend", (c[i] - c[i - 20]) / (unit * math.sqrt(20)),
                      f"up {month:.1%} in 20 days and above its 200-day average"))
    if c[i] > max(bars.high[i - 20:i]):
        found.append(("new high", 2.0, "closed above every price of the last 20 days"))
    fall = (c[i - 1] - c[i]) / unit
    if fall > 1:
        found.append(("sharp fall", fall, f"fell {1 - c[i] / c[i - 1]:.1%} in a day, "
                                          f"{fall:.1f}x its usual daily range"))
    if c[i] > average and c[i] < min(c[i - 5:i]):
        found.append(("pullback", 1.2, "lowest close in 5 days, still above its 200-day average"))
    usual = sum(bars.volume[i - 20:i]) / 20
    if usual and bars.volume[i] > 1.8 * usual:
        found.append(("heavy volume", bars.volume[i] / usual / 1.5,
                      f"volume {bars.volume[i] / usual:.1f}x its 20-day average"))
    day = date.fromisoformat(bars.dates[i])
    if day.day >= calendar.monthrange(day.year, day.month)[1] - 7:
        found.append(("month end", 1.0, "the month ends within a week"))
    return found


def scan(desk, limits, prices) -> tuple:
    """Returns (leads, problems). Every market is read; one failing never
    stops the others."""

    leads, problems = [], []
    for market in limits.all_markets():
        kind = limits.kind(market)
        try:
            bars = prices.get(market, kind).research()
        except DataError as error:
            problems.append(f"{market}: NOT VERIFIED ({error})")
            continue
        for lead, strength, seen in look(bars):
            if lead == "month end" and kind != "etf":
                continue
            leads.append({"market": market, "lead": lead, "strength": round(strength, 2),
                          "seen": seen, "close": bars.close[-1], "day": bars.dates[-1],
                          "source": bars.source, "fetched": bars.fetched})
    leads.sort(key=lambda x: -x["strength"])
    return leads, problems


def news(limits, researcher=None) -> dict:
    """One web question a night. Without links it is NOT VERIFIED."""

    from soven import web

    question = ("In 5 short bullets with dates: what moved "
                + ", ".join(limits.all_markets()) + " in the last 24 hours, and which scheduled "
                "events (Fed, CPI, jobs, big earnings) fall in the next 7 days? Facts only, no advice.")
    try:
        found = (researcher or web.WebResearcher()).search(question)
    except Exception as error:   # news is optional: never stop the night for it
        return {"verified": False, "text": f"news search failed ({type(error).__name__})", "links": []}
    links = list(found.links)
    if not links or "claude" not in str(found.route).lower():
        return {"verified": False, "text": "no live news search available", "links": []}
    return {"verified": True, "text": found.text, "links": links}

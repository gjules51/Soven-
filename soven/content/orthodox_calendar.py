"""
SOVEN Orthodox Calendar

Fetches the day's commemorations, feasts, fasting rule and scripture readings
from the public Orthocal API (https://orthocal.info).

Scripture text comes from this source, never from the AI, so quotes are real.
"""

import json
import urllib.request
from dataclasses import dataclass, field
from datetime import date as date_type

ORTHOCAL_URL = "https://orthocal.info/api/gregorian/{year}/{month}/{day}/"


@dataclass
class Reading:
    reference: str
    text: str
    source: str = ""


@dataclass
class CalendarDay:
    date: str
    title: str
    feast_level: str = ""
    fast_rule: str = ""
    saints: list = field(default_factory=list)
    feasts: list = field(default_factory=list)
    readings: list = field(default_factory=list)
    stories: list = field(default_factory=list)

    def all_scripture_text(self) -> str:
        return "\n".join(reading.text for reading in self.readings)


def _reading_from_api(raw: dict) -> Reading:
    verses = raw.get("passage") or []
    text = " ".join(
        (verse.get("content") or "").strip() for verse in verses
    ).strip()

    return Reading(
        reference=raw.get("display") or raw.get("short_display") or "",
        text=text,
        source=raw.get("source") or "",
    )


def parse_day(raw: dict, day: date_type) -> CalendarDay:
    """Convert an Orthocal API response into a CalendarDay."""

    if not isinstance(raw, dict):
        raise ValueError("Calendar response must be a JSON object.")

    titles = raw.get("titles") or []

    return CalendarDay(
        date=day.isoformat(),
        title=raw.get("summary_title") or (titles[0] if titles else ""),
        feast_level=raw.get("feast_level_description") or "",
        fast_rule=raw.get("fast_exception_desc")
        or raw.get("fast_level_desc")
        or "",
        saints=list(raw.get("saints") or []),
        feasts=list(raw.get("feasts") or []),
        readings=[
            _reading_from_api(item)
            for item in (raw.get("readings") or [])
            if item.get("passage")
        ],
        stories=[
            {"title": s.get("title", ""), "story": s.get("story", "")}
            for s in (raw.get("stories") or [])
        ],
    )


class OrthodoxCalendar:

    def __init__(self, fetcher=None, timeout=20):
        self.fetcher = fetcher or self._http_fetch
        self.timeout = timeout

    def _http_fetch(self, url: str) -> dict:
        request = urllib.request.Request(
            url, headers={"User-Agent": "soven-content/0.1"}
        )

        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def get_day(self, day: date_type) -> CalendarDay:
        url = ORTHOCAL_URL.format(
            year=day.year, month=day.month, day=day.day
        )
        return parse_day(self.fetcher(url), day)

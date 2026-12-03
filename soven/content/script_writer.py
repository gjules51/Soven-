"""
SOVEN Script Writer

Turns a CalendarDay into a YouTube Shorts / TikTok script using the
model router's "content" task.
"""

import json
import re
from dataclasses import dataclass, field, asdict

from soven.content.orthodox_calendar import CalendarDay

MAX_STORY_CHARS = 2500


@dataclass
class Script:
    title: str
    hook: str
    narration: str
    scripture_quote: str = ""
    scripture_reference: str = ""
    description: str = ""
    tags: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class ScriptParseError(ValueError):
    pass


def build_prompt(day: CalendarDay) -> str:
    readings = "\n\n".join(
        f"[{r.reference}]\n{r.text}" for r in day.readings
    ) or "(none provided)"

    stories = "\n\n".join(
        f"{s['title']}:\n{s['story']}" for s in day.stories
    )[:MAX_STORY_CHARS] or "(none provided)"

    return f"""You write scripts for a respectful Eastern Orthodox Christian
YouTube Shorts and TikTok channel. Write one 45-60 second vertical video
script for {day.date}.

TODAY ON THE ORTHODOX CALENDAR
Title: {day.title}
Feast level: {day.feast_level or "n/a"}
Fasting: {day.fast_rule or "n/a"}
Saints commemorated: {", ".join(day.saints) or "n/a"}
Feasts: {", ".join(day.feasts) or "n/a"}

SCRIPTURE READINGS (authoritative text)
{readings}

LIVES OF THE SAINTS (authoritative text)
{stories}

RULES
- Use only facts found above. Do not invent miracles, dates, or quotes.
- scripture_quote must be copied word-for-word from the readings above
  (one or two verses), or be an empty string.
- Faithful to Orthodox teaching, reverent tone, no sensationalism,
  no attacks on other Christians or other faiths.
- hook: one short opening line that makes people keep watching.
- narration: 110-160 words, spoken aloud, simple and warm.
- title: under 70 characters. description: 2-3 sentences.
- tags: 5-8 lowercase tags without '#'.

Reply with ONLY a JSON object with keys:
title, hook, narration, scripture_quote, scripture_reference,
description, tags
"""


def parse_script(text: str) -> Script:
    """Extract the JSON object from a model response."""

    if not text:
        raise ScriptParseError("Empty model response.")

    match = re.search(r"\{.*\}", text, re.DOTALL)

    if not match:
        raise ScriptParseError("No JSON object found in model response.")

    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as error:
        raise ScriptParseError(f"Invalid JSON: {error}") from error

    for key in ("title", "hook", "narration"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ScriptParseError(f"Missing required field: {key}")

    tags = data.get("tags") or []

    if not isinstance(tags, list):
        tags = []

    return Script(
        title=data["title"].strip(),
        hook=data["hook"].strip(),
        narration=data["narration"].strip(),
        scripture_quote=str(data.get("scripture_quote") or "").strip(),
        scripture_reference=str(data.get("scripture_reference") or "").strip(),
        description=str(data.get("description") or "").strip(),
        tags=[str(t).strip().lstrip("#").lower() for t in tags if str(t).strip()],
    )


class ScriptWriter:

    def __init__(self, router, task_type="content", attempts=2):
        self.router = router
        self.task_type = task_type
        self.attempts = attempts

    def write(self, day: CalendarDay) -> Script:
        prompt = build_prompt(day)
        last_error = None

        for _ in range(self.attempts):
            response = self.router.route(self.task_type, prompt)

            try:
                return parse_script(response)
            except ScriptParseError as error:
                last_error = error

        raise ScriptParseError(
            f"Could not get a valid script after {self.attempts} attempts: "
            f"{last_error}"
        )

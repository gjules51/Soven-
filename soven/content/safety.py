"""
SOVEN Content Safety Review

Every script must pass these checks before it can be published automatically.
"""

import re
from dataclasses import dataclass, field

from soven.content.orthodox_calendar import CalendarDay
from soven.content.script_writer import Script

# (min, max) narration words per format.
WORD_LIMITS = {
    "short": (60, 220),
    "long": (1000, 2100),
}
MAX_TITLE_CHARS = 100

BLOCKED_PATTERNS = [
    r"\bheretic(s|al)?\b",
    r"\bdamned\b",
    r"\bsubscribe or\b",
    r"\bguaranteed (miracle|healing|blessing)\b",
    r"\bsend (money|donation)s?\b",
]


@dataclass
class SafetyResult:
    approved: bool
    problems: list = field(default_factory=list)


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class ContentSafety:

    def review(self, script: Script, day: CalendarDay) -> SafetyResult:
        problems = []

        words = len(script.narration.split())
        min_words, max_words = WORD_LIMITS.get(script.format, WORD_LIMITS["short"])

        if words < min_words:
            problems.append(f"Narration too short ({words} words).")

        if words > max_words:
            problems.append(f"Narration too long ({words} words).")

        if len(script.title) > MAX_TITLE_CHARS:
            problems.append("Title is longer than YouTube allows.")

        if script.scripture_quote:
            quote = _normalize(script.scripture_quote)
            source = _normalize(day.all_scripture_text())

            if not quote or quote not in source:
                problems.append(
                    "Scripture quote does not match the day's readings word-for-word."
                )

        full_text = " ".join(
            [script.title, script.hook, script.narration, script.description]
        )

        for pattern in BLOCKED_PATTERNS:
            if re.search(pattern, full_text, re.IGNORECASE):
                problems.append(f"Blocked phrase matched: {pattern}")

        if "[MOCK AI RESPONSE]" in full_text or "[BACKUP RESPONSE]" in full_text:
            problems.append("Script came from a test provider, not a real AI.")

        return SafetyResult(approved=not problems, problems=problems)

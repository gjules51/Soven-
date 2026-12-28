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
    "short": (40, 150),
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


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]


def _words(sentence: str) -> set[str]:
    return set(re.findall(r"[a-z']+", sentence.lower()))


def repeated_sentences(spoken: str) -> list[str]:
    """Sentences (or questions) said twice, word for word or nearly so."""

    found, seen = [], []
    for sentence in _sentences(spoken):
        words = _words(sentence)
        if len(words) < 4:
            continue
        question = sentence.endswith("?")
        for earlier, earlier_words, earlier_question in seen:
            overlap = len(words & earlier_words) / len(words | earlier_words)
            # Two questions asking the same thing in other words count too.
            limit = 0.6 if question and earlier_question else 0.75
            if overlap >= limit:
                found.append(sentence)
                break
        seen.append((sentence, words, question))
    return found


@dataclass
class SafetyResult:
    approved: bool
    problems: list = field(default_factory=list)


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class ContentSafety:

    def __init__(self, short_limits=None):
        self.short_limits = short_limits  # another channel's Short length

    def review(self, script: Script, day: CalendarDay) -> SafetyResult:
        problems = []

        words = len(script.narration.split())
        min_words, max_words = WORD_LIMITS.get(script.format, WORD_LIMITS["short"])
        if self.short_limits and script.format != "long":
            min_words, max_words = self.short_limits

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

        for sentence in repeated_sentences(f"{script.hook} {script.narration}"):
            problems.append(
                f'Repeats itself: "{sentence}" says again something already '
                "said (or asks the same question twice). Say it once, then move on."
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

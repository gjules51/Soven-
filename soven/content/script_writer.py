"""
SOVEN Script Writer

Turns a CalendarDay into a YouTube Shorts / TikTok script using the
model router's "content" task.
"""

import json
import time
import os
import re
from dataclasses import dataclass, field, asdict

from soven.content.orthodox_calendar import CalendarDay

MAX_STORY_CHARS = 2500
MAX_STORY_CHARS_LONG = 12000

# One Short per angle each day, so the three videos never repeat.
SHORT_ANGLES = {
    "saint": "Tell the life of ONE saint commemorated today: who they were "
             "and one moment from their life that teaches us something.",
    "scripture": "Reflect on ONE of today's scripture readings: what it says "
                 "and how to live it today. The video is about the reading "
                 "itself, not about a saint's life.",
    "practice": "Explain today's feast or fasting rule, or a short prayer "
                "fitting the day, and how Orthodox Christians keep it. The "
                "video is about the practice, not a retelling of a saint's "
                "life.",
}

LONG_BRIEF = (
    "Write an 8-12 minute long-form video. Explain the Gospel reading of "
    "this day in depth, verse by verse, connect it to the saints "
    "commemorated today, and end with a practical application and a short "
    "prayer. Structure it with a strong opening, 4-6 clear sections, and a "
    "closing. Draw only on the texts provided."
)

LIFE_BRIEF = (
    "Write an 8-12 minute long-form video: the full life of ONE saint "
    "commemorated today whose life is told in the texts below (choose the one "
    "with the richest, most dramatic life). Open in the middle of the most "
    "dramatic moment of their life, then tell the life in order in 4-6 "
    "chapters, show what it cost them and why the Church remembers them, and "
    "end with what their life asks of us today and a short prayer to them. "
    "Draw only on the texts provided."
)

# The long video's kind: the Sunday Gospel, or a saint's life (Wednesdays).
LONG_BRIEFS = {"gospel": LONG_BRIEF, "life": LIFE_BRIEF}

# Paragraph breaks become natural pauses in the narration.
LONG_RULES = (
    "- Write the narration in paragraphs of 3-6 sentences separated by a blank\n"
    "  line (\\n\\n in the JSON string): each break becomes a natural pause.\n"
    "- thumbnail_text: 2-4 words for the video's thumbnail: the person's name or\n"
    "  the conflict (for example \"Bishop vs Emperor\"), no punctuation.\n"
)

SHORT_RULES = (
    "- This Short is brief: tell ONE moment and leave the viewer ONE point.\n"
    "  Leave out the rest of the story.\n"
    "- The hook is at most 12 words and starts at the most striking moment,\n"
    "  holding the answer back. Never open with a name, a date, a place or an\n"
    "  introduction.\n"
    "- No sentence that only sets the scene: every sentence moves it forward.\n"
    "- The one picture stays on screen the whole video: describe the single\n"
    "  most moving image of the story, calm and still, with one clear subject.\n"
)

WORD_TARGETS = {
    "short": "55-75 words",
    "long": "1300-1700 words",
}

# How many pictures each video gets (shown in order with the narration).
SCENE_COUNTS = {
    "short": "1",
    "long": "12-16",
}


@dataclass
class Script:
    title: str
    hook: str
    narration: str
    scripture_quote: str = ""
    scripture_reference: str = ""
    description: str = ""
    tags: list = field(default_factory=list)
    visual_keywords: list = field(default_factory=list)
    icon_subject: str = ""
    scenes: list = field(default_factory=list)
    thumbnail_text: str = ""
    mood: str = ""          # picks the music (soven/content/audio.py)
    format: str = "short"
    angle: str = ""
    hook_style: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class ScriptParseError(ValueError):
    pass


def earlier_note(earlier) -> str:
    """What today's other videos already covered, so this one is different."""

    if not earlier:
        return ""

    lines = "\n".join(
        f"- \"{e.get('title', '')}\" (opening line: \"{e.get('hook', '')}\")"
        for e in earlier
    )
    return f"""
ALREADY MADE TODAY (do not repeat)
{lines}
This video must have a different subject, a different title and a
completely different opening line. Do not retell the same story.
"""


def rejected_note(problems) -> str:
    """Why the fact-checker turned down the last draft, so it can be fixed."""

    if not problems:
        return ""

    lines = "\n".join(f"- {problem}" for problem in problems)
    return (
        "\nYOUR LAST DRAFT WAS REJECTED BY THE FACT-CHECKER FOR:\n"
        f"{lines}\n"
        "Write a new draft that fixes this. Stay strictly truthful: if you\n"
        "cannot quote scripture exactly from the readings below, leave\n"
        "scripture_quote empty instead of guessing.\n"
    )


def style_note(hook_style: str) -> str:
    from soven.content.performance import HOOK_STYLES

    if hook_style not in HOOK_STYLES:
        return ""
    return (f"- Opening style for this video: {hook_style}, that is "
            f"{HOOK_STYLES[hook_style]}. It must still be true and fit the story.\n")


def build_prompt(day: CalendarDay, fmt: str = "short", angle: str = "saint",
                 earlier=None, rejected=None, insights: str = "",
                 hook_style: str = "", brief: str = "") -> str:
    """brief: a research subject's task (Lost Sheep research agent). Then
    `day` holds that subject's source texts instead of the calendar."""

    if fmt == "long":
        brief = LONG_BRIEFS.get(angle, LONG_BRIEF)
        story_limit = MAX_STORY_CHARS_LONG
        title_rule = "title: under 90 characters, compelling, no clickbait."
    else:
        brief = (
            "Write one 25-30 second vertical video script. "
            + (brief or SHORT_ANGLES[angle])
        )
        story_limit = MAX_STORY_CHARS
        title_rule = "title: under 70 characters."

    readings = "\n\n".join(
        f"[{r.reference}]\n{r.text}" for r in day.readings
    ) or "(none provided)"

    stories = "\n\n".join(
        f"{s['title']}:\n{s['story']}" for s in day.stories
    )[:story_limit] or "(none provided)"

    if day.feast_level == "research":
        context = f"""SUBJECT
{day.title}

SCRIPTURE (authoritative text)
{readings}

SOURCES (authoritative text)
{stories}
"""
    else:
        context = f"""TODAY ON THE ORTHODOX CALENDAR
Title: {day.title}
Feast level: {day.feast_level or "n/a"}
Fasting: {day.fast_rule or "n/a"}
Saints commemorated: {", ".join(day.saints) or "n/a"}
Feasts: {", ".join(day.feasts) or "n/a"}

SCRIPTURE READINGS (authoritative text)
{readings}

LIVES OF THE SAINTS (authoritative text)
{stories}
"""

    return f"""You write scripts for a respectful Eastern Orthodox Christian
YouTube channel. Date: {day.date}.

TASK
{brief}
{earlier_note(earlier)}{rejected_note(rejected)}
{context}
RULES
- Use only facts found above. Do not invent miracles, dates, or quotes.
- scripture_quote must be copied word-for-word from the readings above
  (one or two verses), or be an empty string.
- Faithful to Orthodox teaching, reverent tone, no sensationalism,
  no attacks on other Christians or other faiths.
- hook: one short opening line that makes people keep watching.
{style_note(hook_style) if fmt == "short" else ""}- narration: {WORD_TARGETS[fmt]}, spoken aloud, simple and warm.
  Plain sentences only: no headings, stage directions, or brackets.
{LONG_RULES if fmt == "long" else SHORT_RULES}- The hook is spoken first and the narration carries straight on from it,
  so the narration must NOT repeat or restate the hook. Never say the same
  sentence, or the same point in other words, twice.
- Questions (including "imagine..." or "what if..." questions): ask each
  one only once. Right after it, answer it or move the story forward with
  something new; never ask it again in different words. A question must be
  about this saint, feast or reading, make sense, and lead into the next
  sentence.
- Stay on one line of thought from the first word to the last: every
  sentence follows from the one before and serves this one story. No side
  topics, tangents or generic filler.
- {title_rule} description: 2-3 sentences.
- tags: 5-8 lowercase tags without '#'.
- icon_subject: the name of the saint or feast to search icons for
  (for example "Saint Nicholas of Myra").
- visual_keywords: 4-6 short English stock-footage searches that fit the
  narration (for example "church candles", "monastery", "sunrise").
- scenes: {SCENE_COUNTS[fmt]} picture descriptions, in the same order as
  the narration, each showing exactly what is being said at that moment.
  An illustrator will paint each one. Describe who is there, where, and
  what they are doing, in one or two sentences.
  For a saint, show them doing what they are known for, taken from the
  life above (for example "Saint Nicholas at night, secretly dropping a
  bag of gold coins through the window of a poor family's house").
  For scripture, show the event or teaching of the passage (for example
  "Jesus standing in a boat on the Sea of Galilee, calming the storm while
  the frightened disciples hold on").
  For a practice, show people doing it (for example "a family praying
  before an icon corner lit by a vigil lamp").
  No text, letters or words in the pictures.
- mood: the music this needs, one of: solemn (repentance, suffering,
  martyrs), tender (mercy, love, comfort), hopeful (encouragement, new
  beginnings), majestic (feasts, glory, victory).

{insights if fmt == "short" else ""}
Reply with ONLY a JSON object with keys:
title, hook, narration, scripture_quote, scripture_reference,
description, tags, icon_subject, visual_keywords, scenes, mood{", thumbnail_text" if fmt == "long" else ""}
"""


def _str_list(value) -> list:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def parse_script(text: str) -> Script:
    """Extract the JSON object from a model response."""

    if not text:
        raise ScriptParseError("Empty model response.")

    match = re.search(r"\{.*\}", text, re.DOTALL)

    if not match:
        raise ScriptParseError("No JSON object found in model response.")

    try:
        # strict=False: a narration written with real line breaks (paragraph
        # pauses) inside the JSON string is still read.
        data = json.loads(match.group(0), strict=False)
    except json.JSONDecodeError as error:
        raise ScriptParseError(f"Invalid JSON: {error}") from error

    for key in ("title", "hook", "narration"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ScriptParseError(f"Missing required field: {key}")

    tags = _str_list(data.get("tags"))

    return Script(
        title=data["title"].strip(),
        hook=data["hook"].strip(),
        narration=data["narration"].strip(),
        scripture_quote=str(data.get("scripture_quote") or "").strip(),
        scripture_reference=str(data.get("scripture_reference") or "").strip(),
        description=str(data.get("description") or "").strip(),
        tags=[t.lstrip("#").lower() for t in tags],
        visual_keywords=_str_list(data.get("visual_keywords"))[:6],
        icon_subject=str(data.get("icon_subject") or "").strip(),
        scenes=_str_list(data.get("scenes"))[:20],
        thumbnail_text=str(data.get("thumbnail_text") or "").strip()[:40],
        mood=str(data.get("mood") or "").strip().lower()[:20],
    )


class ScriptWriter:

    NO_PROVIDER = "No available provider"

    def __init__(self, router, task_type="content", attempts=2, prompt_builder=None,
                 retry_wait=None):
        self.router = router
        self.task_type = task_type
        self.attempts = attempts
        # When no AI model answered, wait out the router's 60 s recovery
        # window before trying again, instead of failing straight away.
        if retry_wait is None:
            retry_wait = float(os.getenv("SOVEN_SCRIPT_RETRY_WAIT") or 65)
        self.retry_wait = retry_wait
        self.prompt_builder = prompt_builder or build_prompt  # a channel's own voice

    def write(self, day: CalendarDay, fmt="short", angle="saint",
              earlier=None, rejected=None, insights="", hook_style="",
              brief="") -> Script:
        prompt = self.prompt_builder(day, fmt=fmt, angle=angle, earlier=earlier,
                              rejected=rejected, insights=insights,
                              hook_style=hook_style, brief=brief)
        last_error = None

        for attempt in range(self.attempts):
            response = self.router.route(self.task_type, prompt)

            if isinstance(response, str) and response.startswith(self.NO_PROVIDER):
                reason = getattr(self.router, "last_error", "") or "no details"
                last_error = ScriptParseError(f"No AI model answered ({reason}).")
                if attempt + 1 < self.attempts and self.retry_wait > 0:
                    time.sleep(self.retry_wait)
                continue

            try:
                script = parse_script(response)
                script.format = fmt
                script.angle = angle  # Lost Sheep's long video: "gospel" or "life"
                script.hook_style = hook_style if fmt == "short" else ""
                return script
            except ScriptParseError as error:
                last_error = error

        raise ScriptParseError(
            f"Could not get a valid script after {self.attempts} attempts: "
            f"{last_error}"
        )

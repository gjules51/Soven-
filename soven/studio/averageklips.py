"""
AVERAGEKLIPS (public name: NAME, "YourDailyMindEater"): philosophy and mindset
Shorts (5 a day), original and narrated, about warrior-philosophers,
philosopher-kings, Stoics and great thinkers; plus an in-depth YouTube video
on one person's life on AVERAGEKLIPS_LONG_DAYS (default Wednesday and
Saturday): how they lived, their mindset, what they did, what to learn.

    research    ThinkerResearcher: picks one sharp idea per video from the
                Stoics and other great thinkers, true stories from their
                lives, and big ideas (memento mori, amor fati...). Grounds
                each in real text: the person's verified quotes (Wikiquote,
                without its disputed and misattributed sections) and the
                Wikipedia article. When the backlog runs low it searches
                the web for what philosophy and mindset videos are pulling
                views now and proposes new subjects; never repeats one
                within a year.
    production  MindsetMaker: searches the web for each subject (Claude web
                search, Wikipedia as backup), then Claude writes from the
                sources only; voice, painted cinematic scenes, music, video
    quality     MindsetInspector: every quote word for word in the verified
                quotes, no hype or advice the channel must not give, no
                repeated titles, and the video itself (size, length, sound,
                black frames)
    publishing  the same publisher as Lost Sheep, on Averageklips' own
                accounts: its Buffer (BUFFER_CLIPS_API_KEY: TikTok,
                Instagram, YouTube) and, with its own YouTube login
                (CLIPS_YOUTUBE_REFRESH_TOKEN), YouTube directly
    analytics   MindsetAnalyst: views and watch time per format and opening,
                how many a day (AVERAGEKLIPS_DAILY_MIN..MAX), the report,
                and lessons distilled from the best vs worst posts that every
                later script is told (stats/knowledge/averageklips.jsonl)

    python -m soven.studio averageklips            # today's videos
    python -m soven.studio averageklips --list     # show today's subjects
    python -m soven.studio averageklips --build    # make videos, don't post
    python -m soven.studio averageklips --now      # post 1 right away (test)
    python -m soven.studio averageklips --long     # also make the in-depth video today

Pause: repository variable AVERAGEKLIPS_PAUSED=1.
"""

import json
import os
import re
from datetime import date as date_type, datetime, timezone
from pathlib import Path

from soven.content import clip_learning, performance
from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.knowledge import Knowledge
from soven.studio import review
from soven.studio.core import (
    PROJECT_ROOT, AnalyticsAgent, Item, Operator, Plan, PlatformLimits, ProductionAgent,
    QualityAgent, ResearchAgent, Verdict, OPS_DIR, env_int,
)
from soven.studio.lost_sheep import LostSheepPublisher, length_bucket, spread_hours
from soven.studio.quality import video_problems
from soven.studio.research import (
    SourceMissing, _append, _read, choose_pillars, is_new, subject_key,
)
from soven.web import WebResearcher, is_real, web_off, wikipedia_search

CHANNEL = "averageklips"
FOLDER = PROJECT_ROOT / "stats" / CHANNEL
HISTORY = FOLDER / "videos.jsonl"
LEDGER = FOLDER / "topics.jsonl"
BACKLOG = FOLDER / "backlog.jsonl"
REPORT = FOLDER / "report.md"
LIVES_LEDGER = FOLDER / "lives.jsonl"     # in-depth YouTube videos made (one per person)
LONG_HISTORY = FOLDER / "long-videos.jsonl"
WORK = PROJECT_ROOT / "data" / CHANNEL
MUSIC_DIR = PROJECT_ROOT / "music" / CHANNEL
YOUTUBE_PREFIX = "CLIPS_"          # the channel's own YouTube login secrets

DEFAULT_CAPS = {"youtube": 6}      # YouTube API uploads a day (10,000-unit quota)
BACKLOG_LOW = 15
MIN_SOURCE_CHARS = 400
MAX_QUOTE_CHARS = 5000
MAX_LIFE_CHARS = 16000     # Wikipedia text for an in-depth video
LONG_DAYS = "wed,sat"      # AVERAGEKLIPS_LONG_DAYS: days with an in-depth YouTube video
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# The channel's public name (its files, secrets and workflow keep the id
# "averageklips"). Change it here or with the AVERAGEKLIPS_NAME variable.
NAME = os.getenv("AVERAGEKLIPS_NAME") or "YourDailyMindEater"
ABOUT = (f"{NAME}, a philosophy and mindset channel about warrior-philosophers, "
         "philosopher-kings, Stoics and great thinkers: how they lived, what they "
         "believed, what they did, and what a person today can learn from them")

PILLARS = {
    "stoic": {
        "label": "Stoic lesson",
        "brief": "Teach ONE idea from the Stoic in the subject: who they were in a "
                 "sentence, what they taught, and exactly how to use it today."},
    "thinker": {
        "label": "Great thinker",
        "brief": "Teach ONE idea from the thinker in the subject, made clear in plain "
                 "words: what they meant, why it is hard, and what it changes in a "
                 "person's life today."},
    "idea": {
        "label": "Big idea",
        "brief": "Explain the idea in the subject: where it comes from, what it really "
                 "means (not the cliché version), and one way to live it today."},
    "story": {
        "label": "True story",
        "brief": "Tell the true story in the subject as a story: open in its most "
                 "dramatic moment, then what happened, then the lesson it teaches."},
    "ruler": {
        "label": "Rulers and warriors",
        "brief": "Tell the moment in the subject when this ruler or warrior had to "
                 "choose between power and principle (or fear and duty): open in that "
                 "moment, show what they chose and what it cost, then the lesson for "
                 "a person today. Be honest about their cruelty or failures when the "
                 "sources show them: learn from them, never excuse or glorify them."},
    "discipline": {
        "label": "Discipline and habits",
        "brief": "Teach the discipline or habit in the subject as its source describes "
                 "it: what it is, why it works, and one small way to start today."},
}

HOOK_STYLES = {
    "bold truth": "open with a hard, true statement about the viewer's life",
    "story moment": "open in the middle of the most dramatic moment of the story",
    "question": "open with a short question the video answers",
    "quote first": "open with the thinker's real words, copied from the quotes",
    "surprising fact": "open with a true, little-known fact from the sources",
}

FEATURES = {
    "angle": "Formats",
    "hook_style": "Kinds of opening",
    "length": "Video length",
    "hour": "Posting hour (UTC)",
}

# Starting catalogue: (pillar, title, Wikipedia article, Wikiquote page).
CATALOG = [
    ("stoic", "Marcus Aurelius: the obstacle is the way", "Meditations", "Marcus Aurelius"),
    ("stoic", "Epictetus: some things are up to you, some are not",
     "Discourses of Epictetus", "Epictetus"),
    ("stoic", "Seneca: we suffer more in imagination than in reality",
     "Epistulae Morales ad Lucilium", "Seneca the Younger"),
    ("stoic", "Seneca on the shortness of life", "De Brevitate Vitae", "Seneca the Younger"),
    ("stoic", "Zeno lost everything in a shipwreck and found philosophy",
     "Zeno of Citium", "Zeno of Citium"),
    ("stoic", "The Enchiridion: a manual for hard days", "Enchiridion of Epictetus", "Epictetus"),
    ("stoic", "Musonius Rufus: practice beats theory", "Gaius Musonius Rufus", "Musonius Rufus"),
    ("stoic", "Cato the Younger: the man who would not bend", "Cato the Younger",
     "Cato the Younger"),
    ("thinker", "Nietzsche: become who you are", "Friedrich Nietzsche", "Friedrich Nietzsche"),
    ("thinker", "Schopenhauer on why we are never satisfied", "Arthur Schopenhauer",
     "Arthur Schopenhauer"),
    ("thinker", "Aristotle: you become what you repeatedly do", "Nicomachean Ethics", "Aristotle"),
    ("thinker", "Socrates: the unexamined life", "Socrates", "Socrates"),
    ("thinker", "Lao Tzu and the strength of water", "Tao Te Ching", "Laozi"),
    ("thinker", "Confucius on learning and reflecting", "Analects", "Confucius"),
    ("thinker", "Musashi's rules for walking alone", "Dokkōdō", "Miyamoto Musashi"),
    ("thinker", "Sun Tzu: win before the battle starts", "The Art of War", "Sun Tzu"),
    ("thinker", "Kierkegaard: anxiety is the dizziness of freedom", "The Concept of Anxiety",
     "Søren Kierkegaard"),
    ("thinker", "Camus: one must imagine Sisyphus happy", "The Myth of Sisyphus", "Albert Camus"),
    ("thinker", "Pascal: the trouble with sitting quietly in a room", "Pensées", "Blaise Pascal"),
    ("thinker", "Emerson on trusting yourself", "Self-Reliance", "Ralph Waldo Emerson"),
    ("thinker", "Thoreau: why he went to the woods", "Walden", "Henry David Thoreau"),
    ("thinker", "Epicurus: what you actually need to be happy", "Epicurus", "Epicurus"),
    ("thinker", "Heraclitus: you never step in the same river twice", "Heraclitus", "Heraclitus"),
    ("thinker", "Plato's cave: are you seeing shadows?", "Allegory of the cave", "Plato"),
    ("idea", "Memento mori: remember you will die", "Memento mori", ""),
    ("idea", "Amor fati: love your fate", "Amor fati", "Friedrich Nietzsche"),
    ("idea", "The hedonic treadmill: why more never feels like enough", "Hedonic treadmill", ""),
    ("idea", "Eudaimonia: what the Greeks meant by a good life", "Eudaimonia", "Aristotle"),
    ("idea", "Wu wei: the power of not forcing it", "Wu wei", "Laozi"),
    ("idea", "The ship of Theseus: are you still the same person?", "Ship of Theseus", ""),
    ("idea", "The sunk cost trap", "Sunk cost", ""),
    ("idea", "Stoic virtue: the only thing that is truly yours", "Stoicism", "Epictetus"),
    ("story", "Diogenes tells Alexander the Great to move out of his sun",
     "Diogenes", "Diogenes of Sinope"),
    ("story", "The trial and death of Socrates", "Trial of Socrates", "Socrates"),
    ("story", "Epictetus was born a slave", "Epictetus", "Epictetus"),
    ("story", "Seneca's eight years of exile", "Seneca the Younger", "Seneca the Younger"),
    ("story", "Marcus Aurelius ruled through a plague", "Antonine Plague", "Marcus Aurelius"),
    ("story", "Stockdale: seven years as a prisoner of war", "James Stockdale", "James Stockdale"),
    ("story", "Boethius wrote his greatest book waiting for execution",
     "The Consolation of Philosophy", "Boethius"),
    ("story", "Viktor Frankl and the last human freedom", "Man's Search for Meaning",
     "Viktor Frankl"),
    ("story", "Musashi's sixty duels", "Miyamoto Musashi", "Miyamoto Musashi"),
    ("story", "Cincinnatus gave up absolute power and went back to his farm", "Cincinnatus", ""),
    ("ruler", "Ashoka saw the dead at Kalinga and gave up conquest", "Kalinga War", "Ashoka"),
    ("ruler", "Frederick the Great: the king as first servant of the state",
     "Frederick the Great", "Frederick the Great"),
    ("ruler", "Emperor Wu of Han built an empire on Confucian learning", "Emperor Wu of Han", ""),
    ("ruler", "Suleiman the Magnificent, the lawgiver", "Suleiman the Magnificent",
     "Suleiman the Magnificent"),
    ("ruler", "Alexander the Great and his teacher Aristotle", "Alexander the Great",
     "Alexander the Great"),
    ("ruler", "Cyrus the Great let the captives of Babylon go home", "Cyrus the Great",
     "Cyrus the Great"),
    ("ruler", "Hadrian: the emperor who walked his whole empire", "Hadrian", "Hadrian"),
    ("ruler", "Caesar at the Rubicon: the point of no return", "Crossing the Rubicon",
     "Julius Caesar"),
    ("ruler", "Alfred the Great learned to read as a grown king", "Alfred the Great",
     "Alfred the Great"),
    ("ruler", "Akbar invited every faith to argue in his hall", "Akbar", "Akbar"),
    ("ruler", "Saladin's mercy at Jerusalem", "Saladin", "Saladin"),
    ("ruler", "Charlemagne kept a slate under his pillow to learn to write", "Charlemagne",
     "Charlemagne"),
    ("ruler", "George Washington gave up power twice", "George Washington", "George Washington"),
    ("ruler", "Pericles' funeral oration", "Pericles' Funeral Oration", "Pericles"),
    ("ruler", "Leonidas at Thermopylae", "Battle of Thermopylae", "Leonidas I"),
    ("ruler", "Epaminondas, the general who broke Sparta", "Epaminondas", "Epaminondas"),
    ("ruler", "Xenophon led ten thousand men home", "Anabasis (Xenophon)", "Xenophon"),
    ("ruler", "Hannibal crosses the Alps", "Hannibal's crossing of the Alps", "Hannibal"),
    ("ruler", "Scipio beat Hannibal by studying him", "Scipio Africanus", "Scipio Africanus"),
    ("ruler", "Admiral Yi: thirteen ships against more than a hundred",
     "Battle of Myeongnyang", "Yi Sun-sin"),
    ("ruler", "Tokugawa Ieyasu: patience won Japan", "Tokugawa Ieyasu", "Tokugawa Ieyasu"),
    ("ruler", "Genghis Khan: discipline, loyalty and the cost of conquest", "Genghis Khan",
     "Genghis Khan"),
    ("ruler", "Napoleon: ambition, discipline and downfall", "Napoleon", "Napoleon"),
    ("ruler", "Belisarius stayed loyal to an emperor who never trusted him", "Belisarius", ""),
    ("ruler", "Julian, the philosopher emperor", "Julian (emperor)", "Julian (emperor)"),
    ("ruler", "Bruce Lee: be like water", "Bruce Lee", "Bruce Lee"),
    ("discipline", "Benjamin Franklin's thirteen virtues", "The Autobiography of Benjamin Franklin",
     "Benjamin Franklin"),
    ("discipline", "The Spartan training of the agoge", "Agoge", ""),
    ("discipline", "Kaizen: one small improvement a day", "Kaizen", ""),
    ("discipline", "Hagakure: the way of the samurai", "Hagakure", "Yamamoto Tsunetomo"),
    ("discipline", "Bushido's code of conduct", "Bushido", ""),
]

# In-depth YouTube videos: one person's life, how they lived, their mindset,
# what they did and what to learn. (title, Wikipedia article, Wikiquote page)
LIVES = [
    ("Marcus Aurelius", "Marcus Aurelius", "Marcus Aurelius"),
    ("Seneca", "Seneca the Younger", "Seneca the Younger"),
    ("Epictetus", "Epictetus", "Epictetus"),
    ("Socrates", "Socrates", "Socrates"),
    ("Miyamoto Musashi", "Miyamoto Musashi", "Miyamoto Musashi"),
    ("Sun Tzu", "Sun Tzu", "Sun Tzu"),
    ("Ashoka", "Ashoka", "Ashoka"),
    ("Frederick the Great", "Frederick the Great", "Frederick the Great"),
    ("Emperor Wu of Han", "Emperor Wu of Han", ""),
    ("Suleiman the Magnificent", "Suleiman the Magnificent", "Suleiman the Magnificent"),
    ("Alexander the Great", "Alexander the Great", "Alexander the Great"),
    ("Cyrus the Great", "Cyrus the Great", "Cyrus the Great"),
    ("Hadrian", "Hadrian", "Hadrian"),
    ("Julius Caesar", "Julius Caesar", "Julius Caesar"),
    ("Alfred the Great", "Alfred the Great", "Alfred the Great"),
    ("Akbar", "Akbar", "Akbar"),
    ("Saladin", "Saladin", "Saladin"),
    ("Charlemagne", "Charlemagne", "Charlemagne"),
    ("George Washington", "George Washington", "George Washington"),
    ("Leonidas", "Leonidas I", "Leonidas I"),
    ("Xenophon", "Xenophon", "Xenophon"),
    ("Hannibal", "Hannibal", "Hannibal"),
    ("Scipio Africanus", "Scipio Africanus", "Scipio Africanus"),
    ("Admiral Yi Sun-sin", "Yi Sun-sin", "Yi Sun-sin"),
    ("Tokugawa Ieyasu", "Tokugawa Ieyasu", "Tokugawa Ieyasu"),
    ("Genghis Khan", "Genghis Khan", "Genghis Khan"),
    ("Napoleon", "Napoleon", "Napoleon"),
    ("Cato the Younger", "Cato the Younger", "Cato the Younger"),
    ("Diogenes", "Diogenes", "Diogenes of Sinope"),
    ("Confucius", "Confucius", "Confucius"),
    ("Benjamin Franklin", "Benjamin Franklin", "Benjamin Franklin"),
    ("Frederick Douglass", "Frederick Douglass", "Frederick Douglass"),
    ("Theodore Roosevelt", "Theodore Roosevelt", "Theodore Roosevelt"),
    ("Viktor Frankl", "Viktor Frankl", "Viktor Frankl"),
    ("Bruce Lee", "Bruce Lee", "Bruce Lee"),
    ("Julian the Philosopher", "Julian (emperor)", "Julian (emperor)"),
]

LONG_BRIEF = (
    "Write a 10-12 minute in-depth YouTube video about this person's life. "
    "Structure, in this order: (1) a cold open in the most dramatic moment of "
    "their life; (2) who they were and the world they were born into; (3) how "
    "they actually lived day to day: habits, routines, discipline, what they ate, "
    "read or trained, when the sources say; (4) their mindset: what they "
    "believed and how they thought, with their real words where QUOTES has them; "
    "(5) what they did: the turning points, the hardest decisions and what they "
    "cost; (6) their failures and dark side, honestly; (7) 4-5 clear lessons a "
    "person today can use, each tied to something from their life; (8) a short "
    "closing that lands. Use smooth spoken transitions, no headings."
)

VISUAL_STYLE = (
    "Cinematic painted digital art, dark and moody with dramatic chiaroscuro light: "
    "deep blacks, stormy blues and warm gold highlights. Ancient Greek, Roman, "
    "Japanese or old-world settings when the story has them; marble statues, lone "
    "figures on cliffs, candlelit studies, stormy seas, mountains at dawn. Serious, "
    "timeless and powerful, never cheesy. Historical figures look like their "
    "classical busts and portraits. No gore. No text, letters, words or watermarks "
    "anywhere in the image."
)

BASE_TAGS = ["philosophy", "stoicism", "mindset", "history"]
DISCLOSURE = ("This video was made with the help of AI. Quotes are checked word for word "
              "against Wikiquote; facts come from the sources researched for it.")

# Things this channel never says, whatever the results reward.
BLOCKED = [
    (r"\b(sigma|alpha male|beta male)\b", "hustle-culture labels"),
    (r"\bget rich\b|\bguaranteed (income|results|success)\b", "money or success promises"),
    (r"\b(cure|cures|treat|treats) (your )?(depression|anxiety|adhd)\b", "medical claims"),
    (r"\b(women|men) are (all|just)\b", "contempt for a group"),
]


# ---------- the script ----------

def rejected_note(problems) -> str:
    if not problems:
        return ""
    lines = "\n".join(f"- {p}" for p in problems)
    return ("\nYOUR LAST DRAFT WAS REJECTED FOR:\n" + lines + "\n"
            "Write a new draft that fixes this. A 'scripture quote' problem means the\n"
            "quote was not copied exactly from QUOTES: copy it character for\n"
            "character, or leave scripture_quote empty and paraphrase instead.\n")


def earlier_note(earlier) -> str:
    if not earlier:
        return ""
    lines = "\n".join(f"- \"{e.get('title', '')}\" (opening: \"{e.get('hook', '')}\")"
                      for e in earlier)
    return ("\nALREADY MADE TODAY (do not repeat)\n" + lines + "\n"
            "This video needs a different idea, title and opening line.\n")


def build_prompt(day: CalendarDay, fmt="short", angle="idea", earlier=None, rejected=None,
                 insights="", hook_style="", brief="") -> str:
    long_form = fmt == "long"
    quotes = "\n\n".join(f"[{r.reference}]\n{r.text}" for r in day.readings) \
        or "(none: do not quote anyone; paraphrase)"
    sources = "\n\n".join(f"{s['title']}:\n{s['story']}" for s in day.stories)[
        :24000 if long_form else 9000] or "(none provided)"
    if long_form:
        task = LONG_BRIEF
        from soven.content.script_writer import LONG_RULES
        spoken = ("- narration: 1500-1900 words, spoken aloud, plain sentences, no\n"
                  "  headings or stage directions. The hook is spoken first and the\n"
                  "  narration carries on from it; never say the same point twice.\n"
                  + LONG_RULES.rstrip("\n"))
        title_rule = ("- title: under 90 characters, compelling and honest, with the "
                      "person's name. description: 3-5 sentences.")
        scene_rule = "12-16"
    else:
        task = ("Write one 45-60 second vertical video script. "
                + (brief or PILLARS.get(angle, {}).get("brief", "")))
        spoken = ("- narration: 110-160 words, spoken aloud, plain sentences, no headings or\n"
                  "  stage directions. The hook is spoken first and the narration carries on\n"
                  "  from it, so never repeat the hook or say the same point twice. Ask any\n"
                  "  question only once, then answer it. End on a line worth rewatching.")
        title_rule = "- title: under 70 characters, honest, no clickbait. description: 2-3 sentences."
        scene_rule = "5-6"
    style = (f"- Opening style for this video: {hook_style}, that is "
             f"{HOOK_STYLES[hook_style]}. It must still be true.\n"
             if hook_style in HOOK_STYLES else "")
    return f"""You write scripts for {ABOUT}. The audience wants to think
clearly, get disciplined and live better. Date: {day.date}.

TASK
{task}
{earlier_note(earlier)}{rejected_note(rejected)}
SUBJECT
{day.title}

QUOTES (verified; the ONLY place a quote may come from)
{quotes}

SOURCES (facts, dates and stories may come only from here)
{sources}

RULES
- Never invent a quote, story, date or statistic. Famous lines you remember
  are often fake: quote ONLY words that appear in QUOTES, character for
  character; otherwise paraphrase ("Seneca wrote that...").
- scripture_quote: one or two sentences copied exactly from QUOTES (this
  channel uses the field for the thinker's quote), or an empty string.
- scripture_reference: who said it and where, e.g. "Seneca, Letters to Lucilius".
- Speak to the viewer's real life: work, discipline, fear, anger, loss,
  purpose. One idea, made sharp, then one thing to do or think about today.
- No hype or hustle clichés ("grind", "sigma", "alpha"), no promises of
  money or success, no medical, legal or money advice, no contempt for any
  group of people.
- hook: one short opening line, under 12 words, that makes people stay.
{style}{spoken}
{title_rule}
- Rulers and warriors: be honest about cruelty and failure when the sources
  show it; learn from it, never excuse or glorify it.
- tags: 5-8 lowercase tags without '#'.
- icon_subject: the thinker's name (for pictures of their statue or portrait),
  or the idea's name if there is no person.
- visual_keywords: 4-6 short stock-footage searches that fit the narration
  (for example "stormy sea", "marble statue", "man walking alone at dawn").
- scenes: {scene_rule} picture descriptions in the same order as the narration, each
  showing exactly what is being said at that moment (who, where, doing
  what), in one or two sentences. No text or words in the pictures.

{insights if not long_form else ""}
Reply with ONLY a JSON object with keys:
title, hook, narration, scripture_quote, scripture_reference,
description, tags, icon_subject, visual_keywords, scenes{", thumbnail_text" if long_form else ""}
"""


# ---------- research ----------

def discovery_prompt(covered: list[str], count: int, trending: str, knowledge: str) -> str:
    lines = "\n".join(f"- {t}" for t in covered[-150:]) or "- (nothing yet)"
    kinds = "\n".join(f"- {p}: {v['label']}" for p, v in PILLARS.items())
    return f"""You research subjects for {ABOUT}.

Propose {count} NEW subjects. Each is ONE idea, person or true story, specific
enough for a 45-60 second video, with real depth (not generic motivation).
Mix well-known thinkers with less-known ones that have a strong story.

Kinds of subject:
{kinds}

WHAT IS PULLING VIEWS NOW (from a web search; lean toward these when they
are true and have depth, never copy a video):
{trending or "- (no web results this time)"}

{knowledge}

ALREADY COVERED (do not repeat these or anything close to them):
{lines}

Each subject needs real sources:
- "wiki": the exact title of an English Wikipedia article about it
- "quotes": the exact title of the English Wikiquote page of the person
  (or work) whose words fit, or "" if there is none
Do not invent page titles you are not sure of.

Reply with ONLY a JSON array of objects with keys: pillar, title, why, wiki, quotes
"""


def parse_subjects(text: str) -> list[dict]:
    match = re.search(r"\[.*\]", text or "", re.DOTALL)
    if not match or not is_real(text):
        return []
    try:
        raw = json.loads(match.group(0))
    except ValueError:
        return []
    found = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        pillar = str(entry.get("pillar", "")).strip().lower()
        title = str(entry.get("title", "")).strip()
        wiki = str(entry.get("wiki") or "").strip()
        if pillar in PILLARS and title and len(title) <= 120 and wiki:
            found.append({"pillar": pillar, "title": title, "wiki": wiki,
                          "quotes": str(entry.get("quotes") or "").strip(),
                          "why": str(entry.get("why", ""))[:300], "found_by": "research"})
    return found


class ThinkerResearcher(ResearchAgent):
    summary = ("Finds one sharp idea per video (Stoics, great thinkers, true stories, "
               "big ideas), grounded in verified quotes and Wikipedia; never repeats.")

    def __init__(self, channel=CHANNEL, router=None, web=None, knowledge=None,
                 ledger=LEDGER, backlog=BACKLOG, lives=LIVES_LEDGER):
        super().__init__(channel)
        self.router = router
        self.web = web or WebResearcher()
        self.knowledge = knowledge or Knowledge(channel)
        self.ledger_path, self.backlog_path = Path(ledger), Path(backlog)
        self.lives_path = Path(lives)
        self.network_failures = 0

    def ledger(self) -> list[dict]:
        return _read(self.ledger_path)

    def remember(self, subject: dict, day: date_type, status: str = "posted") -> None:
        _append(self.ledger_path, {"date": day.isoformat(), "status": status,
                                   "pillar": subject.get("pillar", ""),
                                   "title": subject.get("title", ""),
                                   "key": subject_key(subject),
                                   "wiki": subject.get("wiki", ""),
                                   "quotes": subject.get("quotes", "")})

    def waiting(self, day: date_type) -> list[dict]:
        ledger = self.ledger()
        catalogue = [{"pillar": p, "title": t, "wiki": w, "quotes": q, "found_by": "catalogue"}
                     for p, t, w, q in CATALOG]
        seen, out = set(), []
        for subject in _read(self.backlog_path) + catalogue:
            key = subject_key(subject)
            if key in seen or not is_new(subject, ledger, day):
                continue
            seen.add(key)
            out.append(subject)
        return out

    def trending(self, plan) -> str:
        """What philosophy and mindset Shorts are getting views right now."""

        finding = self.web.search(
            "Which philosophy, Stoicism and mindset topics, thinkers and video formats "
            "are getting the most views on YouTube Shorts and TikTok right now? List "
            "specific subjects and what makes those videos work, briefly.")
        for failure in finding.tried:
            plan.journal.note("research", detail=f"web search workaround: {failure}")
        if finding.ok:
            plan.journal.note("research", detail=f"trends found via {finding.route}")
            self.knowledge.add("finding", "Trending now: " + finding.text[:380],
                               source=", ".join(finding.links[:3]))
        return finding.note(2000)

    def discover_more(self, day: date_type, plan, count: int = 15) -> int:
        if self.router is None:
            return 0
        covered = [r["title"] for r in self.ledger()] + [s["title"] for s in self.waiting(day)]
        prompt = discovery_prompt(covered, count, self.trending(plan), self.knowledge.note())
        try:
            reply = self.router.route("research", prompt)
        except Exception as error:
            plan.journal.note("research", detail=f"subject discovery failed: {error}")
            return 0
        added, ledger = 0, self.ledger()
        known = {subject_key(s) for s in _read(self.backlog_path)}
        for subject in parse_subjects(reply):
            if subject_key(subject) in known or not is_new(subject, ledger, day):
                continue
            known.add(subject_key(subject))
            _append(self.backlog_path, {**subject, "added": day.isoformat()})
            added += 1
        return added

    def source_pack(self, subject: dict, day: date_type) -> CalendarDay:
        """Verified quotes (as 'readings', so the quote check uses them) and
        the Wikipedia article. A missing article is looked up by search
        before the subject is given up."""

        readings, stories = [], []
        if subject.get("quotes"):
            quotes = self.web.wikiquote(subject["quotes"], MAX_QUOTE_CHARS)
            if quotes:
                readings.append(Reading(f"{subject['quotes']} (Wikiquote)", quotes, "Wikiquote"))
        article = self.web.wikipedia(subject["wiki"]) if subject.get("wiki") else ""
        if not article and not web_off():
            # Workaround: the page title was wrong; search Wikipedia for the subject.
            found = wikipedia_search(subject["title"], self.web.fetch_json)
            if len(found.text) >= MIN_SOURCE_CHARS:
                article = found.text
                self.knowledge.add("workaround", "When a Wikipedia title is wrong, searching "
                                   "Wikipedia for the subject finds usable sources.")
        if len(article) >= MIN_SOURCE_CHARS:
            stories.append({"title": subject.get("wiki") or subject["title"], "story": article})
        if not stories:
            raise SourceMissing("no Wikipedia article with enough text")
        return CalendarDay(date=day.isoformat(), title=subject["title"],
                           feast_level="research", readings=readings, stories=stories)

    # --- in-depth YouTube videos: one person's whole life ---

    def lives_done(self) -> set[str]:
        return {r.get("wiki", "") for r in _read(self.lives_path)}

    def lives_waiting(self) -> list[dict]:
        done = self.lives_done()
        people = [{"title": t, "wiki": w, "quotes": q, "found_by": "catalogue"}
                  for t, w, q in LIVES]
        people += [r for r in _read(self.lives_path.with_name("lives-backlog.jsonl"))]
        seen, out = set(), []
        for person in people:
            if person["wiki"] in done or person["wiki"] in seen:
                continue
            seen.add(person["wiki"])
            out.append(person)
        return out

    def find_more_people(self, plan, count: int = 10) -> int:
        """When every listed person has had their video: ask for more like them."""

        if self.router is None:
            return 0
        done = [r.get("title", "") for r in _read(self.lives_path)]
        prompt = f"""You research subjects for {ABOUT}.
Propose {count} more historical people like these for in-depth videos about
their lives: warrior-philosophers, philosopher-kings, great generals and
rulers who thought deeply, Stoics and thinkers whose lives teach something.
Each must have a long English Wikipedia article.

ALREADY DONE (do not repeat):
{chr(10).join("- " + t for t in done) or "- (none)"}

Reply with ONLY a JSON array of objects with keys: title, wiki, quotes
("quotes" = the exact English Wikiquote page title, or "")."""
        try:
            reply = self.router.route("research", prompt)
            match = re.search(r"\[.*\]", reply or "", re.DOTALL)
            people = json.loads(match.group(0)) if match and is_real(reply) else []
        except Exception as error:
            plan.journal.note("research", detail=f"finding more people failed: {error}")
            return 0
        added, known = 0, self.lives_done() | {p["wiki"] for p in self.lives_waiting()}
        for person in people if isinstance(people, list) else []:
            if not isinstance(person, dict) or not person.get("wiki") or person["wiki"] in known:
                continue
            known.add(person["wiki"])
            _append(self.lives_path.with_name("lives-backlog.jsonl"),
                    {"title": str(person.get("title") or person["wiki"])[:80],
                     "wiki": str(person["wiki"]), "quotes": str(person.get("quotes") or ""),
                     "found_by": "research"})
            added += 1
        return added

    def life_pack(self, person: dict, day: date_type) -> CalendarDay:
        readings, stories = [], []
        if person.get("quotes"):
            quotes = self.web.wikiquote(person["quotes"], MAX_QUOTE_CHARS)
            if quotes:
                readings.append(Reading(f"{person['quotes']} (Wikiquote)", quotes, "Wikiquote"))
        article = self.web.wikipedia(person["wiki"], MAX_LIFE_CHARS)
        if len(article) < 3000:
            raise SourceMissing("Wikipedia article too short for an in-depth video")
        stories.append({"title": person["wiki"], "story": article})
        return CalendarDay(date=day.isoformat(), title=f"The life of {person['title']}",
                           feast_level="research", readings=readings, stories=stories)

    def life_item(self, plan) -> Item | None:
        """The next person for an in-depth video, with their sources."""

        waiting = self.lives_waiting()
        if not waiting and plan.mode != "list":
            plan.journal.note("research", detail=f"{self.find_more_people(plan)} more people found")
            waiting = self.lives_waiting()
        for person in waiting[:5]:
            try:
                pack = self.life_pack(person, plan.day)
            except SourceMissing as error:
                if plan.mode != "list":
                    self.remember_life(person, plan.day, "unusable")
                plan.journal.note("research", detail=f"dropped life of {person['title']}: {error}")
                continue
            except Exception as error:
                plan.journal.note("research", detail=f"sources unreachable for "
                                                     f"{person['title']}: {error}")
                return None
            slug = re.sub(r"[^a-z0-9]+", "-", person["title"].lower()).strip("-")[:40]
            return Item(f"life-{slug}-{plan.day.isoformat()}",
                        {**person, "pillar": "life"}, {"angle": "life"},
                        {"pack": pack, "angle": "life", "fmt": "long", "index": 0,
                         "label": f"In-depth: the life of {person['title']}"})
        return None

    def remember_life(self, person: dict, day: date_type, status: str = "posted") -> None:
        _append(self.lives_path, {"date": day.isoformat(), "status": status,
                                  "title": person.get("title", ""), "wiki": person.get("wiki", "")})

    def discover(self, count, learned, plan):
        day = plan.day
        pillars = choose_pillars(learned, plan.batch or count, day, False, PILLARS)
        plan.journal.note("research", detail="formats today: " + ", ".join(pillars))
        waiting = self.waiting(day)
        if sum(1 for s in waiting if s.get("found_by") == "research") < BACKLOG_LOW \
                and plan.mode != "list":
            added = self.discover_more(day, plan)
            plan.journal.note("research", detail=f"{added} new subjects found")
            waiting = self.waiting(day)

        items, used = [], set()
        for pillar in pillars:
            item = self._item(pillar, waiting, used, day, plan)
            if item:
                items.append(item)
        # Spares, any format, in case one fails; then any subject at all.
        for pillar in list(PILLARS) * 2:
            if len(items) >= count:
                break
            item = self._item(pillar, waiting, used, day, plan)
            if item:
                items.append(item)
        return items

    def _item(self, pillar, waiting, used, day, plan):
        for subject in waiting:
            key = subject_key(subject)
            if subject["pillar"] != pillar or key in used:
                continue
            if self.network_failures >= 3:
                return None
            used.add(key)
            try:
                pack = self.source_pack(subject, day)
            except SourceMissing as error:
                if plan.mode != "list":
                    self.remember(subject, day, "unusable")
                plan.journal.note("research", detail=f"dropped \"{subject['title']}\": {error}")
                continue
            except Exception as error:
                self.network_failures += 1
                if self.network_failures == 3:
                    plan.journal.attention(f"Wikipedia/Wikiquote unreachable ({error}); "
                                           "fewer subjects this run.")
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", subject["title"].lower()).strip("-")[:40]
            return Item(f"{slug}-{day.isoformat()}", subject, {"angle": pillar},
                        {"pack": pack, "brief": PILLARS[pillar]["brief"], "angle": pillar,
                         "label": f"{PILLARS[pillar]['label']}: {subject['title']} "
                                  f"({subject.get('found_by')})"})
        return None


# ---------- production ----------

class MindsetMaker(ProductionAgent):
    summary = ("Researches the subject on the web, writes from the sources only "
               "(quotes checked, rewritten when blocked), then voice, painted scenes, video.")

    def __init__(self, channel=CHANNEL, router=None, web=None, knowledge=None, workroot=None):
        super().__init__(channel)
        self.router = router
        self.web = web or WebResearcher()
        self.knowledge = knowledge or Knowledge(channel)
        self.workroot = workroot or WORK / "work"
        self.pipeline = None
        self.voice = self.finder = None
        self.earlier = []

    def _setup(self, plan):
        if self.pipeline is None:
            from soven.content.pipeline import ContentPipeline
            from soven.content.script_writer import ScriptWriter
            insights = "\n\n".join(n for n in (getattr(plan.learned, "note", ""),
                                               self.knowledge.note()) if n)
            self.pipeline = ContentPipeline(
                self.router, calendar=object(), insights=insights, output_dir=WORK / "content",
                writer=ScriptWriter(self.router, prompt_builder=build_prompt),
                safety=MindsetSafety())

    def research(self, item, plan) -> None:
        """Add what the web says about the subject to its sources."""

        subject = item.subject
        if item.data.get("fmt") == "long":
            question = (f"{subject['title']}: research this person's life in depth. How did "
                        f"they live day to day (habits, routines, training, discipline)? What "
                        f"was their mindset and philosophy? Their key decisions, turning points "
                        f"and failures? Be accurate, separate legend from fact, and say where "
                        f"each fact comes from.")
        else:
            question = (f"{subject['title']}: give the key facts, context and the most useful "
                        f"insight for someone applying it to their life today. Be accurate; "
                        f"say where each fact comes from.")
        finding = self.web.search(question)
        for failure in finding.tried:
            plan.journal.note("research", item.id, f"web search workaround: {failure}")
        if finding.ok:
            item.data["pack"].stories.append(
                {"title": f"Web research ({finding.route}; background only, not for quotes)",
                 "story": finding.note(6000 if item.data.get("fmt") == "long" else 3000)})
            item.data["web_route"] = finding.route
        elif finding.tried:
            self.knowledge.add("workaround", "Web research failed for a subject ("
                               + "; ".join(finding.tried)[:200]
                               + "); the video was written from Wikipedia and Wikiquote only.")

    def write(self, item, plan) -> dict:
        self._setup(plan)
        self.research(item, plan)
        index = item.data.get("index", 0)
        fmt = item.data.get("fmt", "short")
        if fmt == "long":
            style, slot, earlier = "", "ak-long", None
        else:
            style = plan.learned.hook_style(index, plan.batch, plan.day)
            slot, earlier = f"ak-short-{plan.done + index + 1}", self.earlier
        package = self.pipeline._make(
            item.data["pack"], plan.day, fmt, item.data["angle"], slot,
            earlier=earlier, hook_style=style, brief=item.data.get("brief", ""),
            subject=item.subject)
        package.update(base_tags=BASE_TAGS, disclosure=DISCLOSURE, category_id="27",
                       channel=CHANNEL)
        item.data["package"] = package
        return package

    def produce(self, item, plan):
        if getattr(self.voice, "out_of_credits", False):
            # Don't pay for a script that can't be narrated.
            from soven.content.voice import OUT_OF_CREDITS
            plan.journal.attention(OUT_OF_CREDITS)
            raise RuntimeError(OUT_OF_CREDITS)
        package = self.write(item, plan)
        if package["status"] != "approved":
            return item
        if self.voice is None:
            from soven.content.visuals import VisualFinder
            from soven.content.voice import log_credits, narrator
            self.voice = narrator("averageklips")
            log_credits(" at the start")
            self.finder = VisualFinder(style=VISUAL_STYLE, icon_query="{subject} bust")
        from soven.content import daily_run
        video = daily_run.produce(package, self.voice, self.finder, Path(self.workroot),
                                  music_dir=MUSIC_DIR)
        if package.get("voice") == "backup":
            from soven.content.voice import BACKUP_NOTE
            plan.journal.attention(f"{package['id']}: " + BACKUP_NOTE.format(
                reason=package.get("voice_note", "")[:160]))
        package["video_path"] = item.data["video"] = str(video)
        self.pipeline.save(package)
        if package["format"] == "short":
            self.earlier.append(package["script"])
        plan.journal.note("made", item.id, f"{item.data['angle']}: "
                                           f"{package['script'].get('title', '')}")
        return item


# ---------- quality ----------

def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


class MindsetSafety:
    """Lost Sheep's checks (length, exact quotes, no repetition, no test
    text) plus what this channel must never say."""

    def review(self, script, day):
        from soven.content.safety import ContentSafety, SafetyResult
        result = ContentSafety(short_limits=(60, 220)).review(script, day)
        problems = list(result.problems)
        text = " ".join([script.title, script.hook, script.narration, script.description])
        for pattern, why in BLOCKED:
            if re.search(pattern, text, re.IGNORECASE):
                problems.append(f"Not for this channel ({why}): matched {pattern}")
        if script.scripture_quote and not day.readings:
            problems.append("Quote given but there are no verified quotes for this subject.")
        return SafetyResult(approved=not problems, problems=problems)


class MindsetInspector(QualityAgent):
    summary = "Checks every quote word for word, what the channel must not say, and the video."

    def __init__(self, channel=CHANNEL, history=HISTORY):
        super().__init__(channel)
        self.history = history

    def inspect(self, item, plan):
        from soven.content.script_writer import Script

        package = item.data.get("package") or {}
        if package.get("status") != "approved":
            return Verdict(False, [f"script {package.get('status', 'missing')}"]
                           + list(package.get("problems") or []))
        script = package["script"]
        problems = list(MindsetSafety().review(Script(**script), item.data["pack"]).problems)
        long_form = package.get("format") == "long"
        history = LONG_HISTORY if long_form else self.history
        titles = {_normal(v.get("title")) for v in performance.load_history(history)}
        if _normal(script.get("title")) in titles:
            problems.append("Same title as an earlier video.")
        size = (1920, 1080, 240, 1500) if long_form else (1080, 1920, 15, 179)
        problems += video_problems(item.data.get("video", ""), *size)
        return Verdict(not problems, problems)


# ---------- analytics ----------

class MindsetAnalyst(AnalyticsAgent):
    summary = ("Learns which formats and openings hold people, turns the best vs worst "
               "posts into lessons for the writers, sets the daily volume, reports.")

    def __init__(self, channel=CHANNEL, buffer=None, limits=None, researcher=None, day=None,
                 history=HISTORY, report_path=REPORT, router=None, knowledge=None,
                 long_day=False):
        super().__init__(channel)
        self.long_day = long_day
        self.buffer, self.limits, self.researcher = buffer, limits, researcher
        self.day, self.history, self.report_path = day, history, report_path
        self.router = router
        self.knowledge = knowledge or Knowledge(channel)
        self.lessons_added = 0

    def _learned(self, scored, today=None):
        for video in scored:
            video.setdefault("length", length_bucket(video.get("seconds") or 0))
        learned = clip_learning.Learned(scored, features=FEATURES, pick_keys=("angle",),
                                        hook_styles=HOOK_STYLES, channel=CHANNEL, today=today)
        from soven.learning.memory import production_brief
        learned.note = "\n\n".join(n for n in (performance.insights_note(scored),
                                                 learned.recipe.get("hook_rules", ""),
                                                 learned.competitor_note,
                                                 # the learning system's brief: empty
                                                 # until LEARNING_MODE is "active"
                                                 production_brief(CHANNEL)) if n)
        return learned

    def learn(self):
        if self.buffer is None:
            return self.empty()
        videos = performance.load_history(self.history)
        scored = performance.score(videos, performance.fetch_metrics(self.buffer)) \
            if videos else []
        print(f"Learning from {len(scored)} Averageklips videos with stats")
        self.lessons_added = self.knowledge.distil(
            self.router, scored,
            lambda v: f"\"{v.get('title', '')}\" ({v.get('angle', '')}, "
                      f"{v.get('hook_style') or '?'} opening \"{v.get('hook', '')}\", "
                      f"{v.get('seconds') or '?'}s, posted {v.get('hour') or '?'}:00 UTC)",
            ABOUT)
        return self._learned(scored)

    def empty(self):
        return self._learned([])

    def plan(self, learned, mode, count, now):
        day = self.day or datetime.now(timezone.utc).date()
        low, high = review.bounds(CHANNEL)
        target, reason = review.full_volume(CHANNEL, low, high)
        today = [v for v in performance.load_history(self.history)
                 if v.get("date") == day.isoformat()]
        done = len(today)
        if count:
            batch, reason = count, f"asked for {count}"
        elif now:
            batch, reason = 1, "post-now test"
        else:
            batch = max(0, target - done)
        hours = spread_hours([int(h) for h in (
            os.getenv("AVERAGEKLIPS_PUBLISH_HOURS_UTC") or "13,16,19,22,1").split(",")
            if h.strip().isdigit()], done + batch)
        from soven.content.daily_run import publish_time
        slots = [publish_time(day, hours[(done + i) % len(hours)]) for i in range(batch)]
        allowance = {}
        cap = self.limits.cap("youtube", day) if self.limits else None
        if cap is not None:
            used = sum(1 for v in today if v.get("youtube_id"))
            allowance["youtube"] = max(0, cap - used - (1 if self.long_day else 0))
        return Plan(CHANNEL, day, target, done, batch, reason, mode, now, slots,
                    allowance, extra={"youtube_used": 0})

    def record(self, item, plan):
        package = item.data["package"]
        if package.get("format") == "long":
            _append(LONG_HISTORY, {"id": package["id"], "date": package["date"],
                                   "person": item.subject.get("title", ""),
                                   "title": package["script"].get("title", ""),
                                   "youtube_id": package.get("youtube_id", ""),
                                   "characters": package.get("narration_characters") or 0,
                                   "voice": package.get("voice") or "eren",
                                   "thumbnail": bool(package.get("thumbnail_set")),
                                   "playlist": package.get("playlist", "")})
            if self.researcher is not None:
                self.researcher.remember_life(item.subject, plan.day)
            return
        performance.record([package], self.history)
        if self.researcher is not None:
            self.researcher.remember(item.subject, plan.day)

    def youtube_report(self):
        youtube = getattr(self, "youtube", None)
        if youtube is None:
            return
        from soven.content import youtube_stats
        videos = performance.load_history(self.history) + [
            {**v, "format": "long"} for v in performance.load_history(LONG_HISTORY)]
        youtube_stats.update("YourDailyMindEater", videos, FOLDER, youtube,
                             prefix=YOUTUBE_PREFIX)

    def report(self, learned, plan):
        self.youtube_report()
        made = plan.done + (plan.journal.count("published") if plan.journal else 0)
        formats = ", ".join(f"{PILLARS[k]['label']} {v:.2f}" for k, v in sorted(
            learned.effects.get("angle", {}).items(), key=lambda kv: -kv[1])
            if k in PILLARS) or "not enough stats yet"
        lessons = [f"- {r['text']}" for r in self.knowledge.top("lesson", 8)] \
            or ["- none yet (they start once 6 posts have stats)"]
        clip_learning.report(
            learned, self.report_path, title="Averageklips: what's working",
            platforms="TikTok + Instagram + YouTube", extra=[
                f"**Today:** {made} of {plan.target} posted. Daily volume: {plan.reason}.",
                "", f"**Formats (1.00 = average):** {formats}", "",
                "**Lessons the writers follow** (stats/knowledge/averageklips.jsonl):", "",
                *lessons, ""])


# ---------- the channel ----------

def is_paused() -> bool:
    return (os.getenv("AVERAGEKLIPS_PAUSED") or "").strip().lower() in ("1", "true", "yes", "on")


def buffer_account(direct_youtube: bool):
    """The channel's Buffer account, or None. Buffer posts to YouTube too
    only when the channel has no YouTube login of its own (no doubles)."""

    from soven.content.buffer_poster import BufferPoster

    key = os.getenv("BUFFER_CLIPS_API_KEY")
    if not key:
        print("Averageklips Buffer account not set up (BUFFER_CLIPS_API_KEY missing).")
        return None
    services = os.getenv("BUFFER_CLIPS_SERVICES") or "tiktok,instagram,youtube"
    if direct_youtube:
        services = ",".join(s for s in services.split(",") if s.strip().lower() != "youtube")
    poster = BufferPoster(api_key=key, allow_youtube=not direct_youtube, services=services)
    try:
        channels = poster.channels()
    except Exception as error:
        print(f"Averageklips Buffer login failed: {error}")
        return None
    if not channels:
        print("Averageklips Buffer account has no channels connected.")
        return None
    print("Averageklips Buffer account; posting to: " + ", ".join(
        f"{c['service']} ({c['name']})" for c in channels))
    return poster


def direct_youtube():
    from soven.content import youtube_uploader
    if not youtube_uploader.has_login(YOUTUBE_PREFIX) or not youtube_uploader.check(YOUTUBE_PREFIX):
        return None
    return youtube_uploader.YouTubeUploader(prefix=YOUTUBE_PREFIX)


def build(day=None, privacy="public", connect=True, router=None, web=None,
          long_day=False) -> Operator:
    """The five Averageklips agents and their operator. connect=False builds
    without logging in anywhere (list and build runs)."""

    uploader = buffer = None
    notes = []
    if connect:
        uploader = direct_youtube()
        buffer = buffer_account(uploader is not None)
        if uploader is None and buffer is None:
            notes.append("No YouTube login and no Buffer account: nothing can be posted.")
    if router is None:
        from soven.runtime import create_runtime
        router = create_runtime().router
    web = web or WebResearcher()
    knowledge = Knowledge(CHANNEL)
    limits = PlatformLimits(OPS_DIR / f"{CHANNEL}-limits.json", DEFAULT_CAPS,
                            "AVERAGEKLIPS_DAILY_CAPS")
    researcher = ThinkerResearcher(CHANNEL, router, web, knowledge)
    operator = Operator(
        CHANNEL, researcher, MindsetMaker(CHANNEL, router, web, knowledge),
        MindsetInspector(CHANNEL),
        LostSheepPublisher(CHANNEL, uploader, buffer, None, limits, privacy,
                           playlists=playlist_for),
        MindsetAnalyst(CHANNEL, buffer, limits, researcher, day, router=router,
                       knowledge=knowledge, long_day=long_day))
    operator.analytics.youtube = uploader  # for its YouTube stats report
    for note in notes:
        operator.journal.attention(note)
    return operator


def playlist_for(package: dict) -> str | None:
    """Long videos: "In-Depth Lives". Shorts: their format, when
    YOUTUBE_SHORTS_PLAYLISTS=1 (each costs 50 quota units)."""

    from soven.studio.lost_sheep import shorts_playlists

    if package.get("format") == "long":
        return "In-Depth Lives"
    angle = package.get("angle", "")
    if shorts_playlists() and angle in PILLARS:
        return f"{PILLARS[angle]['label']} | Shorts"
    return None


def is_long_day(day: date_type) -> bool:
    days = (os.getenv("AVERAGEKLIPS_LONG_DAYS") or LONG_DAYS).lower()
    wanted = {d.strip()[:3] for d in days.split(",") if d.strip()}
    return WEEKDAYS[day.weekday()] in wanted


def make_long(operator: Operator, plan: Plan, mode: str) -> bool:
    """The in-depth YouTube video: one person's life (same research,
    checks and publishing as the Shorts, YouTube only)."""

    journal = operator.journal
    publisher = operator.publishing
    if mode == "post" and not getattr(publisher, "uploader", None):
        journal.attention("In-depth video skipped: it needs the channel's own YouTube login "
                          "(CLIPS_YOUTUBE_REFRESH_TOKEN; docs/averageklips-youtube.md).")
        return True
    item = operator.research.life_item(plan)
    if item is None:
        journal.attention("In-depth video skipped: no person with enough sources today.")
        return False
    journal.note("research", item.id, item.data["label"])
    try:
        operator.production.produce(item, plan)
    except Exception as error:
        journal.note("failed", item.id, f"production: {error}")
        return False
    verdict = operator.quality.inspect(item, plan)
    if not verdict.passed:
        journal.note("rejected", item.id, "; ".join(verdict.problems))
        return False
    if mode == "build":
        journal.note("built", item.id, item.data["video"])
        return True
    results = publisher.publish(item, 0, plan)
    journal.note("published", item.id, results)
    if str(results.get("youtube", "error")).startswith("error"):
        return False
    operator.analytics.record(item, plan)
    return True


def main(args) -> int:
    if is_paused():
        print("Paused (AVERAGEKLIPS_PAUSED).")
        return 0
    day = (date_type.fromisoformat(args.date) if getattr(args, "date", None)
           else datetime.now(timezone.utc).date())
    mode = "list" if args.list else "build" if args.build else "post"
    long_day = (bool(getattr(args, "long", False)) or is_long_day(day)) \
        and mode != "list" and not args.now
    operator = build(day, args.privacy, connect=mode == "post", long_day=long_day)
    after = (lambda plan: make_long(operator, plan, mode)) if long_day else None
    code = operator.run(mode, args.count, args.now, after=after)
    added = operator.analytics.lessons_added
    if added:
        print(f"{added} new lessons learned from the results.")
    return code

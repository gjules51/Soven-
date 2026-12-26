"""
Lost Sheep research: finds meaningful subjects and never recycles them.

Formats (each learned separately by the analytics agent):

    from the Orthodox calendar (Orthocal): saint of the day, the day's
        scripture, the day's feast/fast/prayer
    from research: Church Fathers, lives of the saints, scripture study,
        Christian philosophy and theology, spiritual reflections

Research subjects come from three places, in order:
    1. the backlog: subjects found earlier and not used yet
       (stats/lost-sheep/backlog.jsonl)
    2. a starting catalogue of solid subjects (below)
    3. new subjects Claude proposes when the backlog runs low, told what was
       already covered so it keeps finding new ground

Every subject is grounded in real text fetched at run time (Scripture from
bible-api.com, KJV; background from Wikipedia), and the script may only use
that text; the fact-checker holds it to that. Covered subjects go in the
ledger (stats/lost-sheep/topics.jsonl) and nothing close to one used in the
last year is used again. A subject whose sources can't be fetched is marked
unusable so it isn't retried.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date as date_type, timedelta
from pathlib import Path

from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.studio import lost_sheep_experiment as mix
from soven.studio.core import PROJECT_ROOT, Item, ResearchAgent

FOLDER = PROJECT_ROOT / "stats" / "lost-sheep"
LEDGER = FOLDER / "topics.jsonl"
BACKLOG = FOLDER / "backlog.jsonl"

NOVELTY_DAYS = 365     # a subject isn't repeated within this
SIMILAR = 0.6          # word overlap that counts as the same subject
BACKLOG_LOW = 15       # ask for new subjects when fewer are waiting
MIN_SOURCE_CHARS = 300
MAX_SOURCE_CHARS = 6000

PILLARS = {
    # calendar formats (the brief comes from SHORT_ANGLES)
    "saint": {"label": "Saint of the day", "calendar": True},
    "scripture": {"label": "Today's scripture", "calendar": True},
    "practice": {"label": "Today's feast, fast or prayer", "calendar": True},
    # research formats
    "church fathers": {
        "label": "Church Fathers",
        "brief": "Teach ONE idea from the Church Father in the subject: who they "
                 "were in a sentence, what they taught (quote them only if the "
                 "sources quote them), and what it means for a Christian today."},
    "saints": {
        "label": "Lives of the saints",
        "brief": "Tell the life of the saint in the subject: who they were and one "
                 "moment from their life that teaches us something."},
    "scripture study": {
        "label": "Scripture study",
        "brief": "Explain the scripture passage in the subject: what happens or "
                 "what it says, its context, and how to live it today, as the "
                 "Orthodox Church reads it."},
    "philosophy": {
        "label": "Christian philosophy",
        "brief": "Explain the idea in the subject from Christian philosophy or "
                 "Orthodox theology in plain words: what it means, where it comes "
                 "from, and why it changes how we live. One idea, made clear."},
    "reflection": {
        "label": "Spiritual reflection",
        "brief": "A spiritual reflection on the subject, spoken to the viewer's own "
                 "life, grounded only in the scripture and sources given, ending "
                 "with one small thing to do today."},
}

# Starting catalogue: (pillar, title, Wikipedia article, scripture reference).
CATALOG = [
    ("church fathers", "St. John Chrysostom on the poor", "John Chrysostom", "Matthew 25:31-46"),
    ("church fathers", "St. Basil the Great and the first hospital", "Basil of Caesarea", ""),
    ("church fathers", "St. Athanasius: why God became man", "On the Incarnation", "John 1:1-14"),
    ("church fathers", "St. Irenaeus and the glory of God", "Irenaeus", ""),
    ("church fathers", "St. Ignatius of Antioch on the road to Rome", "Ignatius of Antioch", ""),
    ("church fathers", "St. Gregory Palamas and the uncreated light", "Gregory Palamas", "Matthew 17:1-9"),
    ("church fathers", "St. Maximus the Confessor on love", "Maximus the Confessor", ""),
    ("church fathers", "St. Isaac the Syrian and the merciful heart", "Isaac of Nineveh", "Luke 6:36"),
    ("church fathers", "St. John Climacus and the Ladder", "The Ladder of Divine Ascent", ""),
    ("church fathers", "St. Ephrem the Syrian, harp of the Spirit", "Ephrem the Syrian", ""),
    ("church fathers", "St. Gregory the Theologian", "Gregory of Nazianzus", ""),
    ("church fathers", "St. Anthony the Great goes into the desert", "Anthony the Great", "Matthew 19:21"),
    ("church fathers", "Abba Moses the Black: do not judge", "Moses the Black", "Matthew 7:1-5"),
    ("church fathers", "St. Cyril of Jerusalem teaches the newly baptized", "Cyril of Jerusalem", ""),
    ("saints", "St. Seraphim of Sarov: acquire a peaceful spirit", "Seraphim of Sarov", ""),
    ("saints", "St. Mary of Egypt", "Mary of Egypt", ""),
    ("saints", "St. Herman of Alaska", "Herman of Alaska", ""),
    ("saints", "St. Xenia of St. Petersburg", "Xenia of Saint Petersburg", ""),
    ("saints", "St. Paisios of Mount Athos", "Paisios of Mount Athos", ""),
    ("saints", "St. Nektarios of Aegina", "Nectarios of Aegina", ""),
    ("saints", "St. John of Shanghai and San Francisco", "John of Shanghai and San Francisco", ""),
    ("saints", "St. Sergius of Radonezh", "Sergius of Radonezh", ""),
    ("saints", "St. Silouan the Athonite", "Silouan the Athonite", ""),
    ("saints", "St. Photini, the Samaritan woman", "Samaritan woman at the well", "John 4:5-26"),
    ("saints", "St. Innocent of Alaska", "Innocent of Alaska", ""),
    ("saints", "St. John of Kronstadt", "John of Kronstadt", ""),
    ("scripture study", "The lost sheep", "Parable of the Lost Sheep", "Luke 15:3-7"),
    ("scripture study", "The prodigal son", "Parable of the Prodigal Son", "Luke 15:11-32"),
    ("scripture study", "The Beatitudes", "Beatitudes", "Matthew 5:1-12"),
    ("scripture study", "The road to Emmaus", "Road to Emmaus appearance", "Luke 24:13-35"),
    ("scripture study", "The Good Samaritan", "Parable of the Good Samaritan", "Luke 10:25-37"),
    ("scripture study", "Nicodemus comes by night", "Nicodemus", "John 3:1-21"),
    ("scripture study", "The publican and the Pharisee", "Parable of the Pharisee and the Publican", "Luke 18:9-14"),
    ("scripture study", "Peter walks on the water", "Jesus walking on water", "Matthew 14:22-33"),
    ("scripture study", "The thief on the cross", "Penitent thief", "Luke 23:39-43"),
    ("scripture study", "Love is patient", "1 Corinthians 13", "1 Corinthians 13:1-13"),
    ("scripture study", "Elijah and the still small voice", "Elijah", "1 Kings 19:9-13"),
    ("scripture study", "The burning bush", "Burning bush", "Exodus 3:1-15"),
    ("scripture study", "The Lord is my shepherd", "Psalm 23", "Psalm 23:1-6"),
    ("philosophy", "Theosis: becoming like God", "Theosis (Eastern Christian theology)", "2 Peter 1:3-4"),
    ("philosophy", "Knowing God by unknowing", "Apophatic theology", ""),
    ("philosophy", "Hesychasm: the prayer of stillness", "Hesychasm", "Psalm 46:10"),
    ("philosophy", "God's essence and energies", "Essence–energies distinction", ""),
    ("philosophy", "The Logos: the Word made flesh", "Logos (Christianity)", "John 1:1-14"),
    ("philosophy", "The Jesus Prayer", "Jesus Prayer", "Luke 18:13"),
    ("philosophy", "Kenosis: God's self-emptying", "Kenosis", "Philippians 2:5-11"),
    ("philosophy", "Metanoia: repentance as a new mind", "Metanoia (theology)", "Mark 1:15"),
    ("philosophy", "Why Orthodox Christians venerate icons", "Second Council of Nicaea", ""),
    ("philosophy", "Ancestral sin and the healing of the soul", "Ancestral sin", "Romans 5:12-21"),
    ("reflection", "When God feels silent", "", "Psalm 13:1-6"),
    ("reflection", "Forgiving someone who hurt you", "", "Matthew 18:21-35"),
    ("reflection", "Anxiety and prayer", "", "Philippians 4:4-9"),
    ("reflection", "Pride and humility", "", "James 4:6-10"),
    ("reflection", "You are never out of God's sight", "", "Psalm 139:1-12"),
    ("reflection", "Giving thanks in everything", "", "Luke 17:11-19"),
    ("reflection", "Hope in the face of death", "", "1 Thessalonians 4:13-18"),
    ("reflection", "Guarding the tongue", "", "James 3:1-12"),
    ("reflection", "Suffering that produces hope", "", "Romans 5:1-5"),
    ("reflection", "The narrow way", "", "Matthew 7:13-14"),
    ("reflection", "Coming back after falling away", "", "Luke 15:17-24"),
]


# ---------- text sources ----------

class SourceMissing(ValueError):
    """The source doesn't exist or is too thin: the subject is unusable.
    (A network failure is not this: the subject is tried again later.)"""


def _get_json(url: str, timeout=20) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "soven-content/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_scripture(reference: str, get_json=_get_json) -> str:
    url = ("https://bible-api.com/" + urllib.parse.quote(reference)
           + "?translation=kjv")
    try:
        data = get_json(url)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise SourceMissing(f"no such passage {reference}") from error
        raise
    text = " ".join((data.get("text") or "").split())
    if not text:
        raise SourceMissing(f"No scripture text for {reference}")
    return text


def fetch_wikipedia(title: str, get_json=_get_json) -> str:
    url = ("https://en.wikipedia.org/w/api.php?action=query&prop=extracts"
           "&explaintext=1&redirects=1&format=json&titles=" + urllib.parse.quote(title))
    pages = (get_json(url).get("query") or {}).get("pages") or {}
    text = next((p.get("extract") or "" for p in pages.values()), "")
    # Keep the article body, not references and lists at the end.
    text = re.split(r"\n==\s*(See also|References|Notes|Further reading|"
                    r"External links|Sources)\s*==", text)[0]
    return text.strip()[:MAX_SOURCE_CHARS]


# ---------- ledger and novelty ----------

def _words(title: str) -> set[str]:
    stop = {"the", "a", "an", "of", "and", "on", "in", "to", "st", "saint", "s", "is", "for"}
    return {w for w in re.findall(r"[a-z]+", title.lower()) if w not in stop}


def subject_key(subject: dict) -> str:
    return " ".join(sorted(_words(subject.get("title", ""))))


def _read(path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _append(path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def is_new(subject: dict, ledger: list[dict], day: date_type) -> bool:
    """Not the same as, or too close to, anything covered in the last year
    (same title words, same article, or same passage); never a subject
    marked unusable."""

    key, words = subject_key(subject), _words(subject.get("title", ""))
    cutoff = (day - timedelta(days=NOVELTY_DAYS)).isoformat()
    for row in ledger:
        if row.get("status") == "unusable":
            if row.get("key") == key:
                return False
            continue
        if row.get("date", "") < cutoff:
            continue
        if row.get("key") == key:
            return False
        if subject.get("wiki") and subject["wiki"] == row.get("wiki"):
            return False
        if subject.get("scripture") and subject["scripture"] == row.get("scripture"):
            return False
        other = _words(row.get("title", ""))
        if words and other and len(words & other) / len(words | other) >= SIMILAR:
            return False
    return True


# ---------- the agent ----------

def trending_hint() -> str:
    """What similar Christian Shorts with far more views are about this week
    (soven/studio/competitors.py), for the discovery prompt."""

    try:
        from soven.studio import competitors
        found = competitors.usable("lost-sheep")
    except Exception:
        return ""
    subjects, patterns = found.get("subjects") or [], found.get("patterns") or []
    if not subjects and not patterns:
        return ""
    lines = ["", "GETTING MANY VIEWS on similar channels this week (lean toward subjects like",
             "these when they are true to Orthodox teaching; never copy a video):"]
    lines += [f"- {t}" for t in subjects[:8]]
    if patterns:
        lines.append("What makes those videos pull viewers:")
        lines += [f"- {p}" for p in patterns[:4]]
    return "\n".join(lines) + "\n"


def discovery_prompt(covered: list[str], pillars: list[str], count: int,
                     trending: str | None = None) -> str:
    lines = "\n".join(f"- {t}" for t in covered[-120:]) or "- (nothing yet)"
    kinds = "\n".join(f"- {p}: {PILLARS[p]['label']}" for p in pillars)
    trending = trending_hint() if trending is None else trending
    return f"""You research subjects for "Lost Sheep", an Eastern Orthodox
Christian channel of short videos (about a minute each) for people far from
the Church or new to it.

Propose {count} NEW subjects that are meaningful, true and faithful to
Orthodox teaching: Scripture, the Church Fathers, saints (especially less
known ones with a strong story), Christian philosophy, spiritual struggles of
everyday life. Each must be specific enough for one short video.

Kinds of subject:
{kinds}
{trending}
ALREADY COVERED (do not repeat these or anything close to them):
{lines}

Each subject must be grounded in at least one real source:
- "scripture": an exact Bible reference, e.g. "Luke 15:3-7" (max ~25 verses)
- "wiki": the exact title of an English Wikipedia article about the subject
Use both when both fit. Do not invent article titles you are not sure of.

Reply with ONLY a JSON array of objects with keys:
pillar, title, why, wiki, scripture
"""


def parse_subjects(text: str) -> list[dict]:
    match = re.search(r"\[.*\]", text or "", re.DOTALL)
    if not match:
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
        scripture = str(entry.get("scripture") or "").strip()
        if (pillar in PILLARS and not PILLARS[pillar].get("calendar") and title
                and len(title) <= 120 and (wiki or scripture)):
            found.append({"pillar": pillar, "title": title, "wiki": wiki,
                          "scripture": scripture, "why": str(entry.get("why", ""))[:300],
                          "found_by": "research"})
    return found


def choose_pillars(learned, count: int, day: date_type, calendar_ok: bool,
                   pillars: dict | None = None) -> list[str]:
    """Which formats today, in order: always one calendar format (the
    channel's daily anchor), the rest the best-performing formats so far,
    and one slot that tries the least-tested format, so learning continues.
    Before there is enough data, every format takes its turn. pillars: the
    channel's formats (default Lost Sheep's)."""

    pillars = pillars or PILLARS

    names = [p for p in pillars if calendar_ok or not pillars[p].get("calendar")]
    shift = day.toordinal() % len(names)
    rotated = names[shift:] + names[:shift]
    calendar = [p for p in rotated if pillars[p].get("calendar")]
    research = [p for p in rotated if not pillars[p].get("calendar")]

    if not learned:
        return (calendar[:1] + research + calendar[1:])[:count]
    # the channel's own results when they show a clear winner, else the
    # proven recipe (stories hold people: soven/content/recipes.py)
    recipe = (getattr(learned, "recipe", {}) or {}).get("prefer", {}).get("angle", {})
    own = learned.ready and (not hasattr(learned, "clear") or learned.clear("angle"))
    if not learned.ready:
        research = sorted(research, key=lambda p: -recipe.get(p, 1.0))  # stable: keeps rotation
        calendar = sorted(calendar, key=lambda p: -recipe.get(p, 1.0))
        return (calendar[:1] + research + calendar[1:])[:count]

    effect = learned.effects.get("angle", {}) if own else recipe
    tried = {p: sum(1 for v in learned.scored if v.get("angle") == p) for p in names}
    best = sorted(names, key=lambda p: (-effect.get(p, 1.0), tried[p]))
    picks = []
    if calendar:
        picks.append(max(calendar, key=lambda p: effect.get(p, 1.0)))
    for p in best:
        if len(picks) >= max(1, count - 1):
            break
        if p not in picks:
            picks.append(p)
    rest = [p for p in names if p not in picks]
    if rest and len(picks) < count:
        picks.append(min(rest, key=lambda p: (tried[p], rotated.index(p))))
    for p in best:  # fill if there are few formats
        if len(picks) >= count:
            break
        if p not in picks:
            picks.append(p)
    return picks[:count]


class SubjectResearcher(ResearchAgent):
    summary = ("Discovers meaningful subjects (Scripture, Church Fathers, saints, "
               "philosophy, reflections), grounds each in real sources, never repeats.")

    def __init__(self, channel, calendar=None, router=None, ledger=LEDGER,
                 backlog=BACKLOG, get_json=_get_json):
        super().__init__(channel)
        from soven.content.orthodox_calendar import OrthodoxCalendar
        self.calendar = calendar or OrthodoxCalendar()
        self.router = router
        self.ledger_path, self.backlog_path = Path(ledger), Path(backlog)
        self.get_json = get_json
        self.network_failures = 0

    # --- memory ---

    def ledger(self) -> list[dict]:
        return _read(self.ledger_path)

    def remember(self, subject: dict, day: date_type, status: str = "posted") -> None:
        _append(self.ledger_path, {"date": day.isoformat(), "status": status,
                                   "pillar": subject.get("pillar", ""),
                                   "title": subject.get("title", ""),
                                   "key": subject_key(subject),
                                   "wiki": subject.get("wiki", ""),
                                   "scripture": subject.get("scripture", "")})

    def waiting(self, day: date_type) -> list[dict]:
        """Backlog, then catalogue, minus anything already covered."""

        ledger = self.ledger()
        catalogue = [{"pillar": p, "title": t, "wiki": w, "scripture": s,
                      "found_by": "catalogue"} for p, t, w, s in CATALOG]
        seen, out = set(), []
        for subject in _read(self.backlog_path) + catalogue:
            key = subject_key(subject)
            if key in seen or not is_new(subject, ledger, day):
                continue
            seen.add(key)
            out.append(subject)
        return out

    def discover_more(self, day: date_type, pillars: list[str], count: int = 12) -> int:
        """Ask Claude for new subjects and keep the new ones in the backlog."""

        if self.router is None:
            return 0
        covered = [r["title"] for r in self.ledger()] + [
            s["title"] for s in self.waiting(day)]
        try:
            reply = self.router.route("content", discovery_prompt(covered, pillars, count))
        except Exception:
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

    # --- sources ---

    def source_pack(self, subject: dict, day: date_type) -> CalendarDay:
        """The subject's real texts, shaped like a calendar day so the script
        writer and fact-checker use them the same way."""

        readings, stories = [], []
        if subject.get("scripture"):
            readings.append(Reading(subject["scripture"],
                                    fetch_scripture(subject["scripture"], self.get_json),
                                    "bible-api.com (KJV)"))
        if subject.get("wiki"):
            text = fetch_wikipedia(subject["wiki"], self.get_json)
            if len(text) >= MIN_SOURCE_CHARS:
                stories.append({"title": subject["wiki"], "story": text})
        size = sum(len(r.text) for r in readings) + sum(len(s["story"]) for s in stories)
        if size < MIN_SOURCE_CHARS and not readings:
            raise SourceMissing("sources too thin or article not found")
        return CalendarDay(date=day.isoformat(), title=subject["title"],
                           feast_level="research", readings=readings, stories=stories)

    # --- discover ---

    def discover(self, count, learned, plan):
        day = plan.day
        try:
            calendar_day = self.calendar.get_day(day)
        except Exception as error:
            calendar_day = None
            plan.journal.note("research", detail=f"calendar unavailable: {error}")
        # Formats for the videos to make; spares come after, so the
        # experiment slot is always made.
        tests = (getattr(plan, "extra", None) or {}).get("experiment") or []
        if tests and mix.SPARES:
            tests = tests + [{"angle": a, "hook_style": h} for a, h in mix.SPARES]
        if tests and calendar_day is None:
            tests = [{**t, "angle": mix.STAND_IN.get(t["angle"], t["angle"])} for t in tests]
        pillars = ([t["angle"] for t in tests] if tests else
                   choose_pillars(learned, plan.batch or count, day, calendar_day is not None))
        plan.journal.note("research", detail="formats today: " + ", ".join(pillars))

        waiting = self.waiting(day)
        # Ask for the kinds the experiment uses most when they run low, else for all.
        low = [p for p in dict.fromkeys(pillars) if tests and not PILLARS[p].get("calendar")
               and sum(1 for s in waiting if s["pillar"] == p) < mix.LOW]
        if low or sum(1 for s in waiting if s.get("found_by") == "research") < BACKLOG_LOW:
            added = self.discover_more(day, low or [p for p in PILLARS
                                                    if not PILLARS[p].get("calendar")])
            plan.journal.note("research", detail=f"{added} new subjects found")
            waiting = self.waiting(day)

        items, used = [], set()
        for slot, pillar in enumerate(pillars):
            item = None
            if PILLARS[pillar].get("calendar"):
                item = self._calendar_item(pillar, calendar_day, day) if calendar_day else None
            else:
                item = self._research_item(pillar, waiting, used, day, plan)
            if item and tests:
                item.data.update(experiment=True, hook_style=tests[slot]["hook_style"],
                                 brief=mix.brief_for(pillar, item.data["brief"]))
            if item:
                items.append(item)
        # Spares: more research subjects of other formats, in case one fails.
        for pillar in [p for p in PILLARS if not PILLARS[p].get("calendar")]:
            if len(items) >= count:
                break
            item = self._research_item(pillar, waiting, used, day, plan)
            if item:
                items.append(item)
        # Last resort (sources down, nothing new left): the other calendar formats.
        taken = ({i.data["angle"] for i in items}
                 | (getattr(plan, "extra", None) or {}).get("posted_kinds", set()))
        for pillar in [p for p in PILLARS if PILLARS[p].get("calendar")]:
            if len(items) >= count or calendar_day is None:
                break
            if pillar not in taken:
                items.append(self._calendar_item(pillar, calendar_day, day))
        if tests:  # stand-ins count too, so what was posted can be set against the plan
            for item in items:
                if not item.data.get("experiment"):
                    item.data.update(experiment=True, hook_style=mix.SPARES[0][1],
                                     brief=mix.brief_for(item.data["angle"], item.data["brief"]))
        return items

    def _calendar_item(self, pillar, calendar_day, day):
        title = (calendar_day.saints[0] if pillar == "saint" and calendar_day.saints
                 else calendar_day.title)
        subject = {"pillar": pillar, "title": title, "found_by": "calendar"}
        return Item(f"{pillar}-{day.isoformat()}", subject, {"angle": pillar},
                    {"pack": calendar_day, "brief": "", "angle": pillar,
                     "label": f"{PILLARS[pillar]['label']}: {title}"})

    def _research_item(self, pillar, waiting, used, day, plan):
        for subject in waiting:
            key = subject_key(subject)
            if subject["pillar"] != pillar or key in used:
                continue
            if self.network_failures >= 3:
                return None  # the source sites are down: calendar formats only today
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
                    plan.journal.attention(f"Source sites unreachable ({error}); "
                                           "research formats skipped this run.")
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", subject["title"].lower()).strip("-")[:40]
            return Item(f"{slug}-{day.isoformat()}", subject, {"angle": pillar},
                        {"pack": pack, "brief": PILLARS[pillar]["brief"], "angle": pillar,
                         "label": f"{PILLARS[pillar]['label']}: {subject['title']} "
                                  f"({subject.get('found_by')})"})
        return None


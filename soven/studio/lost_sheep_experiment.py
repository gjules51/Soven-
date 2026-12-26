"""
Lost Sheep Vision only: the 14-day content experiment the owner approved on
2026-12-26, run at the channel's normal volume.

    question   do more Scripture, prayer and practical teaching, fewer question
               openings and better-told saint stories get more views than what
               the channel posted before?
    plan       PLAN below, repeated in order across the 14 posting days
    tag        each video's history line carries {"experiments": {TAG: "yes"}}.
               Progress is counted from those lines, so nothing else has to be
               remembered between runs. Missed days are made up
    judging    the learning system's own evaluations and guards
               (soven/learning/analyze.py), each platform on its own, against
               the videos posted before the start. This is a before/after
               test: soven/learning/experiments.py changes one variable at a
               time and stays off (shadow mode); this changes a mix.
    report     stats/learning/lost-sheep/content-experiment.md, every night

The teaching, tone and painted style don't change. ENABLED = False stops it.
"""

from datetime import date as date_type, timedelta
from pathlib import Path
from statistics import median

from soven.learning import analyze, store
from soven.learning.store import READY

ENABLED = True
TAG = "content-14d"
DAYS = 14                 # posting days
MAX_DAYS = 21             # stop here even if days were missed
# The result that decides, fixed before the start: YouTube Analytics' views in
# exactly the first 2 days (the other source is read at 2.3 to 3.5 days).
MAIN = ("youtube", "youtube_analytics", 2)

# (subject type, opening). Of every 14: 9 teaching, 3 saints, 2 Church Fathers;
# 2 question openings (they were about 1 in 4).
PLAN = [
    ("scripture study", "scripture line"), ("reflection", "direct address"),
    ("saints", "story moment"), ("practice", "surprising fact"),
    ("scripture study", "story moment"), ("church fathers", "story moment"),
    ("reflection", "scripture line"), ("scripture", "direct address"),
    ("saint", "story moment"), ("philosophy", "surprising fact"),
    ("scripture study", "question"), ("church fathers", "surprising fact"),
    ("practice", "question"), ("saints", "surprising fact"),
]
# Extra candidates, for when a video fails.
SPARES = [("scripture study", "story moment"), ("reflection", "direct address")]
# There is one calendar subject of each type a day; a second one, or any when
# the calendar is down, becomes a researched subject of the same theme.
LOW = 4                   # ask for more subjects of a type below this
STAND_IN = {"saint": "saints", "scripture": "scripture study", "practice": "reflection"}
THEMES = {
    "Scripture, teaching and prayer": ("scripture study", "scripture", "reflection",
                                       "practice", "philosophy"),
    "Saint stories": ("saints", "saint"),
    "Church Fathers": ("church fathers",),
}
SAINT_BRIEF = (
    "Tell ONE true moment from the life of ONE saint in the sources, not a summary of the "
    "whole life. Choose a moment when the saint acts: helps, gives, forgives, refuses or "
    "decides. Start inside that moment, make clear what was at stake, tell what they did and "
    "what followed, and end with what it asks of the viewer today. Name the saint early. Leave "
    "out lists of dates, places and titles. If the sources don't tell the moment in detail, "
    "keep it simple: never add details, words or feelings they don't give.")


def theme_of(angle: str) -> str:
    return next((name for name, angles in THEMES.items() if angle in angles), "")


def tagged(videos: list[dict]) -> list[dict]:
    return sorted((v for v in videos if TAG in (v.get("experiments") or {})),
                  key=lambda v: v.get("date", ""))


def running(videos: list[dict], day: date_type) -> bool:
    days = sorted({v["date"] for v in tagged(videos)})
    if not ENABLED:
        return False
    if not days or day.isoformat() in days:
        return True
    return (len(days) < DAYS
            and day < date_type.fromisoformat(days[0]) + timedelta(days=MAX_DAYS))


def slots(videos: list[dict], day: date_type, count: int) -> list[dict]:
    """The next `count` videos of the plan, [] when it isn't running."""

    if not running(videos, day):
        return []
    done = tagged(videos)
    taken = {v.get("angle") for v in done if v["date"] == day.isoformat()}
    out = []
    for n in range(count):
        angle, hook = PLAN[(len(done) + n) % len(PLAN)]
        if angle in taken:
            angle = STAND_IN.get(angle, angle)
        taken.add(angle)
        out.append({"angle": angle, "hook_style": hook})
    return out


def brief_for(angle: str, usual: str) -> str:
    return SAINT_BRIEF if angle in THEMES["Saint stories"] else usual


# ---------- report ----------

def _views(ev: dict) -> int:
    return store.number(ev["metrics"]["views"])


def _middle(evs: list) -> str:
    return f"{median(map(_views, evs)):,.0f} ({len(evs)})" if evs else "- (0)"


def results(evaluations: list) -> list[dict]:
    """Experiment against the videos before it, per platform, source and age.
    Backup-voice videos are left out: another narrator is another change."""

    trait = f"exp:{TAG}"
    shorts = [e for e in evaluations if e["format"] == "short"]
    starts = [e["published_at"] for e in shorts if e["traits"].get(trait)
              and e.get("published_at")]
    start = min(starts, default="9999")
    out = []
    for key in analyze.groups(shorts):
        ready = [e for e in shorts if analyze.group_key(e) == key and e["state"] == READY
                 and e["traits"].get("voice") != "backup"]
        new = [e for e in ready if e["traits"].get(trait)]
        old = [e for e in ready if not e["traits"].get(trait) and e["published_at"] < start]
        result = analyze.compare([analyze._log(_views(e)) for e in new],
                                 [analyze._log(_views(e)) for e in old])
        out.append({"platform": key[0], "source": key[1], "age": key[3], "new": new, "old": old,
                    "result": result})
    return out


def verdict(row: dict, finished: bool) -> str:
    result = row["result"]
    if result["state"] != READY:
        return f"too early ({len(row['new'])} measured)"
    text = f"{result['verdict']}, {result['lift'] * 100:+.0f}%"
    return text if finished else f"so far: {text}"


def report(videos: list[dict], evaluations: list, now, path: Path) -> str:
    done = tagged(videos)
    current = running(videos, now.date())
    days = len({v["date"] for v in done})
    current = current and days < DAYS
    status = ("Not started: it begins with the next daily run." if not done and current else
              f"Running: day {days} of {DAYS}, {len(done)} videos posted since "
              f"{done[0]['date']}." if current else
              f"Posting ended: {len(done)} videos on {days} days." if done else "Switched off.")
    lines = ["# Lost Sheep Vision: 14-day content experiment", "",
             f"Updated {now:%Y-%m-%d %H:%M} UTC. {status}", "",
             "Typical views (median), with the number of videos measured in brackets. Each "
             "platform is compared only with itself. A verdict needs "
             f"{analyze.MIN_GROUP}+ videos on each side and must hold without its most "
             f"extreme video. The result that counts is YouTube Analytics at {MAIN[2]} days; the "
             "others are cross-checks, because with this many rows one can look good by "
             "luck.", "",
             "| Platform | Age | Before | Experiment | Verdict |", "|---|---|---|---|---|"]
    rows = results(evaluations)
    for r in rows:
        lines.append(f"| {r['platform']} ({r['source'].replace('_', ' ')}) | {r['age']} days | "
                     f"{_middle(r['old'])} | {_middle(r['new'])} | "
                     f"{verdict(r, not current)}"
                     f"{' **(main)**' if (r['platform'], r['source'], r['age']) == MAIN else ''} |")
    if not rows:
        lines.append("| - | - | no measured videos yet | - | - |")
    lines += ["", "## By theme", "",
              "Few videos per theme: read as hints, not proof.", "",
              "| Platform | Age | Theme | Before | Experiment |", "|---|---|---|---|---|"]
    for r in rows:
        for theme, angles in THEMES.items():
            old, new = ([e for e in side if e["traits"].get("angle") in angles]
                        for side in (r["old"], r["new"]))
            lines.append(f"| {r['platform']} ({r['source'].replace('_', ' ')}) | {r['age']} days | "
                         f"{theme} | {_middle(old)} | {_middle(new)} |")
    if done:
        lines += ["", "## Videos", "", "| # | Date | Type | Opening | Title | Voice | Script by |",
                  "|---|---|---|---|---|---|---|"]
        lines += [f"| {n} | {v['date']} | {v.get('angle', '')} | {v.get('hook_style', '')} | "
                  f"{v.get('title', '').replace('|', '/')} | {v.get('voice', '')} | "
                  f"{v.get('writer', '')} |" for n, v in enumerate(done, 1)]
    lines += ["", "## What this can't tell you", "",
              "- This compares before with after. Holidays and channel growth change views too, "
              "and several things change at once, so a better result doesn't prove which change "
              "caused it.",
              "- SOVEN has no record of Claude writing any script from Dec 18 to 24, so many "
              "earlier videos were probably written by its backup AI.",
              "- Backup-voice videos are listed but not compared.", ""]
    text = "\n".join(lines)
    path.write_text(text, encoding="utf-8")
    return text

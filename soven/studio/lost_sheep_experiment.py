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

from collections import Counter
from datetime import date as date_type, timedelta
from math import ceil
from pathlib import Path
from statistics import median

from soven.learning import analyze, collect, store
from soven.learning.store import PENDING, READY

ENABLED = False           # ended 2026-12-28 by the owner: Shorts became shorter
TAG = "content-14d"
DAYS = 14                 # posting days
COMPLETE = 0.8            # share of the videos that must be measured for a final verdict
MAX_DAYS = 21             # stop here even if days were missed
# The result that decides, fixed before the start: YouTube Analytics' views on
# the day of posting and the 2 calendar days after it. That is not exactly 48
# hours, but both sides are measured the same way and posted at the same hours.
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
    # Everything posted that day, videos made by hand too.
    taken = {v.get("angle") for v in videos if v.get("date") == day.isoformat()}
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


def overdue(source: str, age: int, posted: str, today) -> bool:
    """No number for this age can still arrive (the collector's own limits)."""

    if today is None:
        return False
    day = date_type.fromisoformat(posted[:10])
    if source == "youtube_analytics":
        return today >= day + timedelta(
            days=age + collect.ANALYTICS_LAG_DAYS + collect.ANALYTICS_GIVE_UP_DAYS)
    return today > day + timedelta(days=ceil(age + collect.TOLERANCE.get(age, 2.0)))


def unmeasured(videos: list, measured: list, platform: str, source: str, age: int,
               today) -> tuple[int, int]:
    """(still to come, never came): the experiment's posts on this platform
    that have no measurement record at this age at all. A record only appears
    with a video's first numbers, so the newest posts have none."""

    seen = {e["video"] for e in measured}
    missing = [v for v in tagged(videos) if v["id"] not in seen and v.get("voice") != "backup"
               and ((v.get("posts") or {}).get(platform) or v.get(f"{platform}_id"))
               and not (platform == "youtube" and v.get("youtube_at"))]
    coming = sum(not overdue(source, age, v["date"], today) for v in missing)
    return coming, len(missing) - coming


def results(evaluations: list, videos=(), today=None) -> list[dict]:
    """Experiment against the videos before it, per platform, source and age.
    Backup-voice videos are left out: another narrator is another change."""

    trait = f"exp:{TAG}"
    # A Short YouTube got days later was posted under other conditions, and a
    # late one must not change a finished comparison.
    late = {v["id"] for v in videos if v.get("youtube_at")}
    shorts = [e for e in evaluations if e["format"] == "short"
              and not (e.get("platform") == "youtube" and e["video"] in late)]
    starts = [e["published_at"] for e in shorts if e["traits"].get(trait)
              and e.get("published_at")]
    start = min(starts, default="9999")
    out = []
    for key in analyze.groups(shorts):
        mine = [e for e in shorts if analyze.group_key(e) == key
                and e["traits"].get("voice") != "backup"]
        ready = [e for e in mine if e["state"] == READY]
        planned = [e for e in mine if e["traits"].get(trait)]
        new = [e for e in ready if e["traits"].get(trait)]
        old = [e for e in ready if not e["traits"].get(trait) and e["published_at"] < start]
        result = compare([analyze._log(_views(e)) for e in new],
                         [analyze._log(_views(e)) for e in old])
        coming, never = unmeasured(videos, planned, *key[:2], key[3], today)
        out.append({"platform": key[0], "source": key[1], "age": key[3], "new": new, "old": old,
                    "result": result, "planned": len(planned) + coming + never,
                    "pending": coming + sum(
                        e["state"] == PENDING and not (e.get("published_at") and overdue(
                            key[1], key[3], e["published_at"], today)) for e in planned)})
    return out


def compare(new: list, old: list) -> dict:
    """The learning system's comparison, asked twice: the whole verdict must
    also hold without the experiment's most extreme video."""

    result = analyze.compare(new, old)
    if result.get("verdict") in ("better", "worse"):
        fewer = sorted(new)[:-1] if result["verdict"] == "better" else sorted(new)[1:]
        if analyze.compare(fewer, old).get("verdict") != result["verdict"]:
            result = {**result, "verdict": "no clear difference"}
    return result


def verdict(row: dict, posting: bool) -> str:
    """Final only when posting has ended, nothing is still being measured,
    and enough of the videos were measured."""

    result, share = row["result"], len(row["new"]) / max(1, row["planned"])
    if result["state"] != READY:
        return f"too early ({len(row['new'])} measured)"
    text = f"{result['verdict']}, {result['lift'] * 100:+.0f}%"
    if posting:
        return f"so far: {text}"
    if row["pending"]:
        return f"waiting for {row['pending']} more; so far: {text}"
    if share < COMPLETE:
        return f"incomplete ({len(row['new'])} of {row['planned']} measured): {text}"
    return f"final: {text}"


def _frozen(rows: list, posting: bool, path: Path, now) -> dict:
    """{platform/source/age: [before, experiment, verdict]}: a final verdict
    stays as it was on the day it was reached. Numbers can still trickle in
    after that, and a result that keeps moving isn't final."""

    kept = store.read_json(path)
    fresh = {}
    for r in rows:
        key, words = f"{r['platform']}/{r['source']}/{r['age']}", verdict(r, posting)
        if key not in kept and words.startswith("final"):
            fresh[key] = [_middle(r["old"]), _middle(r["new"]),
                          f"{words} (fixed on {now:%Y-%m-%d})"]
    if fresh:
        kept = {**kept, **fresh}
        store.write_json(path, kept)
    return kept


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
             f"{analyze.MIN_GROUP}+ videos on each side, and must hold without the experiment's "
             f"most extreme video. The result that counts is YouTube Analytics at {MAIN[2]} days (the day of posting and the {MAIN[2]} "
             "calendar days after it); the "
             "others are cross-checks, because with this many rows one can look good by "
             "luck.", "",
             "| Platform | Age | Before | Experiment | Verdict |", "|---|---|---|---|---|"]
    rows = results(evaluations, videos, now.date())
    if done and not any((r["platform"], r["source"], r["age"]) == MAIN for r in rows):
        lines.append(f"| {MAIN[0]} ({MAIN[1].replace('_', ' ')}) | {MAIN[2]} days | - (0) | - (0) | "
                     "no numbers yet: nothing is decided without them **(main)** |")
    frozen = _frozen(rows, current, path.with_name("content-experiment-final.json"), now)
    for r in rows:
        key = f"{r['platform']}/{r['source']}/{r['age']}"
        old, new, words = frozen.get(key) or (_middle(r["old"]), _middle(r["new"]),
                                              verdict(r, current))
        lines.append(f"| {r['platform']} ({r['source'].replace('_', ' ')}) | {r['age']} days | "
                     f"{old} | {new} | {words}"
                     f"{' **(main)**' if (r['platform'], r['source'], r['age']) == MAIN else ''} |")
    if not rows and not done:
        lines.append("| - | - | no measured videos yet | - | - |")
    direct = sum(1 for v in done if v.get("tiktok_publish_id"))
    if direct:
        lines += ["", f"{direct} videos went straight to TikTok: they count as posted, but TikTok "
                  "didn't confirm them here and their views can't be measured."]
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
        planned = Counter(theme_of(PLAN[n % len(PLAN)][0]) for n in range(len(done)))
        posted = Counter(theme_of(v.get("angle", "")) for v in done)
        lines += ["", "## Planned and posted", "", "| Theme | Planned | Posted |", "|---|---|---|"]
        lines += [f"| {theme} | {planned[theme]} | {posted[theme]} |" for theme in THEMES]
        asked = sum(v.get("hook_style") == "question" for v in done)
        lines += [f"| Question openings asked for | "
                  f"{sum(PLAN[n % len(PLAN)][1] == 'question' for n in range(len(done)))} | "
                  f"{asked} |"]
        lines += ["", "## Videos", "", "| # | Date | Type | Opening | Title | Voice | Script by |",
                  "|---|---|---|---|---|---|---|"]
        lines += [f"| {n} | {v['date']} | {v.get('angle', '')} | {v.get('hook_style', '')} | "
                  f"{v.get('title', '').replace('|', '/')} | {v.get('voice', '')} | "
                  f"{v.get('writer', '')} |" for n, v in enumerate(done, 1)]
    lines += ["", "## What this can't tell you", "",
              "- This compares before with after. Holidays and channel growth change views too, "
              "and several things change at once, so a better result doesn't prove which change "
              "caused it.",
              "- Videos from before the experiment don't record which AI wrote them, so a "
              "change of writer can't be ruled out.",
              "- The opening is the kind the writer was asked for; nothing checks that it is.",
              "- Backup-voice videos are listed but not compared.", ""]
    text = "\n".join(lines)
    path.write_text(text, encoding="utf-8")
    return text

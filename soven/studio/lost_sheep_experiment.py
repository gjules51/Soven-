"""
Lost Sheep Vision only: the 14-video content experiment the owner approved
on 2026-12-26 (one Short a day, so 14 days; missed days are made up).

    question   do Scripture, prayer and practical teaching, with fewer
               question openings and better-told saint stories, get more
               views than what the channel posted before?
    plan       PLAN below: one subject type and opening per video
    tag        each video's history line carries {"experiments": {TAG: "yes"}}.
               The experiment's day is counted from those lines, so nothing
               else has to be remembered between runs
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
MAX_DAYS = 21                               # stop here even if days were missed
CREDITS_RESET = date_type(2027, 1, 16)      # one Short a day and no long videos before this

# (subject type, opening). 9 teaching, 3 saints, 2 Church Fathers;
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
# If a subject fails, the next one tried is of the same theme.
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


def slot(videos: list[dict], day: date_type) -> dict | None:
    """Today's place in the plan, or None when the experiment isn't running."""

    done = tagged(videos)
    if not ENABLED or len(done) >= len(PLAN):
        return None
    if done and day > date_type.fromisoformat(done[0]["date"]) + timedelta(days=MAX_DAYS - 1):
        return None
    angle, hook = PLAN[len(done)]
    same = [a for a in THEMES[theme_of(angle)] if a != angle]
    return {"number": len(done) + 1, "angle": angle, "hook_style": hook,
            "pillars": ([angle] + same + [THEMES[theme_of(angle)][0]] * 2)[:3]}


def saving_credits(day: date_type) -> bool:
    return day < CREDITS_RESET


def daily_limit(target: int, videos: list[dict], day: date_type) -> tuple[int, str]:
    """(videos today, why), "" when nothing limits it."""

    if saving_credits(day):
        return min(target, 1), f"one a day until voice credits reset on {CREDITS_RESET}"
    if slot(videos, day):
        return min(target, 1), "one a day during the content experiment"
    return target, ""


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
    current = slot(videos, now.date())
    status = ("Not started: it begins with the next daily run." if not done and current else
              f"Running: {len(done)} of {len(PLAN)} videos posted since {done[0]['date']}."
              if current else
              f"Ended: {len(done)} of {len(PLAN)} videos posted." if done else "Switched off.")
    lines = ["# Lost Sheep Vision: 14-day content experiment", "",
             f"Updated {now:%Y-%m-%d %H:%M} UTC. {status}", "",
             "Typical views (median), with the number of videos measured in brackets. Each "
             "platform is compared only with itself. A verdict needs "
             f"{analyze.MIN_GROUP}+ videos on each side and must hold without its most "
             "extreme video.", "",
             "| Platform | Age | Before | Experiment | Verdict |", "|---|---|---|---|---|"]
    rows = results(evaluations)
    for r in rows:
        lines.append(f"| {r['platform']} ({r['source'].replace('_', ' ')}) | {r['age']} days | "
                     f"{_middle(r['old'])} | {_middle(r['new'])} | "
                     f"{verdict(r, current is None)} |")
    if not rows:
        lines.append("| - | - | no measured videos yet | - | - |")
    lines += ["", "## By theme", "",
              "Too few videos per theme to prove anything on their own: read as hints.", "",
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
              "- The channel also went from five videos a day to one, and holidays and channel "
              "growth change views too. A better result isn't proof that the subjects caused it.",
              "- SOVEN has no record of Claude writing any script from Dec 18 to 24, so many "
              "earlier videos were probably written by its backup AI.",
              "- Backup-voice videos are listed but not compared.", ""]
    text = "\n".join(lines)
    path.write_text(text, encoding="utf-8")
    return text

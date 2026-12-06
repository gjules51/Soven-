"""
Streamer clips: learn from each post's results.

Every clip that goes out is written to stats/clips.jsonl (streamer, game,
kind of clip, length, hook, kind of hook, hour, Buffer post ids). Before
picking the next clips, the views, average watch time and
likes/comments/shares/saves of the last 30 days are read from Buffer (TikTok,
Instagram and YouTube) and each post gets a score: how many people it
reached and, counting most, how much of it they watched.

That is used three ways:
    picking   candidates get a bonus or penalty for what has done well or
              badly (game, streamer, talking vs gameplay, length); one clip a
              day stays an experiment, so it keeps finding new winners
    hooks     the hook writer sees the hooks that held people and the ones
              that lost them, and gets a kind of hook to use (the best ones
              so far plus one to try)
    report    stats/clips-report.md: best and worst posts, what works, and
              whether views are going up

Buffer refreshes stats about once a day, so learning starts after 1-2 days
and changes the picks once MIN_POSTS posts have stats.
"""

import json
import math
from datetime import datetime, timezone
from pathlib import Path

from soven.content import performance

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HISTORY = PROJECT_ROOT / "stats" / "clips.jsonl"
REPORT = PROJECT_ROOT / "stats" / "clips-report.md"

MIN_POSTS = 6      # below this, too little data to change anything
SHRINK = 3         # a group needs this many posts before it counts fully
MAX_EFFECT = 1.6   # one learned trait can at most boost/cut a pick this much

HOOK_STYLES = {
    "tease": "make people wait for the payoff (e.g. 'Wait for it...')",
    "question": "ask a short question the clip answers",
    "reaction": "point at the streamer's reaction",
    "bold claim": "a bold but true claim about what happens",
    "stakes": "say what's at stake or how rare this is",
}

FEATURES = {
    "game": "Games / categories",
    "streamer": "Streamers",
    "kind": "Talking vs gameplay clips",
    "length": "Clip length",
    "platform": "Where the clip came from",
    "origin": "Found via (trending streamer / trending game)",
    "layout": "Layout",
    "hook_style": "Kinds of hook",
    "hour": "Posting hour (UTC)",
}


def length_bucket(seconds: float) -> str:
    if seconds < 20:
        return "under 20s"
    if seconds < 35:
        return "20-35s"
    return "35s+"


def traits(clip, kind: str) -> dict:
    """The traits learning compares, for a clip about to be picked."""

    return {"game": clip.game or "", "streamer": clip.broadcaster_login.lower(),
            "kind": kind, "length": length_bucket(min(clip.seconds, 61)),
            "platform": clip.platform, "origin": getattr(clip, "origin", "") or "streamer"}


# Traits that change which clips get picked (the rest are only reported).
PICK_KEYS = ("game", "streamer", "kind", "length", "platform", "origin")


# ---------- history ----------

def record(entry: dict, path=HISTORY) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def entry_for(clip, kind: str, hook: str, hook_style: str, seconds: float,
              due_at: str | None, results: dict, layout: str,
              day: str | None = None) -> dict:
    when = due_at or datetime.now(timezone.utc).isoformat()
    return {
        "id": clip.id, "date": when[:10], "hour": when[11:13],
        # the operating day it was made for (a late post can go live after
        # midnight UTC but still counts toward that day's target)
        "day": day or when[:10],
        **traits(clip, kind),
        "name": clip.broadcaster, "clip_views": clip.views,
        "title": clip.title, "hook": hook, "hook_style": hook_style,
        "seconds": round(seconds, 1), "layout": layout,
        "posts": {s: p for s, p in results.items() if not str(p).startswith("error")},
        # performance.score / _describe expect these
        "angle": kind,
    }


# ---------- learning ----------

class Learned:
    """What the results so far say. Empty (changes nothing) without data.

    Each channel learns on its own: features (what is compared),
    pick_keys (which of them change the picks) and hook_styles are the
    channel's own; the defaults are the streamer clips account's."""

    def __init__(self, scored: list[dict], features=None, pick_keys=None,
                 hook_styles=None):
        self.scored = scored
        self.features = features or FEATURES
        self.pick_keys = tuple(pick_keys or PICK_KEYS)
        self.hook_styles = hook_styles or HOOK_STYLES
        self.ready = len(scored) >= MIN_POSTS
        self.effects = {name: self._effects(name) for name in self.features}

    def _effects(self, key: str) -> dict:
        """Multiplier per value of a trait: how its posts scored against the
        average, pulled toward 1 while there are few of them."""

        if not self.scored:
            return {}
        overall = sum(v["score"] for v in self.scored) / len(self.scored) or 1e-9
        groups = {}
        for video in self.scored:
            if video.get(key):
                groups.setdefault(str(video[key]), []).append(video["score"])
        effects = {}
        for value, scores in groups.items():
            ratio = (sum(scores) / len(scores)) / overall
            weight = len(scores) / (len(scores) + SHRINK)
            effect = 1 + (ratio - 1) * weight
            effects[value] = max(1 / MAX_EFFECT, min(MAX_EFFECT, effect))
        return effects

    def multiplier(self, clip_traits: dict) -> float:
        if not self.ready:
            return 1.0
        result = 1.0
        for key in self.pick_keys:
            result *= self.effects.get(key, {}).get(str(clip_traits.get(key, "")), 1.0)
        return result

    def hook_note(self) -> str:
        if not self.ready:
            return ""
        best, worst = self.scored[:3], self.scored[-3:]

        def line(video):
            kept = (f", watched {video['retention']:.0%}"
                    if video.get("retention") is not None else "")
            return f'- "{video["hook"]}" ({video["views"]} views{kept})'

        return "\n".join([
            "Hooks that kept people watching on this account:",
            *map(line, best),
            "Hooks that lost people:",
            *map(line, worst),
            "Write in the spirit of the first ones; never copy an old hook.",
        ])

    def hook_style(self, index: int, count: int, day) -> str:
        """Kind of hook for today's clip number index: the best kinds so far,
        and the last clip of the day tries the least-tested kind."""

        names = list(self.hook_styles)
        shift = (day.toordinal() + index) % len(names)
        if not self.ready:
            return names[shift]
        averages = {k: v for k, v in self.effects.get("hook_style", {}).items()
                    if k in self.hook_styles}
        best = sorted(averages, key=lambda k: -averages[k])
        if (count > 1 and index == count - 1) or not best:  # the experiment slot
            tried = {n: sum(1 for v in self.scored if v.get("hook_style") == n)
                     for n in names}
            return min(names, key=lambda n: (tried[n], (names.index(n) - shift) % len(names)))
        return best[index % min(2, len(best))]


def plan_volume(scored: list[dict], low: int, high: int) -> tuple[int, str]:
    """How many posts a day, between low and high: start at low, go up while
    views per post hold up as volume grows, back down when they slip (more
    posts that each do worse is not growth)."""

    if high <= low:
        return low, "fixed target"
    window = max(low * 2, 6)
    if len(scored) < window * 2:
        return low, f"starting at {low} until {window * 2} posts have stats"
    by_date = sorted(scored, key=lambda v: (v.get("date", ""), v.get("hour", "")))
    recent, earlier = by_date[-window:], by_date[-2 * window:-window]
    avg = lambda vs: sum(v["views"] for v in vs) / len(vs)  # noqa: E731
    ratio = avg(recent) / max(avg(earlier), 1)
    share = min(1.0, max(0.0, (ratio - 0.9) / 0.2))  # 0.9x -> low, 1.1x -> high
    count = low + round((high - low) * share)
    return count, (f"views per post {ratio:.2f}x the {window} posts before "
                   f"-> {count} a day")


def learn(poster, path=HISTORY) -> Learned:
    videos = performance.load_history(path)
    scored = performance.score(videos, performance.fetch_metrics(poster)) if videos else []
    learned = Learned(scored)
    print(f"Learning from {len(scored)} clips with stats"
          + ("" if learned.ready else f" (picks change once {MIN_POSTS} have stats)"))
    return learned


def rank(candidates: list, count: int, learned: Learned, kind_of) -> list:
    """Order the day's candidates. Without data: most-viewed first. With
    data: views times what has worked, and the last slot is an experiment
    (the best candidate whose game hasn't been tried yet, if any)."""

    def expected(clip):
        return math.log10(clip.views + 1) * learned.multiplier(traits(clip, kind_of(clip)))

    ordered = sorted(candidates, key=lambda c: (-expected(c), -c.views))
    if not learned.ready or count < 2 or len(ordered) <= count:
        return ordered[:count]
    picks = ordered[:count - 1]
    known = learned.effects["game"]
    fresh = [c for c in ordered[count - 1:] if (c.game or "") not in known]
    picks.append(fresh[0] if fresh else ordered[count - 1])
    return picks


# ---------- report ----------

def report(learned: Learned, path=REPORT, title="Streamer clips: what's working",
           platforms="TikTok + Instagram + YouTube", extra=()) -> str:
    scored = learned.scored
    lines = [f"# {title}", "",
             f"Updated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from "
             f"{len(scored)} posts with stats ({platforms}, "
             "last 30 days, from Buffer).", "", *extra]
    if not scored:
        lines.append("No stats yet: Buffer refreshes them about once a day.")
    else:
        by_date = sorted(scored, key=lambda v: (v.get("date", ""), v.get("hour", "")))
        recent, earlier = by_date[-7:], by_date[-14:-7]
        avg = lambda vs: sum(v["views"] for v in vs) / len(vs)  # noqa: E731
        lines.append(f"**Average views, last {len(recent)} posts: {avg(recent):,.0f}**"
                     + (f" (the {len(earlier)} before: {avg(earlier):,.0f})" if earlier else ""))
        lines += ["", "## Best posts", "",
                  "| Views | Watched | Who / format | Subject | Hook |",
                  "|---|---|---|---|---|"]
        for v in scored[:5]:
            kept = f"{v['retention']:.0%}" if v.get("retention") is not None else "?"
            who = v.get("name") or v.get("streamer") or v.get("angle", "")
            subject = v.get("game") or v.get("title", "")
            lines.append(f"| {v['views']:,} | {kept} | {who} | {subject} | {v['hook']} |")
        lines += ["", "## What works (1.00 = average)", ""]
        for key, label in learned.features.items():
            effects = learned.effects.get(key) or {}
            if len(effects) > 1:
                ranked = sorted(effects.items(), key=lambda kv: -kv[1])
                lines.append(f"- **{label}:** " + ", ".join(
                    f"{name} {value:.2f}" for name, value in ranked[:6]))
        if not learned.ready:
            lines += ["", f"Picks start following this once {MIN_POSTS} posts have stats."]
    text = "\n".join(lines) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text

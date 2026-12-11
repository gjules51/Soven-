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
from datetime import date, datetime, timezone
from pathlib import Path

from soven.content import performance

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HISTORY = PROJECT_ROOT / "stats" / "clips.jsonl"
REPORT = PROJECT_ROOT / "stats" / "clips-report.md"

MIN_POSTS = 6      # below this, too little data to change anything
SHRINK = 3         # a group needs this many posts before it counts fully
MAX_EFFECT = 1.6   # one learned trait can at most boost/cut a pick this much
HALF_LIFE_DAYS = 3  # follow the trend: a post's weight halves every 3 days
TREND_BOOST = 1.5  # a fresh clip from a streamer whose posts are getting views
NICHE_BOOST = 1.3  # a clip from one of the account's core streamers (clips.NICHE)
CLEAR = 1.10       # the account's own result counts as a clear winner from here;
                   # below it, the proven recipe is used (soven/content/recipes.py)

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

def recency(video: dict, today=None) -> float:
    """Weight of a post in learning: recent results count more, so picks
    follow what is working now (half-life HALF_LIFE_DAYS)."""

    day = video.get("day") or video.get("date") or ""
    try:
        posted = date.fromisoformat(day[:10])
    except ValueError:
        return 1.0
    age = max(0, ((today or datetime.now(timezone.utc).date()) - posted).days)
    return 0.5 ** (age / HALF_LIFE_DAYS)


class Learned:
    """What the results so far say. Empty (changes nothing) without data.

    Each channel learns on its own: features (what is compared),
    pick_keys (which of them change the picks) and hook_styles are the
    channel's own; the defaults are the streamer clips account's. Where
    the account's own results show no clear winner for a trait, the channel's
    proven recipe (soven/content/recipes.py) is followed instead."""

    def __init__(self, scored: list[dict], features=None, pick_keys=None,
                 hook_styles=None, channel="averageklips"):
        from soven.content import recipes

        self.scored = scored
        self.channel = channel
        self.recipe = recipes.recipe(channel)
        self.competitor_note = ""
        try:  # what bigger channels like this one do (soven/studio/competitors.py)
            from soven.studio import competitors
            self.competitor_note = competitors.writer_note(channel)
            bucket = competitors.length_bucket_of(channel)
            lengths = self.recipe.get("prefer", {}).get("length")
            if bucket and lengths and bucket in lengths:
                self.recipe = {**self.recipe, "prefer": {
                    **self.recipe["prefer"],
                    "length": {b: (1.2 if b == bucket else 0.9) for b in lengths}}}
        except Exception:
            pass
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
        weights = [recency(v) for v in self.scored]
        overall = (sum(w * v["score"] for w, v in zip(weights, self.scored))
                   / max(sum(weights), 1e-9)) or 1e-9
        groups = {}
        for w, video in zip(weights, self.scored):
            if video.get(key):
                groups.setdefault(str(video[key]), []).append((w, video["score"]))
        effects = {}
        for value, pairs in groups.items():
            total = sum(w for w, _ in pairs)
            ratio = (sum(w * s for w, s in pairs) / max(total, 1e-9)) / overall
            weight = total / (total + SHRINK)
            effect = 1 + (ratio - 1) * weight
            effects[value] = max(1 / MAX_EFFECT, min(MAX_EFFECT, effect))
        return effects

    def clear(self, key: str) -> bool:
        """Do this account's own results show a clear winner for the trait?"""

        effects = self.effects.get(key) or {}
        return self.ready and bool(effects) and max(effects.values()) >= CLEAR

    def multiplier(self, clip_traits: dict) -> float:
        """Own results where they're clear; the proven recipe where not."""

        from soven.content.recipes import RECIPE_MAX

        result = 1.0
        prefer = self.recipe.get("prefer", {})
        for key in self.pick_keys:
            value = str(clip_traits.get(key, ""))
            if self.clear(key):
                result *= self.effects[key].get(value, 1.0)
            elif key in prefer:
                result *= max(1 / RECIPE_MAX, min(RECIPE_MAX, prefer[key].get(value, 1.0)))
        return result

    def recipe_keys(self) -> list[str]:
        """Traits currently following the recipe (no clear own winner)."""

        return [k for k in self.recipe.get("prefer", {})
                if k in self.pick_keys and not self.clear(k)] + \
            ([] if self.clear("hook_style") else ["hook_style"])

    def hook_note(self) -> str:
        rules = "\n\n".join(n for n in (self.recipe.get("hook_rules", ""),
                                          self.competitor_note) if n)
        if not self.ready:
            return rules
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
            *([rules] if rules else []),
        ])

    def hook_style(self, index: int, count: int, day) -> str:
        """Kind of hook for today's clip number index: the best kinds so far,
        and the last clip of the day tries the least-tested kind."""

        names = list(self.hook_styles)
        shift = (day.toordinal() + index) % len(names)
        proven = [n for n in self.recipe.get("hook_styles", []) if n in self.hook_styles]
        experiment = count > 1 and index == count - 1
        if not self.clear("hook_style") and proven and not experiment:
            return proven[(day.toordinal() + index) % len(proven)]
        if not self.ready:
            return names[shift]
        averages = {k: v for k, v in self.effects.get("hook_style", {}).items()
                    if k in self.hook_styles}
        best = sorted(averages, key=lambda k: -averages[k])
        if experiment or not best:  # the experiment slot
            tried = {n: sum(1 for v in self.scored if v.get("hook_style") == n)
                     for n in names}
            return min(names, key=lambda n: (tried[n], (names.index(n) - shift) % len(names)))
        return best[index % min(2, len(best))]


def learn(poster, path=HISTORY) -> Learned:
    videos = performance.load_history(path)
    scored = performance.score(videos, performance.fetch_metrics(poster)) if videos else []
    learned = Learned(scored)
    print(f"Learning from {len(scored)} clips with stats"
          + ("" if learned.ready else f" (picks change once {MIN_POSTS} have stats)"))
    return learned


def rank(candidates: list, count: int, learned: Learned, kind_of) -> list:
    """Order the day's candidates. Without data: fastest-spreading first
    (views per day). With data: that times what has worked, and the last slot is an experiment
    (the best candidate whose game hasn't been tried yet, if any)."""

    def expected(clip):
        boost = (TREND_BOOST if getattr(clip, "trend", False) else 1.0) \
            * (NICHE_BOOST if getattr(clip, "niche", False) else 1.0)
        # how fast it is gaining views now (views per day), not total views
        heat = clip.heat() if hasattr(clip, "heat") else clip.views
        return math.log10(heat + 1) * learned.multiplier(traits(clip, kind_of(clip))) * boost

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

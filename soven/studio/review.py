"""
SOVEN Studio: the end-of-day review.

Volume always stays at the top of each channel's range: views decide WHAT
gets made, not how much. Once a day, after the posting window closes, each
channel looks at the posts of the last few days that have had time to
collect views and follows what is getting them:

    - views per post, per platform (TikTok, Instagram, YouTube via Buffer)
    - the best and worst posts
    - what is trending up: the formats, kinds of opening and lengths whose
      posts beat the channel's average

The winners are saved to stats/ops/<channel>-focus.json, and both channels'
picks and openings lean on recent results more than old ones
(soven/content/clip_learning.py).
Written to stats/ops/<channel>-review.md (newest first).

    python -m soven.studio.review                 # both channels
    python -m soven.studio.review averageklips
"""

import json
import os
import sys
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.studio.core import OPS_DIR, env_int

REVIEWS_KEPT = 30
TREND_DAYS = 3      # the days reviewed (the day that just ended is too fresh)
WINNER = 1.25       # a group whose posts beat the channel average by this much
FOCUS_STREAMERS = 8

CHANNELS = {
    # channel: (history file, min env, max env, defaults, Buffer key env)
    "averageklips": ("averageklips/videos.jsonl", "AVERAGEKLIPS_DAILY_MIN",
                     "AVERAGEKLIPS_DAILY_MAX", (5, 5), "BUFFER_CLIPS_API_KEY"),
    "lost-sheep": ("videos.jsonl", "LOST_SHEEP_DAILY_MIN", "LOST_SHEEP_DAILY_MAX", (5, 5),
                   "BUFFER_API_KEY"),
}


def focus_file(channel: str, folder=OPS_DIR) -> Path:
    return Path(folder) / f"{channel}-focus.json"


def bounds(channel: str) -> tuple[int, int]:
    _, low_env, high_env, (low, high), _ = CHANNELS[channel]
    low = env_int(low_env, low)
    return low, max(low, env_int(high_env, high))


def full_volume(channel: str, low: int, high: int) -> tuple[int, str]:
    """Every day at the top of the range: views steer what is made."""

    return high, f"full volume, {high} a day; views steer what gets made"


def load_focus(channel: str, folder=OPS_DIR) -> dict:
    try:
        return json.loads(focus_file(channel, folder).read_text())
    except (OSError, ValueError):
        return {}


def entry_day(entry: dict) -> str:
    return entry.get("day") or entry.get("date") or ""


def views_of(entry: dict, metrics: dict) -> tuple[int, dict]:
    """Total Buffer views of one post, and views per service."""

    per = {}
    for service, post_id in (entry.get("posts") or {}).items():
        stats = metrics.get(post_id)
        if stats is not None:
            per[service] = int(stats.get("views") or 0)
    return sum(per.values()), per


TRAITS = {
    "averageklips": [("angle", "Formats"), ("hook_style", "Opening kinds"), ("length", "Lengths")],
    "lost-sheep": [("angle", "Formats"), ("hook_style", "Opening kinds"), ("length", "Lengths")],
}


def trends(channel: str, history: list[dict], metrics: dict, days: list[str]) -> tuple[dict, float]:
    """{trait: [(value, views per post, posts)]} for groups beating the
    channel's average over `days`, best first; and that average."""

    rows = []
    for entry in history:
        if entry_day(entry) in days:
            total, per = views_of(entry, metrics)
            if per:
                rows.append((total, entry))
    if not rows:
        return {}, 0.0
    average = sum(t for t, _ in rows) / len(rows)
    found = {}
    for key, _label in TRAITS[channel]:
        groups = {}
        for total, entry in rows:
            value = entry.get(key)
            if key == "streamer" and value:
                value = f"{entry.get('platform') or 'twitch'}:{str(value).lower()}"
            if value:
                groups.setdefault(str(value), []).append(total)
        winners = [(v, sum(t) / len(t), len(t)) for v, t in groups.items()
                   if sum(t) / len(t) >= average * WINNER]
        found[key] = sorted(winners, key=lambda w: -w[1])
    return found, average


def platform_table(history: list[dict], metrics: dict, day_list: list[str]) -> list[str]:
    lines = ["| Day | Posts | " + " | ".join(("TikTok", "Instagram", "YouTube")) + " |",
             "|---|---|---|---|---|"]
    for day in day_list:
        entries = [e for e in history if entry_day(e) == day]
        if not entries:
            continue
        cells = []
        for service in ("tiktok", "instagram", "youtube"):
            values = [metrics[e["posts"][service]].get("views") or 0 for e in entries
                      if service in (e.get("posts") or {}) and e["posts"][service] in metrics]
            cells.append(f"{sum(values):,} views / {len(values)} posts" if values else "-")
        lines.append(f"| {day} | {len(entries)} | " + " | ".join(cells) + " |")
    return lines


def best_and_worst(history: list[dict], metrics: dict, day_list: list[str]) -> list[str]:
    rows = []
    for entry in history:
        if entry_day(entry) in day_list:
            total, per = views_of(entry, metrics)
            if per:
                rows.append((total, entry))
    if not rows:
        return []
    rows.sort(key=lambda r: -r[0])
    describe = lambda e: (e.get("name") or e.get("streamer") or e.get("angle") or "")  # noqa: E731
    out = ["", "Best:"]
    out += [f"- {t:,} views: {describe(e)} - \"{e.get('hook', '')}\"" for t, e in rows[:3]]
    if len(rows) > 3:
        out += ["", "Worst:"]
        out += [f"- {t:,} views: {describe(e)} - \"{e.get('hook', '')}\"" for t, e in rows[-3:]]
    return out


def review(channel: str, history: list[dict], metrics: dict, today: date_type,
           folder=OPS_DIR) -> dict:
    """Review the channel and save what to follow tomorrow. `today` is the
    day that just ended (UTC); the TREND_DAYS before it are judged."""

    low, high = bounds(channel)
    target, _ = full_volume(channel, low, high)
    mix = []
    if channel == "lost-sheep":
        from soven.studio import lost_sheep_experiment
        mix = lost_sheep_experiment.slots(history, today + timedelta(days=1), target)
    judged = [(today - timedelta(days=n)).isoformat() for n in range(1, TREND_DAYS + 1)]
    found, average = trends(channel, history, metrics, judged)
    tomorrow = (today + timedelta(days=1)).isoformat()
    streamers = [{"platform": v.split(":", 1)[0], "login": v.split(":", 1)[1],
                  "views": round(avg)} for v, avg, _ in found.get("streamer", [])[:FOCUS_STREAMERS]]
    focus = {"for": tomorrow, "judged": judged, "average": round(average),
             "streamers": streamers,
             **{key: [v for v, _, _ in found.get(key, [])] for key, _ in TRAITS[channel]
                if key != "streamer"}}
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    focus_file(channel, folder).write_text(json.dumps(focus, indent=1) + "\n")

    following = []
    for key, label in TRAITS[channel]:
        winners = found.get(key) or []
        if winners:
            following.append(f"- **{label}:** " + ", ".join(
                f"{v.split(':', 1)[-1]} ({avg:,.0f} views a post, {n} post{'s' if n > 1 else ''})"
                for v, avg, n in winners[:6]))
    from soven.content import recipes
    recipe = recipes.recipe(channel)
    labels = dict(TRAITS[channel])
    no_winner = [k for k in list(recipe.get("prefer", {})) + ["hook_style"]
                 if not found.get(k)]
    if no_winner and recipe:
        parts = []
        for key in no_winner:
            liked = (recipe.get("hook_styles", []) if key == "hook_style" else
                     [v for v, m in recipe["prefer"][key].items() if m > 1])
            if liked:
                parts.append(f"{labels.get(key, key).lower()}: {', '.join(liked)}")
        if parts:
            following.append("- **No clear winner yet, so following the proven recipe** "
                             "(soven/content/recipes.py): " + "; ".join(parts))
    if not found and not following:
        following = ["- Nothing to follow yet: no stats for those days."]
    elif not following:
        following = ["- Nothing clearly beat the average yet; " + (
            "the research agent keeps rotating formats and subjects.")]
    if mix:
        following = ["- **Content experiment:** " + ", ".join(
            f"{m['angle']} ({m['hook_style']})" for m in mix)
            + ". The winners below are for information.", *following]
    shown = [(today - timedelta(days=n)).isoformat() for n in range(0, 7)]
    section = [f"## {today.isoformat()} (reviewed {datetime.now(timezone.utc):%H:%M} UTC)", "",
               f"**Tomorrow ({tomorrow}): {target} posts (full volume).** "
               f"Average over {judged[-1]}..{judged[0]}: {average:,.0f} views a post.", "",
               f"Following tomorrow (beat the average by {WINNER - 1:.0%} or more):", "",
               *following, "",
               "Views from Buffer (YouTube direct uploads aren't counted; Instagram "
               "sometimes reports 0 views through Buffer, so check the app for it).", "",
               *platform_table(history, metrics, shown), "",
               *competitors_lines(channel, folder),
               *best_and_worst(history, metrics, judged), ""]
    path = folder / f"{channel}-review.md"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    sections = [s for s in old.split("\n## ")[1:]]
    sections = [s for s in sections if not s.startswith(today.isoformat())]
    header = [f"# End-of-day review: {channel}", "",
              "Newest first. Each night the channel looks at which posts got views and "
              "follows what's working the next day, at full volume (soven/studio/review.py).", ""]
    body = "\n".join(section) + "".join("\n## " + s for s in sections[:REVIEWS_KEPT - 1])
    path.write_text("\n".join(header) + "\n" + body.rstrip() + "\n", encoding="utf-8")
    return {"channel": channel, "target": target, "focus": focus, "average": average}


def competitors_lines(channel: str, folder) -> list[str]:
    from soven.studio import competitors
    return competitors.report_lines(channel, folder)


def research_competitors(channel: str, history=None, metrics=None) -> dict | None:
    """Look at bigger videos like ours on YouTube (soven/studio/competitors.py)."""

    from soven.studio import competitors
    if not os.getenv("YOUTUBE_API_KEY"):
        print(f"[{channel}] YOUTUBE_API_KEY not set; skipping competitor research.")
        return None
    ours = []
    for entry in history or []:
        total, per = views_of(entry, metrics or {})
        if per:
            ours.append({"hook": entry.get("hook") or entry.get("title", ""), "views": total,
                         "day": entry_day(entry)})
    ours.sort(key=lambda o: o["day"], reverse=True)
    extra = {}
    if channel == "lost-sheep":  # compare YouTube with YouTube, and never with ourselves
        from soven.learning import store
        from soven.studio import lost_sheep_research
        ours = lost_sheep_research.own_youtube(store.ROOT / channel / "evaluations.json")
        extra["own_ids"] = {h["youtube_id"] for h in history or [] if h.get("youtube_id")}
    router = None
    if channel == "lost-sheep":  # Claude, and OpenAI when Claude can't
        backup = os.getenv("LOST_SHEEP_OPENAI_API_KEY") or ""
        if os.getenv("ANTHROPIC_API_KEY") or backup:
            from soven.studio.lost_sheep_ai import router as own_router
            router = own_router(backup)
    elif os.getenv("ANTHROPIC_API_KEY"):
        from soven.runtime import create_runtime
        router = create_runtime().router
    try:
        found = competitors.research(channel, competitors.YouTubeSearch(), ours, router, **extra)
    except Exception as error:
        print(f"[{channel}] competitor research failed: {error}")
        return None
    who = found.get(competitors.WHO[channel][0]) or []
    print(f"[{channel}] competitors: {len(found.get('top', []))} top Shorts, median "
          f"{found.get('median_views', 0):,} views, {found.get('median_seconds', '?')}s; "
          f"featuring: {', '.join(who[:6]) or '-'}")
    return found


def run(channel: str, today: date_type | None = None) -> dict | None:
    from soven.content import buffer_poster, performance
    from soven.studio.core import PROJECT_ROOT

    history_name, *_, key_env = CHANNELS[channel]
    key = os.getenv(key_env)
    if not key:
        print(f"[{channel}] {key_env} not set; skipping the review.")
        return None
    today = today or (datetime.now(timezone.utc) - timedelta(hours=6)).date()
    history = performance.load_history(PROJECT_ROOT / "stats" / history_name)
    metrics = performance.fetch_metrics(buffer_poster.BufferPoster(api_key=key))
    research_competitors(channel, history, metrics)
    result = review(channel, history, metrics, today)
    focus = result["focus"]
    print(f"[{channel}] tomorrow: {result['target']} posts; average {result['average']:,.0f} "
          f"views a post; following formats: "
          + (", ".join(focus.get("angle") or []) or "none yet"))
    return result


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    failed = 0
    for channel in (argv or list(CHANNELS)):
        try:
            run(channel)
        except Exception as error:
            failed += 1
            print(f"[{channel}] review failed: {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

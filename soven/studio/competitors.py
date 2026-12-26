"""
SOVEN Studio: competitor research. Learn from videos like ours that get
far more views.

Once a day (with the end-of-day review) each channel searches YouTube for
Shorts like its own from the last week, keeps the ones with the most views,
and works out what they have in common:

    hooks / titles   the wording patterns of the top videos, plus examples
    length           how long the top videos are
    hashtags         the tags they use most
    who / what       for Averageklips: the streamers in the big clips (their
                     fresh clips get looked up and ranked higher); for Lost
                     Sheep: the saints, stories and themes getting views

Saved to stats/ops/<channel>-competitors.json and used the next day: the
hook and script writers are shown the patterns and examples (never to copy
them word for word), the captions add the common hashtags, Averageklips
follows the streamers, and the preferred length follows the top videos.

TikTok and Instagram have no public search a program can use, so this reads
YouTube Shorts (YOUTUBE_API_KEY); about 600 quota units a channel a day.
The patterns are worked out by Claude (ANTHROPIC_API_KEY); without it, only
the numbers (length, hashtags, top titles) are saved.

    python -m soven.studio.competitors              # both channels
"""

import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from soven.studio import lost_sheep_research as lost_sheep_rules
from soven.studio.core import OPS_DIR

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
DAYS = 7            # how recent the videos must be
TOP = 25            # videos kept and studied
MIN_VIEWS = {"averageklips": 20_000, "lost-sheep": lost_sheep_rules.MIN_VIEWS}
MAX_SHORT_SECONDS = 180

SEARCHES = {
    "averageklips": ["stoicism", "marcus aurelius", "philosophy shorts", "mindset",
                     "warrior philosopher", "philosopher king", "musashi", "ancient leaders lessons"],
    "lost-sheep": lost_sheep_rules.SEARCHES,
}


def competitors_file(channel: str, folder=None) -> Path:
    return Path(folder or OPS_DIR) / f"{channel}-competitors.json"


def load(channel: str, folder=None) -> dict:
    try:
        return json.loads(competitors_file(channel, folder).read_text())
    except (OSError, ValueError):
        return {}


def usable(channel: str, folder=None) -> dict:
    """The findings a channel may act on. Lost Sheep's wait for the owner."""

    if channel == "lost-sheep":
        return lost_sheep_rules.usable(competitors_file(channel, folder))
    return load(channel, folder)


def seconds_of(duration: str) -> int:
    """ISO 8601 duration (PT1M5S) in seconds."""

    match = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration or "")
    if not match:
        return 0
    d, h, m, s = (int(x or 0) for x in match.groups())
    return ((d * 24 + h) * 60 + m) * 60 + s


def hashtags_of(*texts: str) -> list[str]:
    return [t.lower() for text in texts for t in re.findall(r"#(\w{2,30})", text or "")]


def english(snippet: dict) -> bool:
    """English videos only: the stated language when there is one, and no
    title mostly in another script."""

    stated = (snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or "").lower()
    if stated and not stated.startswith("en"):
        return False
    return not foreign_title(snippet.get("title", ""))


FOREIGN_SCRIPT = re.compile(r"[^\u0000-\u024F\u1E00-\u1EFF]")


def foreign_title(title: str) -> bool:
    """Mostly written in a non-Latin script."""

    letters = [ch for ch in title if ch.isalpha()]
    foreign = sum(1 for ch in letters if FOREIGN_SCRIPT.match(ch))
    return foreign >= 2 and foreign >= len(letters) / 3


class YouTubeSearch:
    def __init__(self, session=None, key=None):
        if session is None:
            import requests
            session = requests.Session()
        self.session = session
        self.key = key or os.environ["YOUTUBE_API_KEY"]

    def get(self, path: str, params: dict) -> list[dict]:
        response = self.session.get(f"{YOUTUBE_API}/{path}", params={**params, "key": self.key},
                                    timeout=30)
        if response.status_code >= 400:
            raise RuntimeError(f"YouTube {path}: HTTP {response.status_code} {response.text[:200]}")
        return response.json().get("items", [])

    def top_shorts(self, queries: list[str], days=DAYS, now=None) -> list[dict]:
        """The most-viewed short videos of the last `days` for the queries."""

        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ids = []
        for query in queries:
            for item in self.get("search", {
                    "part": "id", "q": query, "type": "video", "order": "viewCount",
                    "videoDuration": "short", "publishedAfter": since, "maxResults": 25,
                    "regionCode": "US", "relevanceLanguage": "en"}):
                video_id = (item.get("id") or {}).get("videoId")
                if video_id and video_id not in ids:
                    ids.append(video_id)
        videos = []
        for start in range(0, len(ids), 50):
            for item in self.get("videos", {"part": "snippet,statistics,contentDetails",
                                            "id": ",".join(ids[start:start + 50])}):
                snippet, stats = item.get("snippet") or {}, item.get("statistics") or {}
                seconds = seconds_of((item.get("contentDetails") or {}).get("duration", ""))
                if not seconds or seconds > MAX_SHORT_SECONDS or not english(snippet):
                    continue
                videos.append({
                    "id": item["id"], "title": snippet.get("title", ""),
                    "channel": snippet.get("channelTitle", ""),
                    "views": int(stats.get("viewCount") or 0),
                    "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                    "seconds": seconds, "published": snippet.get("publishedAt", ""),
                    "hashtags": hashtags_of(snippet.get("title", ""),
                                            snippet.get("description", ""))[:15],
                    "tags": (snippet.get("tags") or [])[:10],
                })
        videos.sort(key=lambda v: -v["views"])
        return videos


def numbers(videos: list[dict]) -> dict:
    """What the top videos have in common, without any AI: length and tags."""

    if not videos:
        return {}
    lengths = sorted(v["seconds"] for v in videos)
    tags = Counter(t for v in videos for t in set(v["hashtags"])
                   if t not in ("shorts", "short", "youtubeshorts", "viral", "fyp"))
    return {"median_seconds": lengths[len(lengths) // 2],
            "seconds_range": [lengths[len(lengths) // 4], lengths[(3 * len(lengths)) // 4]],
            "hashtags": [t for t, n in tags.most_common(8) if n >= 2],
            "median_views": sorted(v["views"] for v in videos)[len(videos) // 2]}


PROMPT = """You study short videos that get far more views than ours, so our channel can
do what they do. Our channel: {about}

Our recent posts and their views:
{ours}

Top short videos like ours from the last {days} days (views, length, title):
{theirs}

Reply with JSON only, no other text:
{{
 "patterns": ["5 short, concrete things the top videos' titles/hooks do that ours don't"],
 "example_hooks": ["8 hooks for OUR kind of video in the style of the top ones (max 10 words each, no hashtags, nothing untrue)"],
 "{who_key}": ["up to 10 {who_label} that appear in the top videos, most-viewed first"],
 "notes": ["2-3 other things worth copying (format, length, pacing, topic choice)"]
}}"""

ABOUT = {
    "averageklips": "philosophy and mindset Shorts: Stoicism, great thinkers, one idea "
                    "a video that changes how you live, narrated over painted cinematic "
                    "scenes; every quote must be real.",
    "lost-sheep": "Eastern Orthodox Christian Shorts: lives of the saints, Scripture, the "
                  "Church Fathers and Christian philosophy, narrated with painted scenes; "
                  "everything must be true to the sources.",
}
WHO = {"averageklips": ("subjects", "thinkers, ideas or themes"),
       "lost-sheep": ("subjects", "saints, Bible stories or themes")}


def analyze(channel: str, videos: list[dict], ours: list[dict], router) -> dict:
    """Ask Claude what the top videos do; {} if that isn't possible."""

    if router is None or not videos:
        return {}
    who_key, who_label = WHO[channel]
    prompt = PROMPT.format(
        about=ABOUT[channel], days=DAYS, who_key=who_key, who_label=who_label,
        ours="\n".join(f"- {o['views']:,} views: {o['hook']}" for o in ours[:15]) or "- (none yet)",
        theirs="\n".join(f"- {v['views']:,} views, {v['seconds']}s, {v['channel']}: {v['title']}"
                         for v in videos[:TOP]))
    try:
        text = str(router.route("content", prompt))
        found = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except Exception as error:
        print(f"[{channel}] competitor analysis skipped: {error}")
        return {}
    out = {}
    for key in ("patterns", "example_hooks", who_key, "notes"):
        values = found.get(key) or []
        if isinstance(values, list):
            out[key] = [str(v).strip() for v in values if str(v).strip()][:10]
    return out


def research(channel: str, search: YouTubeSearch, ours: list[dict], router=None,
             folder=None, now=None, own_ids=()) -> dict:
    """Search, study and save. ours: our recent posts [{"hook", "views"}].
    own_ids: our own YouTube videos (Lost Sheep), which are not competitors."""

    now = now or datetime.now(timezone.utc)
    videos = search.top_shorts(SEARCHES[channel], now=now)
    if channel == "lost-sheep":
        videos = lost_sheep_rules.similar(videos, own_ids)[:TOP]
        findings = lost_sheep_rules.ask(videos, ours, router, DAYS)
    else:
        videos = [v for v in videos if v["views"] >= MIN_VIEWS[channel]][:TOP]
        findings = analyze(channel, videos, ours, router)
    result = {"at": now.strftime("%Y-%m-%d %H:%M"), "searched": SEARCHES[channel],
              **numbers(videos), **findings,
              "top": [{k: v[k] for k in ("title", "channel", "views", "seconds", "id")}
                      for v in videos[:10]]}
    if channel == "lost-sheep":
        result = {"id": lost_sheep_rules.new_id(result), **result}
    path = competitors_file(channel, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if channel == "lost-sheep":
        lost_sheep_rules.remember(result, path)
    return result


# ---------- used by the channels ----------

def writer_note(channel: str, folder=None) -> str:
    """For the hook / script writer: what bigger videos like ours do."""

    found = usable(channel, folder)
    if not found.get("patterns") and not found.get("example_hooks"):
        return ""
    lines = [f"Shorts like ours with far more views this week "
             f"(median {found.get('median_views', 0):,} views, about "
             f"{found.get('median_seconds', '?')}s long) do this:"]
    lines += [f"- {p}" for p in found.get("patterns", [])[:5]]
    if found.get("example_hooks"):
        lines.append("Hooks in their style (for inspiration; never copy one word for word):")
        lines += [f"- {h}" for h in found["example_hooks"][:6]]
    return "\n".join(lines)


def hashtags(channel: str, folder=None, limit=3) -> list[str]:
    return [re.sub(r"[^A-Za-z0-9]", "", t) for t in load(channel, folder).get("hashtags", [])
            if re.sub(r"[^A-Za-z0-9]", "", t)][:limit]


def names(channel: str, folder=None) -> list[str]:
    """Names featured in the top videos, simplified."""

    found = load(channel, folder).get(WHO[channel][0], [])
    out = []
    for name in found:
        login = re.sub(r"[^a-z0-9_]", "", str(name).lower())
        if login and login not in out:
            out.append(login)
    return out[:10]


def length_bucket_of(channel: str, folder=None) -> str:
    """The length bucket of the top videos' median length, in the channel's
    own buckets, or "" when unknown."""

    seconds = usable(channel, folder).get("median_seconds")
    if not seconds:
        return ""
    from soven.studio.lost_sheep import length_bucket  # both channels use these buckets
    return length_bucket(seconds)


def report_lines(channel: str, folder=None) -> list[str]:
    found = load(channel, folder)
    if not found.get("top"):
        return []
    lines = [f"### What bigger channels like this are doing (YouTube Shorts, last {DAYS} days)", "",
             f"Top {len(found['top'])} similar Shorts: median {found.get('median_views', 0):,} views, "
             f"median length {found.get('median_seconds', '?')}s "
             f"(most between {found.get('seconds_range', ['?', '?'])[0]}-"
             f"{found.get('seconds_range', ['?', '?'])[1]}s).", ""]
    if channel == "lost-sheep":
        if found.get("analysis", "ok") != "ok":
            lines.append(f"- No analysis: {found['analysis']}.")
        elif lost_sheep_rules.APPROVED != found.get("id"):
            lines.append("- For you to read. None of this is used in the videos until you approve it "
                         f"(findings {found.get('id', '?')}).")
    for p in found.get("patterns", [])[:5]:
        lines.append(f"- {p}")
    who = found.get(WHO[channel][0]) or []
    if who:
        lines.append(f"- **In the top videos:** {', '.join(who[:8])}")
    if found.get("hashtags"):
        lines.append("- **Their hashtags:** " + " ".join("#" + t for t in found["hashtags"][:6]))
    lines += ["", "Biggest:"]
    lines += [f"- {v['views']:,} views, {v['seconds']}s: {v['title']} ({v['channel']})"
              for v in found["top"][:5]]
    return lines + [""]


def main(argv=None) -> int:
    from soven.studio import review
    argv = sys.argv[1:] if argv is None else argv
    for channel in (argv or list(SEARCHES)):
        review.research_competitors(channel)
    return 0


if __name__ == "__main__":
    sys.exit(main())

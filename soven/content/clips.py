"""
SOVEN Streamer Clips

A second, separate content line: the most-watched recent Twitch and Kick
clips from the streamers who are trending right now, turned into vertical
videos and posted through a SECOND Buffer account (not the Orthodox one).

    Twitch + Kick: top live streamers by viewers, plus the streamers trending
    on YouTube Gaming -> their most-viewed clips of the last 2 days -> skip ones already posted -> download -> 9:16 video with
    a hook on top and the streamer's credit underneath -> Buffer (clips
    account), scheduled through the day

Usage:
    python -m soven.content.clips --list         # show what would be picked
    python -m soven.content.clips --no-upload    # build the videos only
    python -m soven.content.clips                # build and schedule

GitHub repository secrets:
    TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET
                        from dev.twitch.tv > Console > Register Your
                        Application (category: Application Integration,
                        redirect URL http://localhost). Free.
    BUFFER_CLIPS_API_KEY
                        API key of the second Buffer account (Settings > API,
                        posts and assets read/write scopes).
    YOUTUBE_API_KEY     optional: finds who is trending on YouTube Gaming
                        (Google Cloud > APIs & Services > Credentials >
                        Create credentials > API key; same project as the
                        YouTube uploads). Kick needs no key.

Optional GitHub variables:
    CLIPS_PAUSED            1 = nothing runs (kill switch)
    CLIPS_PER_DAY           clips posted per day, default 4
    CLIPS_PUBLISH_HOURS_UTC go-live hours, default "15,18,21,23"
    CLIPS_STREAMERS         only these streamers, comma separated: Twitch
                            logins, "kick:name" for Kick; blank = whoever
                            is trending now
    CLIPS_SOURCES           platforms, default "twitch,kick"
    CLIPS_YOUTUBE_TRENDS    0 = don't use YouTube trends
    CLIPS_BLOCKED           never these streamers (e.g. ones who asked
                            not to be reposted)
    CLIPS_LANGUAGE          stream language, default "en"
    CLIPS_MIN_VIEWS         skip clips with fewer views, default 1000
    CLIPS_KICK_MIN_VIEWS    the same for Kick, default 200 (Kick clips get
                            far fewer views than Twitch ones)
    CLIPS_KICK_SHARE        at least this share of the picks come from Kick
                            when it has usable clips, default 0.25 (0 = off)
    CLIPS_KICK_STARS        big Kick streamers: always looked up (live or
                            not), and their clips may be up to a week old
                            (everyone else: 2 days). Default: KICK_STARS
    CLIPS_SPLIT             split screen (clip on top, gameplay below):
                            "always" (default), "auto" = talking clips
                            only (Just Chatting, IRL...), "never"
    BUFFER_CLIPS_SERVICES   channels on the clips account, default
                            "tiktok,instagram,youtube" (YouTube Shorts go to
                            the YouTube channel connected in THAT Buffer
                            account; use a separate channel, not the
                            Orthodox one)

Captions: what is said is burned in word by word (OpenAI, OPENAI_API_KEY).
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import textwrap
from dataclasses import asdict
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.content.clip_sources import Clip, Kick, Twitch, YouTubeTrends
from soven.content.pipeline import PROJECT_ROOT
from soven.logger import logger

DATA_DIR = PROJECT_ROOT / "data" / "clips"
POSTED_FILE = DATA_DIR / "posted.json"
VIDEO_DIR = DATA_DIR / "videos"


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
WIDTH, HEIGHT = 1080, 1920

BLOCKED_TITLE_WORDS = [r"\bnsfw\b", r"\bleak(ed)?\b", r"\bdox", r"\bnude"]

# Talking clips have little movement, so they get gameplay underneath to keep
# eyes on screen. Gaming clips already have their own gameplay.
TALK_CATEGORIES = {"just chatting", "irl", "talk shows & podcasts", "music",
                   "art", "food & drink", "science & technology",
                   "travel & outdoors", "special events"}

# Your own footage goes here (see gameplay/README.md); it is used first.
GAMEPLAY_DIR = PROJECT_ROOT / "gameplay"
VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm"}

# Without your own footage: free Pexels videos (free to use and edit, no
# credit needed) that hold attention like gameplay does. No people in them.
BACKGROUND_SEARCHES = [
    "kinetic sand cutting", "slime satisfying", "paint mixing",
    "soap cutting", "highway driving pov", "drone flight mountains",
    "marble run", "cake decorating", "night city driving pov",
    "pottery wheel", "waves aerial", "racing track pov",
]

MAX_CLIP_SECONDS = 61
MIN_CLIP_SECONDS = 6
KEEP_POSTED_DAYS = 30


def _list(name: str) -> list[str]:
    return [v.strip().lower() for v in (os.getenv(name) or "").split(",")
            if v.strip()]


def _int(name: str, default: int) -> int:
    return int(os.getenv(name) or default)


def is_paused() -> bool:
    return os.getenv("CLIPS_PAUSED", "").strip().lower() in ("1", "true", "yes", "on")


# ---------- picking ----------

def load_posted(path=POSTED_FILE) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_posted(posted: dict, path=POSTED_FILE, today=None) -> None:
    today = today or datetime.now(timezone.utc).date()
    cutoff = (today - timedelta(days=KEEP_POSTED_DAYS)).isoformat()
    kept = {k: v for k, v in posted.items() if v >= cutoff}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept, indent=1, sort_keys=True))


# Titles mostly in another script (Japanese, Korean, Chinese, Cyrillic,
# Arabic...) are other-language streams, even when tagged English.
FOREIGN_SCRIPT = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u0e00-\u0e7f\u3040-\u30ff"
                            r"\u3400-\u9fff\uac00-\ud7af]")


def foreign_title(title: str) -> bool:
    if (os.getenv("CLIPS_LANGUAGE") or "en") != "en":
        return False
    letters = [ch for ch in title if ch.isalpha()]
    foreign = sum(1 for ch in letters if FOREIGN_SCRIPT.match(ch))
    return foreign >= 2 and foreign >= len(letters) / 3


FULL_FLOOR_HOURS = 12  # a clip younger than this needs fewer views (it's still spreading)


def floor_for(clip: Clip, min_views: int, now=None) -> int:
    """The view floor, lowered for very fresh clips: a 3-hour-old clip with
    300 views is spreading faster than a 2-day-old one with 1,000."""

    age = clip.age_hours(now)
    if age is None:
        return min_views
    return int(min_views * min(1.0, max(0.25, age / FULL_FLOOR_HOURS)))


def acceptable(clip: Clip, min_views: int, now=None) -> bool:
    if clip.views < floor_for(clip, min_views, now):
        return False
    if foreign_title(clip.title):
        return False
    if not MIN_CLIP_SECONDS <= clip.seconds <= MAX_CLIP_SECONDS:
        return False
    return not any(re.search(p, clip.title, re.IGNORECASE)
                   for p in BLOCKED_TITLE_WORDS)


def wanted_names(platform: str) -> list[str]:
    """CLIPS_STREAMERS entries for one platform: "kick:name" for Kick,
    plain names (or "twitch:name") for Twitch."""

    names = []
    for entry in _list("CLIPS_STREAMERS"):
        where, _, name = entry.rpartition(":")
        if (where or "twitch") == platform:
            names.append(name)
    return names


def default_sources() -> list:
    wanted = _list("CLIPS_SOURCES") or ["twitch", "kick"]
    sources = []
    for kind in (Twitch, Kick):
        if kind.platform in wanted and kind.available():
            sources.append(kind())
    return sources


# The biggest Kick streamers. Kick has few fresh clips, so these are
# looked up even when they're offline, and a week of their clips counts.
KICK_STARS = ["cuffem", "adinross", "n3on", "iceposeidon", "sneako", "jackdoherty",
              "hstikkytokky", "amouranth", "xqc", "cheesur"]
STAR_DAYS = 7
FRESH_DAYS = 2
# The account's core: big streamers who share one young US gaming/reaction
# audience, so the apps learn who to show the clips to. Always looked up
# first; the broad trending search only fills in when they don't have enough
# fresh clips. CLIPS_NICHE replaces the list ("twitch:name" / "kick:name",
# plain = Twitch); CLIPS_NICHE=off goes back to the broad search.
NICHE = ["stableronaldo", "lacy", "jynxzi", "caseoh", "lospollostv", "shvfty",
         "mayahiga", "kaicenat", "asmongold", "jasontheween"]
BROAD_IF_UNDER = 2   # broad search when the niche gives fewer than count x this
TREND_DAYS = 3   # streamers the end-of-day review says are getting views
FOCUS_FILE = PROJECT_ROOT / "stats" / "ops" / "averageklips-focus.json"


def trend_streamers(platform: str, path=None) -> list[str]:
    """Streamers whose posts beat the account's average in the last
    end-of-day review (soven/studio/review.py), for one platform."""

    try:
        focus = json.loads(Path(path or FOCUS_FILE).read_text())
    except (OSError, ValueError):
        focus = {}
    names = [s["login"].lower() for s in focus.get("streamers") or []
             if (s.get("platform") or "twitch") == platform and s.get("login")]
    if path is None:  # plus the streamers in bigger clip channels' top Shorts
        try:
            from soven.studio import competitors
            names += [n for n in competitors.names("averageklips") if n not in names]
        except Exception:
            pass
    return names


def niche_names(platform: str) -> list[str]:
    raw = _list("CLIPS_NICHE")
    if raw and raw[0].lower() in ("off", "0", "none", "no"):
        return []
    names = []
    for entry in raw or NICHE:
        where, _, name = entry.rpartition(":")
        if (where or "twitch").lower() == platform and name:
            names.append(name.lower())
    return names


def kick_stars() -> list[str]:
    return [n.lower() for n in (_list("CLIPS_KICK_STARS") or KICK_STARS)]


def gather_streamers(source, count: int, trend_names: list[str], broad=True) -> list[dict]:
    """Who to take clips from: the account's niche, then streamers whose
    clips are getting views (our review, bigger channels), the big Kick
    names, and, when broad, whoever is trending right now."""

    if _list("CLIPS_STREAMERS"):
        names = wanted_names(source.platform)
        return source.users(names) if names else []
    language = os.getenv("CLIPS_LANGUAGE") or "en"
    streamers = []
    niche = niche_names(source.platform)
    if niche:
        try:
            found = source.users(niche)
        except Exception as error:
            found = []
            logger.error(f"{source.platform} lookup of the niche: {error}")
        for streamer in found:
            streamer["niche"] = True
        streamers += found
    trending = trend_streamers(source.platform)
    if trending:  # follow what's getting views: always looked up first
        try:
            found = source.users(trending)
        except Exception as error:
            found = []
            logger.error(f"{source.platform} lookup of trending streamers: {error}")
        for streamer in found:
            streamer["trend"] = True
        streamers += found
    if source.platform == "kick":
        stars = kick_stars()
        try:
            found = source.users(stars)
        except Exception as error:
            found = []
            logger.error(f"kick lookup of stars: {error}")
        for streamer in found:
            streamer["star"] = True
        streamers += found
    if broad or not niche:
        streamers += source.trending_streamers(language, limit=max(15, count * 4))
    if trend_names and (broad or not niche):
        try:
            streamers += source.users(trend_names)
        except Exception as error:
            logger.error(f"{source.platform} lookup of YouTube names: {error}")
    seen, unique = set(), []
    for streamer in streamers:
        if streamer["login"].lower() not in seen:
            seen.add(streamer["login"].lower())
            unique.append(streamer)
    return unique


def pick_clips(sources, count: int, posted: dict, now=None,
               trend_names=None, learned=None) -> list[Clip]:
    """The day's clips, at most one per streamer (also across platforms):
    most-viewed first, or, once there are stats, ranked by what has done
    well on this account (see clip_learning). A platform that fails is
    skipped, not fatal."""

    now = now or datetime.now(timezone.utc)
    blocked = set(_list("CLIPS_BLOCKED"))
    min_views = _int("CLIPS_MIN_VIEWS", 1000)

    best = {}  # platform:login -> their hottest unposted clip
    scanned = set()

    def better(clip, key):
        return key not in best or clip.heat(now) > best[key].heat(now)

    def scan(broad):
        for source in sources:
            try:
                streamers = gather_streamers(source, count, trend_names or [], broad=broad)
            except Exception as error:
                print(f"[{source.platform}] skipped: {error}")
                continue
            streamers = [s for s in streamers
                         if f"{source.platform}:{s['login'].lower()}" not in scanned]
            if not streamers:
                continue
            print(f"[{source.platform}] {len(streamers)} streamers"
                  + (" (niche first)" if not broad else "") + ": "
                  + ", ".join(s["login"] for s in streamers[:30]))
            floor = min_views_for(source.platform, min_views)
            seen = usable = failed = 0
            for streamer in streamers:
                login = streamer["login"].lower()
                scanned.add(f"{source.platform}:{login}")
                if login in blocked:
                    continue
                days = (STAR_DAYS if streamer.get("star")
                        else TREND_DAYS if streamer.get("trend") else FRESH_DAYS)
                try:
                    found = source.top_clips(streamer, now - timedelta(days=days), now, count=20)
                except Exception as error:
                    failed += 1
                    logger.error(f"Clips for {source.platform}/{login}: {error}")
                    continue
                seen += len(found)
                fresh = [c for c in found if c.id not in posted and acceptable(c, floor, now)]
                if not fresh:
                    continue
                usable += 1
                clip = max(fresh, key=lambda c: c.heat(now))  # spreading fastest right now
                clip.trend = bool(streamer.get("trend"))
                key = f"{source.platform}:{login}"
                if better(clip, key):
                    best[key] = clip
            print(f"[{source.platform}] {seen} recent clips, {usable} streamers with a usable one"
                  f" (min {floor:,} views, less for clips under {FULL_FLOOR_HOURS}h old)"
                  + (f", {failed} failed to load" if failed else ""))

    niche = bool(niche_names("twitch") or niche_names("kick")) and not _list("CLIPS_STREAMERS")
    broad = not niche
    if niche:
        scan(broad=False)
        if len(best) < count * BROAD_IF_UNDER:
            print(f"[niche] {len(best)} streamers with a fresh clip; widening the search")
            broad = True
    if broad:
        scan(broad=True)

    # Trending moments: the most-clipped moments in the games everyone is
    # watching right now, from any streamer (Twitch). CLIPS_TRENDING_GAMES
    # sets how many games (0 = off); skipped when CLIPS_STREAMERS is set, and
    # when the niche alone has enough clips.
    games = 0 if (_list("CLIPS_STREAMERS") or not broad) else _int("CLIPS_TRENDING_GAMES", 8)
    for source in sources:
        if not games or not hasattr(source, "top_games"):
            continue
        try:
            top = source.top_games(games)
        except Exception as error:
            print(f"[{source.platform}] trending games skipped: {error}")
            continue
        print(f"[{source.platform}] trending games: " + ", ".join(g["name"] for g in top))
        for game in top:
            try:
                found = source.game_clips(game, now - timedelta(days=2), now)
            except Exception as error:
                logger.error(f"Clips for {game['name']}: {error}")
                continue
            for clip in found:
                login = clip.broadcaster_login.lower()
                key = f"{source.platform}:{login}"
                if (login in blocked or clip.id in posted
                        or not acceptable(clip, min_views_for(source.platform, min_views), now)):
                    continue
                if better(clip, key):
                    best[key] = clip

    niche_keys = {f"twitch:{n}" for n in niche_names("twitch")} | \
        {f"kick:{n}" for n in niche_names("kick")}
    for key, clip in best.items():
        clip.niche = key in niche_keys

    following = {f"twitch:{n}" for n in trend_streamers("twitch")} \
        | {f"kick:{n}" for n in trend_streamers("kick")}
    for key, clip in best.items():
        if key in following:
            clip.trend = True
    if following:
        print(f"[trend] following: {', '.join(sorted(following))}; "
              f"{sum(1 for c in best.values() if c.trend)} have a fresh clip")

    from soven.content.clip_learning import Learned
    return mix_platforms(one_per_streamer(best.values()), count, learned or Learned([]))


def min_views_for(platform: str, default: int) -> int:
    return _int("CLIPS_KICK_MIN_VIEWS", 200) if platform == "kick" else default


def one_per_streamer(clips) -> list[Clip]:
    """The same streamer on Twitch and Kick: keep the clip with more views."""

    best = {}
    for clip in clips:
        login = clip.broadcaster_login.lower()
        if login not in best or clip.views > best[login].views:
            best[login] = clip
    return list(best.values())


def mix_platforms(candidates: list[Clip], count: int, learned) -> list[Clip]:
    """Rank the candidates, then make sure Kick gets its share
    (CLIPS_KICK_SHARE) when it has usable clips: Kick clips have fewer views,
    so on raw views alone they never make it. Kick picks are spread through
    the list, not put last, so they are not only the spares."""

    from soven.content.clip_learning import rank

    picks = rank(candidates, count, learned, clip_kind)
    try:
        share = float(os.getenv("CLIPS_KICK_SHARE") or 0.25)
    except ValueError:
        share = 0.25
    kick = [c for c in candidates if c.platform == "kick"]
    want = min(len(kick), math.ceil(count * share)) if share > 0 else 0
    have = sum(1 for c in picks if c.platform == "kick")
    if want <= have:
        return picks
    extra = [c for c in rank(kick, len(kick), learned, clip_kind) if c not in picks]
    extra = extra[:want - have]
    keep = list(picks)
    for _ in extra:  # drop the lowest-ranked non-Kick picks
        for i in range(len(keep) - 1, -1, -1):
            if keep[i].platform != "kick":
                del keep[i]
                break
    for n, clip in enumerate(extra):
        keep.insert(min(len(keep), round((n + 1) * len(keep) / (len(extra) + 1))), clip)
    return keep[:count]


def clip_kind(clip: Clip) -> str:
    return "talking" if is_talk(clip) else "gameplay"


def youtube_trend_names() -> list[str]:
    if _list("CLIPS_STREAMERS") or not YouTubeTrends.available():
        return []
    try:
        names = YouTubeTrends().trending_names(os.getenv("CLIPS_LANGUAGE") or "en")
    except Exception as error:
        print(f"[youtube] trends skipped: {error}")
        return []
    print(f"[youtube] trending names to look for: {', '.join(names[:30])}")
    return names


# ---------- words ----------

def _tag(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", text)


def competitor_hashtags() -> list[str]:
    """The hashtags bigger clip channels use most (soven/studio/competitors.py)."""

    try:
        from soven.studio import competitors
        return competitors.hashtags("averageklips")
    except Exception:
        return []


def caption(clip: Clip, hook: str | None = None, title: str | None = None) -> str:
    """Post title (or the hook), credit to the streamer, then hashtags led by
    the streamer's name (under 2,200 chars)."""

    site = clip.site.lower()
    tags = [_tag(clip.broadcaster), "streamerclips", _tag(clip.game), *competitor_hashtags(),
            site, f"{site}clips", "streamer", "clips", "fyp"]
    seen, hashtags = set(), []
    for tag in tags:
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            hashtags.append("#" + tag)
    lines = [title or hook or clip.title,
             f"🎥 {clip.broadcaster} on {clip.site}: {clip.channel_url}",
             " ".join(hashtags)]
    return "\n\n".join(lines)[:2200]


def shorts_title(clip: Clip, hook: str | None = None, title: str | None = None) -> str:
    """YouTube Shorts title: the post title (or the hook), the streamer,
    #shorts (max 100)."""

    from soven.content.buffer_poster import youtube_title

    hook = title or hook or clip.title
    name = clip.broadcaster
    title = hook if name.lower() in hook.lower() else f"{hook} | {name}"
    return youtube_title(f"{title} #shorts" if len(title) <= 92 else title)


TITLE_EXAMPLES = ['He was telling the truth😮', '"Welcome Comrade" 😭🙏',
                  'Lacy did NOT see that coming 💀', 'jynxzi chat went crazy ngl 😭']


def write_title(clip: Clip, hook: str, router=None, note: str = "") -> str:
    """The post's title and first caption line, written the way the big clip
    channels write theirs: like chat talking, the punchline or the
    streamer's own words, one word in CAPS at most, one emoji at the end.
    (The on-screen hook stays plain: the video font has no emoji.)
    Falls back to the hook."""

    if router is None or not os.getenv("ANTHROPIC_API_KEY"):
        return hook
    prompt = (
        "Write the TITLE for a short streamer clip on TikTok, Instagram Reels and "
        "YouTube Shorts, the way the biggest clip channels write them.\n"
        f"Streamer: {clip.broadcaster}. Game/category: {clip.game or 'n/a'}. "
        f"Clip title on {clip.site}: \"{clip.title}\". On-screen hook: \"{hook}\".\n"
        "Rules: max 60 characters; sound like chat talking, not an ad (lowercase and "
        "slang are fine); say the punchline or quote what the streamer says, don't ask "
        "a question or say 'wait for it'; name the streamer; at most one word in CAPS; "
        "end with ONE emoji that fits (😭 💀 😂 🤯 😮 🙏); no hashtags; nothing that "
        "isn't in the clip title.\n"
        "Examples of the style: " + " | ".join(TITLE_EXAMPLES) + "\n"
        "Reply with the title only."
        + (f"\n\n{note}" if note else ""))
    try:
        title = str(router.route("content", prompt)).strip().strip('"').splitlines()[0].strip()
    except Exception as error:
        logger.error(f"Title for {clip.id}: {error}")
        return hook
    if (not title or "[MOCK" in title or "[BACKUP" in title or len(title) > 80
            or "#" in title
            or any(re.search(p, title, re.IGNORECASE) for p in BLOCKED_TITLE_WORDS)):
        return hook
    return title


def write_hook(clip: Clip, router=None, style: str = "", note: str = "") -> str:
    """A short, punchy on-screen line. Falls back to the clip's own title.
    style: a kind of hook to use; note: what has worked on this account."""

    if router is None or not os.getenv("ANTHROPIC_API_KEY"):
        return clip.title
    from soven.content.clip_learning import HOOK_STYLES
    prompt = (
        "Write ONE short hook (max 8 words) to put on top of a viral "
        f"streamer clip. Streamer: {clip.broadcaster}. Game: {clip.game or 'n/a'}. "
        f"Clip title: \"{clip.title}\". Make people want to watch to the end. "
        + (f"Kind of hook to use: {style}: {HOOK_STYLES[style]}. "
           if style in HOOK_STYLES else "")
        + "No hashtags, no emojis, no quotes, no clickbait lies, don't invent "
        "facts that aren't in the title. Reply with the hook only."
        + (f"\n\n{note}" if note else "")
    )
    try:
        hook = str(router.route("content", prompt)).strip().strip('"').splitlines()[0]
    except Exception as error:
        logger.error(f"Hook for {clip.id}: {error}")
        return clip.title
    if not hook or "[MOCK" in hook or "[BACKUP" in hook or len(hook) > 70:
        return clip.title
    return hook


# ---------- video ----------

def download(clip: Clip, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    if clip.media:
        # A direct .mp4 or .m3u8 link: FFmpeg copies it without re-encoding.
        result = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", clip.media,
             "-c", "copy", "-bsf:a", "aac_adtstoasc", str(out)],
            capture_output=True, text=True)
        if result.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return out
        errors.append(result.stderr[-300:])
    result = subprocess.run(
        [sys.executable, "-m", "yt_dlp", "--quiet", "--no-warnings",
         "-f", "best[ext=mp4]/best", "-o", str(out), clip.url],
        capture_output=True, text=True)
    if result.returncode != 0 or not out.exists():
        errors.append(result.stderr[-500:])
        raise RuntimeError(f"Download failed for {clip.url}: {' | '.join(errors)}")
    return out


def wrap(text: str, width: int = 22, lines: int = 3) -> str:
    return "\n".join(textwrap.wrap(text, width)[:lines])


def _text(file: Path, size: int, y: str, border: int = 6) -> str:
    return (f"drawtext=fontfile={FONT}:textfile={file.name}:fontsize={size}:"
            f"fontcolor=white:borderw={border}:bordercolor=black:"
            f"line_spacing=10:text_align=C:x=(w-text_w)/2:y={y}")


def _captions(captions: str | None) -> str:
    return f"subtitles={captions}," if captions else ""


def vertical_filter(hook_file: Path, credit_file: Path,
                    captions: str | None = None) -> str:
    """No gameplay: blurred, darkened copy filling 9:16, the clip slightly
    zoomed in the middle, the hook above and the credit below."""

    w, h = WIDTH, HEIGHT
    fg_w = int(w * 1.2)  # slight zoom: the clip reads bigger on a phone
    return (
        f"[0:v]split[a][b];"
        f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"boxblur=25:4,eq=brightness=-0.25[bg];"
        f"[b]scale={fg_w}:-2,crop={w}:ih[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        f"{_text(hook_file, 74, 'h*0.17')},"
        f"{_text(credit_file, 46, 'h*0.78', 4)},"
        f"{_captions(captions)}"
        f"fps=30,format=yuv420p[v]"
    )


# Split layout, top half (960 px): a gaming clip is shown whole (HUD and
# facecam stay visible) at the bottom of it, with the hook in the band above;
# a talking clip fills the top half, cropped, with the hook over it.
FIT_CLIP_HEIGHT = 608
FIT_CLIP_Y = HEIGHT // 2 - FIT_CLIP_HEIGHT


def split_filter(hook_file: Path, credit_file: Path, fit: bool = False,
                 captions: str | None = None) -> str:
    """Clip on the top half, gameplay (muted) on the bottom half, captions
    across the seam."""

    w, half = WIDTH, HEIGHT // 2
    fill = (f"scale={w}:{half}:force_original_aspect_ratio=increase,"
            f"crop={w}:{half},setsar=1,fps=30,format=yuv420p")
    if fit:
        top = (f"[0:v]split[a][b];"
               f"[a]{fill},boxblur=25:4,eq=brightness=-0.35[blur];"
               f"[b]scale={w}:{FIT_CLIP_HEIGHT},setsar=1,fps=30,format=yuv420p[clip];"
               f"[blur][clip]overlay=0:{FIT_CLIP_Y}[top];")
        hook = _text(hook_file, 58, f"max(120\\,{FIT_CLIP_Y}-text_h-70)")
        credit = _text(credit_file, 34, f"{FIT_CLIP_Y}-50", 3)
    else:
        top = f"[0:v]{fill}[top];"
        hook = _text(hook_file, 62, "130", 7)
        credit = _text(credit_file, 36, f"{half}-150", 4)
    return (
        f"{top}"
        f"[1:v]{fill}[bottom];"
        f"[top][bottom]vstack=inputs=2:shortest=1,"
        f"{hook},{credit},"
        f"{_captions(captions)}"
        f"format=yuv420p[v]"
    )


# ---------- captions ----------

CAPTION_WORDS = 3      # words on screen at once
CAPTION_GAP = 0.6      # a pause this long starts a new line
HIGHLIGHT = "&H00FFFF&"  # ASS colours are BGR: this is yellow


def transcribe(video: Path, workdir: Path) -> list[dict]:
    """What is said in the clip, word by word with times (OpenAI).
    Empty if there is no key, no speech, or it fails: the clip still posts."""

    if not os.getenv("OPENAI_API_KEY"):
        return []
    audio = workdir / "speech.mp3"
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", "-b:a", "48k", str(audio)],
        capture_output=True, text=True)
    if result.returncode != 0 or not audio.exists():
        return []
    try:
        from openai import OpenAI

        with open(audio, "rb") as file:
            response = OpenAI(timeout=120.0).audio.transcriptions.create(
                model="whisper-1", file=file, response_format="verbose_json",
                timestamp_granularities=["word"])
    except Exception as error:
        logger.error(f"Captions failed for {video.name}: {error}")
        return []
    return [{"word": w.word.strip(), "start": float(w.start), "end": float(w.end)}
            for w in (getattr(response, "words", None) or []) if w.word.strip()]


def caption_lines(words: list[dict]) -> list[list[dict]]:
    lines, current = [], []
    for word in words:
        if current and (len(current) >= CAPTION_WORDS
                        or word["start"] - current[-1]["end"] > CAPTION_GAP):
            lines.append(current)
            current = []
        current.append(word)
    if current:
        lines.append(current)
    return lines


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    return (f"{int(seconds // 3600)}:{int(seconds % 3600 // 60):02d}:"
            f"{seconds % 60:05.2f}")


def captions_ass(words: list[dict], y: int) -> str:
    """Big white words, the one being said in yellow, centred at height y."""

    events = []
    lines = caption_lines(words)
    for index, line in enumerate(lines):
        next_start = lines[index + 1][0]["start"] if index + 1 < len(lines) else None
        line_end = line[-1]["end"] + 0.25
        if next_start is not None:
            line_end = min(line_end, next_start)
        for position, word in enumerate(line):
            start = word["start"]
            end = line[position + 1]["start"] if position + 1 < len(line) else line_end
            text = " ".join(
                (f"{{\\c{HIGHLIGHT}}}{w['word'].upper()}{{\\c&HFFFFFF&}}"
                 if i == position else w["word"].upper())
                for i, w in enumerate(line))
            events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(max(end, start + 0.05))},"
                          f"Caption,,0,0,0,,{{\\pos({WIDTH // 2},{y})}}{text}")
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,DejaVu Sans,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,2,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n"


def _seed(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def is_talk(clip: Clip) -> bool:
    return clip.game.strip().lower() in TALK_CATEGORIES


def wants_split(clip: Clip) -> bool:
    mode = (os.getenv("CLIPS_SPLIT") or "always").strip().lower()
    if mode in ("never", "0", "off", "no"):
        return False
    if mode == "auto":
        return is_talk(clip)
    return True


def own_gameplay(folder=None) -> list[Path]:
    folder = Path(folder or GAMEPLAY_DIR)
    if not folder.is_dir():
        return []
    return sorted(f for f in folder.iterdir() if f.suffix.lower() in VIDEO_TYPES)


def pexels_background(clip: Clip, folder: Path, fetch_json=None,
                      fetch=None) -> Path | None:
    """A free Pexels video for under the clip; each clip gets a different one."""

    import urllib.parse

    from soven.content.visuals import (PEXELS_VIDEO_API, _download, _get_json,
                                       parse_pexels)

    api_key = os.getenv("PEXELS_API_KEY")
    if not api_key:
        return None
    fetch_json, fetch = fetch_json or _get_json, fetch or _download
    seed = _seed(clip.id)
    search = BACKGROUND_SEARCHES[seed % len(BACKGROUND_SEARCHES)]
    params = {"query": search, "orientation": "landscape", "per_page": "10",
              "size": "medium"}
    data = fetch_json(f"{PEXELS_VIDEO_API}?{urllib.parse.urlencode(params)}",
                      headers={"Authorization": api_key})
    found = parse_pexels(data, portrait=False, limit=10)
    if not found:
        return None
    url, _credit = found[(seed // len(BACKGROUND_SEARCHES)) % len(found)]
    folder.mkdir(parents=True, exist_ok=True)
    return fetch(url, folder / "background.mp4")


def background_for(clip: Clip, folder: Path) -> Path | None:
    """Gameplay for under the clip: your own footage first, else Pexels.
    None = use the normal layout."""

    own = own_gameplay()
    if own:
        return own[_seed(clip.id) % len(own)]
    try:
        return pexels_background(clip, folder)
    except Exception as error:
        logger.error(f"Background for {clip.id}: {error}")
        return None


def start_offset(background: Path, clip: Clip) -> float:
    """Start somewhere different in the footage each time."""

    from soven.content.video_builder import media_duration

    try:
        spare = media_duration(background) - MAX_CLIP_SECONDS
    except Exception:
        return 0.0
    return float(_seed(clip.id + "start") % int(spare)) if spare >= 1 else 0.0


def make_vertical(source: Path, out: Path, hook: str, clip: Clip,
                  workdir: Path, background: Path | None = None,
                  words: list[dict] | None = None) -> Path:
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    hook_file = workdir / "hook.txt"
    credit_file = workdir / "credit.txt"
    hook_file.write_text(wrap(hook))
    credit_file.write_text(clip.credit)
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    captions = None
    if words:
        y = HEIGHT // 2 if background else int(HEIGHT * 0.66)
        (workdir / "captions.ass").write_text(captions_ass(words, y))
        captions = "captions.ass"

    source = Path(source).resolve()
    if background:
        inputs = ["-i", str(source), "-stream_loop", "-1",
                  "-ss", f"{start_offset(background, clip):.1f}",
                  "-i", str(Path(background).resolve())]
        graph = split_filter(hook_file, credit_file, fit=not is_talk(clip),
                             captions=captions)
    else:
        inputs = ["-i", str(source)]
        graph = vertical_filter(hook_file, credit_file, captions=captions)
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs,
         "-filter_complex", graph,
         "-map", "[v]", "-map", "0:a?", "-t", str(MAX_CLIP_SECONDS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
        capture_output=True, text=True, cwd=workdir)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {clip.id}: {result.stderr[-1000:]}")
    return out


# ---------- run ----------

def schedule(day: date_type, index: int) -> str | None:
    from soven.content.daily_run import publish_time

    hours = [int(h) for h in
             (os.getenv("CLIPS_PUBLISH_HOURS_UTC") or "15,18,21,23").split(",")]
    return publish_time(day, hours[index % len(hours)])


def buffer_account():
    """The clips Buffer account, or None if it isn't set up / reachable."""

    from soven.content.buffer_poster import BufferPoster

    key = os.getenv("BUFFER_CLIPS_API_KEY")
    if not key:
        print("Clips Buffer account not set up (BUFFER_CLIPS_API_KEY missing).")
        return None
    poster = BufferPoster(api_key=key, ai_generated=False, allow_youtube=True,
                          services=os.getenv("BUFFER_CLIPS_SERVICES")
                          or "tiktok,instagram,youtube")
    try:
        channels = poster.channels()
    except Exception as error:
        print(f"Clips Buffer login failed: {error}")
        return None
    if not channels:
        print("Clips Buffer account has no TikTok/Instagram/YouTube channel connected.")
        return None
    print("Clips Buffer account; posting to: " + ", ".join(
        f"{c['service']} ({c['name']})" for c in channels))
    return poster


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="SOVEN streamer clips")
    parser.add_argument("--count", type=int, help="clips to post (default CLIPS_PER_DAY or 4)")
    parser.add_argument("--list", action="store_true", help="only show the picks")
    parser.add_argument("--no-upload", action="store_true", help="build videos only")
    parser.add_argument("--now", action="store_true", help="post now instead of scheduling")
    args = parser.parse_args(argv)

    if is_paused():
        print("Paused (CLIPS_PAUSED).")
        return 0

    count = args.count or _int("CLIPS_PER_DAY", 4)

    poster = None
    if not (args.list or args.no_upload):
        poster = buffer_account()
        if poster is None:
            return 1

    from soven.content import clip_learning
    learned = clip_learning.Learned([])
    if poster:
        try:
            learned = clip_learning.learn(poster)
            clip_learning.report(learned)
        except Exception as error:
            print(f"Couldn't read clip stats from Buffer: {error}")
            if "insight" in str(error).lower() or "scope" in str(error).lower():
                print("The clips Buffer API key may need the insights/analytics "
                      "permission: make a new key with it and update "
                      "BUFFER_CLIPS_API_KEY.")

    posted = load_posted()
    sources = default_sources()
    if not sources:
        print("No clip sources: add TWITCH_CLIENT_ID/TWITCH_CLIENT_SECRET "
              "or allow Kick in CLIPS_SOURCES.")
        return 1
    clips = pick_clips(sources, count, posted, trend_names=youtube_trend_names(),
                       learned=learned)
    if not clips:
        print("No new clips found.")
        return 1

    for clip in clips:
        print(f"[pick] {clip.site}: {clip.broadcaster} ({clip.game}) {clip.views:,} views, "
              f"{clip.seconds:.0f}s: {clip.title} {clip.url}")
    if args.list:
        return 0

    router = None
    if os.getenv("ANTHROPIC_API_KEY"):
        from soven.runtime import create_runtime
        router = create_runtime().router

    today = datetime.now(timezone.utc).date()
    work = DATA_DIR / "work"
    failures = 0

    for index, clip in enumerate(clips):
        try:
            style = learned.hook_style(index, len(clips), today)
            hook = write_hook(clip, router, style, learned.hook_note())
            raw = download(clip, work / clip.id / "source.mp4")
            background = (background_for(clip, work / clip.id)
                          if wants_split(clip) else None)
            video = make_vertical(raw, VIDEO_DIR / f"{clip.id}.mp4", hook, clip,
                                  work / clip.id, background=background,
                                  words=transcribe(raw, work / clip.id))
            layout = f"split with {background.name}" if background else "full"
            print(f"[built] {clip.id} ({layout}): {video} — {hook}")
            record = {**asdict(clip), "hook": hook, "video": str(video),
                      "background": str(background) if background else None}

            if poster:
                due = None if args.now else schedule(today, index)
                results = poster.post(video, {}, due_at=due,
                                      caption=caption(clip, hook),
                                      title=shorts_title(clip, hook),
                                      youtube_category="24" if is_talk(clip) else "20")
                record.update(buffer=results, due_at=due, hook_style=style)
                for service, result in results.items():
                    print(f"[{service}] {clip.id}: {result} (goes live {due or 'now'})")
                posted[clip.id] = today.isoformat()
                save_posted(posted)
                from soven.content.video_builder import media_duration
                try:
                    seconds = media_duration(video)
                except Exception:
                    seconds = min(clip.seconds, MAX_CLIP_SECONDS)
                clip_learning.record(clip_learning.entry_for(
                    clip, clip_kind(clip), hook, style, seconds, due, results,
                    "split" if background else "full"))

            (DATA_DIR / f"{clip.id}.json").write_text(json.dumps(record, indent=1))
        except Exception as error:
            logger.error(f"Clip {clip.id} failed: {error}")
            print(f"[failed] {clip.id}: {error}")
            failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

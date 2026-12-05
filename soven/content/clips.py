"""
SOVEN Streamer Clips

A second, separate content line: the most-watched recent Twitch clips from
the streamers who are trending right now, turned into vertical videos and
posted through a SECOND Buffer account (not the Orthodox one).

    Twitch: top live streamers by viewers -> their most-viewed clips of the
    last 2 days -> skip ones already posted -> download -> 9:16 video with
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

Optional GitHub variables:
    CLIPS_PAUSED            1 = nothing runs (kill switch)
    CLIPS_PER_DAY           clips posted per day, default 4
    CLIPS_PUBLISH_HOURS_UTC go-live hours, default "15,18,21,23"
    CLIPS_STREAMERS         only these streamers (Twitch logins, comma
                            separated); blank = whoever is trending now
    CLIPS_BLOCKED           never these streamers (e.g. ones who asked
                            not to be reposted)
    CLIPS_LANGUAGE          stream language, default "en"
    CLIPS_MIN_VIEWS         skip clips with fewer views, default 1000
    BUFFER_CLIPS_SERVICES   channels on the clips account, default
                            "tiktok,instagram"
"""

import argparse
import json
import os
import re
import subprocess
import sys
import textwrap
from dataclasses import asdict, dataclass
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.content.pipeline import PROJECT_ROOT
from soven.logger import logger

DATA_DIR = PROJECT_ROOT / "data" / "clips"
POSTED_FILE = DATA_DIR / "posted.json"
VIDEO_DIR = DATA_DIR / "videos"

HELIX = "https://api.twitch.tv/helix"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
WIDTH, HEIGHT = 1080, 1920

# Streams with these Twitch labels are skipped: Instagram and TikTok limit
# or remove that kind of content, and it can get the account flagged.
SKIP_LABELS = {"Gambling", "SexualThemes", "DrugsIntoxication"}

BLOCKED_TITLE_WORDS = [r"\bnsfw\b", r"\bleak(ed)?\b", r"\bdox", r"\bnude"]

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


@dataclass
class Clip:
    id: str
    url: str
    title: str
    broadcaster: str          # display name
    broadcaster_login: str
    game: str
    views: int
    seconds: float
    created_at: str

    @property
    def channel_url(self) -> str:
        return f"https://twitch.tv/{self.broadcaster_login}"


class TwitchError(RuntimeError):
    pass


class Twitch:
    """Read-only Twitch API access with an app token (no user login)."""

    def __init__(self, session=None):
        if session is None:
            import requests
            session = requests.Session()
        self.session = session
        self._token = None
        self._games = {}

    def token(self) -> str:
        if self._token is None:
            response = self.session.post(TOKEN_URL, data={
                "client_id": os.environ["TWITCH_CLIENT_ID"],
                "client_secret": os.environ["TWITCH_CLIENT_SECRET"],
                "grant_type": "client_credentials",
            })
            if response.status_code >= 400:
                raise TwitchError(f"Twitch login failed (HTTP {response.status_code}): "
                                  "check TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET.")
            self._token = response.json()["access_token"]
        return self._token

    def get(self, path: str, params) -> list[dict]:
        response = self.session.get(f"{HELIX}/{path}", params=params, headers={
            "Client-Id": os.environ["TWITCH_CLIENT_ID"],
            "Authorization": f"Bearer {self.token()}",
        })
        if response.status_code >= 400:
            raise TwitchError(f"Twitch {path}: HTTP {response.status_code} "
                              f"{response.text[:200]}")
        return response.json().get("data", [])

    def trending_streamers(self, language: str, limit: int) -> list[dict]:
        """Live streamers with the most viewers right now, biggest first."""

        streams = self.get("streams", {"first": 100, "language": language,
                                       "type": "live"})
        picked, seen = [], set()
        for stream in sorted(streams, key=lambda s: -s.get("viewer_count", 0)):
            labels = set(stream.get("content_classification_labels") or [])
            if labels & SKIP_LABELS or stream["user_id"] in seen:
                continue
            seen.add(stream["user_id"])
            picked.append({"id": stream["user_id"], "login": stream["user_login"],
                           "name": stream["user_name"]})
            if len(picked) >= limit:
                break
        return picked

    def users(self, logins: list[str]) -> list[dict]:
        found = self.get("users", [("login", login) for login in logins[:100]])
        return [{"id": u["id"], "login": u["login"], "name": u["display_name"]}
                for u in found]

    def game_name(self, game_id: str) -> str:
        if not game_id:
            return ""
        if game_id not in self._games:
            found = self.get("games", {"id": game_id})
            self._games[game_id] = found[0]["name"] if found else ""
        return self._games[game_id]

    def top_clips(self, streamer: dict, since: datetime, until: datetime,
                  count: int = 10) -> list[Clip]:
        """The streamer's most-viewed clips made between since and until."""

        found = self.get("clips", {
            "broadcaster_id": streamer["id"], "first": count,
            "started_at": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ended_at": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        return [Clip(id=c["id"], url=c["url"], title=c["title"].strip(),
                     broadcaster=c["broadcaster_name"],
                     broadcaster_login=streamer["login"],
                     game=self.game_name(c.get("game_id", "")),
                     views=c["view_count"], seconds=c.get("duration", 0),
                     created_at=c["created_at"])
                for c in found]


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


def acceptable(clip: Clip, min_views: int) -> bool:
    if clip.views < min_views:
        return False
    if not MIN_CLIP_SECONDS <= clip.seconds <= MAX_CLIP_SECONDS:
        return False
    return not any(re.search(p, clip.title, re.IGNORECASE)
                   for p in BLOCKED_TITLE_WORDS)


def pick_clips(twitch: Twitch, count: int, posted: dict, now=None) -> list[Clip]:
    """The day's clips: most-viewed first, at most one per streamer."""

    now = now or datetime.now(timezone.utc)
    blocked = set(_list("CLIPS_BLOCKED"))
    only = _list("CLIPS_STREAMERS")
    min_views = _int("CLIPS_MIN_VIEWS", 1000)

    if only:
        streamers = twitch.users(only)
    else:
        language = os.getenv("CLIPS_LANGUAGE") or "en"
        streamers = twitch.trending_streamers(language, limit=max(15, count * 4))
    streamers = [s for s in streamers if s["login"].lower() not in blocked]

    candidates = []
    for streamer in streamers:
        try:
            clips = twitch.top_clips(streamer, now - timedelta(days=2), now)
        except TwitchError as error:
            logger.error(f"Clips for {streamer['login']}: {error}")
            continue
        for clip in clips:
            if clip.id not in posted and acceptable(clip, min_views):
                candidates.append(clip)
                break  # this streamer's best unposted clip

    candidates.sort(key=lambda c: -c.views)
    return candidates[:count]


# ---------- words ----------

def _tag(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", text)


def caption(clip: Clip, hook: str | None = None) -> str:
    """Hook, credit to the streamer, then hashtags (under 2,200 chars)."""

    tags = [_tag(clip.broadcaster), _tag(clip.game), "twitch", "twitchclips",
            "streamer", "clips", "fyp"]
    seen, hashtags = set(), []
    for tag in tags:
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            hashtags.append("#" + tag)
    lines = [hook or clip.title,
             f"🎥 {clip.broadcaster} on Twitch: {clip.channel_url}",
             " ".join(hashtags)]
    return "\n\n".join(lines)[:2200]


def write_hook(clip: Clip, router=None) -> str:
    """A short, punchy on-screen line. Falls back to the clip's own title."""

    if router is None or not os.getenv("ANTHROPIC_API_KEY"):
        return clip.title
    prompt = (
        "Write ONE short hook (max 8 words) to put on top of a viral "
        f"streamer clip. Streamer: {clip.broadcaster}. Game: {clip.game or 'n/a'}. "
        f"Clip title: \"{clip.title}\". Make people want to watch to the end. "
        "No hashtags, no emojis, no quotes, no clickbait lies, don't invent "
        "facts that aren't in the title. Reply with the hook only."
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
    result = subprocess.run(
        [sys.executable, "-m", "yt_dlp", "--quiet", "--no-warnings",
         "-f", "best[ext=mp4]/best", "-o", str(out), clip.url],
        capture_output=True, text=True)
    if result.returncode != 0 or not out.exists():
        raise RuntimeError(f"Download failed for {clip.url}: {result.stderr[-500:]}")
    return out


def wrap(text: str, width: int = 22, lines: int = 3) -> str:
    return "\n".join(textwrap.wrap(text, width)[:lines])


def vertical_filter(hook_file: Path, credit_file: Path) -> str:
    """Blurred, darkened copy filling 9:16, the clip slightly zoomed in the
    middle, the hook above and the credit below."""

    w, h = WIDTH, HEIGHT
    fg_w = int(w * 1.2)  # slight zoom: the clip reads bigger on a phone
    return (
        f"[0:v]split[a][b];"
        f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"boxblur=25:4,eq=brightness=-0.25[bg];"
        f"[b]scale={fg_w}:-2,crop={w}:ih[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        f"drawtext=fontfile={FONT}:textfile={hook_file}:fontsize=74:"
        f"fontcolor=white:borderw=6:bordercolor=black:line_spacing=14:text_align=C:"
        f"x=(w-text_w)/2:y=h*0.17,"
        f"drawtext=fontfile={FONT}:textfile={credit_file}:fontsize=46:"
        f"fontcolor=white:borderw=4:bordercolor=black:"
        f"x=(w-text_w)/2:y=h*0.78,"
        f"fps=30,format=yuv420p[v]"
    )


def make_vertical(source: Path, out: Path, hook: str, clip: Clip,
                  workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    hook_file = workdir / "hook.txt"
    credit_file = workdir / "credit.txt"
    hook_file.write_text(wrap(hook))
    credit_file.write_text(f"twitch.tv/{clip.broadcaster_login}")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source),
         "-filter_complex", vertical_filter(hook_file, credit_file),
         "-map", "[v]", "-map", "0:a?", "-t", str(MAX_CLIP_SECONDS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
        capture_output=True, text=True)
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
    poster = BufferPoster(api_key=key, ai_generated=False,
                          services=os.getenv("BUFFER_CLIPS_SERVICES")
                          or "tiktok,instagram")
    try:
        channels = poster.channels()
    except Exception as error:
        print(f"Clips Buffer login failed: {error}")
        return None
    if not channels:
        print("Clips Buffer account has no TikTok/Instagram channel connected.")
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

    posted = load_posted()
    clips = pick_clips(Twitch(), count, posted)
    if not clips:
        print("No new clips found.")
        return 1

    for clip in clips:
        print(f"[pick] {clip.broadcaster} ({clip.game}) {clip.views:,} views, "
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
            hook = write_hook(clip, router)
            raw = download(clip, work / clip.id / "source.mp4")
            video = make_vertical(raw, VIDEO_DIR / f"{clip.id}.mp4", hook, clip,
                                  work / clip.id)
            print(f"[built] {clip.id}: {video} — {hook}")
            record = {**asdict(clip), "hook": hook, "video": str(video)}

            if poster:
                due = None if args.now else schedule(today, index)
                results = poster.post(video, {}, due_at=due,
                                      caption=caption(clip, hook))
                record.update(buffer=results, due_at=due)
                for service, result in results.items():
                    print(f"[{service}] {clip.id}: {result} (goes live {due or 'now'})")
                posted[clip.id] = today.isoformat()
                save_posted(posted)

            (DATA_DIR / f"{clip.id}.json").write_text(json.dumps(record, indent=1))
        except Exception as error:
            logger.error(f"Clip {clip.id} failed: {error}")
            print(f"[failed] {clip.id}: {error}")
            failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

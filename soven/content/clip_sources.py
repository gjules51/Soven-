"""
Where streamer clips come from.

    Twitch   official API (TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET)
    Kick     Kick's website API: no key needed, but not an official API, so
             it can change or block us; the clips run then goes on with
             Twitch alone
    YouTube  not a clip source: its trending live gaming streams only say
             WHICH streamers are hot right now (YOUTUBE_API_KEY); their
             clips are then taken from Twitch or Kick

Every source gives streamers as {"platform", "id", "login", "name"} and has
trending_streamers(language, limit), users(names) and
top_clips(streamer, since, until).
"""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from soven.logger import logger

SITES = {"twitch": ("Twitch", "twitch.tv"), "kick": ("Kick", "kick.com")}


@dataclass
class Clip:
    id: str
    url: str                  # clip page (what yt-dlp downloads)
    title: str
    broadcaster: str          # display name
    broadcaster_login: str
    game: str
    views: int
    seconds: float
    created_at: str
    platform: str = "twitch"
    media: str = ""           # direct video link, when the site gives one
    origin: str = "streamer"  # how it was found: "streamer" or "game" (trending game)
    trend: bool = False       # streamer whose posts are getting views right now
    niche: bool = False       # one of the account's core streamers (clips.NICHE)

    def age_hours(self, now: datetime | None = None) -> float | None:
        made = _parse_time(self.created_at) if self.created_at else None
        if made is None:
            return None
        if made.tzinfo is None:
            made = made.replace(tzinfo=timezone.utc)
        now = now or datetime.now(timezone.utc)
        return max(0.0, (now - made).total_seconds() / 3600)

    def heat(self, now: datetime | None = None) -> float:
        """How fast the clip is gaining views, as views per day: a moment that
        is spreading right now beats an older clip with more views in total.
        Clips without a known age count their total views."""

        age = self.age_hours(now)
        if age is None:
            return float(self.views)
        return self.views * 24 / max(1.0, age)

    @property
    def site(self) -> str:
        return SITES[self.platform][0]

    @property
    def credit(self) -> str:
        return f"{SITES[self.platform][1]}/{self.broadcaster_login}"

    @property
    def channel_url(self) -> str:
        return f"https://{self.credit}"


def _browser_session():
    """Kick sits behind Cloudflare, which turns away plain scripts; curl_cffi
    looks like a real Chrome. Falls back to requests when not installed."""

    try:
        from curl_cffi import requests as browser_requests
        return browser_requests.Session(impersonate="chrome")
    except Exception:
        import requests
        return requests.Session()


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------- Twitch ----------

HELIX = "https://api.twitch.tv/helix"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"

# Streams with these Twitch labels are skipped: Instagram and TikTok limit
# or remove that kind of content, and it can get the account flagged.
SKIP_LABELS = {"Gambling", "SexualThemes", "DrugsIntoxication"}


class SourceError(RuntimeError):
    pass


TwitchError = SourceError


class Twitch:
    """Read-only Twitch API access with an app token (no user login)."""

    platform = "twitch"

    def __init__(self, session=None):
        if session is None:
            import requests
            session = requests.Session()
        self.session = session
        self._token = None
        self._games = {}

    @staticmethod
    def available() -> bool:
        return bool(os.getenv("TWITCH_CLIENT_ID") and os.getenv("TWITCH_CLIENT_SECRET"))

    def token(self) -> str:
        if self._token is None:
            response = self.session.post(TOKEN_URL, data={
                "client_id": os.environ["TWITCH_CLIENT_ID"],
                "client_secret": os.environ["TWITCH_CLIENT_SECRET"],
                "grant_type": "client_credentials",
            })
            if response.status_code >= 400:
                raise SourceError(f"Twitch login failed (HTTP {response.status_code}): "
                                  "check TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET.")
            self._token = response.json()["access_token"]
        return self._token

    def get(self, path: str, params) -> list[dict]:
        response = self.session.get(f"{HELIX}/{path}", params=params, headers={
            "Client-Id": os.environ["TWITCH_CLIENT_ID"],
            "Authorization": f"Bearer {self.token()}",
        })
        if response.status_code >= 400:
            raise SourceError(f"Twitch {path}: HTTP {response.status_code} "
                              f"{response.text[:200]}")
        return response.json().get("data", [])

    def _streamer(self, user_id, login, name) -> dict:
        return {"platform": "twitch", "id": user_id, "login": login, "name": name}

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
            picked.append(self._streamer(stream["user_id"], stream["user_login"],
                                         stream["user_name"]))
            if len(picked) >= limit:
                break
        return picked

    def users(self, logins: list[str]) -> list[dict]:
        valid = [n for n in logins if re.fullmatch(r"[a-z0-9_]{3,25}", n)]
        if not valid:
            return []
        found = self.get("users", [("login", login) for login in valid[:100]])
        return [self._streamer(u["id"], u["login"], u["display_name"]) for u in found]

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
                     created_at=c["created_at"], platform="twitch")
                for c in found]


    def top_games(self, limit: int = 8) -> list[dict]:
        """The games and categories most watched on Twitch right now."""

        return [{"id": g["id"], "name": g["name"]}
                for g in self.get("games/top", {"first": min(100, limit)})][:limit]

    def game_clips(self, game: dict, since: datetime, until: datetime,
                   count: int = 20) -> list[Clip]:
        """The most-viewed clips of a game between since and until, from any
        streamer: the moments everyone is clipping right now."""

        found = self.get("clips", {
            "game_id": game["id"], "first": count,
            "started_at": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ended_at": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        clips = []
        for c in found:
            if c.get("language") and c["language"] != (os.getenv("CLIPS_LANGUAGE") or "en"):
                continue
            login = re.sub(r"[^a-z0-9_]", "", c["broadcaster_name"].lower())
            if not login:
                continue
            self._games.setdefault(game["id"], game["name"])
            clips.append(Clip(id=c["id"], url=c["url"], title=c["title"].strip(),
                              broadcaster=c["broadcaster_name"], broadcaster_login=login,
                              game=game["name"], views=c["view_count"],
                              seconds=c.get("duration", 0), created_at=c["created_at"],
                              platform="twitch", origin="game"))
        return clips


# ---------- Kick ----------

KICK = "https://kick.com"

# Kick is full of casino streams; those are never posted.
GAMBLING = re.compile(r"slot|casino|gambl|poker|blackjack|roulette|stake|betting",
                      re.IGNORECASE)


LANGUAGE_NAMES = {"en": "english", "es": "spanish", "pt": "portuguese", "fr": "french",
                  "de": "german", "ar": "arabic", "it": "italian", "ru": "russian"}


def kick_language_ok(stream: dict, language: str) -> bool:
    """Kick's livestream list can mix languages: keep a stream only when its
    stated language matches (no stated language: keep it)."""

    channel = stream.get("channel") or {}
    stated = (stream.get("language") or channel.get("language")
              or (stream.get("livestream") or {}).get("language") or "")
    if not isinstance(stated, str) or not stated.strip():
        return True
    stated = stated.strip().lower()
    wanted = language.lower()
    return stated in (wanted, LANGUAGE_NAMES.get(wanted, wanted)) or stated.startswith(wanted + "-")


class Kick:
    """Kick's website API. Not official: shapes are read defensively."""

    platform = "kick"

    def __init__(self, session=None):
        self.session = session or _browser_session()

    @staticmethod
    def available() -> bool:
        return True

    def get(self, path: str, params=None):
        response = self.session.get(f"{KICK}{path}", params=params or {}, headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
        })
        if response.status_code >= 400:
            raise SourceError(f"Kick {path}: HTTP {response.status_code} (Kick may "
                              "be blocking automated requests)")
        try:
            return response.json()
        except ValueError:
            raise SourceError(f"Kick {path}: answered with a web page, not data")

    @staticmethod
    def _items(data, *keys) -> list:
        if isinstance(data, list):
            return data
        for key in keys:
            value = (data or {}).get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                inner = Kick._items(value, *keys)
                if inner:
                    return inner
        return []

    @staticmethod
    def _category_names(item: dict) -> list[str]:
        names = [c.get("name", "") for c in item.get("categories") or []
                 if isinstance(c, dict)]
        category = item.get("category")
        if isinstance(category, dict):
            names.append(category.get("name", ""))
        return [n for n in names if n]

    def _streamer(self, slug, name, user_id="") -> dict:
        return {"platform": "kick", "id": str(user_id or slug), "login": slug,
                "name": name or slug}

    def trending_streamers(self, language: str, limit: int) -> list[dict]:
        data = self.get(f"/stream/livestreams/{language}",
                        {"page": 1, "limit": 24, "sort": "desc"})
        streams = self._items(data, "data", "livestreams")
        picked, seen = [], set()
        for stream in sorted(streams, key=lambda s: -int(
                s.get("viewer_count") or s.get("viewers") or 0)):
            channel = stream.get("channel") or {}
            slug = channel.get("slug") or stream.get("slug")
            if not slug or slug in seen:
                continue
            if stream.get("is_mature") or any(
                    GAMBLING.search(n) for n in self._category_names(stream)):
                continue
            if not kick_language_ok(stream, language):
                continue
            seen.add(slug)
            user = channel.get("user") or {}
            picked.append(self._streamer(slug, user.get("username") or slug,
                                         channel.get("id")))
            if len(picked) >= limit:
                break
        return picked

    def users(self, names: list[str]) -> list[dict]:
        found = []
        for name in names[:15]:
            if not re.fullmatch(r"[a-z0-9_-]{3,25}", name):
                continue
            try:
                channel = self.get(f"/api/v2/channels/{name}")
            except SourceError:
                continue
            if isinstance(channel, dict) and channel.get("slug"):
                user = channel.get("user") or {}
                found.append(self._streamer(channel["slug"],
                                            user.get("username"), channel.get("id")))
        return found

    def top_clips(self, streamer: dict, since: datetime, until: datetime,
                  count: int = 10) -> list[Clip]:
        slug = streamer["login"]
        data = self.get(f"/api/v2/channels/{slug}/clips",
                        {"sort": "view", "time": "week"})
        clips = []
        for c in self._items(data, "clips", "data"):
            made = _parse_time(c.get("created_at", ""))
            if made and not since <= made <= until:
                continue
            categories = self._category_names(c)
            if any(GAMBLING.search(n) for n in categories) or c.get("is_mature"):
                continue
            media = c.get("video_url") or c.get("clip_url") or ""
            clips.append(Clip(
                id=str(c["id"]), url=f"{KICK}/{slug}/clips/{c['id']}",
                title=(c.get("title") or "").strip(),
                broadcaster=streamer["name"], broadcaster_login=slug,
                game=categories[0] if categories else "",
                views=int(c.get("views") or c.get("view_count") or 0),
                seconds=float(c.get("duration") or 0),
                created_at=c.get("created_at", ""), platform="kick", media=media))
        clips.sort(key=lambda clip: -clip.views)
        return clips[:count]


# ---------- YouTube (who is trending, not clips) ----------

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
GAMING = "20"


def handle_names(channel: dict) -> list[str]:
    """Names a YouTube channel probably uses on Twitch/Kick: its @handle,
    then its title without spaces."""

    snippet = channel.get("snippet") or {}
    names = []
    for raw in (snippet.get("customUrl", "").lstrip("@"), snippet.get("title", "")):
        name = re.sub(r"[^a-z0-9_]", "", raw.lower())
        if name and name not in names:
            names.append(name)
    return names


class YouTubeTrends:

    def __init__(self, session=None):
        if session is None:
            import requests
            session = requests.Session()
        self.session = session

    @staticmethod
    def available() -> bool:
        return bool(os.getenv("YOUTUBE_API_KEY")) and (
            os.getenv("CLIPS_YOUTUBE_TRENDS", "1").strip().lower()
            not in ("0", "no", "off", "false"))

    def get(self, path: str, params: dict) -> list[dict]:
        response = self.session.get(f"{YOUTUBE_API}/{path}", params={
            **params, "key": os.environ["YOUTUBE_API_KEY"]})
        if response.status_code >= 400:
            raise SourceError(f"YouTube {path}: HTTP {response.status_code} "
                              f"{response.text[:200]}")
        return response.json().get("items", [])

    def trending_names(self, language: str = "en", region: str = "US",
                       limit: int = 20) -> list[str]:
        """Likely Twitch/Kick names of the YouTube gaming channels that are
        live with the most viewers right now, then of today's trending
        gaming videos."""

        live = self.get("search", {
            "part": "snippet", "eventType": "live", "type": "video",
            "videoCategoryId": GAMING, "order": "viewCount", "regionCode": region,
            "relevanceLanguage": language, "maxResults": 25})
        popular = self.get("videos", {
            "part": "snippet", "chart": "mostPopular", "videoCategoryId": GAMING,
            "regionCode": region, "maxResults": 25})
        channel_ids = []
        for item in live + popular:
            channel_id = (item.get("snippet") or {}).get("channelId")
            if channel_id and channel_id not in channel_ids:
                channel_ids.append(channel_id)
        channel_ids = channel_ids[:limit]
        if not channel_ids:
            return []
        channels = {c["id"]: c for c in self.get(
            "channels", {"part": "snippet", "id": ",".join(channel_ids)})}
        names = []
        for channel_id in channel_ids:
            for name in handle_names(channels.get(channel_id, {})):
                if name not in names:
                    names.append(name)
        logger.info(f"YouTube trending streamers: {', '.join(names)}")
        return names

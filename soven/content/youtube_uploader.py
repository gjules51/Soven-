"""
SOVEN YouTube Uploader

Uploads finished Shorts to YouTube with the official YouTube Data API v3.

One-time login (run on your own computer, opens a browser):
    python -m soven.content.youtube_uploader login

That saves youtube_token.json in the project root (never commit it).
For GitHub Actions, put these three values in repository secrets instead:
    YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN
(`login` prints them for you.)

Test the login (prints nothing secret):
    python -m soven.content.youtube_uploader check

A second channel (Averageklips) logs in the same way with --clips: sign in
as THAT channel's Google account. Its secrets are CLIPS_YOUTUBE_REFRESH_TOKEN
and, from its own Google Cloud project so it has its own upload quota,
CLIPS_YOUTUBE_CLIENT_ID and CLIPS_YOUTUBE_CLIENT_SECRET (without them it uses
YOUTUBE_CLIENT_ID/SECRET and shares their quota):
    python -m soven.content.youtube_uploader login --clips
    python -m soven.content.youtube_uploader check --clips

Upload a video by hand:
    python -m soven.content.youtube_uploader upload video.mp4 data/content/2026-12-06.json
"""

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CLIENT_SECRET_FILE = PROJECT_ROOT / "client_secret.json"
TOKEN_FILE = PROJECT_ROOT / "youtube_token.json"

# The publishing login: uploading, plus playlists and thumbnails
# ("youtube"). A login made before "youtube" was added still uploads;
# reconnect it (get_youtube_token.py) to turn playlists on.
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]
# The stats login, kept separate and read-only: watch time, retention and
# the rest of YouTube Analytics. It can't upload, edit or delete anything.
# Secrets: YOUTUBE_STATS_REFRESH_TOKEN / CLIPS_YOUTUBE_STATS_REFRESH_TOKEN.
STATS_SCOPES = [
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
# The comments login, also separate: Google requires this permission to reply
# to comments. Secret: YOUTUBE_COMMENTS_REFRESH_TOKEN.
COMMENT_SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
ACCESS = {"publishing": ("YOUTUBE_REFRESH_TOKEN", SCOPES),
          "stats": ("YOUTUBE_STATS_REFRESH_TOKEN", STATS_SCOPES),
          "comments": ("YOUTUBE_COMMENTS_REFRESH_TOKEN", COMMENT_SCOPES)}
TOKEN_URI = "https://oauth2.googleapis.com/token"

# 27 = Education. Change to 22 (People & Blogs) if you prefer.
DEFAULT_CATEGORY_ID = "27"
MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_CHARS = 5000


def build_metadata(package: dict, privacy: str = "private", publish_at=None) -> dict:
    """Turn a content package into a YouTube video resource.

    publish_at (RFC 3339) schedules the video: YouTube requires it to be
    uploaded as private, then it goes public at that time.
    """

    script = package.get("script") or {}
    title = (script.get("title") or "").strip()
    is_short = package.get("format", "short") == "short"

    if (is_short and "#shorts" not in title.lower()
            and len(title) + 8 <= MAX_TITLE_CHARS):
        title = f"{title} #Shorts"

    lines = [script.get("description", "").strip()]

    if script.get("scripture_quote"):
        lines.append(
            f"\n\"{script['scripture_quote']}\" — {script.get('scripture_reference', '')}"
        )

    lines.append("\n" + (package.get("disclosure") or (
        "This video was made with the help of AI. Scripture and the lives "
        "of the saints are taken from the Orthodox Church calendar.")))

    credits = package.get("credits") or []

    if credits:
        lines.append("\nImage and video credits:\n" + "\n".join(credits))

    hashtags = " ".join(
        "#" + tag.replace(" ", "") for tag in script.get("tags", [])[:5]
    )

    if hashtags:
        lines.append("\n" + hashtags)

    status = {
        "privacyStatus": "private" if publish_at else privacy,
        "selfDeclaredMadeForKids": False,
        # YouTube's altered/synthetic content disclosure.
        "containsSyntheticMedia": True,
    }

    if publish_at:
        status["publishAt"] = publish_at

    return {
        "snippet": {
            "title": title[:MAX_TITLE_CHARS],
            "description": "\n".join(lines)[:MAX_DESCRIPTION_CHARS],
            "tags": script.get("tags", []),
            "categoryId": package.get("category_id") or DEFAULT_CATEGORY_ID,
        },
        "status": status,
    }


CREDENTIAL_NAMES = (
    "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
)


def _env(name: str) -> str:
    """Read a setting, dropping stray spaces, line breaks and quotes that
    often sneak in when pasting into GitHub secrets or .env."""

    return (os.getenv(name) or "").strip().strip("\"'").strip()


def fingerprint(value: str) -> str:
    """Safe-to-print summary of a secret: its length and a short hash.
    Compare fingerprints between your Mac and the GitHub log to spot a
    mismatched or mis-pasted secret, without revealing it."""

    import hashlib

    if not value:
        return "MISSING"
    digest = hashlib.sha256(value.encode()).hexdigest()[:8]
    return f"len={len(value)} sha={digest}"


def _setting(name: str, prefix: str = "") -> str:
    """CLIPS_YOUTUBE_CLIENT_ID etc. for a second channel; the client id and
    secret fall back to the main ones (same Google Cloud project)."""

    value = _env(prefix + name)
    if not value and prefix and not name.endswith("REFRESH_TOKEN"):
        value = _env(name)
    return value


def token_file(prefix: str = "") -> Path:
    if not prefix:
        return TOKEN_FILE
    return PROJECT_ROOT / f"youtube_token_{prefix.strip('_').lower()}.json"


def has_login(prefix: str = "") -> bool:
    import soven.settings  # noqa: F401  loads .env when present

    return bool(_env(prefix + "YOUTUBE_REFRESH_TOKEN")) or token_file(prefix).exists()


def credential_fingerprints(prefix: str = "") -> dict:
    import soven.settings  # noqa: F401  loads .env when present

    return {prefix + name: fingerprint(_setting(name, prefix)) for name in CREDENTIAL_NAMES}


def load_credentials(prefix: str = "", token: str = "YOUTUBE_REFRESH_TOKEN"):
    """Load OAuth credentials from env vars (CI) or youtube_token.json.
    token="YOUTUBE_STATS_REFRESH_TOKEN" loads the read-only stats login."""

    import soven.settings  # noqa: F401  loads .env when present
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    refresh_token = _setting(token, prefix)
    saved = token_file(prefix)

    if not refresh_token and token != "YOUTUBE_REFRESH_TOKEN":
        flag = "--comments" if "COMMENTS" in token else "--stats"
        raise RuntimeError(f"No {prefix}{token} secret: that login isn't connected "
                           f"(get_youtube_token.py {flag}{' --clips' if prefix else ''}).")
    if refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            client_id=_setting("YOUTUBE_CLIENT_ID", prefix),
            client_secret=_setting("YOUTUBE_CLIENT_SECRET", prefix),
            token_uri=TOKEN_URI,
            # No scopes asked on refresh: Google returns whatever this login
            # was granted, so an upload-only login keeps working.
        )
    elif saved.exists():
        creds = Credentials.from_authorized_user_file(str(saved))
    else:
        raise RuntimeError(
            "No YouTube login found. Run: "
            "python -m soven.content.youtube_uploader login"
            + (" --clips" if prefix == "CLIPS_" else "")
        )

    if not creds.valid:
        creds.refresh(Request())

    return creds


def login(prefix: str = ""):
    """One-time browser login. Saves a refresh token."""

    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_SECRET_FILE.exists():
        raise RuntimeError(
            f"Put your OAuth client file at {CLIENT_SECRET_FILE} "
            "(Google Cloud > Credentials > OAuth client > Download JSON)."
        )

    flow = InstalledAppFlow.from_client_secrets_file(
        str(CLIENT_SECRET_FILE), SCOPES
    )
    creds = flow.run_local_server(port=0, prompt="consent")

    saved = token_file(prefix)
    saved.write_text(creds.to_json())

    print(f"Saved login to {saved}")
    print("\nFor GitHub Actions, add these repository secrets:")
    print(f"  {prefix}YOUTUBE_CLIENT_ID     = {creds.client_id}")
    print(f"  {prefix}YOUTUBE_CLIENT_SECRET = (client_secret from client_secret.json)")
    print(f"  {prefix}YOUTUBE_REFRESH_TOKEN = (refresh_token from {saved.name})")


# ---------- sign-in by link ----------

REDIRECT_URI = "http://localhost"
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"


def sign_in_link(prefix: str = "", access: str = "publishing") -> str:
    """The Google sign-in page for this client. After signing in, the
    browser goes to http://localhost/?code=... (the page won't load: that's
    expected); the code is in the address bar."""

    from urllib.parse import urlencode

    return AUTH_URI + "?" + urlencode({
        "client_id": _setting("YOUTUBE_CLIENT_ID", prefix),
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(ACCESS[access][1]),
        "access_type": "offline",
        "prompt": "consent select_account",
    })


def code_from(text: str) -> str:
    """The code, from the code itself or the whole address-bar link."""

    from urllib.parse import parse_qs, unquote, urlparse

    text = (text or "").strip()
    if "code=" in text:
        found = parse_qs(urlparse(text).query).get("code") or parse_qs(text).get("code")
        if found:
            return found[0].strip()
        text = text.split("code=", 1)[1].split("&", 1)[0]
    return unquote(text).strip()


def exchange_code(text: str, prefix: str = "", session=None) -> str:
    """Turn the sign-in code into a refresh token."""

    if session is None:
        import requests
        session = requests.Session()
    response = session.post(TOKEN_URI, data={
        "code": code_from(text),
        "client_id": _setting("YOUTUBE_CLIENT_ID", prefix),
        "client_secret": _setting("YOUTUBE_CLIENT_SECRET", prefix),
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    })
    data = response.json() if response.content else {}
    if response.status_code >= 400 or not data.get("refresh_token"):
        problem = data.get("error_description") or data.get("error") or response.status_code
        raise RuntimeError(f"Google did not give a refresh token: {problem}")
    return data["refresh_token"]


class YouTubeUploader:

    def __init__(self, service=None, prefix: str = ""):
        self._service = service
        self.prefix = prefix

    @property
    def service(self):
        if self._service is None:
            from googleapiclient.discovery import build

            self._service = build(
                "youtube", "v3", credentials=load_credentials(self.prefix),
                cache_discovery=False,
            )
        return self._service

    def upload(self, video_path, package: dict, privacy="private",
               publish_at=None) -> str:
        """Upload a video and return its YouTube video ID."""

        if package.get("status") != "approved":
            raise ValueError(
                f"Refusing to upload content with status "
                f"'{package.get('status')}'."
            )

        return self.upload_with(
            video_path, build_metadata(package, privacy=privacy, publish_at=publish_at))

    def upload_with(self, video_path, body: dict) -> str:
        """Upload a video with a ready YouTube video resource; returns its ID."""

        from googleapiclient.http import MediaFileUpload

        video_path = Path(video_path)

        if not video_path.exists():
            raise FileNotFoundError(video_path)

        media = MediaFileUpload(
            str(video_path), mimetype="video/mp4",
            chunksize=-1, resumable=True,
        )

        request = self.service.videos().insert(
            part="snippet,status", body=body, media_body=media,
        )

        response = None

        while response is None:
            _, response = request.next_chunk()

        return response["id"]

    def set_thumbnail(self, video_id: str, image_path) -> None:
        """Custom thumbnail (50 quota units). The channel must be
        phone-verified on YouTube for custom thumbnails."""

        from googleapiclient.http import MediaFileUpload

        self.service.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(image_path), mimetype="image/jpeg"),
        ).execute()

    def playlist_id(self, title: str) -> str:
        """The channel's playlist with this title, made (public) if missing."""

        cache = self.__dict__.setdefault("_playlists", None)
        if cache is None:
            cache, token = {}, None
            while True:
                page = self.service.playlists().list(
                    part="snippet", mine=True, maxResults=50, pageToken=token).execute()
                for entry in page.get("items", []):
                    cache[entry["snippet"]["title"].strip().lower()] = entry["id"]
                token = page.get("nextPageToken")
                if not token:
                    break
            self._playlists = cache
        key = title.strip().lower()
        if key not in cache:
            made = self.service.playlists().insert(part="snippet,status", body={
                "snippet": {"title": title},
                "status": {"privacyStatus": "public"},
            }).execute()
            cache[key] = made["id"]
        return cache[key]

    def add_to_playlist(self, video_id: str, title: str) -> str:
        """Add a video to the named playlist (50 quota units); returns its id."""

        playlist = self.playlist_id(title)
        self.service.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": playlist,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }}).execute()
        return playlist


# ---------- thumbnails and playlists ----------

THUMBNAIL_SIZE = (1280, 720)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _wrap(words: list, width: int = 14) -> list:
    lines, current = [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    return lines + ([current] if current else [])


def make_thumbnail(image, text: str, out_path) -> Path:
    """A 1280x720 thumbnail: the video's opening picture, darkened at the
    bottom, with 2-4 big words. Needs ffmpeg."""

    import subprocess

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = THUMBNAIL_SIZE
    words = (text or "").upper().replace("'", "\u2019").split()[:6]
    lines = _wrap(words)[:2]
    size = 150 if max((len(l) for l in lines), default=0) <= 10 else 112
    filters = [f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
               "eq=contrast=1.15:saturation=1.2",
               # dark band behind the words so they read on any picture
               f"drawbox=x=0:y={h // 2}:w={w}:h={h // 2}:color=black@0.45:t=fill"]
    for index, line in enumerate(lines):
        y = h - 70 - (len(lines) - index) * (size + 10)
        safe = line.replace("\\", "").replace(":", "\\:").replace("%", "\\%")
        filters.append(f"drawtext=fontfile={FONT}:text='{safe}':fontsize={size}:"
                       f"fontcolor=white:borderw=8:bordercolor=black:x=70:y={y}")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(image),
                    "-vf", ",".join(filters), "-frames:v", "1", "-q:v", "3",
                    str(out_path)], check=True)
    return out_path


def is_scope_error(error) -> bool:
    text = str(error).lower()
    return "insufficient" in text and ("scope" in text or "permission" in text)


def check(prefix: str = "") -> bool:
    """Test the YouTube login with Google. Prints nothing secret."""

    print("YouTube login check" + (f" ({prefix.strip('_').lower()})" if prefix else ""))
    for name, fp in credential_fingerprints(prefix).items():
        print(f"  {name}: {fp}")

    try:
        load_credentials(prefix)
    except Exception as error:
        print(f"FAILED: {error}")
        print("  invalid_grant = Google rejected the refresh token: it was")
        print("  copied wrong, revoked, or made with a different OAuth client")
        print("  than YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET.")
        return False

    print("OK: Google accepted the YouTube login.")
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    prefix = "CLIPS_" if "--clips" in argv else ""
    argv = [a for a in argv if a != "--clips"]

    if argv[:1] == ["check"]:
        return 0 if check(prefix) else 1

    if argv[:1] == ["login"]:
        login(prefix)
        return 0

    if argv[:1] == ["upload"] and len(argv) >= 3:
        package = json.loads(Path(argv[2]).read_text())
        privacy = argv[3] if len(argv) > 3 else "private"
        video_id = YouTubeUploader().upload(argv[1], package, privacy)
        print(f"Uploaded: https://youtube.com/shorts/{video_id}")
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())

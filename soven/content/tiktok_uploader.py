"""
SOVEN TikTok Uploader

Posts finished Shorts to TikTok with the official Content Posting API
(Direct Post). Until TikTok approves the app, posts can only be private
("only me"); set TIKTOK_PRIVACY=PUBLIC_TO_EVERYONE after approval.

GitHub repository secrets:
    TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET   from the TikTok developer app
    TIKTOK_REFRESH_TOKEN                      from "connect" below

One-time connect:
    On your own computer, with the client key and secret in .env:
        python -m soven.content.tiktok_uploader connect
    Open the link, approve, and paste the code the page shows. The refresh
    token goes into .env, never on the screen; copy it from there into the
    GitHub secret. It is never made on GitHub: downloads of a public
    repository are open to everyone who is signed in.

Test the connection (prints nothing secret):
    python -m soven.content.tiktok_uploader check
"""

import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

API = "https://open.tiktokapis.com/v2"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
REDIRECT_URI = "https://gjules51.github.io/soven-site/callback.html"
SCOPES = "user.info.basic,video.upload,video.publish"

MAX_TITLE_CHARS = 2200
MAX_SINGLE_CHUNK = 64 * 1024 * 1024


def privacy_level() -> str:
    return (os.getenv("TIKTOK_PRIVACY") or "SELF_ONLY").strip().upper()


def enabled() -> bool:
    """TikTok posting is on only when its secrets are set."""
    return all(os.getenv(name) for name in
               ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"))


def login_link(client_key: str, state: str = "soven") -> str:
    return AUTH_URL + "?" + urlencode({
        "client_key": client_key,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "state": state,
    })


def build_caption(package: dict) -> str:
    """Title, then hashtags, within TikTok's caption limit."""

    script = package.get("script") or {}
    title = (script.get("title") or "").strip()
    # A channel's own base hashtags (package["base_tags"]); Lost Sheep's by default.
    base = package.get("base_tags") or ["orthodox", "orthodoxchristian", "faith"]
    tags = list(base) + [
        tag.replace(" ", "") for tag in script.get("tags", [])
    ]
    seen, hashtags = set(), []
    for tag in tags:
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            hashtags.append("#" + tag)
    return f"{title} {' '.join(hashtags[:8])}".strip()[:MAX_TITLE_CHARS]


class TikTokError(RuntimeError):
    pass


def _check(response) -> dict:
    try:
        body = response.json()
    except ValueError:
        raise TikTokError(f"TikTok HTTP {response.status_code}: {response.text[:200]}")

    error = body.get("error") or {}
    code = error.get("code") if isinstance(error, dict) else error

    if response.status_code >= 400 or (code and code != "ok"):
        message = error.get("message") if isinstance(error, dict) else body.get(
            "error_description")
        raise TikTokError(f"TikTok error {code}: {message}")
    return body


def exchange_code(code: str, session=None) -> dict:
    """One-time: turn the code from the callback page into tokens."""

    session = session or _session()
    response = session.post(f"{API}/oauth/token/", data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "code": code.strip(),
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    })
    return _check(response)


def _session():
    import requests
    return requests.Session()


class TikTokUploader:

    def __init__(self, session=None, sleep=time.sleep):
        self.session = session or _session()
        self.sleep = sleep
        self._token = None

    @property
    def token(self) -> str:
        if self._token is None:
            body = _check(self.session.post(f"{API}/oauth/token/", data={
                "client_key": os.environ["TIKTOK_CLIENT_KEY"],
                "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
                "grant_type": "refresh_token",
                "refresh_token": os.environ["TIKTOK_REFRESH_TOKEN"],
            }))
            self._token = body["access_token"]
        return self._token

    def _post(self, path: str, payload: dict) -> dict:
        return _check(self.session.post(
            f"{API}{path}", json=payload,
            headers={"Authorization": f"Bearer {self.token}",
                     "Content-Type": "application/json; charset=UTF-8"},
        ))

    def creator_info(self) -> dict:
        return self._post("/post/publish/creator_info/query/", {})["data"]

    def upload(self, video_path, package: dict) -> str:
        """Post one video. Returns TikTok's publish id."""

        video_path = Path(video_path)
        size = video_path.stat().st_size
        if size > MAX_SINGLE_CHUNK:
            raise TikTokError("Video is larger than 64 MB; not supported yet.")

        info = self.creator_info()
        privacy = privacy_level()
        allowed = info.get("privacy_level_options") or []
        if allowed and privacy not in allowed:
            # Unapproved apps may only post privately.
            privacy = "SELF_ONLY" if "SELF_ONLY" in allowed else allowed[0]

        init = self._post("/post/publish/video/init/", {
            "post_info": {
                "title": build_caption(package),
                "privacy_level": privacy,
                "disable_comment": bool(info.get("comment_disabled")),
                "disable_duet": bool(info.get("duet_disabled")),
                "disable_stitch": bool(info.get("stitch_disabled")),
                "is_aigc": True,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            },
        })["data"]

        with open(video_path, "rb") as video:
            put = self.session.put(init["upload_url"], data=video, headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(size),
                "Content-Range": f"bytes 0-{size - 1}/{size}",
            })
        if put.status_code >= 300:
            raise TikTokError(f"Video upload failed: HTTP {put.status_code}")

        publish_id = init["publish_id"]
        self.wait(publish_id)
        return publish_id

    def wait(self, publish_id: str, tries: int = 30) -> str:
        for _ in range(tries):
            data = self._post("/post/publish/status/fetch/",
                              {"publish_id": publish_id})["data"]
            status = data.get("status", "")
            if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
                return status
            if status == "FAILED":
                raise TikTokError(f"TikTok rejected the post: {data.get('fail_reason')}")
            self.sleep(10)
        return "PROCESSING"


def check() -> bool:
    if not enabled():
        print("TikTok is not set up (secrets missing); skipping.")
        return False
    try:
        info = TikTokUploader().creator_info()
    except Exception as error:
        print(f"TikTok login failed: {error}")
        return False
    print(f"TikTok connected as {info.get('creator_nickname', '?')}; "
          f"posting as {privacy_level()}.")
    return True


def connect(env_path=None, ask=None, session=None) -> int:
    """Sign in once; the refresh token goes into .env only."""

    import getpass
    from dotenv import load_dotenv, set_key

    env_path = Path(env_path or Path(__file__).resolve().parents[2] / ".env")
    env_path.touch(mode=0o600, exist_ok=True)
    env_path.chmod(0o600)
    load_dotenv(env_path)
    if not (os.getenv("TIKTOK_CLIENT_KEY") and os.getenv("TIKTOK_CLIENT_SECRET")):
        print(f"Put TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET in {env_path} first.")
        return 1
    print("Open this link and approve:\n" + login_link(os.environ["TIKTOK_CLIENT_KEY"]))
    tokens = exchange_code((ask or getpass.getpass)("Code from the page (stays hidden): "), session)
    set_key(str(env_path), "TIKTOK_REFRESH_TOKEN", tokens["refresh_token"])
    env_path.chmod(0o600)
    print(f"Saved TIKTOK_REFRESH_TOKEN to {env_path}. Now put it in the GitHub secret.")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv else "check"

    if command == "login-link":
        print(login_link(os.environ["TIKTOK_CLIENT_KEY"]))
        return 0
    if command == "connect":
        return connect()
    if command == "check":
        return 0 if check() else 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())

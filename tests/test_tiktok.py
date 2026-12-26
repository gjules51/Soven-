"""TikTok uploader tests (no network: TikTok is faked)."""

import pytest

from soven.content import tiktok_uploader as tt


class Resp:
    def __init__(self, body=None, status=200):
        self.body, self.status_code, self.text = body or {}, status, ""

    def json(self):
        return self.body


class FakeTikTok:
    def __init__(self, privacy_options=("SELF_ONLY",), statuses=("PUBLISH_COMPLETE",)):
        self.calls = []
        self.privacy_options = list(privacy_options)
        self.statuses = list(statuses)

    def post(self, url, json=None, data=None, headers=None):
        self.calls.append((url, json or data))
        ok = {"error": {"code": "ok"}}
        if url.endswith("/oauth/token/"):
            return Resp({"access_token": "AT", "refresh_token": "RT"})
        if url.endswith("/creator_info/query/"):
            return Resp({**ok, "data": {"creator_nickname": "shepherd",
                                        "privacy_level_options": self.privacy_options}})
        if url.endswith("/video/init/"):
            return Resp({**ok, "data": {"publish_id": "p1", "upload_url": "https://up"}})
        if url.endswith("/status/fetch/"):
            return Resp({**ok, "data": {"status": self.statuses.pop(0)}})
        raise AssertionError(url)

    def put(self, url, data=None, headers=None):
        self.calls.append((url, headers))
        return Resp(status=201)


@pytest.fixture
def secrets(monkeypatch):
    for name in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"):
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("TIKTOK_PRIVACY", raising=False)


PACKAGE = {"format": "short", "script": {"title": "Saint Barbara's courage",
                                          "tags": ["saint barbara", "orthodox"]}}


def test_upload_posts_privately_until_approved(tmp_path, secrets, monkeypatch):
    monkeypatch.setenv("TIKTOK_PRIVACY", "PUBLIC_TO_EVERYONE")
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 1000)
    fake = FakeTikTok(statuses=("PROCESSING_UPLOAD", "PUBLISH_COMPLETE"))

    publish_id = tt.TikTokUploader(session=fake, sleep=lambda s: None).upload(video, PACKAGE)

    assert publish_id == "p1"
    init = next(body for url, body in fake.calls if url.endswith("/video/init/"))
    assert init["post_info"]["privacy_level"] == "SELF_ONLY"  # not allowed public yet
    assert init["post_info"]["is_aigc"] is True
    assert init["source_info"]["video_size"] == 1000
    put_headers = next(h for url, h in fake.calls if url == "https://up")
    assert put_headers["Content-Range"] == "bytes 0-999/1000"


def test_public_once_tiktok_allows_it(tmp_path, secrets, monkeypatch):
    monkeypatch.setenv("TIKTOK_PRIVACY", "PUBLIC_TO_EVERYONE")
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 10)
    fake = FakeTikTok(privacy_options=("PUBLIC_TO_EVERYONE", "SELF_ONLY"))

    tt.TikTokUploader(session=fake, sleep=lambda s: None).upload(video, PACKAGE)

    init = next(body for url, body in fake.calls if url.endswith("/video/init/"))
    assert init["post_info"]["privacy_level"] == "PUBLIC_TO_EVERYONE"


def test_failed_post_raises(tmp_path, secrets):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    with pytest.raises(tt.TikTokError):
        tt.TikTokUploader(session=FakeTikTok(statuses=("FAILED",)),
                          sleep=lambda s: None).upload(video, PACKAGE)


def test_caption_has_title_and_unique_hashtags():
    caption = tt.build_caption(PACKAGE)
    assert caption.startswith("Saint Barbara's courage #orthodox")
    assert caption.lower().count("#orthodox ") == 1
    assert "#saintbarbara" in caption


def test_disabled_without_secrets(monkeypatch):
    monkeypatch.delenv("TIKTOK_REFRESH_TOKEN", raising=False)
    assert tt.enabled() is False


def test_login_link_asks_for_posting_scopes():
    link = tt.login_link("KEY")
    assert "client_key=KEY" in link
    assert "video.publish" in link and "callback.html" in link


def test_connecting_keeps_the_login_off_the_screen(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "KEY")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "SECRET")
    monkeypatch.setattr(tt, "exchange_code", lambda code, session: {"refresh_token": "rft-" + code})
    assert tt.connect(env, ask=lambda text: "abc") == 0
    text = env.read_text()
    assert "rft-abc" in text and "OTHER=1" in text and env.stat().st_mode & 0o777 == 0o600
    assert "rft-abc" not in capsys.readouterr().out

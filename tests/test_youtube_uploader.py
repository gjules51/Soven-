"""Tests for the YouTube uploader (no network: the API is faked)."""

import pytest

from soven.content.youtube_uploader import YouTubeUploader, build_metadata

PACKAGE = {
    "status": "approved",
    "script": {
        "title": "Saint Nicholas: the secret giver",
        "description": "Today the Church remembers Saint Nicholas.",
        "scripture_quote": "Obey your leaders and submit to them;",
        "scripture_reference": "Hebrews 13:17",
        "tags": ["orthodox", "saint nicholas"],
    },
}


class FakeRequest:
    def next_chunk(self):
        return None, {"id": "abc123"}


class FakeVideos:
    def __init__(self):
        self.calls = []

    def insert(self, **kwargs):
        self.calls.append(kwargs)
        return FakeRequest()


class FakeService:
    def __init__(self):
        self.fake_videos = FakeVideos()

    def videos(self):
        return self.fake_videos


def test_metadata_marks_ai_and_shorts():
    meta = build_metadata(PACKAGE)

    assert meta["snippet"]["title"].endswith("#Shorts")
    assert meta["status"]["containsSyntheticMedia"] is True
    assert meta["status"]["privacyStatus"] == "private"
    assert "made with the help of AI" in meta["snippet"]["description"]
    assert "#saintnicholas" in meta["snippet"]["description"]


def test_upload_returns_video_id(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"fake")
    service = FakeService()

    video_id = YouTubeUploader(service).upload(video, PACKAGE, privacy="public")

    assert video_id == "abc123"
    body = service.fake_videos.calls[0]["body"]
    assert body["status"]["privacyStatus"] == "public"


def test_upload_refuses_unapproved(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"fake")

    with pytest.raises(ValueError):
        YouTubeUploader(FakeService()).upload(
            video, {**PACKAGE, "status": "blocked"}
        )


def test_env_strips_pasted_spaces_newlines_and_quotes(monkeypatch):
    from soven.content.youtube_uploader import _env

    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", ' "1//abc123"\n')

    assert _env("YOUTUBE_REFRESH_TOKEN") == "1//abc123"


def test_fingerprint_reveals_nothing_but_matches():
    from soven.content.youtube_uploader import fingerprint

    assert fingerprint("") == "MISSING"
    assert fingerprint("secret-value") == fingerprint("secret-value")
    assert "secret" not in fingerprint("secret-value")


def test_check_reports_failure_without_secrets(monkeypatch, capsys):
    import soven.content.youtube_uploader as yt

    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "1//super-secret-token")

    def bad_login():
        raise RuntimeError("invalid_grant: Bad Request")

    monkeypatch.setattr(yt, "load_credentials", bad_login)

    assert yt.check() is False
    output = capsys.readouterr().out
    assert "FAILED" in output
    assert "super-secret-token" not in output


def test_second_channel_login_uses_its_own_token(monkeypatch):
    from soven.content import youtube_uploader as yu
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "main-id")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "main-token")
    monkeypatch.delenv("CLIPS_YOUTUBE_CLIENT_ID", raising=False)
    monkeypatch.delenv("CLIPS_YOUTUBE_REFRESH_TOKEN", raising=False)
    assert yu._setting("YOUTUBE_CLIENT_ID", "CLIPS_") == "main-id"   # shared client
    assert yu._setting("YOUTUBE_REFRESH_TOKEN", "CLIPS_") == ""      # never the main channel
    monkeypatch.setenv("CLIPS_YOUTUBE_REFRESH_TOKEN", "clips-token")
    assert yu._setting("YOUTUBE_REFRESH_TOKEN", "CLIPS_") == "clips-token"
    assert yu.token_file("CLIPS_").name == "youtube_token_clips.json"


def test_connect_without_a_terminal(monkeypatch):
    from soven.content import youtube_uploader as yu
    monkeypatch.setenv("CLIPS_YOUTUBE_CLIENT_ID", "clips-id")
    monkeypatch.setenv("CLIPS_YOUTUBE_CLIENT_SECRET", "clips-secret")
    link = yu.sign_in_link("CLIPS_")
    assert "client_id=clips-id" in link and "access_type=offline" in link
    address = "http://localhost/?code=4/0AbC_d-e&scope=https://www.googleapis.com/auth/youtube.upload"
    assert yu.code_from(address) == "4/0AbC_d-e"
    assert yu.code_from("4%2F0AbC_d-e") == "4/0AbC_d-e"

    class Session:
        def post(self, url, data):
            self.data = data

            class R:
                status_code, content = 200, b"x"

                def json(self_inner):
                    return {"refresh_token": "1//new"}
            return R()

    session = Session()
    assert yu.exchange_code(address, "CLIPS_", session) == "1//new"
    assert session.data["client_secret"] == "clips-secret"
    assert session.data["code"] == "4/0AbC_d-e"

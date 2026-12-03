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

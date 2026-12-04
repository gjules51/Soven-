"""Tests for voice splitting, visual parsing, scheduling, and a real render."""

import shutil
import subprocess
from datetime import date

import pytest

from soven.content.daily_run import publish_time
from soven.content.video_builder import (
    LONG, SHORT, Layout, build_ass, build_video, media_duration,
)
from soven.content.visuals import Visual, parse_commons, parse_pexels
from soven.content.voice import split_text
from soven.content.youtube_uploader import build_metadata


def test_split_text_respects_limit():
    text = " ".join(["This is one sentence."] * 400)
    chunks = split_text(text, limit=500)

    assert all(len(c) <= 500 for c in chunks)
    assert " ".join(chunks).split() == text.split()


def test_parse_commons_keeps_only_free_licenses():
    data = {"query": {"pages": {
        "1": {"index": 1, "title": "File:Nicholas.jpg", "imageinfo": [{
            "thumburl": "https://x/nicholas.jpg", "mime": "image/jpeg",
            "extmetadata": {"LicenseShortName": {"value": "Public domain"}}}]},
        "2": {"index": 2, "title": "File:Modern.jpg", "imageinfo": [{
            "thumburl": "https://x/modern.jpg", "mime": "image/jpeg",
            "extmetadata": {"LicenseShortName": {"value": "All rights reserved"}}}]},
        "3": {"index": 3, "title": "File:Church.jpg", "imageinfo": [{
            "thumburl": "https://x/church.jpg", "mime": "image/jpeg",
            "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"},
                            "Artist": {"value": "<a>Jane</a>"}}}]},
    }}}

    results = parse_commons(data, limit=5)

    assert [url for url, _ in results] == ["https://x/nicholas.jpg", "https://x/church.jpg"]
    assert results[0][1] == ""  # public domain: no credit needed
    assert "Jane" in results[1][1] and "CC BY-SA" in results[1][1]


def test_parse_pexels_picks_closest_resolution():
    data = {"videos": [{"user": {"name": "Ana"}, "video_files": [
        {"file_type": "video/mp4", "height": 720, "link": "https://p/720.mp4"},
        {"file_type": "video/mp4", "height": 1920, "link": "https://p/1920.mp4"},
    ]}]}

    assert parse_pexels(data, portrait=True, limit=1) == [
        ("https://p/1920.mp4", "Video by Ana on Pexels")
    ]


def test_publish_time_skips_past_hours():
    assert publish_time(date(2000, 1, 1), 13) is None
    assert publish_time(date(2999, 1, 1), 13) == "2999-01-01T13:00:00Z"


def test_long_video_metadata_has_no_shorts_tag_and_schedules():
    package = {"format": "long", "credits": ["Icon — Jane, CC BY-SA 4.0"],
               "script": {"title": "The Gospel of Luke", "tags": []}}

    meta = build_metadata(package, privacy="public", publish_at="2999-01-01T16:00:00Z")

    assert "#Shorts" not in meta["snippet"]["title"]
    assert meta["status"]["privacyStatus"] == "private"
    assert meta["status"]["publishAt"] == "2999-01-01T16:00:00Z"
    assert "Jane" in meta["snippet"]["description"]


def test_ass_captions_cover_full_duration():
    ass = build_ass("one two three four five six seven eight", 8.0, SHORT)
    lines = [l for l in ass.splitlines() if l.startswith("Dialogue")]

    assert len(lines) == 2
    assert lines[-1].split(",")[2] == "0:00:08.00"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_real_render_mixes_icon_and_video(tmp_path):
    tiny = Layout(180, 320, 1.0, 3, 20, 40, 2)

    audio = tmp_path / "voice.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:duration=3", str(audio)], check=True)
    icon = tmp_path / "icon.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=300x400:duration=1", "-frames:v", "1", str(icon)], check=True)
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=30:duration=1", str(clip)], check=True)

    out = build_video(
        audio, [Visual(icon, "image"), Visual(clip, "video")],
        "Lord have mercy on us all", tmp_path / "out.mp4", tiny, tmp_path / "work",
    )

    assert out.exists()
    assert abs(media_duration(out) - 3.0) < 0.3


def test_empty_settings_fall_back_to_defaults(monkeypatch):
    from soven.content.daily_run import schedule_for
    from soven.content.voice import OpenAIVoice

    monkeypatch.setenv("SOVEN_TTS_MODEL", "")
    monkeypatch.setenv("SOVEN_TTS_VOICE", "")
    monkeypatch.setenv("SOVEN_PUBLISH_HOURS_UTC", "")
    monkeypatch.setenv("SOVEN_LONG_PUBLISH_HOUR_UTC", "")

    voice = OpenAIVoice(client=object())
    assert voice.model == "gpt-4o-mini-tts"
    assert voice.voice == "cedar"

    assert schedule_for({"date": "2999-01-01", "format": "short"}, 1) == "2999-01-01T18:00:00Z"
    assert schedule_for({"date": "2999-01-01", "format": "long"}, 0) == "2999-01-01T16:00:00Z"


def test_fallback_voice_uses_backup_when_primary_fails(tmp_path):
    from soven.content.voice import FallbackVoice

    class Broken:
        def synthesize(self, text, out_path):
            raise RuntimeError("401 missing scopes")

    class Works:
        def synthesize(self, text, out_path):
            out_path.write_bytes(b"audio")
            return out_path

    out = FallbackVoice(Broken(), Works()).synthesize("Hi", tmp_path / "v.mp3")

    assert out.read_bytes() == b"audio"


def test_fallback_voice_reports_all_failures(tmp_path):
    from soven.content.voice import FallbackVoice

    class Broken:
        def synthesize(self, text, out_path):
            raise RuntimeError("down")

    with pytest.raises(RuntimeError, match="All voices failed"):
        FallbackVoice(Broken(), Broken()).synthesize("Hi", tmp_path / "v.mp3")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_kokoro_voice_writes_mp3_from_pipeline(tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("soundfile")
    from soven.content.voice import KokoroVoice

    class FakeResult:
        audio = np.zeros(24000, dtype="float32")  # one second of silence

    class FakePipeline:
        def __call__(self, text, voice, speed):
            yield FakeResult()

    out = KokoroVoice(pipeline=FakePipeline()).synthesize(
        "Lord have mercy.", tmp_path / "voice.mp3"
    )

    assert out.exists() and out.stat().st_size > 0
    assert not (tmp_path / "voice.wav").exists()

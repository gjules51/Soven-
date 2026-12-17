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


class _FakeResponse:
    def __init__(self, status=200, content=b"ID3audio", body=None):
        self.status_code, self.content, self._body = status, content, body or {}
        self.text = str(self._body)

    def json(self):
        return self._body


class _FakeSession:
    def __init__(self, response, gets=None):
        self.response, self.calls, self.gets = response, [], list(gets or [])

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.gets.pop(0)

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_elevenlabs_writes_audio_with_channel_voice(tmp_path, monkeypatch):
    from soven.content.voice import ElevenLabsVoice

    monkeypatch.setenv("AVERAGEKLIPS_ELEVENLABS_VOICE_ID", "voice123")
    session = _FakeSession(_FakeResponse())
    voice = ElevenLabsVoice(channel="averageklips", api_key="k", session=session)
    out = voice.synthesize("Hello there.", tmp_path / "v.mp3")

    assert out.read_bytes() == b"ID3audio"
    url, kwargs = session.calls[0]
    assert url.endswith("/voice123")
    assert kwargs["headers"]["xi-api-key"] == "k"
    assert kwargs["json"]["text"] == "Hello there."


def test_elevenlabs_default_voice_is_pinned_eren(monkeypatch):
    from soven.content.voice import DEFAULT_VOICE_ID, ElevenLabsVoice

    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    monkeypatch.delenv("ELEVENLABS_VOICE_NAME", raising=False)
    assert ElevenLabsVoice(api_key="k").voice_id == DEFAULT_VOICE_ID == "qKapDUHSW4Kg1S1OnxyU"


def test_elevenlabs_voice_name_found_in_library(tmp_path, monkeypatch):
    from soven.content import voice as voice_module
    from soven.content.voice import ElevenLabsVoice

    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    monkeypatch.setenv("ELEVENLABS_VOICE_NAME", "Eren - deep")
    monkeypatch.setattr(voice_module, "_found_voices", {})
    session = _FakeSession(_FakeResponse(), gets=[
        _FakeResponse(body={"voices": [{"voice_id": "own1", "name": "George"}]}),
        _FakeResponse(body={"voices": [
            {"voice_id": "eren1", "name": "Eren - deep narrator", "public_owner_id": "o1"},
            {"voice_id": "eren2", "name": "Eren 2", "public_owner_id": "o2"}]}),
    ])
    voice = ElevenLabsVoice(api_key="k", session=session)
    assert voice.voice_id is None
    voice.synthesize("Hello.", tmp_path / "v.mp3")

    urls = [url for url, _ in session.calls]
    assert urls[1].endswith("/shared-voices")
    assert urls[2].endswith("/voices/add/o1/eren1")
    assert urls[3].endswith("/text-to-speech/eren1")
    # Both channels share it, and the search is not repeated.
    other = _FakeSession(_FakeResponse())
    ElevenLabsVoice(channel="averageklips", api_key="k", session=other).synthesize(
        "Hi.", tmp_path / "w.mp3")
    assert other.calls[0][0].endswith("/text-to-speech/eren1")


def test_elevenlabs_error_and_long_script_raise(tmp_path):
    from soven.content.voice import ElevenLabsVoice

    refused = ElevenLabsVoice(api_key="k", voice_id="v1", session=_FakeSession(_FakeResponse(
        status=401, content=b"", body={"detail": {"message": "quota_exceeded"}})))
    with pytest.raises(RuntimeError, match="quota_exceeded"):
        refused.synthesize("Hi.", tmp_path / "a.mp3")

    session = _FakeSession(_FakeResponse())
    long_voice = ElevenLabsVoice(api_key="k", session=session, max_chars=10)
    with pytest.raises(RuntimeError, match="saves credits"):
        long_voice.synthesize("This script is too long.", tmp_path / "b.mp3")
    assert session.calls == []


def test_narrator_uses_elevenlabs_only_with_key(monkeypatch):
    from soven.content.voice import ElevenLabsVoice, OpenAIVoice, narrator

    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert not any(isinstance(v, ElevenLabsVoice) for v in narrator().voices)

    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    voices = narrator("averageklips", instructions="calm").voices
    assert isinstance(voices[0], ElevenLabsVoice)
    assert isinstance(voices[1], OpenAIVoice) and voices[1].instructions == "calm"

"""Tests for voice splitting, visual parsing, scheduling, and a real render."""

import shutil
import subprocess
from datetime import date
from pathlib import Path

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
    chunks = split_text(text, 500)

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


def _alignment(text, start=0.0, per_char=0.1):
    times = [round(start + i * per_char, 3) for i in range(len(text))]
    return {"characters": list(text), "character_start_times_seconds": times,
            "character_end_times_seconds": [round(t + per_char, 3) for t in times]}


def test_words_from_alignment():
    from soven.content.voice import words_from_alignment

    words = words_from_alignment(_alignment("Lord, have mercy."), offset=2.0)
    assert [w[0] for w in words] == ["Lord,", "have", "mercy."]
    assert words[0][1:] == [2.0, 2.5] and words[1][1] == 2.6


def test_elevenlabs_saves_word_timings(tmp_path):
    import base64
    import json

    from soven.content.voice import ElevenLabsVoice

    body = {"audio_base64": base64.b64encode(b"ID3audio").decode(),
            "alignment": _alignment("Hello there.")}
    voice = ElevenLabsVoice(api_key="k", voice_id="v1", words={},
                            session=_FakeSession(_FakeResponse(content=b"", body=body)))
    out = voice.synthesize("Hello there.", tmp_path / "v.mp3")

    assert out.read_bytes() == b"ID3audio"
    assert [w[0] for w in voice.last_words] == ["Hello", "there."]
    assert json.loads((tmp_path / "v.words.json").read_text()) == voice.last_words
    assert voice.last_spoken == "Hello there."


def test_word_timings_carry_across_parts(tmp_path, monkeypatch):
    import base64

    from soven.content import voice as voice_module
    from soven.content.voice import PART_PAUSE, ElevenLabsVoice

    monkeypatch.setattr(voice_module, "join_parts",
                        lambda parts, out: Path(out).write_bytes(b"x"))

    class Session(_FakeSession):
        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            text = kwargs["json"]["text"]
            return _FakeResponse(body={"audio_base64": base64.b64encode(b"ID3").decode(),
                                       "alignment": _alignment(text, per_char=0.01)})

    paragraph = " ".join(["Saint Basil built a city for the poor."] * 20)
    script = f"{paragraph}\n\n{paragraph}"
    voice = ElevenLabsVoice(api_key="k", voice_id="v1", session=Session(None),
                            words={}, chunk_chars=800)
    monkeypatch.setattr(voice_module, "media_seconds", lambda path: len(script) / 15)
    voice.synthesize(script, tmp_path / "long.mp3")

    words = voice.last_words
    assert len(words) == len(script.split())
    second = len(paragraph.split())        # first word of the second part
    assert words[second][1] == pytest.approx(len(script) / 15 + PART_PAUSE)


def test_align_words_keeps_script_words_and_fills_gaps():
    from soven.content.voice import align_words

    heard = [["Saint", 0.0, 0.4], ["Paul", 0.5, 0.9], ["red", 1.0, 1.3],
             ["John", 2.0, 2.4]]
    timed = align_words("Saint Paul read the Gospel of John.", heard)
    assert [w[0] for w in timed] == ["Saint", "Paul", "read", "the", "Gospel", "of", "John."]
    assert timed[-1][1:] == [2.0, 2.4]
    assert 0.9 <= timed[2][1] < timed[3][1] < timed[4][1] < timed[5][1] <= 2.0
    assert align_words("One two.", []) == []


def test_backup_voice_times_words_with_a_transcription(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from soven.content.voice import Narrator, OpenAIVoice

    class Speech:
        def create(self, **kw):
            return SimpleNamespace(content=b"ID3fake")

    class Transcriptions:
        def create(self, **kw):
            assert kw["timestamp_granularities"] == ["word"]
            return SimpleNamespace(words=[SimpleNamespace(word="Glory", start=0.1, end=0.5),
                                          SimpleNamespace(word="to", start=0.5, end=0.6),
                                          SimpleNamespace(word="God", start=0.6, end=1.0)])

    client = SimpleNamespace(audio=SimpleNamespace(speech=Speech(),
                                                   transcriptions=Transcriptions()))

    class Failing:
        out_of_credits, characters, last_characters = False, 0, 0

        def synthesize(self, text, out_path):
            raise RuntimeError("ElevenLabs down")

    voice = Narrator(Failing(), OpenAIVoice(client=client))
    voice.synthesize("Glory to God!", tmp_path / "a.mp3")
    assert voice.last_words == [["Glory", 0.1, 0.5], ["to", 0.5, 0.6], ["God!", 0.6, 1.0]]
    assert voice.last_spoken == "Glory to God!"


def test_captions_follow_word_timings():
    words = [["Lord", 1.0, 1.3], ["have", 1.35, 1.6], ["mercy.", 1.65, 2.2],
             ["Christ", 4.0, 4.4], ["is", 4.45, 4.6], ["risen,", 4.65, 5.0],
             ["truly", 5.05, 5.4], ["risen.", 5.45, 6.0]]
    ass = build_ass("unused", 7.0, SHORT, words)
    lines = [l.split(",", 9) for l in ass.splitlines() if l.startswith("Dialogue")]

    assert [l[9].split("}")[-1] for l in lines] == ["Lord have mercy.", "Christ is risen, truly", "risen."]
    assert lines[0][1] == "0:00:01.00" and lines[0][2] == "0:00:02.80"  # held, then gone
    assert lines[1][1] == "0:00:04.00" and lines[1][2] == "0:00:05.45"  # runs to the next
    assert "Inter SemiBold" in ass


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

    monkeypatch.setenv("SOVEN_PUBLISH_HOURS_UTC", "")
    monkeypatch.setenv("SOVEN_LONG_PUBLISH_HOUR_UTC", "")

    assert schedule_for({"date": "2999-01-01", "format": "short"}, 1) == "2999-01-01T18:00:00Z"
    assert schedule_for({"date": "2999-01-01", "format": "long"}, 0) == "2999-01-01T16:00:00Z"


class _FakeResponse:
    def __init__(self, status=200, content=b"ID3audio", body=None, headers=None):
        self.status_code, self.content, self._body = status, content, body or {}
        self.text = str(self._body)
        self.headers = headers or {}

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def _audio_length(monkeypatch):
    """Fake audio bytes have no length: say 15 characters a second."""
    from soven.content import voice as voice_module
    monkeypatch.setattr(voice_module, "media_seconds", lambda path: 10.0)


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
    assert url.endswith("/voice123/with-timestamps")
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
    assert urls[3].endswith("/text-to-speech/eren1/with-timestamps")
    # Both channels share it, and the search is not repeated.
    other = _FakeSession(_FakeResponse())
    ElevenLabsVoice(channel="averageklips", api_key="k", session=other).synthesize(
        "Hi.", tmp_path / "w.mp3")
    assert other.calls[0][0].endswith("/text-to-speech/eren1/with-timestamps")


def test_elevenlabs_error_and_missing_key_raise(tmp_path, monkeypatch):
    from soven.content.voice import ElevenLabsVoice

    refused = ElevenLabsVoice(api_key="k", voice_id="v1", session=_FakeSession(_FakeResponse(
        status=401, content=b"", body={"detail": {"message": "quota_exceeded"}})))
    with pytest.raises(RuntimeError, match="quota_exceeded"):
        refused.synthesize("Hi.", tmp_path / "a.mp3")

    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="Eren"):
        ElevenLabsVoice(voice_id="v1", session=_FakeSession(_FakeResponse())).synthesize(
            "Hi.", tmp_path / "b.mp3")


def test_narrator_is_eren_first_with_backup(monkeypatch):
    from soven.content.voice import DEFAULT_VOICE_ID, Narrator, OpenAIVoice, narrator

    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.delenv("AVERAGEKLIPS_ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_NAME", raising=False)
    monkeypatch.delenv("SOVEN_BACKUP_VOICE", raising=False)
    for channel in ("lost-sheep", "averageklips"):
        voice = narrator(channel)
        assert isinstance(voice, Narrator) and voice.eren.voice_id == DEFAULT_VOICE_ID
        assert isinstance(voice.backup, OpenAIVoice) and voice.backup.channel == channel
    monkeypatch.setenv("SOVEN_BACKUP_VOICE", "off")
    assert narrator("lost-sheep").backup is None


class _Fake:
    def __init__(self, fail=None, out_of_credits=False):
        self.fail, self.out_of_credits, self.calls = fail, out_of_credits, 0
        self.characters, self.last_characters = 0, 0

    def synthesize(self, text, out_path):
        self.calls += 1
        if self.fail:
            if "quota" in self.fail:
                self.out_of_credits = True
            raise RuntimeError(self.fail)
        self.last_characters = len(text)
        return out_path


def test_eren_reads_when_it_can(tmp_path):
    from soven.content.voice import Narrator

    eren, backup = _Fake(), _Fake()
    voice = Narrator(eren, backup)
    voice.synthesize("Hello there.", tmp_path / "a.mp3")
    assert voice.last_voice == "eren" and backup.calls == 0
    assert voice.last_characters == len("Hello there.")


def test_backup_reads_when_eren_fails_and_eren_is_not_asked_again(tmp_path):
    from soven.content.voice import Narrator

    eren, backup = _Fake(fail="ElevenLabs HTTP 401: quota exceeded"), _Fake()
    voice = Narrator(eren, backup)
    voice.synthesize("One.", tmp_path / "a.mp3")
    assert voice.last_voice == "backup" and "quota" in voice.last_backup_reason
    assert voice.last_characters == 0 and not voice.out_of_credits
    voice.synthesize("Two.", tmp_path / "b.mp3")
    assert eren.calls == 1 and backup.calls == 2 and voice.backup_videos == 2


def test_an_outage_still_tries_eren_on_the_next_video(tmp_path):
    from soven.content.voice import Narrator

    eren, backup = _Fake(fail="ElevenLabs HTTP 503: busy"), _Fake()
    voice = Narrator(eren, backup)
    voice.synthesize("One.", tmp_path / "a.mp3")
    eren.fail = None
    voice.synthesize("Two.", tmp_path / "b.mp3")
    assert voice.last_voice == "eren" and eren.calls == 2


def test_no_backup_means_no_video(tmp_path):
    from soven.content.voice import Narrator

    voice = Narrator(_Fake(fail="ElevenLabs HTTP 401: quota exceeded"), None)
    with pytest.raises(RuntimeError, match="quota"):
        voice.synthesize("One.", tmp_path / "a.mp3")
    assert voice.out_of_credits
    both = Narrator(_Fake(fail="ElevenLabs down"), _Fake(fail="OpenAI down"))
    with pytest.raises(RuntimeError, match="so did the backup"):
        both.synthesize("One.", tmp_path / "b.mp3")


def test_backup_voice_uses_the_channel_style_and_pronunciation(tmp_path):
    from soven.content.voice import OpenAIVoice

    calls = []

    class Speech:
        def create(self, **kw):
            calls.append(kw)
            return type("R", (), {"content": b"ID3fake"})()

    client = type("C", (), {"audio": type("A", (), {"speech": Speech()})()})()
    voice = OpenAIVoice(channel="averageklips", client=client)
    voice.synthesize("St. Paul read John 3:16.", tmp_path / "a.mp3")
    assert "philosophy" in calls[0]["instructions"]
    assert calls[0]["input"] == "Saint Paul read John, chapter 3, verse 16."


def test_long_script_is_stitched_in_parts_and_costed(tmp_path, monkeypatch):
    from soven.content import voice as voice_module
    from soven.content.voice import ElevenLabsVoice

    joined = []
    monkeypatch.setattr(voice_module, "join_parts",
                        lambda parts, out: (joined.append(parts), Path(out).write_bytes(b"x"))[1])

    class Session(_FakeSession):
        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            n = len(self.calls)
            return _FakeResponse(headers={"request-id": f"r{n}",
                                          "character-cost": str(len(kwargs["json"]["text"]))})

    paragraph = " ".join(["Saint Basil built a city for the poor."] * 20)
    script = "\n\n".join([paragraph] * 12)       # about 9,000 characters
    session = Session(None)
    voice = ElevenLabsVoice(api_key="k", voice_id="v1", session=session, words={})
    monkeypatch.setattr(voice_module, "media_seconds", lambda path: len(script) / 15)
    voice.synthesize(script, tmp_path / "long.mp3")

    sent = [kwargs["json"] for _, kwargs in session.calls]
    assert len(sent) == 3 and all(len(b["text"]) <= 4500 for b in sent)
    assert "previous_request_ids" not in sent[0]
    assert sent[1]["previous_request_ids"] == ["r1"]
    assert sent[2]["previous_request_ids"] == ["r1", "r2"]
    assert voice.last_characters == sum(len(b["text"]) for b in sent)
    assert len(joined[0]) == 3

    # A retry in the same run reuses the parts already paid for.
    voice.synthesize(script, tmp_path / "long.mp3")
    assert len(session.calls) == 3 and voice.last_characters == 0


def test_cut_off_narration_is_refused(tmp_path, monkeypatch):
    from soven.content import voice as voice_module
    from soven.content.voice import ElevenLabsVoice

    monkeypatch.setattr(voice_module, "media_seconds", lambda path: 2.0)
    voice = ElevenLabsVoice(api_key="k", voice_id="v1", session=_FakeSession(_FakeResponse()))
    with pytest.raises(RuntimeError, match="cut off"):
        voice.synthesize("A sentence that keeps going. " * 20, tmp_path / "c.mp3")


def test_prepare_text_makes_pronunciation_consistent():
    from soven.content.voice import prepare_text

    text = ("St. Ambrose met Theodosius I in c. 390. \U0001F64F **Read** John 3:16 "
            "and Mark 9:2-8 [pause].\n\nHenry VIII, Pius XII, World War II, "
            "Malcolm X. When I said it. https://example.com")
    assert prepare_text(text, words={"Theodosius": "Theo-DOH-shus"}) == (
        "Saint Ambrose met Theo-DOH-shus I in around 390. Read John, chapter 3, verse 16 "
        "and Mark, chapter 9, verses 2 to 8.\n\nHenry the Eighth, Pius the Twelfth, "
        "World War II, Malcolm X. When I said it.")


def test_split_keeps_paragraphs_whole():
    from soven.content.voice import split_text

    paragraphs = ["A" * 3000, "B" * 1000, "C" * 2000]
    chunks = split_text("\n\n".join(paragraphs), 4500)
    assert chunks == ["A" * 3000 + "\n\n" + "B" * 1000, "C" * 2000]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_parts_join_with_a_pause(tmp_path):
    from soven.content.voice import PART_PAUSE, join_parts

    parts = []
    for index in range(3):
        part = tmp_path / f"p{index}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=300:duration=1:sample_rate=44100", str(part)],
                       check=True)
        parts.append(part)
    out = join_parts(parts, tmp_path / "all.mp3")
    assert abs(media_duration(out) - (3 + 2 * PART_PAUSE)) < 0.2


def test_out_of_credits_stops_further_narration(tmp_path):
    from soven.content.voice import ElevenLabsVoice

    session = _FakeSession(_FakeResponse(status=401, content=b"", body={
        "detail": {"message": "This request exceeds your quota of 40000."}}))
    voice = ElevenLabsVoice(api_key="k", voice_id="v1", session=session)
    with pytest.raises(RuntimeError, match="quota"):
        voice.synthesize("Hi.", tmp_path / "a.mp3")
    assert voice.out_of_credits
    with pytest.raises(RuntimeError, match="used up"):
        voice.synthesize("Again.", tmp_path / "b.mp3")
    assert len(session.calls) == 1  # no second paid request

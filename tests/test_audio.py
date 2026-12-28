import json
from types import SimpleNamespace

from soven.content import audio


def folder(tmp_path, platforms=("youtube", "instagram", "tiktok", "facebook")):
    known = {}
    for name, mood in (("a.mp3", "tender"), ("b.mp3", "tender"), ("c.mp3", "solemn")):
        (tmp_path / name).write_bytes(b"x")
        known[name] = {"mood": mood, "platforms": {p: "yes" for p in platforms}}
    (tmp_path / "catalog.json").write_text(json.dumps(known))
    return tmp_path


def test_the_mood_chooses_and_neighbours_differ(tmp_path):
    f = folder(tmp_path)
    assert audio.pick("2026-12-28-short-1", "solemn", f).name == "c.mp3"
    first = audio.pick("2026-12-28-short-1", "tender", f)
    assert first != audio.pick("2026-12-28-short-2", "tender", f)
    assert first == audio.pick("2026-12-28-short-1", "Tender", f)


def test_no_match_or_not_cleared_everywhere_uses_the_old_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "pick_track", lambda *a: "old")
    f = folder(tmp_path, platforms=("tiktok",))
    assert audio.pick("2026-12-28-short-1", "tender", f) == "old"
    assert audio.pick("2026-12-28-short-1", "unknown", f) == "old"


def test_every_shipped_track_is_in_the_catalog():
    known = audio.catalog()
    assert {t.name for t in audio.tracks(audio.MUSIC_DIR)} == set(known)
    assert all(audio.cleared(e) and e["mood"] in audio.MOODS for e in known.values())


def test_a_trend_needs_a_page_the_search_returned(tmp_path):
    good = {"track": "Song", "platform": "TikTok", "evidence": "rising", "url": "u"}
    text = json.dumps([good, {**good, "track": "Invented", "url": "elsewhere"},
                       {**good, "track": "No proof", "evidence": ""}])
    ask = lambda q: SimpleNamespace(text=text, links=["u"])
    log = tmp_path / "t.jsonl"
    assert [t["track"] for t in audio.research(ask, log, "2026-12-28")] == ["Song"]
    assert audio.research(ask, log, "2026-12-28") == []      # not twice a day
    assert audio.search("song", log)[0]["found"] == "2026-12-28"

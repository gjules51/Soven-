"""Tests for the Openverse image and music source (no network)."""

import sys
import urllib.parse
from pathlib import Path

from soven.content import openverse
from soven.content.visuals import VisualFinder

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import fetch_music  # noqa: E402
import find_music  # noqa: E402


IMAGES = {"results": [
    {"url": "https://x/aurelius.jpg", "filetype": "jpg", "width": 2000,
     "license": "pdm", "title": "Marcus Aurelius bust", "creator": "Museum"},
    {"url": "https://x/nc.jpg", "filetype": "jpg", "width": 2000,
     "license": "by-nc", "title": "Not allowed"},
    {"url": "https://x/tiny.jpg", "filetype": "jpg", "width": 200, "license": "cc0"},
    {"url": "https://x/anim.gif", "filetype": "gif", "width": 2000, "license": "cc0"},
    {"url": "https://x/statue.png", "width": 1200, "license": "by",
     "license_version": "4.0", "title": "Statue", "creator": "Jane",
     "foreign_landing_url": "https://flickr/statue"},
]}

AUDIO = {"results": [
    {"url": "https://a/piano.mp3", "filetype": "mp3", "duration": 180000,
     "license": "by", "license_version": "3.0", "title": "Calm: Piano/1",
     "creator": "Kai", "foreign_landing_url": "https://jamendo/1"},
    {"url": "https://a/short.mp3", "filetype": "mp3", "duration": 20000, "license": "cc0"},
    {"url": "https://a/nd.mp3", "filetype": "mp3", "duration": 180000, "license": "by-nd"},
    {"url": "https://a/hymn.ogg", "filetype": "ogg", "duration": 240000,
     "license": "cc0", "title": "Hymn", "creator": "Choir"},
]}


def test_search_asks_only_for_safe_licenses():
    query = urllib.parse.parse_qs(urllib.parse.urlparse(
        openverse.search_url("images", "Seneca")).query)
    assert query["license"] == ["cc0,pdm,by"]
    assert query["mature"] == ["false"]


def test_parse_images_filters_and_credits():
    results = openverse.parse_images(IMAGES, limit=5)

    assert [url for url, _ in results] == ["https://x/aurelius.jpg", "https://x/statue.png"]
    assert results[0][1] == ""  # public domain: no credit
    assert results[1][1] == '"Statue" by Jane, CC BY 4.0 (https://flickr/statue)'


def test_parse_audio_skips_short_and_unsafe_tracks():
    tracks = openverse.parse_audio(AUDIO, limit=5)

    assert [t["url"] for t in tracks] == ["https://a/piano.mp3", "https://a/hymn.ogg"]
    assert tracks[0]["name"] == "Calm Piano 1 - Kai.mp3"
    assert "Kai" in tracks[0]["credit"] and tracks[1]["credit"] == ""


def test_visual_finder_tops_up_icons_from_openverse(tmp_path):
    calls = []

    def fetch(url, headers=None):
        calls.append(url)
        return IMAGES if "openverse" in url else {}  # Commons finds nothing

    def download(url, path):
        path.write_bytes(b"img")
        return path

    finder = VisualFinder(fetch_json=fetch, download=download)
    visuals = finder.open_images("Marcus Aurelius", tmp_path, limit=3)

    assert [v.path.name for v in visuals] == ["open0.jpg", "open1.png"]
    assert visuals[1].credit.startswith('"Statue" by Jane')


def test_openverse_stands_in_for_missing_stock(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_VISUAL_STYLE", "classic")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)

    def fetch(url, headers=None):
        return IMAGES if "openverse" in url else {}

    def download(url, path):
        path.write_bytes(b"img")
        return path

    finder = VisualFinder(fetch_json=fetch, download=download)
    visuals = finder.gather({"icon_subject": "Seneca", "visual_keywords": ["sea"]},
                            tmp_path)

    names = [v.path.name for v in visuals]
    assert "open0.jpg" in names and "openkw0_0.jpg" in names


def test_find_music_adds_new_lines_once(tmp_path, monkeypatch):
    monkeypatch.setattr(find_music, "MUSIC", tmp_path)
    search = lambda query, limit: openverse.parse_audio(AUDIO, limit)

    assert find_music.main(["piano", "--channel", "averageklips"], search=search) == 0
    assert find_music.main(["piano", "--channel", "averageklips"], search=search) == 1

    lines = [l for l in (tmp_path / "averageklips" / "tracks.txt").read_text().splitlines()
             if l and not l.startswith("#")]
    assert len(lines) == 2
    assert lines[0].endswith("(https://jamendo/1)")


def test_fetch_music_saves_credit_note(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_music, "MUSIC", tmp_path)
    monkeypatch.setattr(fetch_music, "download", lambda url: b"audio")
    monkeypatch.setattr(fetch_music.time, "sleep", lambda s: None)
    (tmp_path / "tracks.txt").write_text(
        "# header\nSong.mp3 | CC BY 4.0 | https://a/s.mp3 | \"Song\" by Kai, CC BY 4.0\n"
        "Free.ogg | CC0 | https://a/f.ogg\n")

    assert fetch_music.main() == 0
    assert (tmp_path / "Song.txt").read_text().strip() == '"Song" by Kai, CC BY 4.0'
    assert not (tmp_path / "Free.txt").exists()
    assert (tmp_path / "Free.ogg").read_bytes() == b"audio"

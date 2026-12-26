"""Long videos, thumbnails, playlists and YouTube stats (no network)."""

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from soven.content import youtube_stats
from soven.content.orthodox_calendar import CalendarDay
from soven.content.script_writer import build_prompt, parse_script
from soven.studio import averageklips as ak
from soven.studio import core, lost_sheep as ls

WEDNESDAY, SUNDAY, MONDAY = date(2026, 12, 23), date(2026, 12, 27), date(2026, 12, 21)


def test_lost_sheep_long_days_and_kinds(monkeypatch):
    monkeypatch.delenv("LOST_SHEEP_LONG_DAYS", raising=False)
    assert ls.is_long_day(SUNDAY) and ls.is_long_day(WEDNESDAY)
    assert not ls.is_long_day(MONDAY)
    assert ls.long_kind(SUNDAY) == "gospel" and ls.long_kind(WEDNESDAY) == "life"
    monkeypatch.setenv("LOST_SHEEP_LONG_DAYS", "sun")
    assert not ls.is_long_day(WEDNESDAY)


def test_long_prompts_ask_for_paragraphs_and_thumbnail_words():
    day = CalendarDay(date="2026-12-23", title="Ten Martyrs of Crete")
    life = build_prompt(day, fmt="long", angle="life")
    gospel = build_prompt(day, fmt="long", angle="gospel")
    short = build_prompt(day, fmt="short", angle="saint")
    assert "full life of ONE saint" in life and "Gospel reading" in gospel
    for prompt in (life, gospel):
        assert "thumbnail_text" in prompt and "blank" in prompt
    assert "thumbnail_text" not in short
    ak_long = ak.build_prompt(day, fmt="long", angle="life")
    assert "thumbnail_text" in ak_long
    script = parse_script(json.dumps({"title": "t", "hook": "h", "narration": "n",
                                      "thumbnail_text": "Bishop vs Emperor"}))
    assert script.thumbnail_text == "Bishop vs Emperor"


def test_playlists(monkeypatch):
    monkeypatch.delenv("YOUTUBE_SHORTS_PLAYLISTS", raising=False)
    assert ls.playlist_for({"format": "long", "angle": "gospel"}) == "Gospel Sundays"
    assert ls.playlist_for({"format": "long", "angle": "life"}) == "Lives of the Saints"
    assert ls.playlist_for({"format": "short", "angle": "saint"}) is None
    assert ak.playlist_for({"format": "long", "angle": "life"}) == "In-Depth Lives"
    monkeypatch.setenv("YOUTUBE_SHORTS_PLAYLISTS", "1")
    assert ls.playlist_for({"format": "short", "angle": "saint"}).endswith("| Shorts")


class FakeUploader:
    def __init__(self, refuse=None):
        self.refuse, self.calls = refuse, []

    def upload(self, video, package, privacy="public", publish_at=None):
        self.calls.append("upload")
        return "vid1"

    def set_thumbnail(self, video_id, path):
        self.calls.append(("thumbnail", video_id, path))
        if self.refuse:
            raise RuntimeError(self.refuse)

    def add_to_playlist(self, video_id, title):
        self.calls.append(("playlist", video_id, title))
        if self.refuse:
            raise RuntimeError(self.refuse)


def _long_item(tmp_path):
    package = {"id": "2026-12-23-long", "date": "2026-12-23", "format": "long",
               "angle": "life", "thumbnail": "thumb.jpg", "path": str(tmp_path / "p.json"),
               "script": {"title": "Saint Philip vs Ivan the Terrible"}}
    return core.Item("long-life", {}, {}, {"package": package, "video": "v.mp4"})


def _plan(tmp_path):
    return core.Plan("lost-sheep", WEDNESDAY, 1, 0, 0, "", mode="post",
                     journal=core.Journal("test", tmp_path, echo=lambda *_: None))


def test_long_upload_gets_thumbnail_and_playlist(tmp_path):
    uploader = FakeUploader()
    publisher = ls.LostSheepPublisher("lost-sheep", uploader)
    item, plan = _long_item(tmp_path), _plan(tmp_path)
    results = publisher.publish(item, 0, plan)
    assert results["youtube"] == "vid1"
    assert ("thumbnail", "vid1", "thumb.jpg") in uploader.calls
    assert ("playlist", "vid1", "Lives of the Saints") in uploader.calls
    package = item.data["package"]
    assert package["thumbnail_set"] and package["playlist"] == "Lives of the Saints"


def test_upload_only_login_is_reported_once_and_upload_stands(tmp_path):
    uploader = FakeUploader(refuse="Request had insufficient authentication scopes.")
    publisher = ls.LostSheepPublisher("lost-sheep", uploader)
    plan = _plan(tmp_path)
    for _ in range(2):
        assert publisher.publish(_long_item(tmp_path), 0, plan)["youtube"] == "vid1"
    notes = [a for a in plan.journal.entry["attention"] if "soven.local connect youtube" in a]
    assert len(notes) == 1


def test_long_video_history_line(tmp_path):
    path = tmp_path / "long.jsonl"
    ls.record_long(path, {"id": "x", "date": "2026-12-23", "angle": "life",
                          "script": {"title": "T"}, "youtube_id": "v",
                          "narration_characters": 9100, "thumbnail_set": True,
                          "playlist": "Lives of the Saints"})
    line = json.loads(path.read_text())
    assert line["characters"] == 9100 and line["kind"] == "life" and line["thumbnail"]


class StatsSession:
    def __init__(self):
        self.urls = []

    def get(self, url, params=None, timeout=None):
        self.urls.append(url)

        class R:
            def raise_for_status(self):
                pass

            def json(self_inner):
                if url.endswith("/videos"):
                    return {"items": [{"id": i, "snippet": {"channelId": "UC1"},
                                       "statistics": {"viewCount": "120", "likeCount": "9",
                                                      "commentCount": "2"}}
                                      for i in params["id"].split(",")]}
                return {"items": [{"statistics": {"subscriberCount": "151"}}]}
        return R()


def test_youtube_stats_report(tmp_path):
    session = StatsSession()
    numbers = youtube_stats.public_stats(["a", "b"], api_key="k", session=session)
    assert numbers["a"]["views"] == 120 and numbers["b"]["channel"] == "UC1"
    assert youtube_stats.subscribers("UC1", api_key="k", session=session) == 151

    videos = [{"date": "2026-12-20", "title": "Short | one", "youtube_id": "a"},
              {"date": "2026-12-23", "title": "Long", "youtube_id": "b", "format": "long"}]
    watch = {"videos": {"b": {"minutes": 600, "avg_percent": 41.5, "avg_seconds": 250}},
             "watch_hours_365": 12.5, "shorts_views_90": 3400}
    path = youtube_stats.write_report("Lost Sheep", videos, numbers, watch, 151, [], tmp_path)
    text = path.read_text()
    assert "151 of 1,000" in text and "12.5 of 8,000" in text and "3,400 of 20,000,000" in text
    assert "## Long videos" in text and "| 10.0 | 41.5 |" in text
    assert "Short / one" in text  # a | in a title can't break the table
    saved = json.loads((tmp_path / "youtube.json").read_text())
    assert saved["subscribers"] == 151 and len(saved["videos"]) == 2


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_thumbnail_is_1280x720(tmp_path):
    from soven.content.youtube_uploader import make_thumbnail

    picture = tmp_path / "scene.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=1080x1920", "-frames:v", "1", str(picture)], check=True)
    out = make_thumbnail(picture, "Seneca's: last 100% lesson", tmp_path / "t.jpg")
    size = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
    assert size.strip() == "1280,720"

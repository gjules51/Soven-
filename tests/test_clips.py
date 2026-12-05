"""Streamer clips tests (no network: Twitch and Buffer are faked)."""

from datetime import date, datetime, timezone

import pytest

from soven.content import clips as cl
from soven.content.buffer_poster import BufferPoster, post_metadata

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.text = body, status, ""

    def json(self):
        return self.body


def stream(login, viewers, labels=()):
    return {"user_id": "id-" + login, "user_login": login, "user_name": login.title(),
            "viewer_count": viewers, "content_classification_labels": list(labels)}


def clip(cid, views, seconds=30, title="insane clutch"):
    return {"id": cid, "url": f"https://clips.twitch.tv/{cid}", "title": title,
            "broadcaster_name": "X", "game_id": "g1", "view_count": views,
            "duration": seconds, "created_at": "2026-12-05T01:00:00Z"}


class FakeTwitch:
    def __init__(self, streams, clips_by_id, users=()):
        self.streams, self.clips_by_id, self.users = streams, clips_by_id, users
        self.requests = []

    def post(self, url, data=None):
        return Resp({"access_token": "t"})

    def get(self, url, params=None, headers=None):
        path = url.rsplit("/", 1)[1]
        self.requests.append((path, params))
        if path == "streams":
            return Resp({"data": self.streams})
        if path == "users":
            logins = [v for k, v in params if k == "login"]
            return Resp({"data": [u for u in self.users if u["login"] in logins]})
        if path == "games":
            return Resp({"data": [{"name": "Fortnite"}]})
        if path == "clips":
            return Resp({"data": self.clips_by_id.get(params["broadcaster_id"], [])})
        raise AssertionError(path)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "cid")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "sec")
    for name in ("CLIPS_STREAMERS", "CLIPS_BLOCKED", "CLIPS_MIN_VIEWS"):
        monkeypatch.delenv(name, raising=False)


def test_picks_most_viewed_one_per_streamer_and_skips_posted():
    fake = FakeTwitch(
        streams=[stream("small", 100), stream("big", 90000), stream("mid", 5000)],
        clips_by_id={
            "id-big": [clip("b1", 90000), clip("b2", 50000)],
            "id-mid": [clip("m1", 70000)],
            "id-small": [clip("s1", 2000)],
        })
    picks = cl.pick_clips(cl.Twitch(session=fake), 2, posted={"b1": "2026-12-04"},
                          now=NOW)
    assert [p.id for p in picks] == ["m1", "b2"]
    assert picks[1].broadcaster_login == "big"
    assert picks[1].game == "Fortnite"


def test_skips_gambling_blocked_low_views_and_bad_titles(monkeypatch):
    monkeypatch.setenv("CLIPS_BLOCKED", "nope")
    fake = FakeTwitch(
        streams=[stream("slots", 99999, ["Gambling"]), stream("nope", 9999),
                 stream("ok", 10)],
        clips_by_id={
            "id-slots": [clip("g1", 99999)],
            "id-nope": [clip("n1", 99999)],
            "id-ok": [clip("o1", 5), clip("o2", 99999, title="LEAKED nsfw"),
                      clip("o3", 99999, seconds=2), clip("o4", 3000)],
        })
    picks = cl.pick_clips(cl.Twitch(session=fake), 5, posted={}, now=NOW)
    assert [p.id for p in picks] == ["o4"]


def test_only_listed_streamers(monkeypatch):
    monkeypatch.setenv("CLIPS_STREAMERS", "chosen")
    fake = FakeTwitch(streams=[stream("other", 1)],
                      clips_by_id={"id-chosen": [clip("c1", 5000)]},
                      users=[{"id": "id-chosen", "login": "chosen",
                              "display_name": "Chosen"}])
    picks = cl.pick_clips(cl.Twitch(session=fake), 4, posted={}, now=NOW)
    assert [p.id for p in picks] == ["c1"]
    assert "streams" not in [path for path, _ in fake.requests]


def test_caption_credits_streamer():
    c = cl.Clip("c1", "u", "insane clutch", "Big Streamer", "bigstreamer",
                "Counter-Strike 2", 5000, 30, "")
    text = cl.caption(c, "He did not see that coming")
    assert text.startswith("He did not see that coming")
    assert "twitch.tv/bigstreamer" in text
    assert "#BigStreamer" in text and "#CounterStrike2" in text


def test_hook_falls_back_to_title_without_ai(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = cl.Clip("c1", "u", "insane clutch", "X", "x", "", 1, 30, "")
    assert cl.write_hook(c, router=object()) == "insane clutch"


def test_posted_list_forgets_old_clips(tmp_path):
    path = tmp_path / "posted.json"
    cl.save_posted({"old": "2026-10-01", "new": "2026-12-04"}, path,
                   today=date(2026, 12, 5))
    assert cl.load_posted(path) == {"new": "2026-12-04"}


def test_clips_account_uses_its_own_key_and_no_ai_label(monkeypatch):
    monkeypatch.setenv("BUFFER_API_KEY", "main-key")
    poster = BufferPoster(session=object(), api_key="clips-key", ai_generated=False,
                          services="tiktok,instagram")
    assert poster.headers == {"Authorization": "Bearer clips-key"}
    assert post_metadata("tiktok", False) == {"tiktok": {"isAiGenerated": False}}


def test_paused(monkeypatch, capsys):
    monkeypatch.setenv("CLIPS_PAUSED", "1")
    assert cl.main([]) == 0
    assert "Paused" in capsys.readouterr().out


def talk_clip(game="Just Chatting", cid="c1"):
    return cl.Clip(cid, "u", "t", "X", "x", game, 5000, 30, "")


def test_split_on_every_clip_by_default(monkeypatch):
    monkeypatch.delenv("CLIPS_SPLIT", raising=False)
    assert cl.wants_split(talk_clip("Just Chatting"))
    assert cl.wants_split(talk_clip("Fortnite"))
    monkeypatch.setenv("CLIPS_SPLIT", "auto")
    assert cl.wants_split(talk_clip("IRL"))
    assert not cl.wants_split(talk_clip("Fortnite"))
    monkeypatch.setenv("CLIPS_SPLIT", "never")
    assert not cl.wants_split(talk_clip("Just Chatting"))


def test_gaming_clips_shown_whole_talking_clips_cropped(tmp_path):
    hook, credit = tmp_path / "hook.txt", tmp_path / "credit.txt"
    fit = cl.split_filter(hook, credit, fit=True, captions="captions.ass")
    crop = cl.split_filter(hook, credit, fit=False)
    assert f"scale=1080:{cl.FIT_CLIP_HEIGHT}" in fit and "subtitles=captions.ass" in fit
    assert "subtitles" not in crop and "vstack" in crop


def words(text, gap_after=None):
    out, t = [], 0.0
    for i, w in enumerate(text.split()):
        out.append({"word": w, "start": t, "end": t + 0.3})
        t += 0.35 + (1.0 if i == gap_after else 0)
    return out


def test_captions_three_words_at_a_time_and_break_on_pauses():
    lines = cl.caption_lines(words("we cannot die right now bro okay"))
    assert [len(l) for l in lines] == [3, 3, 1]
    lines = cl.caption_lines(words("you know what man", gap_after=0))
    assert [[w["word"] for w in l] for l in lines] == [["you"], ["know", "what", "man"]]


def test_captions_highlight_the_word_being_said():
    ass = cl.captions_ass(words("we cannot die"), 960)
    events = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    assert len(events) == 3
    assert "{\\c&H00FFFF&}CANNOT{\\c&HFFFFFF&}" in events[1]
    assert "\\pos(540,960)" in events[0]
    assert events[0].split(",")[1:3] == ["0:00:00.00", "0:00:00.35"]


def test_no_captions_without_openai_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert cl.transcribe(tmp_path / "x.mp4", tmp_path) == []


def test_own_gameplay_is_used_before_pexels(tmp_path, monkeypatch):
    (tmp_path / "parkour.mp4").write_bytes(b"0")
    (tmp_path / "notes.txt").write_text("x")
    monkeypatch.setattr(cl, "GAMEPLAY_DIR", tmp_path)
    monkeypatch.setattr(cl, "pexels_background",
                        lambda *a, **k: pytest.fail("should not use Pexels"))
    assert cl.background_for(talk_clip(), tmp_path / "work") == tmp_path / "parkour.mp4"


def test_pexels_background_varies_by_clip(tmp_path, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "k")
    searches = []

    def fetch_json(url, headers=None):
        searches.append(url)
        return {"videos": [{"video_files": [
            {"file_type": "video/mp4", "link": f"https://v/{i}.mp4", "height": 1080}]}
            for i in range(10)]}

    got = cl.pexels_background(talk_clip(cid="a"), tmp_path, fetch_json=fetch_json,
                               fetch=lambda url, path: url)
    assert got.startswith("https://v/")
    assert "orientation=landscape" in searches[0]
    others = {cl.pexels_background(talk_clip(cid=str(i)), tmp_path,
                                   fetch_json=fetch_json, fetch=lambda u, p: u)
              for i in range(12)}
    assert len(others) > 1


def test_no_background_without_footage_or_pexels(tmp_path, monkeypatch):
    monkeypatch.setattr(cl, "GAMEPLAY_DIR", tmp_path / "none")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    assert cl.background_for(talk_clip(), tmp_path) is None

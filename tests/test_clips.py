"""Streamer clips tests (no network: Twitch, Kick, YouTube and Buffer are faked)."""

from datetime import date, datetime, timezone
from pathlib import Path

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
    picks = cl.pick_clips([cl.Twitch(session=fake)], 2, posted={"b1": "2026-12-04"},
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
    picks = cl.pick_clips([cl.Twitch(session=fake)], 5, posted={}, now=NOW)
    assert [p.id for p in picks] == ["o4"]


def test_only_listed_streamers(monkeypatch):
    monkeypatch.setenv("CLIPS_STREAMERS", "chosen")
    fake = FakeTwitch(streams=[stream("other", 1)],
                      clips_by_id={"id-chosen": [clip("c1", 5000)]},
                      users=[{"id": "id-chosen", "login": "chosen",
                              "display_name": "Chosen"}])
    picks = cl.pick_clips([cl.Twitch(session=fake)], 4, posted={}, now=NOW)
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


# ---------- Kick and YouTube ----------

from soven.content import clip_sources as cs


class FakeKick:
    def __init__(self, live=None, clips=None, channels=None, status=200):
        self.live, self.clips, self.channels = live or [], clips or {}, channels or {}
        self.status = status

    def get(self, url, params=None, headers=None):
        if self.status != 200:
            return Resp({}, status=self.status)
        path = url.replace(cs.KICK, "")
        if path.startswith("/stream/livestreams/"):
            return Resp({"data": self.live})
        if path.endswith("/clips"):
            return Resp({"clips": self.clips.get(path.split("/")[4], [])})
        if path.startswith("/api/v2/channels/"):
            slug = path.rsplit("/", 1)[1]
            return Resp(self.channels.get(slug, {}), status=200 if slug in self.channels else 404)
        raise AssertionError(path)


def kick_live(slug, viewers, category="Just Chatting", mature=False):
    return {"viewer_count": viewers, "is_mature": mature,
            "categories": [{"name": category}],
            "channel": {"id": 1, "slug": slug, "user": {"username": slug.title()}}}


def kick_clip(cid, views, category="Just Chatting", made="2026-12-05T02:00:00Z"):
    return {"id": cid, "title": "no way", "views": views, "duration": 25,
            "created_at": made, "category": {"name": category},
            "video_url": f"https://clips.kick.com/{cid}.mp4"}


def test_kick_trending_skips_casino_and_mature():
    fake = FakeKick(live=[kick_live("casino", 90000, "Slots & Casino"),
                          kick_live("adult", 80000, mature=True),
                          kick_live("talker", 5000)])
    got = cs.Kick(session=fake).trending_streamers("en", 10)
    assert [s["login"] for s in got] == ["talker"]
    assert got[0]["platform"] == "kick"


def test_kick_clips_are_recent_and_credit_kick():
    fake = FakeKick(clips={"talker": [
        kick_clip("clip_old", 99999, made="2026-11-20T00:00:00Z"),
        kick_clip("clip_bet", 99999, category="Slots & Casino"),
        kick_clip("clip_ok", 4000)]})
    streamer = {"platform": "kick", "id": "1", "login": "talker", "name": "Talker"}
    clips = cs.Kick(session=fake).top_clips(streamer, NOW - cl.timedelta(days=2), NOW)
    assert [c.id for c in clips] == ["clip_ok"]
    clip = clips[0]
    assert clip.url == "https://kick.com/talker/clips/clip_ok"
    assert clip.media.endswith("clip_ok.mp4")
    assert clip.credit == "kick.com/talker"
    assert "on Kick: https://kick.com/talker" in cl.caption(clip)
    assert "#kickclips" in cl.caption(clip)


def test_best_clip_per_streamer_across_platforms_and_blocked_kick_skipped():
    twitch = FakeTwitch(streams=[stream("same", 100)],
                        clips_by_id={"id-same": [clip("t1", 3000)]})
    kick = FakeKick(live=[kick_live("same", 10), kick_live("other", 10)],
                    clips={"same": [kick_clip("clip_k", 8000)],
                           "other": [kick_clip("clip_o", 2000)]})
    picks = cl.pick_clips([cl.Twitch(session=twitch), cs.Kick(session=kick)], 5,
                          posted={}, now=NOW)
    assert [(p.platform, p.id) for p in picks] == [("kick", "clip_k"), ("kick", "clip_o")]

    blocked = FakeKick(status=403)
    picks = cl.pick_clips([cl.Twitch(session=twitch), cs.Kick(session=blocked)], 5,
                          posted={}, now=NOW)
    assert [p.id for p in picks] == ["t1"]  # Kick blocked: Twitch still works


def test_streamer_list_can_name_kick_channels(monkeypatch):
    monkeypatch.setenv("CLIPS_STREAMERS", "twitchguy, kick:kickguy")
    assert cl.wanted_names("twitch") == ["twitchguy"]
    assert cl.wanted_names("kick") == ["kickguy"]
    kick = FakeKick(channels={"kickguy": {"id": 5, "slug": "kickguy",
                                          "user": {"username": "KickGuy"}}},
                    clips={"kickguy": [kick_clip("clip_1", 5000)]})
    picks = cl.pick_clips([cs.Kick(session=kick)], 3, posted={}, now=NOW)
    assert [p.id for p in picks] == ["clip_1"]


def test_youtube_trending_names_from_handles_and_titles(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")

    class FakeYouTube:
        def get(self, url, params=None):
            path = url.rsplit("/", 1)[1]
            if path == "search":
                assert params["eventType"] == "live"
                return Resp({"items": [{"snippet": {"channelId": "A"}}]})
            if path == "videos":
                return Resp({"items": [{"snippet": {"channelId": "B"}},
                                       {"snippet": {"channelId": "A"}}]})
            if path == "channels":
                assert params["id"] == "A,B"
                return Resp({"items": [
                    {"id": "A", "snippet": {"customUrl": "@BigStreamer",
                                            "title": "Big Streamer"}},
                    {"id": "B", "snippet": {"customUrl": "@gamer.tv",
                                            "title": "Gamer"}}]})
            raise AssertionError(path)

    names = cs.YouTubeTrends(session=FakeYouTube()).trending_names()
    assert names == ["bigstreamer", "gamertv", "gamer"]


def test_youtube_names_are_looked_up_on_twitch(monkeypatch):
    twitch = FakeTwitch(streams=[], clips_by_id={"id-ytguy": [clip("y1", 9000)]},
                        users=[{"id": "id-ytguy", "login": "ytguy",
                                "display_name": "YTGuy"}])
    picks = cl.pick_clips([cl.Twitch(session=twitch)], 3, posted={}, now=NOW,
                          trend_names=["ytguy", "not a login!"])
    assert [p.id for p in picks] == ["y1"]


def test_kick_downloads_direct_link_first(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        out = Path(cmd[-1])
        out.write_bytes(b"video")
        class R: returncode, stderr = 0, ""
        return R()

    monkeypatch.setattr(cl.subprocess, "run", fake_run)
    c = cs.Clip("clip_1", "https://kick.com/a/clips/clip_1", "t", "A", "a", "", 1, 20,
                "", platform="kick", media="https://clips.kick.com/clip_1.m3u8")
    cl.download(c, tmp_path / "x.mp4")
    assert calls[0][0] == "ffmpeg" and "https://clips.kick.com/clip_1.m3u8" in calls[0]
    assert len(calls) == 1


# ---------- YouTube Shorts on the clips account ----------

def test_youtube_only_for_the_clips_account(monkeypatch):
    from soven.content import buffer_poster as bp
    monkeypatch.delenv("BUFFER_SERVICES", raising=False)
    assert "youtube" not in bp.wanted_services("tiktok,youtube")
    assert bp.wanted_services("tiktok,youtube", allow_youtube=True) == ["tiktok", "youtube"]


def test_youtube_metadata_has_title_and_category():
    meta = post_metadata("youtube", False, "x" * 150, "20")["youtube"]
    assert len(meta["title"]) == 100 and meta["categoryId"] == "20"
    assert meta["type"] == "short" and meta["privacy"] == "public"
    assert meta["madeForKids"] is False


def test_shorts_title():
    c = cl.Clip("c1", "u", "t", "Lacy", "lacy", "Just Chatting", 1, 30, "")
    assert cl.shorts_title(c, "You need to see this") == "You need to see this | Lacy #shorts"
    assert cl.shorts_title(c, "Lacy lost it") == "Lacy lost it #shorts"
    assert len(cl.shorts_title(c, "word " * 40)) <= 100


class FakeBuffer:
    def __init__(self):
        self.posts = []

    def post(self, url, json=None, headers=None, **kw):
        query, variables = json["query"], json["variables"]
        if "organizations" in query:
            data = {"account": {"organizations": [{"id": "org"}]}}
        elif "channels(" in query:
            data = {"channels": [
                {"id": s, "name": s, "service": s, "type": "", "descriptor": "",
                 "isDisconnected": False, "isLocked": False, "isQueuePaused": False}
                for s in ("tiktok", "instagram", "youtube")]}
        else:
            self.posts.append(variables["input"])
            data = {"createPost": {"post": {"id": f"p{len(self.posts)}"}}}
        return type("R", (), {"status_code": 200, "json": lambda self: {"data": data}})()


def test_clips_account_posts_a_youtube_short(tmp_path):
    fake = FakeBuffer()
    poster = BufferPoster(session=fake, api_key="k", ai_generated=False,
                          services="tiktok,instagram,youtube", allow_youtube=True)
    poster.upload_video = lambda path: "asset"
    results = poster.post(tmp_path / "v.mp4", {}, caption="Hook\n\nmore",
                          title="Hook | Lacy #shorts", youtube_category="24")
    assert set(results) == {"tiktok", "instagram", "youtube"}
    yt = [p for p in fake.posts if p["channelId"] == "youtube"][0]
    assert yt["metadata"]["youtube"]["title"] == "Hook | Lacy #shorts"


def test_main_account_never_posts_youtube(tmp_path, monkeypatch):
    monkeypatch.setenv("BUFFER_API_KEY", "main")
    fake = FakeBuffer()
    poster = BufferPoster(session=fake, services="tiktok,instagram,youtube")
    poster.upload_video = lambda path: "asset"
    assert set(poster.post(tmp_path / "v.mp4", {"title": "t"}, caption="c")) == {
        "tiktok", "instagram"}

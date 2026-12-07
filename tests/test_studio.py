"""SOVEN Studio: both channels' agents and the operator (no network)."""

import json
import urllib.error
from pathlib import Path
from collections import Counter
from datetime import date, datetime, timezone

import pytest

from soven.agent_registry import AgentRegistry
from soven.content import clip_learning
from soven.content.clip_sources import Clip, Twitch
from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.content.script_writer import build_prompt
from soven.studio import averageklips as ak
from soven.studio import core, lost_sheep as ls, research as rs
from soven.studio.quality import video_problems

DAY = date(2026, 12, 7)
NOON = datetime(2026, 12, 7, 13, 20, tzinfo=timezone.utc)


# ---------- operator ----------

class FakeResearch(core.ResearchAgent):
    def __init__(self, ids):
        super().__init__("test")
        self.ids = ids

    def discover(self, count, learned, plan):
        return [core.Item(i, i) for i in self.ids[:count]]


class FakeProduction(core.ProductionAgent):
    def produce(self, item, plan):
        if item.id.startswith("crash"):
            raise RuntimeError("download failed")
        item.data["video"] = f"{item.id}.mp4"
        return item


class FakeQuality(core.QualityAgent):
    def inspect(self, item, plan):
        bad = item.id.startswith("bad")
        return core.Verdict(not bad, ["silent"] if bad else [])


class FakePublishing(core.PublishingAgent):
    def __init__(self):
        super().__init__("test")
        self.slots = []

    def publish(self, item, slot, plan):
        self.slots.append(slot)
        return {"tiktok": f"post-{item.id}"}


class FakeAnalytics(core.AnalyticsAgent):
    def __init__(self, batch):
        super().__init__("test")
        self.batch, self.recorded, self.reported = batch, [], False

    def learn(self):
        return clip_learning.Learned([])

    def empty(self):
        return clip_learning.Learned([])

    def plan(self, learned, mode, count, now):
        return core.Plan("test", DAY, 5, 0, count or self.batch, "test", mode, now,
                         [None] * 9)

    def record(self, item, plan):
        self.recorded.append(item.id)

    def report(self, learned, plan):
        self.reported = True


def operator(ids, batch, tmp_path):
    return core.Operator("test", FakeResearch(ids), FakeProduction("test"),
                         FakeQuality("test"), FakePublishing(), FakeAnalytics(batch),
                         core.Journal("test", tmp_path, echo=lambda _: None))


def test_operator_swaps_in_spares_for_failures(tmp_path):
    op = operator(["crash1", "ok1", "bad1", "ok2", "ok3", "ok4"], 3, tmp_path)
    assert op.run() == 0
    assert op.analytics.recorded == ["ok1", "ok2", "ok3"]
    assert op.publishing.slots == [0, 1, 2]          # slots follow what went out
    assert op.analytics.reported
    run = json.loads((tmp_path / "test.jsonl").read_text())
    kinds = [e["kind"] for e in run["events"]]
    assert kinds.count("rejected") == 1 and kinds.count("failed") == 1
    summary = (tmp_path / "test.md").read_text()
    assert "silent" in summary and "download failed" in summary


def test_operator_is_red_when_most_of_the_batch_fails(tmp_path):
    op = operator(["bad1", "bad2", "ok1", "bad3"], 4, tmp_path)
    assert op.run() == 1
    assert "Made 1 of 4" in (tmp_path / "test.md").read_text()


def test_build_mode_never_publishes(tmp_path):
    op = operator(["ok1", "ok2"], 2, tmp_path)
    assert op.run("build") == 0
    assert op.publishing.slots == [] and op.analytics.recorded == []


def test_agents_register_with_the_soven_registry(tmp_path):
    registry = AgentRegistry()
    operator(["ok"], 1, tmp_path).register(registry)
    assert set(registry.list_agents()) == {
        "test.research", "test.production", "test.quality", "test.publishing",
        "test.analytics"}
    assert registry.find_by_task("test.quality")


# ---------- shared helpers ----------

def test_slots_spread_over_the_window_and_never_in_the_past():
    slots = core.spread_slots(DAY, 18, 6, 6, (13, 28), now=NOON)
    times = [datetime.fromisoformat(s.replace("Z", "+00:00")) for s in slots]
    assert times == sorted(times) and times[0] > NOON
    assert times[-1] <= datetime(2026, 12, 8, 4, tzinfo=timezone.utc)
    assert core.batches_left([13, 18, 23], NOON) == 3
    assert core.batch_size(18, 6, 2) == 6


def test_limits_setting_beats_learned_and_learned_expires(tmp_path, monkeypatch):
    limits = core.PlatformLimits(tmp_path / "l.json", {"youtube": 3}, "TEST_CAPS")
    assert limits.cap("youtube", DAY) == 3 and limits.cap("tiktok", DAY) is None
    limits.hit("tiktok", 12, DAY)
    again = core.PlatformLimits(tmp_path / "l.json", {}, "TEST_CAPS")
    assert again.cap("tiktok", DAY) == 12
    assert again.cap("tiktok", date(2026, 12, 30)) is None   # re-tested later
    monkeypatch.setenv("TEST_CAPS", "tiktok=20")
    assert again.cap("tiktok", DAY) == 20
    assert core.is_limit_error("You have already scheduled the maximum number of posts")


def test_volume_follows_views_per_post():
    def posts(views):
        return [{"views": v, "date": f"2026-11-{i + 1:02d}", "hour": "15"}
                for i, v in enumerate(views)]
    assert clip_learning.plan_volume(posts([100] * 5), 15, 20)[0] == 15
    rising = posts([100] * 30 + [150] * 30)
    falling = posts([150] * 30 + [100] * 30)
    assert clip_learning.plan_volume(rising, 15, 20)[0] == 20
    assert clip_learning.plan_volume(falling, 15, 20)[0] == 15


# ---------- averageklips ----------

def clip(cid, login="streamer", game="Fortnite", views=5000, origin="streamer"):
    return Clip(cid, f"https://clips/{cid}", "big play", login.title(), login, game,
                views, 30, "", "twitch", origin=origin)


class FakePoster:
    def __init__(self, refuse=()):
        self.refuse, self.calls = set(refuse), []

    def services(self):
        return {"tiktok", "instagram", "youtube"}

    def post(self, video, package, due_at=None, caption=None, title="",
             youtube_category="24", only=None):
        self.calls.append(only)
        return {s: ("error: You have already scheduled the maximum number of posts "
                    "YouTube allows in a day (3)." if s in self.refuse else f"id-{s}")
                for s in only}


def test_averageklips_plans_its_share_of_15_a_day(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPS_BATCH_HOURS_UTC", "13,18,23")
    monkeypatch.delenv("CLIPS_DAILY_MIN", raising=False)
    history = tmp_path / "clips.jsonl"
    for n in range(2):
        clip_learning.record(clip_learning.entry_for(
            clip(f"c{n}", "lacy"), "talking", "hook", "tease", 30, "2026-12-07T13:30:00Z",
            {"tiktok": "t", "youtube": "y"}, "split", day="2026-12-07"), history)
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    analyst = ak.ClipAnalyst("averageklips", FakePoster(), limits, history,
                             tmp_path / "r.md", clock=lambda: NOON)
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.target == 15 and plan.done == 2
    assert plan.batch == 5                     # (15 - 2) over 3 runs left
    assert plan.allowance == {"youtube": 1, "tiktok": 3}   # 1 of 3 YouTube left; 10 TikTok - 2 over 3 runs
    assert plan.extra["streamers_today"]["lacy"] == 2
    assert len(plan.slots) == 5 and all(plan.slots)
    test = analyst.plan(analyst.empty(), "post", None, True)
    assert test.batch == ak.NOW_TEST_COUNT and test.slots == [None] * 3


def test_publisher_keeps_youtube_under_its_limit_and_learns_refusals(tmp_path):
    limits = core.PlatformLimits(tmp_path / "l.json", {}, "NONE")
    journal = core.Journal("averageklips", tmp_path, echo=lambda _: None)
    poster = FakePoster(refuse={"youtube"})
    publisher = ak.ClipPublisher("averageklips", poster, limits)
    plan = core.Plan("averageklips", DAY, 15, 0, 2, "", slots=[None, None],
                     allowance={}, journal=journal, extra={"used": Counter(youtube=2)})
    item = core.Item("c1", clip("c1"), data={"video": "v.mp4", "hook": "Wait for it"})
    results = publisher.publish(item, 0, plan)
    assert results["tiktok"] == "id-tiktok"
    assert limits.cap("youtube", DAY) == 2 and plan.allowance["youtube"] == 0
    publisher.publish(item, 1, plan)
    assert poster.calls[-1] == {"tiktok", "instagram"}   # held back from YouTube


def test_scout_keeps_two_per_streamer_a_day(monkeypatch):
    picks = [clip("a1", "lacy"), clip("b1", "tfue"), clip("a2", "lacy2")]
    monkeypatch.setattr(ak.clips, "default_sources", lambda: ["src"])
    monkeypatch.setattr(ak.clips, "load_posted", lambda: {})
    monkeypatch.setattr(ak.clips, "youtube_trend_names", lambda: [])
    monkeypatch.setattr(ak.clips, "pick_clips", lambda *a, **k: picks)
    plan = core.Plan("averageklips", DAY, 15, 2, 3, "",
                     extra={"streamers_today": Counter(lacy=2)})
    items = ak.ClipScout("averageklips").discover(3, clip_learning.Learned([]), plan)
    assert [i.id for i in items] == ["b1", "a2"]


def test_trending_game_clips_are_found(monkeypatch):
    class Session:
        def get(self, url, params=None, headers=None):
            class R:
                status_code = 200
                text = ""

                def json(self_inner):
                    if url.endswith("games/top"):
                        return {"data": [{"id": "g1", "name": "Minecraft"}]}
                    return {"data": [{"id": "c9", "url": "u", "title": "no way",
                                      "broadcaster_name": "Some_One", "view_count": 9000,
                                      "duration": 20, "created_at": "x", "language": "en"}]}
            return R()

    twitch = Twitch(Session())
    twitch._token = "t"
    monkeypatch.setenv("TWITCH_CLIENT_ID", "x")
    games = twitch.top_games(3)
    found = twitch.game_clips(games[0], NOON, NOON)
    assert found[0].origin == "game" and found[0].broadcaster_login == "some_one"
    assert found[0].game == "Minecraft"
    assert clip_learning.traits(found[0], "gameplay")["origin"] == "game"


def test_clip_inspector_rejects_bad_hooks(monkeypatch):
    monkeypatch.setattr(ak, "video_problems", lambda *a, **k: [])
    inspector = ak.ClipInspector("averageklips")
    good = core.Item("c", clip("c"), data={"video": "v", "hook": "He did NOT see that coming"})
    assert inspector.inspect(good, None).passed
    bad = core.Item("c", clip("c"), data={"video": "v", "hook": "[MOCK AI RESPONSE] x"})
    assert not inspector.inspect(bad, None).passed


# ---------- quality ----------

def test_video_problems(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")

    def probe(_):
        return {"streams": [{"codec_type": "video", "width": 1080, "height": 1920},
                            {"codec_type": "audio"}], "format": {"duration": "30"}}

    assert video_problems(video, 1080, 1920, 5, 62, probe, lambda _: (-20.0, 0.0)) == []
    problems = video_problems(video, 1080, 1920, 5, 62, probe, lambda _: (-70.0, 20.0))
    assert any("silent" in p for p in problems) and any("black" in p for p in problems)
    assert video_problems(tmp_path / "none.mp4", 1080, 1920, 5, 62) != []


# ---------- lost sheep research ----------

class FakeCalendar:
    def get_day(self, day):
        return CalendarDay(day.isoformat(), "Saint Nicholas", saints=["Nicholas of Myra"],
                           readings=[Reading("Luke 6.17-23", "Blessed are ye poor")])


def fake_json(missing=(), down=False):
    def get(url):
        if down:
            raise urllib.error.URLError("unreachable")
        if "bible-api" in url:
            if any(m in url for m in missing):
                raise urllib.error.HTTPError(url, 404, "nf", {}, None)
            return {"text": "And he spake this parable unto them. " * 5}
        return {"query": {"pages": {"1": {"extract": "A holy life. " * 60
                                          + "\n== References ==\nx"}}}}
    return get


def research_plan(tmp_path, mode="post"):
    return core.Plan("lost-sheep", DAY, 3, 0, 3, "", mode,
                     journal=core.Journal("lost-sheep", tmp_path, echo=lambda _: None))


def researcher(tmp_path, **kw):
    return rs.SubjectResearcher("lost-sheep", calendar=FakeCalendar(),
                                ledger=tmp_path / "topics.jsonl",
                                backlog=tmp_path / "backlog.jsonl", **kw)


def test_research_mixes_calendar_and_discovered_subjects(tmp_path):
    agent = researcher(tmp_path, get_json=fake_json())
    items = agent.discover(5, None, research_plan(tmp_path))
    pillars = [i.data["angle"] for i in items]
    assert any(rs.PILLARS[p].get("calendar") for p in pillars)
    assert any(not rs.PILLARS[p].get("calendar") for p in pillars)
    research_item = next(i for i in items if i.data["brief"])
    pack = research_item.data["pack"]
    assert pack.feast_level == "research" and (pack.readings or pack.stories)
    assert "References" not in "".join(s["story"] for s in pack.stories)


def test_covered_subjects_are_never_repeated(tmp_path):
    agent = researcher(tmp_path, get_json=fake_json())
    first = agent.discover(5, None, research_plan(tmp_path))
    for item in first:
        agent.remember(item.subject, DAY)
    second = agent.discover(5, None, research_plan(tmp_path))
    titles = {i.subject["title"] for i in first if i.data["brief"]}
    assert not titles & {i.subject["title"] for i in second if i.data["brief"]}
    ledger = agent.ledger()
    assert not rs.is_new({"title": "The Lost Sheep"},
                         [{"title": "The lost sheep", "key": rs.subject_key(
                             {"title": "The lost sheep"}), "date": "2026-12-01"}], DAY)
    assert ledger


def test_network_outage_never_burns_subjects(tmp_path):
    agent = researcher(tmp_path, get_json=fake_json(down=True))
    items = agent.discover(3, None, research_plan(tmp_path))
    assert len(items) == 3                      # calendar formats fill in
    assert all(rs.PILLARS[i.data["angle"]].get("calendar") for i in items)
    assert agent.ledger() == []                 # nothing marked unusable


def test_missing_passage_is_marked_unusable(tmp_path):
    agent = researcher(tmp_path, get_json=fake_json(missing=("Psalm%2013",)))
    subject = {"pillar": "reflection", "title": "When God feels silent",
               "wiki": "", "scripture": "Psalm 13:1-6"}
    with pytest.raises(rs.SourceMissing):
        agent.source_pack(subject, DAY)


def test_discovery_keeps_only_grounded_new_subjects(tmp_path):
    class Router:
        def route(self, task, prompt):
            assert "ALREADY COVERED" in prompt
            return json.dumps([
                {"pillar": "saints", "title": "St. Moses the Ethiopian's repentance",
                 "wiki": "Moses the Black", "scripture": ""},
                {"pillar": "saints", "title": "No source at all", "wiki": "", "scripture": ""},
                {"pillar": "saint", "title": "Calendar kinds aren't researched",
                 "wiki": "X", "scripture": ""},
            ])

    agent = researcher(tmp_path, router=Router(), get_json=fake_json())
    assert agent.discover_more(DAY, ["saints"]) == 1
    assert agent.discover_more(DAY, ["saints"]) == 0      # not added twice


def test_formats_follow_results_but_keep_exploring():
    assert rs.choose_pillars(None, 3, DAY, True)[0] in ("saint", "scripture", "practice")

    def post(angle, score):
        return {"angle": angle, "score": score, "views": 100, "hook": "h"}
    scored = ([post("church fathers", 3.0)] * 4 + [post("saint", 2.0)] * 4
              + [post("reflection", 0.5)] * 4)
    learned = clip_learning.Learned(scored, features=ls.FEATURES, pick_keys=("angle",))
    picks = rs.choose_pillars(learned, 4, DAY, True)
    assert picks[0] == "saint" and "church fathers" in picks
    assert picks[-1] not in ("church fathers", "saint", "reflection")   # a format to try


def test_research_prompt_uses_the_subject_not_the_calendar():
    pack = CalendarDay("2026-12-07", "The lost sheep", feast_level="research",
                       readings=[Reading("Luke 15:3-7", "What man of you, having an hundred sheep")],
                       stories=[{"title": "Parable of the Lost Sheep", "story": "A parable."}])
    prompt = build_prompt(pack, angle="scripture study", brief=rs.PILLARS["scripture study"]["brief"])
    assert "SUBJECT\nThe lost sheep" in prompt and "TODAY ON THE ORTHODOX CALENDAR" not in prompt
    assert "Explain the scripture passage" in prompt


# ---------- lost sheep analytics ----------

def test_lost_sheep_plan_and_youtube_quota(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_PUBLISH_HOURS_UTC", "13,18,23")
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY,
                                  history=tmp_path / "videos.jsonl", long_day=True)
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.target == 5 and plan.batch == 5
    assert plan.allowance == {"youtube": 5}     # 6 uploads a day, 1 kept for the long video
    assert ls.spread_hours([13, 18, 23], 5) == [13, 15, 18, 20, 23]


def test_averageklips_schedule_matches_its_batch_hours():
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/streamer-clips.yml").read_text()
    assert f'cron: "13 {ak.BATCH_HOURS} * * *"' in text


# ---------- Kick share and direct YouTube uploads ----------

def kick_clip(cid, login, views):
    c = clip(cid, login, views=views)
    c.platform = "kick"
    return c


def test_kick_gets_its_share_of_the_picks(monkeypatch):
    monkeypatch.delenv("CLIPS_KICK_SHARE", raising=False)
    twitch = [clip(f"t{n}", f"tw{n}", views=50000 - n) for n in range(10)]
    kick = [kick_clip("k1", "kk1", 900), kick_clip("k2", "kk2", 800)]
    picks = ak.clips.mix_platforms(twitch + kick, 8, clip_learning.Learned([]))
    assert len(picks) == 8
    assert {c.id for c in picks if c.platform == "kick"} == {"k1", "k2"}
    assert picks[-1].platform != "kick"   # spread through, not only spares
    monkeypatch.setenv("CLIPS_KICK_SHARE", "0")
    assert all(c.platform == "twitch" for c in
               ak.clips.mix_platforms(twitch + kick, 8, clip_learning.Learned([])))


def test_same_streamer_on_both_sites_counts_once():
    both = [clip("t1", "ludwig", views=9000), kick_clip("k1", "Ludwig", 300)]
    assert [c.id for c in ak.clips.one_per_streamer(both)] == ["t1"]


def test_kick_streams_in_other_languages_are_skipped():
    from soven.content.clip_sources import kick_language_ok
    assert kick_language_ok({"language": "English"}, "en")
    assert kick_language_ok({"channel": {}}, "en")
    assert not kick_language_ok({"language": "Arabic"}, "en")
    assert not kick_language_ok({"channel": {"language": "pt"}}, "en")


class FakeYouTube:
    def __init__(self, refuse=False):
        self.bodies, self.refuse = [], refuse

    def upload_with(self, video, body):
        if self.refuse:
            raise RuntimeError("quotaExceeded: The request cannot be completed")
        self.bodies.append(body)
        return f"yt{len(self.bodies)}"


def test_clips_past_buffers_youtube_limit_go_straight_to_youtube(tmp_path):
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    journal = core.Journal("averageklips", tmp_path, echo=lambda _: None)
    youtube = FakeYouTube()
    publisher = ak.ClipPublisher("averageklips", FakePoster(), limits, youtube)
    due = "2026-12-07T20:00:00Z"
    plan = core.Plan("averageklips", DAY, 15, 3, 2, "", slots=[due, None],
                     allowance={"youtube": 0, ak.DIRECT: 1}, journal=journal,
                     extra={"used": Counter(youtube=3)})
    item = core.Item("c1", clip("c1"), data={"video": "v.mp4", "hook": "Wait for it"})
    results = publisher.publish(item, 0, plan)
    assert "youtube" not in results and results[ak.DIRECT] == "yt1"
    assert youtube.bodies[0]["status"]["publishAt"] == due   # goes live on schedule
    plan.used(results)
    assert plan.allowance[ak.DIRECT] == 0
    publisher.publish(item, 1, plan)
    assert len(youtube.bodies) == 1                           # quota for the day used


def test_direct_youtube_quota_refusal_is_learned(tmp_path):
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    journal = core.Journal("averageklips", tmp_path, echo=lambda _: None)
    publisher = ak.ClipPublisher("averageklips", FakePoster(), limits, FakeYouTube(True))
    plan = core.Plan("averageklips", DAY, 15, 3, 1, "", slots=[None],
                     allowance={"youtube": 0, ak.DIRECT: 6}, journal=journal,
                     extra={"used": Counter({ak.DIRECT: 4})})
    item = core.Item("c1", clip("c1"), data={"video": "v.mp4", "hook": "Wait for it"})
    results = publisher.publish(item, 0, plan)
    assert results[ak.DIRECT].startswith("error") and results["tiktok"] == "id-tiktok"
    assert plan.allowance[ak.DIRECT] == 0             # done for today
    assert limits.cap(ak.DIRECT, DAY) == ak.DEFAULT_CAPS[ak.DIRECT]  # tried again tomorrow


def test_plan_counts_direct_youtube_uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPS_BATCH_HOURS_UTC", "13,18,23")
    monkeypatch.delenv("CLIPS_DAILY_MIN", raising=False)
    history = tmp_path / "clips.jsonl"
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    analyst = ak.ClipAnalyst("averageklips", FakePoster(), limits, history,
                             tmp_path / "r.md", clock=lambda: NOON, direct=True)
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.allowance == {"youtube": 1, ak.DIRECT: 7, "tiktok": 4}   # 3, 20, 10 over 3 runs


def test_kick_stars_are_looked_up_and_get_a_week(monkeypatch):
    from datetime import timedelta
    monkeypatch.delenv("CLIPS_KICK_STARS", raising=False)
    monkeypatch.delenv("CLIPS_STREAMERS", raising=False)
    monkeypatch.setenv("CLIPS_TRENDING_GAMES", "0")
    windows = {}

    class FakeKick:
        platform = "kick"

        def users(self, names):
            return [{"login": n, "name": n} for n in names if n == "cuffem"]

        def trending_streamers(self, language, limit):
            return [{"login": "smallguy", "name": "smallguy"}]

        def top_clips(self, streamer, since, until):
            windows[streamer["login"]] = until - since
            return [kick_clip(f"k-{streamer['login']}", streamer["login"], 5000)]

    picks = ak.clips.pick_clips([FakeKick()], 2, {}, now=NOON)
    assert windows == {"cuffem": timedelta(days=7), "smallguy": timedelta(days=2)}
    assert {c.broadcaster_login for c in picks} == {"cuffem", "smallguy"}


def test_failed_buffer_posts_are_flagged_and_tiktok_paused(tmp_path):
    history = tmp_path / "clips.jsonl"
    clip_learning.record(clip_learning.entry_for(
        clip("c1"), "talking", "hook", "tease", 30, "2026-12-07T04:40:00Z",
        {"tiktok": "t1", "instagram": "i1", ak.DIRECT: "yt"}, "split", day="2026-12-07"), history)
    limit = ("TikTok has detected a large number of posts published through the API "
             "for this channel. Wait 24 hours before trying to publish again.")

    class Poster(FakePoster):
        def post_status(self, post_id):
            assert post_id != "yt"
            if post_id == "t1":
                return {"status": "error", "error": {"message": limit}}
            return {"status": "sent"}

    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    analyst = ak.ClipAnalyst("averageklips", Poster(), limits, history, tmp_path / "r.md",
                             clock=lambda: NOON)
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.allowance["tiktok"] == 0                      # paused this run
    assert plan.extra["sent"]["problems"] == [
        f"tiktok: 1 of the last 1 posts failed in Buffer: {limit}"]
    plan.journal = core.Journal("averageklips", tmp_path, echo=lambda _: None)
    analyst.report(analyst.empty(), plan)
    assert any("paused" in a for a in plan.journal.entry["attention"])
    later = ak.ClipAnalyst("averageklips", Poster(), limits, history, tmp_path / "r.md",
                           clock=lambda: NOON.replace(day=8, hour=13))
    assert later.plan(later.empty(), "post", None, False).allowance["tiktok"] > 0

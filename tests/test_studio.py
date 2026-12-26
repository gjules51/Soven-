"""SOVEN Studio: both channels' agents and the operator (no network)."""

import json
import urllib.error
from pathlib import Path
from datetime import date, datetime, timezone

import pytest

from soven.agent_registry import AgentRegistry
from soven.content import clip_learning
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
    from soven.studio import lost_sheep_experiment
    monkeypatch.setattr(lost_sheep_experiment, "ENABLED", False)      # normal volume
    monkeypatch.setattr(lost_sheep_experiment, "CREDITS_RESET", DAY)
    monkeypatch.setenv("SOVEN_PUBLISH_HOURS_UTC", "13,18,23")
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY,
                                  history=tmp_path / "videos.jsonl", long_day=True)
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.target == 5 and plan.batch == 5
    assert plan.allowance == {"youtube": 5}     # 6 uploads a day, 1 kept for the long video
    assert ls.spread_hours([13, 18, 23], 5) == [13, 15, 18, 20, 23]


# ---------- averageklips: philosophy and mindset ----------

class FakeWeb:
    """Wikipedia, Wikiquote and web search without the network."""

    def __init__(self, articles=None, quotes=None, finding_text="Seneca was exiled to Corsica."):
        from soven.web import Finding
        self.articles = articles or {}
        self.quotes = quotes or {}
        self.finding = Finding("q", finding_text, ["https://example.org/seneca"], route="claude-web-search")
        self.searches = []
        self.fetch_json = lambda url: {"query": {"search": []}}

    def wikipedia(self, title, limit=6000):
        return self.articles.get(title, "")

    def wikiquote(self, title, limit=6000):
        return self.quotes.get(title, "")

    def search(self, question):
        self.searches.append(question)
        return self.finding


ARTICLE = "Lucius Annaeus Seneca was a Stoic philosopher. " * 20
QUOTE = "We suffer more often in imagination than in reality."


def mindset_plan(tmp_path, batch=2, mode="post"):
    plan = core.Plan("averageklips", DAY, 5, 0, batch, "", mode=mode, slots=[None] * batch)
    plan.journal = core.Journal("averageklips", tmp_path, echo=lambda _: None)
    plan.learned = ak.MindsetAnalyst(knowledge=None).empty()
    return plan


def thinker_researcher(tmp_path, web, router=None):
    from soven.knowledge import Knowledge
    return ak.ThinkerResearcher(router=router, web=web, knowledge=Knowledge("averageklips", tmp_path),
                                ledger=tmp_path / "topics.jsonl", backlog=tmp_path / "backlog.jsonl")


def test_mindset_research_grounds_subjects_in_quotes_and_wikipedia(tmp_path):
    articles = {w: ARTICLE for _, _, w, _ in ak.CATALOG}
    web = FakeWeb(articles, {"Seneca the Younger": QUOTE})
    plan = mindset_plan(tmp_path, batch=3, mode="list")
    items = thinker_researcher(tmp_path, web).discover(5, plan.learned, plan)
    assert len(items) == 5 and len({i.subject["title"] for i in items}) == 5
    seneca = [i for i in items if i.subject.get("quotes") == "Seneca the Younger"]
    for item in seneca:
        assert item.data["pack"].readings[0].text == QUOTE     # quotes checked against Wikiquote
    assert all(i.data["pack"].stories for i in items)


def test_mindset_subject_without_sources_is_dropped_for_good(tmp_path):
    web = FakeWeb({})                                         # no article for anything
    plan = mindset_plan(tmp_path, batch=1)
    r = thinker_researcher(tmp_path, web)
    assert r.discover(1, plan.learned, plan) == []
    assert all(row["status"] == "unusable" for row in r.ledger())
    assert r.waiting(DAY) == []                               # never retried


def test_mindset_discovery_uses_web_trends_and_keeps_grounded_subjects(tmp_path):
    class Router:
        def route(self, task, prompt):
            assert "WHAT IS PULLING VIEWS NOW" in prompt and "Seneca was exiled" in prompt
            return json.dumps([
                {"pillar": "story", "title": "Seneca writes from exile", "wiki": "Seneca the Younger",
                 "quotes": "Seneca the Younger", "why": "strong story"},
                {"pillar": "story", "title": "No sources at all", "wiki": "", "quotes": ""},
                {"pillar": "gaming", "title": "Wrong format", "wiki": "X"}])
    r = thinker_researcher(tmp_path, FakeWeb(), Router())
    plan = mindset_plan(tmp_path)
    assert r.discover_more(DAY, plan) == 1
    assert r.knowledge.top("finding")[0]["text"].startswith("Trending now:")


def test_mindset_safety_blocks_fake_quotes_and_hype():
    from soven.content.script_writer import Script
    day = CalendarDay("2026-12-07", "Seneca", feast_level="research",
                      readings=[Reading("Seneca the Younger (Wikiquote)", QUOTE)],
                      stories=[{"title": "Seneca", "story": ARTICLE}])
    narration = ("Fear lives in the future while your life happens now. Seneca lost his "
                 "home, his money and his place in Rome. He wrote anyway. He noticed that "
                 "most of what terrified him never arrived. The pain he expected was worse "
                 "than the pain he met. That is the trap: you pay for disasters twice, once "
                 "in your head and once if they come. Most never come. So tonight, write "
                 "down the thing you dread. Next to it, write what you would actually do "
                 "if it happened. Then put the paper away. You have already survived every "
                 "bad day so far. Treat the next one the same way, when it is real, not "
                 "before. Rome took everything from him except his mind.")
    good = Script("Seneca on fear", "Your fear is lying to you.", narration,
                  scripture_quote=QUOTE, scripture_reference="Seneca")
    assert ak.MindsetSafety().review(good, day).approved
    fake = Script("Seneca on fear", "Your fear is lying to you.", narration,
                  scripture_quote="Luck is what happens when preparation meets opportunity.")
    assert not ak.MindsetSafety().review(fake, day).approved
    hype = Script("Be a sigma", "Sigma mindset.", narration + " Become a sigma.")
    problems = ak.MindsetSafety().review(hype, day).problems
    assert any("hustle-culture" in p for p in problems)


def test_mindset_prompt_has_quotes_sources_lessons_and_style():
    day = CalendarDay("2026-12-07", "Seneca on fear", feast_level="research",
                      readings=[Reading("Seneca the Younger (Wikiquote)", QUOTE)],
                      stories=[{"title": "Seneca", "story": "He was a Stoic."}])
    prompt = ak.build_prompt(day, angle="stoic", hook_style="bold truth",
                             insights="LESSONS FROM THIS CHANNEL'S OWN RESULTS: stories win")
    assert "QUOTES (verified" in prompt and QUOTE in prompt and "He was a Stoic." in prompt
    assert "Opening style for this video: bold truth" in prompt and "stories win" in prompt
    assert "Orthodox" not in prompt


def test_mindset_maker_adds_web_research_before_writing(tmp_path):
    from soven.knowledge import Knowledge
    from soven.studio.core import Item
    web = FakeWeb()
    maker = ak.MindsetMaker(router=None, web=web, knowledge=Knowledge("averageklips", tmp_path))
    pack = CalendarDay("2026-12-07", "Seneca", feast_level="research", stories=[])
    item = Item("seneca", {"title": "Seneca's exile", "pillar": "story"}, {}, {"pack": pack})
    maker.research(item, mindset_plan(tmp_path))
    assert "Seneca was exiled" in pack.stories[0]["story"] and item.data["web_route"]
    assert "not for quotes" in pack.stories[0]["title"]


def test_mindset_plan_volume_and_youtube_quota(tmp_path, monkeypatch):
    monkeypatch.delenv("AVERAGEKLIPS_DAILY_MAX", raising=False)
    monkeypatch.delenv("AVERAGEKLIPS_DAILY_MIN", raising=False)
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    analyst = ak.MindsetAnalyst(limits=limits, day=DAY, history=tmp_path / "videos.jsonl")
    plan = analyst.plan(analyst.empty(), "post", None, False)
    assert plan.target == 5 and plan.batch == 5 and plan.allowance == {"youtube": 6}
    assert analyst.plan(analyst.empty(), "post", None, True).batch == 1


def test_averageklips_agents_register(tmp_path):
    registry = AgentRegistry()
    ak.build(connect=False, router=object(), web=FakeWeb()).register(registry)
    assert {"averageklips.research", "averageklips.production", "averageklips.quality",
            "averageklips.publishing", "averageklips.analytics"} <= set(registry.list_agents())


def test_averageklips_workflow_runs_the_channel_and_saves_knowledge():
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/averageklips.yml").read_text()
    assert "python -m soven.studio averageklips" in text and "stats/knowledge" in text
    assert "pytest" not in text                               # tests never block publishing


# ---------- YourDailyMindEater: rulers, warriors and in-depth videos ----------

def test_rulers_and_warriors_format_and_name():
    assert "ruler" in ak.PILLARS and sum(1 for p, *_ in ak.CATALOG if p == "ruler") >= 20
    assert ak.NAME in ak.ABOUT
    day = CalendarDay("2026-12-07", "Ashoka at Kalinga", feast_level="research",
                      stories=[{"title": "Kalinga War", "story": "x"}])
    prompt = ak.build_prompt(day, angle="ruler", brief=ak.PILLARS["ruler"]["brief"])
    assert "never excuse or glorify" in prompt and "45-60 second" in prompt


def test_long_video_prompt_covers_the_whole_life():
    day = CalendarDay("2026-12-09", "The life of Marcus Aurelius", feast_level="research",
                      readings=[Reading("Marcus Aurelius (Wikiquote)", "Waste no more time.")],
                      stories=[{"title": "Marcus Aurelius", "story": "Emperor. " * 3000}])
    prompt = ak.build_prompt(day, fmt="long", angle="life")
    assert "10-12 minute" in prompt and "how they actually lived day to day" in prompt
    assert "1500-1900 words" in prompt and "12-16 picture" in prompt
    assert len(prompt) > 20000                               # the long article is used


def test_long_days_default_wednesday_and_saturday(monkeypatch):
    monkeypatch.delenv("AVERAGEKLIPS_LONG_DAYS", raising=False)
    assert ak.is_long_day(date(2026, 12, 9)) and ak.is_long_day(date(2026, 12, 12))
    assert not ak.is_long_day(date(2026, 12, 7))
    monkeypatch.setenv("AVERAGEKLIPS_LONG_DAYS", "monday")
    assert ak.is_long_day(date(2026, 12, 7))


def test_life_item_skips_thin_people_and_never_repeats(tmp_path):
    web = FakeWeb({"Marcus Aurelius": "short", "Seneca the Younger": "Seneca. " * 600},
                  {"Seneca the Younger": QUOTE})
    r = thinker_researcher(tmp_path, web)
    r.lives_path = tmp_path / "lives.jsonl"
    plan = mindset_plan(tmp_path)
    item = r.life_item(plan)
    assert item.subject["title"] == "Seneca" and item.data["fmt"] == "long"
    assert item.data["pack"].readings[0].text == QUOTE
    r.remember_life(item.subject, DAY)
    assert "Seneca the Younger" not in {p["wiki"] for p in r.lives_waiting()}
    assert "Marcus Aurelius" not in {p["wiki"] for p in r.lives_waiting()}   # unusable, dropped


def test_long_video_needs_the_channels_youtube_login(tmp_path):
    operator = ak.build(connect=False, router=object(), web=FakeWeb())
    plan = mindset_plan(tmp_path)
    operator.journal = plan.journal
    assert ak.make_long(operator, plan, "post")               # skipped, not a failure
    assert any("YouTube login" in a for a in plan.journal.entry["attention"])


def test_long_day_keeps_a_youtube_upload_for_the_long_video(tmp_path, monkeypatch):
    monkeypatch.delenv("AVERAGEKLIPS_DAILY_MAX", raising=False)
    monkeypatch.delenv("AVERAGEKLIPS_DAILY_MIN", raising=False)
    limits = core.PlatformLimits(tmp_path / "l.json", ak.DEFAULT_CAPS, "NONE")
    analyst = ak.MindsetAnalyst(limits=limits, day=DAY, history=tmp_path / "v.jsonl", long_day=True)
    assert analyst.plan(analyst.empty(), "post", None, False).allowance == {"youtube": 5}

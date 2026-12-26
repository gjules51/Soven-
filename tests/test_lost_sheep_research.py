"""Lost Sheep Vision's competitor research: on topic, honest, and report-only."""

import json

from types import SimpleNamespace

import pytest

from soven.mock_provider import MockProvider
from soven.studio import competitors, lost_sheep_research as rules, research


def video(title, views=50_000, channel="A Channel", hashtags=(), tags=()):
    return {"id": title, "title": title, "channel": channel, "views": views, "seconds": 40,
            "likes": 1, "comments": 1, "published": "", "hashtags": list(hashtags),
            "tags": list(tags)}


class Search:
    def __init__(self, *videos):
        self.videos = list(videos)

    def top_shorts(self, queries, now=None):
        return self.videos


class Router:
    last_error = "anthropic: credit balance too low"

    def __init__(self, answer):
        self.answer, self.prompt = answer, ""

    def route(self, task, prompt):
        self.prompt = prompt
        return self.answer(prompt) if callable(self.answer) else self.answer


def answer(**keys):
    return json.dumps({**{k: [] for k in rules.KEYS}, **keys})


GOOD = Router(json.dumps({"patterns": ["Name the moment, not the saint"], "example_hooks": ["x"],
                          "subjects": ["St Mary of Egypt"], "notes": []}))


@pytest.mark.parametrize("title, channel", [   # real results the old search returned
    ("Saint Asonia – Let Me Live My Life | Powerful Aesthetic Lyrics", "x"),
    ("Avengers Doomsday Ending Explained #marvel", "Devski"),
    ("WHO BENEFITS FROM YOUR BELIEF? | OSHOISM", "OSHOISM"),
    ("Neem Karoli Baba: The Saint Whose Divine Teachings Inspired Millions", "x"),
    ("Marcus Aurelius on Christian mindset", "x"), ("New Orleans Saints highlights", "NFL"),
    ("Christian denominations talking about Star Wars #orthodox", "x"),
    ("Spawning in the orthodox Christian faith", "x"),
    ("DID JESUS APPEAR BEFORE HIS BIRTH?", "End Times Revelation"),
    ("Football highlights", "Christian Smith"), ("Christian Bale interview", "x"),
    ("Orthodox stance boxing drills", "x"), ("Christian Dior show", "x"),
    ("Christian Dior St. Tropez", "x"), ("Christian Slater at St. Louis Comic Con", "x"),
    ("Orthodox men boxing drills", "x"), ("Orthodox Jewish wedding", "x"), ("Jesus song (official video)", "x")])
def test_other_subjects_are_left_out(title, channel):
    assert not rules.on_topic(video(title, channel=channel))


@pytest.mark.parametrize("title, channel", [
    ("Lord Protected this Church | Mosul", "Syrian Orthodoxy"), ("Mount Athos", "x"), ("Christian prayer for tonight", "x"),
    ("An Orthodox monk on anger", "x"), ("How to forgive #orthodoxchristian", "x"),
    ("Baptized for the Kingdom of Heaven", "Your humble brother in Christ, Father Christopher"),
    ("Why did Jesus write in the sand?", "x"), ("St Mary of Egypt, an Orthodox Christian saint", "x")])
def test_christian_shorts_are_kept(title, channel):
    assert rules.on_topic(video(title, channel=channel))


def test_a_real_answer_is_reported_but_not_used(isolated_ops, monkeypatch):
    found = competitors.research("lost-sheep", Search(
        video("Why did Jesus weep?"), video("Rock lyrics by Saint Asonia"),
        video("A small Bible story", views=100)), [], GOOD, folder=isolated_ops)
    assert found["analysis"] == "ok" and [v["title"] for v in found["top"]] == ["Why did Jesus weep?"]
    report = "\n".join(competitors.report_lines("lost-sheep"))
    assert "Name the moment" in report and "until you approve" in report
    assert "Asonia" not in GOOD.prompt and "Never\nsuggest changing" in GOOD.prompt

    assert rules.APPROVED == ""
    assert competitors.writer_note("lost-sheep") == ""
    assert competitors.length_bucket_of("lost-sheep") == ""
    assert research.trending_hint() == ""
    monkeypatch.setattr(rules, "APPROVED", found["id"])
    assert "Name the moment" in competitors.writer_note("lost-sheep")
    assert "Mary of Egypt" in research.trending_hint()


@pytest.mark.parametrize("answer", [
    MockProvider().generate_response, "No available provider could handle this request.",
    "sorry", "{}", answer(), answer(patterns=5), answer(patterns="abc"), answer(notes=["x" * 500]),
    answer(subjects=[None, 42, {"name": "x"}]), answer(patterns={"a": "b"}),
    f'[{answer(patterns=["in a list"])}]', f'null {answer(patterns=["x"])}',
    answer(patterns=["x"]) + answer(patterns=["y"]), '{"patterns": ["keys missing"]}', '{"patterns": 5}', '{"patterns": "abc"}', '{"subjects": [null, 42, {"name": "x"}]}',
    '{"patterns": {"unexpected": "value"}}', '["patterns"]', '{"patterns": ["' + "x" * 500 + '"]}'])
def test_no_real_answer_is_never_saved_as_findings(isolated_ops, monkeypatch, answer):
    monkeypatch.setattr(rules, "APPROVED", "2026-12-26 05:00")
    found = competitors.research("lost-sheep", Search(video("Why did Jesus weep?")), [],
                                 Router(answer), folder=isolated_ops)
    assert found["analysis"] != "ok" and "patterns" not in found
    assert competitors.writer_note("lost-sheep") == "" and research.trending_hint() == ""
    assert "No analysis" in "\n".join(competitors.report_lines("lost-sheep"))


def test_the_reason_for_no_answer_is_kept(isolated_ops):
    found = competitors.research("lost-sheep", Search(video("Why did Jesus weep?")), [],
                                 Router(MockProvider().generate_response), folder=isolated_ops)
    assert "credit balance" in found["analysis"]


def test_old_template_text_already_saved_is_ignored(isolated_ops, monkeypatch):
    monkeypatch.setattr(rules, "APPROVED", "2026-12-26 05:00")
    (isolated_ops / "lost-sheep-competitors.json").write_text(json.dumps(
        {"subjects": ["up to 10 saints, Bible stories or themes"], "patterns": ["5 short things"],
         "median_seconds": 21}))
    assert research.trending_hint() == "" and competitors.writer_note("lost-sheep") == ""
    assert competitors.length_bucket_of("lost-sheep") == ""


def test_a_failed_night_never_wipes_earlier_findings(isolated_ops):
    search = Search(video("Why did Jesus weep?"))
    competitors.research("lost-sheep", search, [], GOOD, folder=isolated_ops)
    competitors.research("lost-sheep", search, [], Router("sorry"), folder=isolated_ops)
    assert competitors.load("lost-sheep", isolated_ops)["analysis"] != "ok"
    kept = (isolated_ops / "lost-sheep-competitors-history.jsonl").read_text().splitlines()
    assert len(kept) == 1 and "Name the moment" in kept[0]


def test_a_failed_ai_never_adds_subjects(tmp_path):
    from datetime import date
    for answer in (MockProvider().generate_response, "No available provider could handle this request.", ""):
        agent = research.SubjectResearcher("lost-sheep", calendar=object(), router=Router(answer),
                                           ledger=tmp_path / "t", backlog=tmp_path / "b")
        assert agent.discover_more(date(2026, 12, 27), ["saints"]) == 0
        assert not (tmp_path / "b").exists()


def test_only_the_findings_the_owner_approved_are_used(isolated_ops, monkeypatch):
    from datetime import datetime, timezone
    search = Search(video("Why did Jesus weep?"))
    night = lambda d: datetime(2026, 12, d, 5, tzinfo=timezone.utc)  # noqa: E731
    first = competitors.research("lost-sheep", search, [], GOOD, isolated_ops, night(26))
    monkeypatch.setattr(rules, "APPROVED", first["id"])
    later = Router(answer(patterns=["Unread idea"]))
    second = competitors.research("lost-sheep", search, [], later, isolated_ops, night(26))
    assert second["at"] == first["at"] and second["id"] != first["id"]      # the same minute
    assert second["id"] in "\n".join(competitors.report_lines("lost-sheep"))
    competitors.research("lost-sheep", search, [], Router("sorry"), isolated_ops, night(28))
    note = competitors.writer_note("lost-sheep")
    assert "Name the moment" in note and "Unread idea" not in note
    monkeypatch.setattr(rules, "APPROVED", second["id"])
    assert "Unread idea" in competitors.writer_note("lost-sheep")
    assert "No analysis" in "\n".join(competitors.report_lines("lost-sheep"))


def test_answers_are_cut_to_what_was_asked_for():
    found = rules.checked({"subjects": [], "patterns": [str(n) for n in range(9)], "notes": ["a"] * 9,
                           "example_hooks": ["short one", "one " * 13]})
    assert len(found["patterns"]) == 5 and len(found["notes"]) == 3
    assert found["example_hooks"] == ["short one"]


def test_our_own_videos_and_one_busy_channel_do_not_fill_the_list():
    found = rules.similar([video("Jesus 1", channel="Lost Sheep Vision"), video("Jesus ours"),
                           *[video(f"Jesus busy {n}", channel="Busy") for n in range(9)],
                           video("Jesus other", channel="Other")], own_ids={"Jesus ours"})
    assert [v["title"] for v in found] == ["Jesus busy 0", "Jesus busy 1", "Jesus busy 2",
                                           "Jesus other"]


def test_our_side_is_youtube_views_at_two_days(tmp_path):
    def ev(n, source="youtube_data", state="ready", checkpoint=2):
        return {"hook": f"h{n}", "published_at": f"2026-12-{n}T12:00:00+00:00", "source": source,
                "state": state, "checkpoint": checkpoint, "format": "short",
                "metrics": {"views": {"value": n}}}
    path = tmp_path / "e.json"
    path.write_text(json.dumps([ev(20), ev(22), ev(21, source="buffer"), ev(23, state="pending"),
                                ev(24, checkpoint=7)]))
    assert rules.own_youtube(path) == [{"hook": "h22", "day": "2026-12-22", "views": 22},
                                       {"hook": "h20", "day": "2026-12-20", "views": 20}]
    assert rules.own_youtube(tmp_path / "missing") == []


def test_the_nightly_review_leaves_our_own_videos_out(isolated_ops, monkeypatch):
    from soven.studio import review
    seen = {}
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(competitors, "YouTubeSearch", lambda: None)
    monkeypatch.setattr(competitors, "research",
                        lambda channel, *a, **k: seen.update({channel: k}) or {})
    review.research_competitors("lost-sheep", [{"youtube_id": "abc"}, {"youtube_id": ""}], {})
    review.research_competitors("averageklips", [{"youtube_id": "abc"}], {})
    assert seen == {"lost-sheep": {"own_ids": {"abc"}}, "averageklips": {}}


def test_an_answer_in_a_code_fence_is_read(isolated_ops):
    fenced = Router("```json\n" + answer(patterns=["Fenced"]) + "\n```\n")
    found = competitors.research("lost-sheep", Search(video("Why did Jesus weep?")), [], fenced,
                                 folder=isolated_ops)
    assert found["patterns"] == ["Fenced"]


def test_a_saint_as_a_surname_is_not_a_saint():
    assert not rules.on_topic({"title": "Christian Saint Laurent fashion show"})
    assert rules.on_topic({"title": "Orthodox saints and their icons"})


@pytest.mark.parametrize("wrap, fine", [("%s", True), ("```json\n%s\n```", True),
                                        ("```json\n%s", False), ("%s\n```", False)])
def test_a_code_fence_counts_only_as_a_pair(wrap, fine):
    answer = json.dumps({k: ["a"] for k in rules.KEYS})
    router = SimpleNamespace(route=lambda *a: wrap % answer)
    videos = [{"views": 1, "seconds": 1, "channel": "c", "title": "t", "orthodox": True}]
    assert (rules.ask(videos, [], router, 7)["analysis"] == "ok") is fine


@pytest.mark.parametrize("channel, claude, backup, own", [
    ("lost-sheep", "x", "", True), ("lost-sheep", "", "k", True), ("lost-sheep", "", "", None),
    ("averageklips", "x", "k", False), ("averageklips", "", "k", None)])
def test_who_judges_the_nightly_research(monkeypatch, channel, claude, backup, own):
    from soven import runtime
    from soven.studio import competitors, lost_sheep_ai, review
    seen = []
    for name, value in (("YOUTUBE_API_KEY", "y"), ("ANTHROPIC_API_KEY", claude),
                        ("LOST_SHEEP_OPENAI_API_KEY", backup)):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(lost_sheep_ai, "router", lambda key="": ("own", key))
    monkeypatch.setattr(runtime, "create_runtime", lambda: SimpleNamespace(router="shared"))
    monkeypatch.setattr(competitors, "YouTubeSearch", lambda: None)
    monkeypatch.setattr(competitors, "research", lambda c, s, o, router, **k: seen.append(router) or {})
    review.research_competitors(channel)
    assert seen == [None if own is None else ("own", backup) if own else "shared"]

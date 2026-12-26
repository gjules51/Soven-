"""Lost Sheep Vision's competitor research: on topic, honest, and report-only."""

import json

import pytest

from soven.mock_provider import MockProvider
from soven.studio import competitors, lost_sheep_research as rules, research


def video(title, views=50_000, channel="A Channel", hashtags=(), tags=()):
    return {"id": title[:8], "title": title, "channel": channel, "views": views, "seconds": 40,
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
    ("Orthodox Jewish wedding", "x"), ("Jesus song (official video)", "x")])
def test_other_subjects_are_left_out(title, channel):
    assert not rules.on_topic(video(title, channel=channel))


@pytest.mark.parametrize("title, channel", [
    ("Lord Protected this Church | Mosul", "Syrian Orthodoxy"),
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

    assert rules.IDEAS_APPROVED is False
    assert competitors.writer_note("lost-sheep") == ""
    assert competitors.length_bucket_of("lost-sheep") == ""
    assert research.trending_hint() == ""
    monkeypatch.setattr(rules, "IDEAS_APPROVED", True)
    assert "Name the moment" in competitors.writer_note("lost-sheep")
    assert "Mary of Egypt" in research.trending_hint()


@pytest.mark.parametrize("answer", [
    MockProvider().generate_response, "No available provider could handle this request.",
    "sorry", "{}", '{"patterns": 5}'])
def test_no_real_answer_is_never_saved_as_findings(isolated_ops, monkeypatch, answer):
    monkeypatch.setattr(rules, "IDEAS_APPROVED", True)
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
    monkeypatch.setattr(rules, "IDEAS_APPROVED", True)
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


def test_posts_too_new_to_judge_are_not_shown_as_failures(isolated_ops):
    from datetime import datetime, timezone
    ours = [{"hook": "Settled post", "views": 300, "day": "2026-12-23"},
            {"hook": "Posted today", "views": 0, "day": "2026-12-25"}]
    competitors.research("lost-sheep", Search(video("Why did Jesus weep?")), ours, GOOD,
                         folder=isolated_ops, now=datetime(2026, 12, 26, 5, tzinfo=timezone.utc))
    assert "Settled post" in GOOD.prompt and "Posted today" not in GOOD.prompt

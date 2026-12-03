"""
Tests for SOVEN Content Operations (System 001).
No network or API keys needed: the calendar and AI are faked.
"""

import json
from datetime import date

from soven.content.orthodox_calendar import OrthodoxCalendar, parse_day
from soven.content.pipeline import ContentPipeline
from soven.content.safety import ContentSafety
from soven.content.script_writer import Script, parse_script, ScriptParseError

DAY = date(2026, 12, 6)

SAMPLE_API_RESPONSE = {
    "summary_title": "Saint Nicholas the Wonderworker",
    "titles": ["Saint Nicholas the Wonderworker"],
    "feast_level_description": "Great Feast",
    "fast_level_desc": "Nativity Fast",
    "saints": ["Nicholas the Wonderworker, Archbishop of Myra in Lycia"],
    "feasts": [],
    "readings": [
        {
            "source": "Epistle",
            "display": "Hebrews 13.17-21",
            "passage": [
                {"content": "Obey your leaders and submit to them;"},
                {"content": "for they are keeping watch over your souls."},
            ],
        },
        {"source": "Gospel", "display": "Luke 6.17-23", "passage": []},
    ],
    "stories": [
        {"title": "St Nicholas", "story": "He was known for secret charity."}
    ],
}

NARRATION = " ".join(["Saint Nicholas gave in secret to those in need."] * 12)


def make_script_json(quote="Obey your leaders and submit to them;"):
    return json.dumps(
        {
            "title": "Saint Nicholas: the secret giver",
            "hook": "The real Saint Nicholas never wanted credit.",
            "narration": NARRATION,
            "scripture_quote": quote,
            "scripture_reference": "Hebrews 13:17",
            "description": "Today the Church remembers Saint Nicholas.",
            "tags": ["#Orthodox", "saint nicholas"],
        }
    )


class FakeRouter:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def route(self, task_type, prompt):
        assert task_type == "content"
        self.calls += 1
        return self.responses.pop(0)


def fake_calendar():
    return OrthodoxCalendar(fetcher=lambda url: SAMPLE_API_RESPONSE)


def test_parse_calendar_day():
    day = parse_day(SAMPLE_API_RESPONSE, DAY)

    assert day.title == "Saint Nicholas the Wonderworker"
    assert day.fast_rule == "Nativity Fast"
    assert len(day.readings) == 1  # empty passage dropped
    assert "keeping watch" in day.all_scripture_text()


def test_calendar_builds_correct_url():
    seen = []
    calendar = OrthodoxCalendar(
        fetcher=lambda url: seen.append(url) or SAMPLE_API_RESPONSE
    )
    calendar.get_day(DAY)

    assert seen == ["https://orthocal.info/api/gregorian/2026/12/6/"]


def test_parse_script_handles_surrounding_text():
    script = parse_script("Here you go:\n" + make_script_json() + "\nDone.")

    assert script.title.startswith("Saint Nicholas")
    assert script.tags == ["orthodox", "saint nicholas"]


def test_parse_script_rejects_garbage():
    try:
        parse_script("[MOCK AI RESPONSE] hello")
    except ScriptParseError:
        return
    raise AssertionError("Expected ScriptParseError")


def test_safety_blocks_invented_scripture():
    day = parse_day(SAMPLE_API_RESPONSE, DAY)
    script = parse_script(make_script_json(quote="Blessed are the bold."))

    result = ContentSafety().review(script, day)

    assert not result.approved
    assert any("Scripture" in p for p in result.problems)


def test_safety_blocks_short_narration():
    day = parse_day(SAMPLE_API_RESPONSE, DAY)
    script = Script(title="t", hook="h", narration="Too short.")

    assert not ContentSafety().review(script, day).approved


def test_pipeline_approves_good_script(tmp_path):
    router = FakeRouter([make_script_json()])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    result = pipeline.run(DAY)

    assert result["status"] == "approved", result["problems"]
    assert result["ai_generated"] is True
    saved = json.loads((tmp_path / "2026-12-06.json").read_text())
    assert saved["script"]["scripture_reference"] == "Hebrews 13:17"


def test_pipeline_retries_then_fails_on_bad_ai_output(tmp_path):
    router = FakeRouter(["No available provider", "still not json"])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    result = pipeline.run(DAY)

    assert router.calls == 2
    assert result["status"] == "failed"


def test_kill_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_CONTENT_PAUSED", "1")
    router = FakeRouter([])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    assert pipeline.run(DAY)["status"] == "paused"
    assert router.calls == 0

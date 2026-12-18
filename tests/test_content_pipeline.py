import pytest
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

NARRATION = (
    "Saint Nicholas was born in Patara to wealthy Christian parents. "
    "When they died, he decided to give his inheritance away. "
    "A poor father in his town had three daughters and no dowry. "
    "One night Nicholas threw a bag of gold through their window. "
    "He came back a second night with another bag. "
    "On the third night the father ran out and caught him. "
    "Nicholas begged him to tell no one what he had done. "
    "Later he became bishop of Myra and cared for his flock. "
    "He defended the faith at the council of Nicaea. "
    "Sailors in storms called on him and found calm seas. "
    "His feast reminds us that real charity hides its own hand. "
    "Give quietly today, and let God see it."
)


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


def test_pipeline_makes_three_distinct_shorts(tmp_path):
    router = FakeRouter([make_script_json()] * 3)
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    packages = pipeline.run_day(DAY, include_long=False)

    assert [p["angle"] for p in packages] == ["saint", "scripture", "practice"]
    assert all(p["status"] == "approved" for p in packages), packages
    saved = json.loads((tmp_path / "2026-12-06-short-1.json").read_text())
    assert saved["script"]["scripture_reference"] == "Hebrews 13:17"
    assert saved["ai_generated"] is True


def test_sunday_adds_long_video(tmp_path):
    long_script = json.loads(make_script_json())
    # 1300 words of distinct sentences (no repeats).
    def word(n):  # a different made-up word for every n
        return "".join(chr(97 + (n // 26 ** i) % 26) for i in range(3)) + "a"

    long_script["narration"] = " ".join(
        f"Mercy {word(4 * n)} {word(4 * n + 1)} {word(4 * n + 2)} {word(4 * n + 3)}."
        for n in range(220)
    )
    router = FakeRouter([make_script_json()] * 3 + [json.dumps(long_script)])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    packages = pipeline.run_day(date(2026, 12, 6))  # a Sunday

    assert packages[-1]["format"] == "long"
    assert packages[-1]["status"] == "approved", packages[-1]["problems"]


def test_long_script_too_short_is_blocked(tmp_path):
    router = FakeRouter([make_script_json()] * 6)  # 3 shorts + long draft and 2 rewrites
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    packages = pipeline.run_day(DAY, include_long=True)

    assert packages[-1]["status"] == "blocked"


def test_pipeline_retries_then_fails_on_bad_ai_output(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_SCRIPT_RETRY_WAIT", "0")
    router = FakeRouter(["No available provider", "still not json"] * 3)
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    packages = pipeline.run_day(DAY, include_long=False)

    assert router.calls == 6
    assert all(p["status"] == "failed" for p in packages)


def test_kill_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_CONTENT_PAUSED", "1")
    router = FakeRouter([])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    assert pipeline.run_day(DAY) == []
    assert router.calls == 0


def test_later_shorts_are_told_what_earlier_ones_covered(tmp_path):
    prompts = []

    class RecordingRouter(FakeRouter):
        def route(self, task_type, prompt):
            prompts.append(prompt)
            return super().route(task_type, prompt)

    router = RecordingRouter([make_script_json()] * 3)
    ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path
                    ).run_day(DAY, include_long=False)

    assert "ALREADY MADE TODAY" not in prompts[0]
    assert "Saint Nicholas: the secret giver" in prompts[1]
    assert "The real Saint Nicholas never wanted credit." in prompts[2]
    assert prompts[2].count("ALREADY MADE TODAY") == 1
    assert "not about a saint's life" in prompts[1]


def test_blocked_script_is_rewritten_with_the_reason(tmp_path):
    prompts = []

    class RecordingRouter(FakeRouter):
        def route(self, task_type, prompt):
            prompts.append(prompt)
            return super().route(task_type, prompt)

    router = RecordingRouter([make_script_json(quote="Blessed are the bold."),
                              make_script_json()])
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    package = pipeline._make(fake_calendar().get_day(DAY), DAY, "short",
                             "saint", "short-1")

    assert package["status"] == "approved"
    assert package["drafts"] == 2
    assert "REJECTED BY THE FACT-CHECKER" not in prompts[0]
    assert "word-for-word" in prompts[1].split("TODAY ON")[0]


def test_still_blocked_after_rewrites_is_not_approved(tmp_path):
    bad = make_script_json(quote="Blessed are the bold.")
    router = FakeRouter([bad] * 3)
    pipeline = ContentPipeline(router, calendar=fake_calendar(), output_dir=tmp_path)

    package = pipeline._make(fake_calendar().get_day(DAY), DAY, "short",
                             "saint", "short-1")

    assert package["status"] == "blocked"
    assert package["drafts"] == 3
    assert router.calls == 3


def test_repeated_sentence_and_hook_are_caught():
    from soven.content.safety import repeated_sentences

    spoken = ("What would you give up for your faith? Saint Barbara gave up "
              "everything. Her father locked her in a tower. "
              "What would you be willing to give up for your faith?")
    assert repeated_sentences(spoken) == [
        "What would you be willing to give up for your faith?"]

    hook = "Saint Nicholas saved three sisters in secret."
    narration = "Saint Nicholas saved three sisters in secret. He threw gold at night."
    assert repeated_sentences(f"{hook} {narration}")


def test_different_sentences_are_not_flagged():
    from soven.content.safety import repeated_sentences

    spoken = ("Have you ever felt alone in a crowd? Saint Anthony did. "
              "He left the city and went into the desert to pray. "
              "There, alone with God, he found peace. What did he learn? "
              "That silence can be full of God.")
    assert repeated_sentences(spoken) == []


def test_no_provider_waits_then_retries_and_names_the_reason(monkeypatch):
    from soven.content import script_writer as sw

    waits = []
    monkeypatch.setattr(sw.time, "sleep", lambda s: waits.append(s))
    router = FakeRouter(["No available provider could handle this request.", make_script_json()])
    router.last_error = "anthropic: overloaded"
    writer = sw.ScriptWriter(router, retry_wait=65)

    script = writer.write(fake_calendar().get_day(DAY))

    assert router.calls == 2 and waits == [65]
    assert script.title

    router = FakeRouter(["No available provider could handle this request."] * 2)
    router.last_error = "anthropic: overloaded"
    with pytest.raises(sw.ScriptParseError, match="No AI model answered .anthropic: overloaded"):
        sw.ScriptWriter(router, retry_wait=0).write(fake_calendar().get_day(DAY))

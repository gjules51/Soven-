"""Lost Sheep Vision's 14-video content experiment and its one-a-day limit."""

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from soven.content import performance
from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.studio import core, lost_sheep as ls, lost_sheep_experiment as ex, research as rs, review

DAY = date(2026, 12, 27)   # a Sunday: normally a long-video day
AFTER = ex.CREDITS_RESET
TAGS = {"experiments": {ex.TAG: "yes"}}


def videos(count, start=DAY):
    return [{"id": f"v{n}", "date": (start + timedelta(days=n)).isoformat(), **TAGS}
            for n in range(count)]


def analyst(tmp_path, day=DAY, history=()):
    path = tmp_path / "videos.jsonl"
    path.write_text("".join(json.dumps(v) + "\n" for v in history))
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    return ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=day, history=path)


# ---------- the plan ----------

def test_the_mix_is_what_was_approved():
    themes = Counter(ex.theme_of(angle) for angle, _ in ex.PLAN)
    assert themes == {"Scripture, teaching and prayer": 9, "Saint stories": 3, "Church Fathers": 2}
    assert sum(hook == "question" for _, hook in ex.PLAN) == 2
    assert "philosophy" in {a for a, _ in ex.PLAN}               # Christian philosophy stays
    assert all(a in rs.PILLARS and h in performance.HOOK_STYLES for a, h in ex.PLAN)


def test_it_moves_on_only_when_a_video_is_posted_and_then_ends():
    assert ex.slot([], DAY)["number"] == 1
    assert ex.slot([{"id": "x", "date": "2026-12-20"}], DAY)["number"] == 1    # older, untagged
    assert ex.slot(videos(3), DAY + timedelta(days=9))["number"] == 4          # missed days made up
    assert ex.slot(videos(14), DAY + timedelta(days=14)) is None
    assert ex.slot(videos(3), DAY + timedelta(days=20)) and not ex.slot(
        videos(3), DAY + timedelta(days=21))


def test_a_failed_subject_is_replaced_from_the_same_theme():
    for done, (angle, _) in enumerate(ex.PLAN):
        pillars = ex.slot(videos(done), DAY)["pillars"]
        assert pillars[0] == angle and len(pillars) == 3
        assert {ex.theme_of(p) for p in pillars} == {ex.theme_of(angle)}
        calendar = [p for p in pillars if rs.PILLARS[p].get("calendar")]
        assert len(calendar) == len(set(calendar))


# ---------- one a day ----------

@pytest.mark.parametrize("day, history, expected", [
    (DAY, [], 1), (date(2027, 1, 15), videos(14), 1), (AFTER, videos(14), 5),
    (AFTER, videos(12, date(2027, 1, 2)), 1)])
def test_one_a_day_until_credits_reset_and_the_experiment_ends(tmp_path, monkeypatch, day,
                                                              history, expected):
    monkeypatch.setenv("LOST_SHEEP_DAILY_MIN", "5")
    monkeypatch.setenv("LOST_SHEEP_DAILY_MAX", "5")
    a = analyst(tmp_path, day, history)
    assert a.plan(a.empty(), "post", None, False).batch == expected


def test_a_second_run_the_same_day_makes_nothing_more(tmp_path):
    a = analyst(tmp_path, DAY, videos(1))
    assert a.plan(a.empty(), "post", None, False).batch == 0


def test_hand_started_runs_are_not_part_of_the_experiment(tmp_path):
    a = analyst(tmp_path)
    assert a.plan(a.empty(), "post", None, False).extra["experiment"]["number"] == 1
    assert a.plan(a.empty(), "post", 2, False).extra["experiment"] is None
    assert a.plan(a.empty(), "post", None, True).extra["experiment"] is None


@pytest.mark.parametrize("day, asked, made", [
    (DAY, False, False), (DAY, True, True), (date(2027, 1, 17), False, True)])
def test_automatic_long_videos_wait_for_credits(monkeypatch, day, asked, made):
    seen = {}
    monkeypatch.setattr(ls, "build", lambda *a, long_day=False, **k: SimpleNamespace(
        run=lambda *a, after=None: seen.update(long=long_day, after=after is not None) or 0))
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    monkeypatch.delenv("LOST_SHEEP_LONG_DAYS", raising=False)
    ls.main(SimpleNamespace(date=day.isoformat(), list=False, build=True, long=asked, now=False,
                            privacy="private", count=None))
    assert seen == {"long": made, "after": made}


# ---------- from subject to history ----------

class Calendar:
    def get_day(self, day):
        return CalendarDay(date=day.isoformat(), title="Day", saints=["Saint Nicholas"],
                           readings=[Reading("Luke 15:3-7", "What man of you " * 40)],
                           stories=[{"title": "Nicholas", "story": "He gave gold. " * 40}])


class Router:
    def __init__(self, provider="anthropic"):
        self.prompts, self.routing_history = [], []
        if provider != "anthropic":
            self.routing_history.append({"provider": "anthropic", "status": "failed",
                                         "error": "credit balance is too low"})
        self.provider = provider

    def route(self, task, prompt):
        self.prompts.append(prompt)
        self.routing_history.append({"provider": self.provider, "status": "success"})
        return json.dumps({"title": "T", "hook": "H", "narration": "word " * 120, "tags": [],
                           "scenes": ["a"]})


def one_day(tmp_path, done, router, down=False):
    def fake(url):
        if down:
            raise OSError("down")
        return ({"text": "And he said unto them. " * 30} if "bible-api" in url else
                {"query": {"pages": {"1": {"extract": "A true life. " * 60}}}})
    a = analyst(tmp_path, DAY + timedelta(days=done), videos(done))
    plan = a.plan(a.empty(), "post", None, False)
    plan.learned, plan.journal = a.empty(), core.Journal("lost-sheep", folder=tmp_path / "ops")
    researcher = rs.SubjectResearcher("lost-sheep", calendar=Calendar(), get_json=fake,
                                      ledger=tmp_path / "t.jsonl", backlog=tmp_path / "b.jsonl")
    items = researcher.discover(plan.batch + 2, plan.learned, plan)
    maker = ls.SermonMaker("lost-sheep", router)
    items[0].data["index"] = 0
    maker._setup(plan)
    maker.pipeline.output_dir = tmp_path / "out"
    package = maker.write(items[0], plan)
    return items, package, plan


def test_every_step_reaches_the_script_and_the_history(tmp_path):
    for done, (angle, hook) in enumerate(ex.PLAN):
        router = Router()
        folder = tmp_path / str(done)
        folder.mkdir()
        items, package, _ = one_day(folder, done, router)
        assert items[0].data["angle"] == angle
        assert package["angle"] == angle and package["script"]["hook_style"] == hook
        assert package["experiments"] == {ex.TAG: "yes"} and package["writer"] == "anthropic"
        assert f"Opening style for this video: {hook}" in router.prompts[0]
        assert ("ONE true moment" in router.prompts[0]) == (angle in ("saint", "saints"))

    history = tmp_path / "h.jsonl"
    performance.record([{**package, "buffer": {"tiktok": "p1"}}], history)
    row = json.loads(history.read_text())
    assert row["experiments"] == {ex.TAG: "yes"} and row["writer"] == "anthropic"
    assert ex.slot([row], DAY)["number"] == 2


def test_when_sources_are_down_a_calendar_subject_of_the_theme_is_used(tmp_path):
    items, package, _ = one_day(tmp_path, 0, Router(), down=True)
    assert items and items[0].data["angle"] == "scripture" and package["experiments"]


def test_a_backup_ai_writing_the_script_is_reported(tmp_path):
    _, package, plan = one_day(tmp_path, 0, Router("openai"))
    assert package["writer"] == "openai"
    notes = str(vars(plan.journal))
    assert "Claude didn't write" in notes and "credit balance" in notes


# ---------- measuring ----------

NOW = datetime(2027, 1, 12, 5, tzinfo=timezone.utc)


def evaluation(n, views, new=False, voice="eren", angle="scripture", platform="youtube",
               state="ready"):
    day = (DAY if new else DAY - timedelta(days=40)) + timedelta(days=n)
    return {"video": f"{new}{n}", "platform": platform, "source": "data", "format": "short",
            "checkpoint": 2, "state": state, "published_at": f"{day}T12:00:00+00:00",
            "metrics": {"views": {"state": state, "value": views}},
            "traits": {"voice": voice, "angle": angle, **({f"exp:{ex.TAG}": "yes"} if new else {})}}


def row(evaluations):
    return ex.results(evaluations)[0]


def test_a_real_difference_is_found_and_a_small_sample_is_not_called():
    before = [evaluation(n, 100 + n) for n in range(12)]
    good = [evaluation(n, 500 + n, new=True) for n in range(8)]
    assert row(before + good)["result"]["verdict"] == "better"
    assert ex.verdict(row(before + good), finished=False).startswith("so far: better")
    assert ex.verdict(row(before + good[:4]), finished=True).startswith("too early")
    same = [evaluation(n, 100 + n, new=True) for n in range(8)]
    assert row(before + same)["result"]["verdict"] == "no clear difference"


def test_one_viral_video_is_not_a_win():
    before = [evaluation(n, 100 + n) for n in range(12)]
    luck = [evaluation(n, v, new=True) for n, v in enumerate([90, 100, 104, 107, 90_000])]
    assert row(before + luck)["result"]["verdict"] == "no clear difference"


def test_only_comparable_videos_are_compared():
    r = row([evaluation(0, 100), evaluation(1, 100, voice="backup"),
             evaluation(2, 100, state="pending"), evaluation(60, 9),       # untagged, after start
             evaluation(3, 5, new=True), evaluation(4, 5, new=True, voice="backup")])
    assert len(r["old"]) == 1 and len(r["new"]) == 1
    split = ex.results([evaluation(0, 1), evaluation(0, 1, platform="tiktok")])
    assert [r["platform"] for r in split] == ["tiktok", "youtube"]


def test_report_before_during_and_after(tmp_path):
    path = tmp_path / "r.md"
    assert "Not started" in ex.report([], [], NOW, path) and path.exists()
    assert "Running: 3 of 14" in ex.report(videos(3), [evaluation(0, 9, new=True)], NOW, path)
    assert "Ended: 14 of 14" in ex.report(videos(14), [], NOW, path)


def test_nightly_review_announces_the_experiment_for_lost_sheep_only(tmp_path):
    out = review.review("lost-sheep", [], {}, DAY, folder=tmp_path)
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert out["target"] == 1 and "Content experiment, video 1 of 14" in text
    other = review.review("averageklips", [], {}, DAY, folder=tmp_path)
    text = (tmp_path / "averageklips-review.md").read_text()
    assert other["target"] > 1 and "(full volume)" in text and "experiment, video" not in text

"""Lost Sheep Vision's 14-day content experiment, at normal volume."""

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from soven.content import performance
from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.studio import core, lost_sheep as ls, lost_sheep_experiment as ex, research as rs, review

DAY = date(2026, 12, 27)   # a Sunday: a long-video day
TAGS = {"experiments": {ex.TAG: "yes"}}


def videos(days, per_day=5, start=DAY):
    return [{"id": f"v{n}-{i}", "date": (start + timedelta(days=n)).isoformat(),
             "angle": ex.PLAN[(n * per_day + i) % 14][0], **TAGS}
            for n in range(days) for i in range(per_day)]


def analyst(tmp_path, day=DAY, history=()):
    path = tmp_path / "videos.jsonl"
    path.write_text("".join(json.dumps(v) + "\n" for v in history))
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    return ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=day, history=path)


@pytest.fixture(autouse=True)
def normal_volume(monkeypatch):
    monkeypatch.setenv("LOST_SHEEP_DAILY_MIN", "5")
    monkeypatch.setenv("LOST_SHEEP_DAILY_MAX", "5")


# ---------- the plan ----------

def test_the_mix_is_what_was_approved():
    themes = Counter(ex.theme_of(angle) for angle, _ in ex.PLAN)
    assert themes == {"Scripture, teaching and prayer": 9, "Saint stories": 3, "Church Fathers": 2}
    assert sum(hook == "question" for _, hook in ex.PLAN) == 2
    assert "philosophy" in {a for a, _ in ex.PLAN}               # Christian philosophy stays
    assert all(a in rs.PILLARS and h in performance.HOOK_STYLES for a, h in ex.PLAN + ex.SPARES)


def test_fourteen_days_at_five_a_day_keep_the_mix():
    history, angles, hooks = [], Counter(), Counter()
    for n in range(14):
        day = DAY + timedelta(days=n)
        mix = ex.slots(history, day, 5)
        assert len(mix) == 5
        calendar = [m["angle"] for m in mix if m["angle"] in ex.STAND_IN]
        assert len(calendar) == len(set(calendar))               # one of each type a day
        for i, m in enumerate(mix):
            angles[ex.theme_of(m["angle"])] += 1
            hooks[m["hook_style"]] += 1
            history.append({"id": f"{n}-{i}", "date": day.isoformat(), "angle": m["angle"], **TAGS})
    assert angles == {"Scripture, teaching and prayer": 45, "Saint stories": 15,
                      "Church Fathers": 10}
    assert hooks["question"] == 10
    assert ex.slots(history, DAY + timedelta(days=14), 5) == []


def test_missed_days_are_made_up_but_not_for_ever():
    old = [{"id": "x", "date": "2026-12-20", "angle": "saint"}]
    assert ex.running([], DAY) and ex.running(old, DAY)
    assert ex.running(videos(13), DAY + timedelta(days=20))
    assert not ex.running(videos(13), DAY + timedelta(days=21))
    assert ex.running(videos(14), DAY + timedelta(days=13))      # finishing the last day
    assert not ex.running(videos(14), DAY + timedelta(days=14))


def test_topping_up_a_day_never_repeats_its_calendar_subject():
    posted = [{"id": "a", "date": DAY.isoformat(), "angle": "practice", **TAGS}] * 3
    assert ex.slots(posted, DAY, 1)[0]["angle"] == "reflection"


# ---------- volume ----------

def test_normal_volume_goes_on_during_the_experiment(tmp_path):
    a = analyst(tmp_path)
    plan = a.plan(a.empty(), "post", None, False)
    assert plan.batch == 5 and len(plan.extra["experiment"]) == 5
    a = analyst(tmp_path, DAY, videos(1))                        # the same day again
    assert a.plan(a.empty(), "post", None, False).batch == 0


def test_hand_started_runs_are_not_part_of_the_experiment(tmp_path):
    a = analyst(tmp_path)
    assert a.plan(a.empty(), "post", 2, False).extra["experiment"] == []
    assert a.plan(a.empty(), "post", None, True).extra["experiment"] == []


def test_long_videos_go_on(monkeypatch):
    seen = {}
    monkeypatch.setattr(ls, "build", lambda *a, long_day=False, **k: SimpleNamespace(
        run=lambda *a, after=None: seen.update(long=long_day, after=after is not None) or 0))
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    monkeypatch.delenv("LOST_SHEEP_LONG_DAYS", raising=False)
    ls.main(SimpleNamespace(date=DAY.isoformat(), list=False, build=True, long=False, now=False,
                            privacy="private", count=None))
    assert seen == {"long": True, "after": True}


# ---------- voice credits ----------

STATUS = {"used": 1000, "limit": 40000, "left": 6000, "tier": "x", "resets": "2027-01-16"}


def test_credit_forecast_uses_what_was_really_billed():
    history = [{"date": "2026-12-26", "characters": 1000}, {"date": "2026-12-26", "characters": 500},
               {"date": "2026-12-27", "characters": 500}, {"date": "2026-11-01", "characters": 9999},
               {"date": "2026-12-27", "characters": 0}]
    found = ls.credit_forecast(STATUS, history, DAY)
    assert found["per_day"] == 1000 and found["days"] == 6 and found["short"]
    assert "6,000 of 40,000 left" in found["text"] and "run out before" in found["text"]
    assert not ls.credit_forecast({**STATUS, "left": 39000}, history, DAY)["short"]


def test_credit_forecast_never_guesses():
    assert ls.credit_forecast(None, [], DAY) == {}
    unknown = ls.credit_forecast({**STATUS, "resets": ""}, [], DAY)
    assert "days" not in unknown and not unknown["short"]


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


def one_day(tmp_path, day_number, router, down=False, calendar=True):
    def fake(url):
        if down:
            raise OSError("down")
        return ({"text": "And he said unto them. " * 30} if "bible-api" in url else
                {"query": {"pages": {"1": {"extract": "A true life. " * 60}}}})
    a = analyst(tmp_path, DAY + timedelta(days=day_number), videos(day_number))
    plan = a.plan(a.empty(), "post", None, False)
    plan.learned, plan.journal = a.empty(), core.Journal("lost-sheep", tmp_path / "ops",
                                                          echo=lambda _: None)
    researcher = rs.SubjectResearcher("lost-sheep", calendar=Calendar() if calendar else object(),
                                      get_json=fake, ledger=tmp_path / "t.jsonl",
                                      backlog=tmp_path / "b.jsonl")
    items = researcher.discover(plan.batch + 2, plan.learned, plan)
    maker = ls.SermonMaker("lost-sheep", router)
    maker._setup(plan)
    maker.pipeline.output_dir = tmp_path / "out"
    packages = []
    for index, item in enumerate(items):
        item.data["index"] = index
        packages.append(maker.write(item, plan))
    return items, packages, plan


@pytest.mark.parametrize("day_number", range(3))
def test_the_mix_reaches_the_scripts_and_the_history(tmp_path, day_number):
    router = Router()
    items, packages, plan = one_day(tmp_path, day_number, router)
    expected = plan.extra["experiment"]
    assert len(items) == 7 and len({i.id for i in items}) == 7   # 5 and 2 different spares
    for n, (package, prompt) in enumerate(zip(packages, router.prompts)):
        assert package["experiments"] == {ex.TAG: "yes"} and package["writer"] == "anthropic"
        if n < 5:
            assert package["angle"] == expected[n]["angle"]
            assert package["script"]["hook_style"] == expected[n]["hook_style"]
        assert f"Opening style for this video: {package['script']['hook_style']}" in prompt
        assert ("ONE true moment" in prompt) == (package["angle"] in ("saint", "saints"))

    history = tmp_path / "h.jsonl"
    performance.record([{**packages[0], "buffer": {"tiktok": "p1"}}], history)
    row = json.loads(history.read_text())
    assert row["experiments"] == {ex.TAG: "yes"} and row["writer"] == "anthropic"
    assert ex.tagged([row]) == [row]


def test_without_the_calendar_the_theme_is_kept(tmp_path):
    items, _, plan = one_day(tmp_path, 0, Router(), calendar=False)
    wanted = [ex.theme_of(m["angle"]) for m in plan.extra["experiment"]]
    assert [ex.theme_of(i.data["angle"]) for i in items[:5]] == wanted


def test_when_sources_are_down_calendar_subjects_are_still_made(tmp_path):
    items, _, _ = one_day(tmp_path, 0, Router(), down=True)
    assert items and all(i.data["angle"] in ex.STAND_IN for i in items)
    assert len({i.id for i in items}) == len(items)


def test_more_subjects_are_asked_for_when_a_needed_type_runs_low(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(rs, "CATALOG", [c for c in rs.CATALOG if c[0] != "reflection"])
    monkeypatch.setattr(rs.SubjectResearcher, "discover_more",
                        lambda self, day, pillars, count=12: asked.append(pillars) or 0)
    one_day(tmp_path, 0, Router())
    assert asked == [["reflection"]]


def test_a_backup_ai_writing_the_script_is_reported(tmp_path):
    _, packages, plan = one_day(tmp_path, 0, Router("openai"))
    assert packages[0]["writer"] == "openai"
    notes = str(vars(plan.journal))
    assert notes.count("Claude didn't write") == 1 and "credit balance" in notes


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
    text = ex.report(videos(3), [evaluation(0, 9, new=True), {
        **evaluation(0, 9, new=True), "source": "youtube_analytics"}], NOW, path)
    assert "day 3 of 14, 15 videos" in text and text.count("**(main)**") == 1
    assert "Posting ended: 70 videos on 14 days" in ex.report(videos(14), [], NOW, path)


def test_nightly_review_announces_the_experiment_for_lost_sheep_only(tmp_path):
    out = review.review("lost-sheep", [], {}, DAY, folder=tmp_path)
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert out["target"] == 5 and "**Content experiment:** scripture study (scripture line)" in text
    review.review("averageklips", [], {}, DAY, folder=tmp_path)
    assert "xperiment:" not in (tmp_path / "averageklips-review.md").read_text()

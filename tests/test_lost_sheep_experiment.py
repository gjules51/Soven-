"""Lost Sheep Vision's 14-day content experiment, at normal volume."""

import json
import os
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from soven.content import performance
from soven.content.orthodox_calendar import CalendarDay, Reading
from soven.studio import core, lost_sheep as ls, lost_sheep_experiment as ex, research as rs, review

DAY = date(2026, 12, 27)   # a Sunday: a long-video day
QUIET = {"publishing": SimpleNamespace(buffer=None, uploader=None),
         "journal": SimpleNamespace(attention=lambda text: None)}
TAGS = {"experiments": {ex.TAG: "yes"}}



@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    """The experiment ended; its rules are still tested."""

    monkeypatch.setattr(ex, "ENABLED", True)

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
def normal_volume(monkeypatch, tmp_path):
    monkeypatch.setattr(ls, "LONG_HISTORY", tmp_path / "no-long-videos.jsonl")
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


def test_the_switch_stops_it(monkeypatch):
    monkeypatch.setattr(ex, "ENABLED", False)
    assert ex.slots([], DAY, 5) == [] and ex.slots(videos(1), DAY, 5) == []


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
        analytics=SimpleNamespace(unsaved=""),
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


def test_credit_forecast_prefers_the_accounts_own_balance():
    balances = [{"date": "2026-12-20", "used": 9999, "resets": "2026-12-22"},      # last cycle
                {"date": "2026-12-22", "used": 100, "resets": "2027-01-16"},
                {"date": "2026-12-26", "used": 900, "resets": "2027-01-16"}]
    history = [{"date": "2026-12-26", "characters": 10}]
    found = ls.credit_forecast({**STATUS, "used": 1100}, history, DAY, balances)
    assert found["per_day"] == 200 and found["basis"] == "whole account"   # 1,000 in 5 days
    assert ls.credit_forecast(STATUS, history, DAY, balances[2:])["basis"] == "posted videos only"


def test_credit_forecast_only_promises_a_backup_that_exists():
    history = [{"date": "2026-12-26", "characters": 1000}]
    assert "backup voice" in ls.credit_forecast(STATUS, history, DAY)["text"]
    text = ls.credit_forecast(STATUS, history, DAY, backup=False)["text"]
    assert "backup" not in text and "no videos" in text


def test_the_balance_is_kept_for_the_next_forecast(tmp_path, monkeypatch):
    from soven.content import voice
    monkeypatch.setattr(ls, "CREDITS", tmp_path / "c.jsonl")
    monkeypatch.setattr(ls, "LONG_HISTORY", tmp_path / "l.jsonl")
    monkeypatch.setattr(voice, "credit_status", lambda: STATUS)
    analyst(tmp_path).voice_credits(DAY)
    assert performance.load_history(ls.CREDITS) == [
        {"date": "2026-12-27", "used": 1000, "limit": 40000, "resets": "2027-01-16"}]
    monkeypatch.setattr(voice, "credit_status", lambda: None)
    assert analyst(tmp_path).voice_credits(DAY) == {}


def test_credit_forecast_never_guesses():
    assert ls.credit_forecast(None, [], DAY) == {}
    unknown = ls.credit_forecast({**STATUS, "resets": ""}, [], DAY)
    assert "days" not in unknown and not unknown["short"]


# ---------- never posted twice ----------

def test_a_posted_long_video_is_not_posted_again(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(ls, "LONG_HISTORY", tmp_path / "long.jsonl")
    monkeypatch.setattr(ls, "build", lambda *a, long_day=False, **k: SimpleNamespace(
        analytics=SimpleNamespace(unsaved=""), **QUIET,
        run=lambda *a, after=None: seen.append(long_day) or 0))
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    monkeypatch.delenv("LOST_SHEEP_LONG_DAYS", raising=False)
    args = SimpleNamespace(date=DAY.isoformat(), list=False, build=False, long=False, now=False,
                           privacy="public", count=None)
    ls.main(args)
    ls.record_long(ls.LONG_HISTORY, {"id": "x", "date": DAY.isoformat(), "angle": "gospel"})
    ls.main(args)
    assert seen == [True, False]


class Uploader:
    def __init__(self):
        self.ids = []

    def upload(self, *a, **k):
        self.ids.append(f"yt{len(self.ids)}")
        return self.ids[-1]


def batch(tmp_path, monkeypatch, history, tiktok=None, remember=lambda *x: None):
    """A real operator, publisher and analyst; three ready videos."""

    from soven.content import daily_run
    monkeypatch.setattr(daily_run, "schedule_for", lambda *a: None, raising=False)
    a = analyst(tmp_path)
    a.history, a.researcher = history, SimpleNamespace(remember=remember)
    a.report = lambda *x: None
    a.learn = a.empty
    uploader = Uploader()
    publisher = ls.LostSheepPublisher("lost-sheep", None if tiktok else uploader,
                                      tiktok=tiktok)
    publisher.extras = lambda *x: None
    items = [core.Item(f"i{n}", {"title": f"t{n}"}, {}, {
        "video": "v.mp4", "angle": "saint", "package": {
            "id": f"p{n}", "date": DAY.isoformat(), "format": "short", "angle": "saint",
            "script": {"title": f"t{n}"}, "path": str(tmp_path / f"p{n}.json")}}) for n in range(5)]
    made = []

    class Maker(core.ProductionAgent):
        summary = ""

        def produce(self, item, plan):
            if plan.extra.get("unsaved"):
                raise RuntimeError("stopped")
            made.append(item.id)

    class Pass(core.QualityAgent):
        summary = ""

        def inspect(self, item, plan):
            return core.Verdict(True, [])

    class Find(core.ResearchAgent):
        summary = ""

        def discover(self, count, learned, plan):
            return items

    op = core.Operator("lost-sheep", Find("lost-sheep"), Maker("lost-sheep"), Pass("lost-sheep"),
                       publisher, a, core.Journal("lost-sheep", tmp_path / "j", echo=lambda _: None))
    op.run("post")
    return uploader, made, items


def test_a_video_only_tiktok_took_is_recorded_too(tmp_path, monkeypatch):
    history, tiktok = tmp_path / "h.jsonl", Uploader()
    batch(tmp_path, monkeypatch, history, tiktok)
    assert [v["tiktok_publish_id"] for v in performance.load_history(history)] == tiktok.ids
    assert len(tiktok.ids) == 5


def test_a_run_that_lost_a_line_ends_red(monkeypatch):
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    args = SimpleNamespace(date="2026-12-29", list=False, build=False, long=False, now=False,
                           privacy="public", count=None)
    for unsaved, code in (("", 0), ("p4", 1)):
        monkeypatch.setattr(ls, "build", lambda *a, **k: SimpleNamespace(
            analytics=SimpleNamespace(unsaved=unsaved), **QUIET, run=lambda *a, after=None: 0))
        assert ls.main(args) == code


def test_the_other_channel_keeps_its_own_failure_handling(tmp_path):
    (tmp_path / "p.json").mkdir()
    for channel in ("lost-sheep", "averageklips"):
        publisher = ls.LostSheepPublisher(channel, Uploader())
        publisher.extras = lambda *x: None
        plan = core.Plan(channel, DAY, 1, 0, 1, "", "post", True, [], {}, extra={})
        plan.journal = core.Journal(channel, tmp_path / channel, echo=lambda _: None)
        item = core.Item("i", {}, {}, {"video": "v", "package": {
            "id": "p", "format": "short", "path": str(tmp_path / "p.json")}})
        if channel == "lost-sheep":
            assert publisher.publish(item, 0, plan) == {"youtube": "yt0"}
        else:
            with pytest.raises(OSError):
                publisher.publish(item, 0, plan)


def test_posting_stops_when_the_history_cannot_be_saved(tmp_path, monkeypatch):
    folder = tmp_path / "is-a-folder"
    folder.mkdir()
    monkeypatch.setattr(performance, "load_history", lambda path=None: [])
    uploader, made, _ = batch(tmp_path, monkeypatch, folder)
    assert uploader.ids == ["yt0"] and made == ["i0"]


def test_a_live_video_is_recorded_even_if_its_file_cannot_be_written(tmp_path, monkeypatch):
    for n in range(5):
        (tmp_path / f"p{n}.json").mkdir()          # writing the package fails
    history = tmp_path / "h.jsonl"
    uploader, _, _ = batch(tmp_path, monkeypatch, history)
    assert len(uploader.ids) == 5
    assert [v["youtube_id"] for v in performance.load_history(history)] == uploader.ids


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
    assert all(i.data["experiment"] for i in items)              # stand-ins are counted too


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
    quiet = {}
    ls.SermonMaker("lost-sheep", SimpleNamespace(routing_history=[
        {"provider": "anthropic", "status": "success"}]))._note_writer(quiet, plan, 1)
    assert quiet == {}                             # an earlier call says nothing about this script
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
    assert ex.verdict(row(before + good), posting=True).startswith("so far: better")
    assert ex.verdict(row(before + good[:4]), posting=False).startswith("too early")
    same = [evaluation(n, 100 + n, new=True) for n in range(8)]
    assert row(before + same)["result"]["verdict"] == "no clear difference"


def test_one_viral_video_is_not_a_win():
    before = [evaluation(n, 100 + n) for n in range(12)]
    luck = [evaluation(n, v, new=True) for n, v in enumerate([90, 100, 104, 107, 90_000])]
    assert row(before + luck)["result"]["verdict"] == "no clear difference"


def test_no_final_verdict_while_results_are_missing():
    before = [evaluation(n, 100 + n) for n in range(12)]
    good = [evaluation(n, 500 + n, new=True) for n in range(8)]
    waiting = [evaluation(20, 0, new=True, state="pending")]
    lost = [evaluation(20 + n, 0, new=True, state="insufficient_data") for n in range(4)]
    assert ex.verdict(row(before + good + waiting), False).startswith("waiting for 1 more")
    assert ex.verdict(row(before + good + lost), False).startswith("incomplete (8 of 12")
    assert ex.verdict(row(before + good), False).startswith("final: better")


def test_the_newest_videos_count_as_waiting_before_their_first_numbers():
    """The real collection rules and evaluation, 14 days of 5 Shorts."""

    from soven.learning import analyze, collect, store
    old = [{"id": f"o{n}", "date": (DAY - timedelta(days=30 - n)).isoformat()} for n in range(20)]
    posted = [{**v, "youtube_id": "x"} for v in videos(14)]
    everything = [{**v, "channel": "lost-sheep", "format": "short", "hook": "", "title": ""}
                  for v in old + posted]

    def on(now, lost=()):
        snaps = []
        for n, v in enumerate(everything):
            published = store.parse_time(f"{v['date']}T12:00:00+00:00")
            for checkpoint, start, end in collect.windows_due(v, published, now, set()):
                row = {"views": (500 if v in everything[20:] else 100) + n}
                if v["id"] not in lost:
                    snap = collect.analytics_snapshot(v, published, "platform", checkpoint, start,
                                                      end, row, None, "", now)
                    snaps.append(snap)
        rows = ex.results(analyze.evaluate("lost-sheep", snaps, everything, now), posted, now.date())
        return next(ex.verdict(r, False) for r in rows
                    if (r["platform"], r["source"], r["age"]) == ex.MAIN)

    last = datetime(2027, 1, 9, 6, tzinfo=timezone.utc)      # the last posting day
    assert on(last + timedelta(days=1)).startswith("waiting for")
    assert on(last + timedelta(days=5)).startswith("final: better")
    lost = [v["id"] for v in posted[-20:]]
    assert on(last + timedelta(days=5), lost).startswith("waiting for 20 more")
    assert on(last + timedelta(days=20), lost).startswith("incomplete (50 of 70")


def test_the_whole_verdict_must_hold_without_the_best_video():
    old = [1.0, 1.01, 1.02, 1.03, 1.04, 1.05]
    new = [1.045, 1.2, 1.2, 1.2, 1.2]
    from soven.learning import analyze
    assert analyze.compare(new, old)["verdict"] == "better"      # 5 videos, 4 without the best
    assert ex.compare(new, old)["verdict"] == "no clear difference"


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
    text = ex.report(videos(14), [], NOW, path)
    assert "Posting ended: 70 videos on 14 days" in text
    assert "| Scripture, teaching and prayer | 45 | 45 |" in text and "| Saint stories | 15 | 15 |" in text


def test_nightly_review_announces_the_experiment_for_lost_sheep_only(tmp_path):
    out = review.review("lost-sheep", [], {}, DAY, folder=tmp_path)
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert out["target"] == 5 and "**Content experiment:** scripture study (scripture line)" in text
    review.review("averageklips", [], {}, DAY, folder=tmp_path)
    assert "xperiment:" not in (tmp_path / "averageklips-review.md").read_text()


@pytest.mark.parametrize("worked, pictures", [(4, None), (1, "stock"), (0, "stock")])
def test_stock_pictures_instead_of_painted_scenes_are_reported(tmp_path, monkeypatch, worked,
                                                                pictures):
    """The real picture finder; 1 of 4 scenes painted is thrown away for stock."""

    from soven.content import daily_run, visuals
    monkeypatch.delenv("SOVEN_VISUAL_STYLE", raising=False)

    def paint_all(scenes, folder, portrait=True):
        folder.mkdir(parents=True)
        paths = [folder / f"scene{n:02d}.png" for n in range(worked)]
        return [p for p in paths if p.write_text("x")]

    finder = visuals.VisualFinder()
    finder._painter = SimpleNamespace(paint_all=paint_all)
    finder.icons = lambda *a, **k: [visuals.Visual(tmp_path / "i.png", "image", "")]
    finder.open_images = finder.stock = lambda *a, **k: []
    monkeypatch.setattr(daily_run, "produce", lambda package, voice, finder, workroot: finder.gather(
        package["script"], workroot / "visuals", portrait=True, long_form=False) and tmp_path / "v")
    plan = SimpleNamespace(extra={}, journal=core.Journal("lost-sheep", tmp_path / "j",
                                                          echo=lambda _: None))
    maker = ls.SermonMaker("lost-sheep", None, workroot=tmp_path)
    package = {"id": "p", "status": "approved", "format": "short",
               "script": {"title": "t", "scenes": ["a", "b", "c", "d"], "icon_subject": "x"}}
    maker.write = lambda item, plan: package
    maker.voice, maker.finder = SimpleNamespace(), finder
    maker.pipeline = SimpleNamespace(save=lambda p: None)
    maker.produce(core.Item("i", {}, {}, {"angle": "saint"}), plan)
    assert package.get("pictures") == pictures
    assert ("stock pictures" in str(vars(plan.journal))) == bool(pictures)


# ---------- saved after every video ----------

def git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=folder,
                          capture_output=True, text=True, check=True).stdout


@pytest.fixture
def clones(tmp_path):
    """The repo on GitHub, the daily run's copy, and someone else's copy."""

    git(tmp_path, "init", "-q", "--bare", "-b", "main", "hub")
    git(tmp_path, "clone", "-q", "hub", "run")
    (tmp_path / "run/stats").mkdir()
    (tmp_path / "run/stats/videos.jsonl").write_text("")
    (tmp_path / "run/code.py").write_text("old")
    git(tmp_path / "run", "checkout", "-q", "-B", "main")
    git(tmp_path / "run", "add", ".")
    git(tmp_path / "run", "commit", "-qm", "start")
    git(tmp_path / "run", "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", "hub", "other")
    return tmp_path


def push_from_other(clones, name, text):
    (clones / "other" / name).write_text(text)
    git(clones / "other", "add", ".")
    git(clones / "other", "commit", "-qm", "other")
    git(clones / "other", "push", "-q", "origin", "main")


HISTORY = "stats/videos.jsonl"


def on_hub(clones, name=HISTORY):
    return git(clones / "hub", "show", f"main:{name}")


def test_each_save_reaches_the_repo_and_touches_nothing_else(clones):
    run = clones / "run"
    push_from_other(clones, "new.txt", "x")
    (run / HISTORY).write_text("one\n")
    (run / "code.py").write_text("staged, not ours")
    git(run, "add", "code.py")
    assert ls.save_to_repo("main", run, wait=0) == ""
    assert on_hub(clones) == "one\n" and on_hub(clones, "code.py") == "old"
    assert git(clones / "hub", "show", "--name-only", "--format=", "main").split() == [HISTORY]
    assert git(run, "status", "--porcelain").split() == ["M", "code.py", "M", HISTORY]
    before = git(clones / "hub", "rev-parse", "main")
    assert ls.save_to_repo("main", run, wait=0) == ""                  # already there
    assert git(clones / "hub", "rev-parse", "main") == before
    assert len(git(run, "worktree", "list").splitlines()) == 1


def test_a_clash_keeps_both_sides(clones):
    run = clones / "run"
    push_from_other(clones, HISTORY, "theirs\n")
    (run / HISTORY).write_text("ours\n")
    assert ls.save_to_repo("main", run, wait=0) == ""
    assert on_hub(clones) == "theirs\nours\n" and (run / HISTORY).read_text() == "ours\n"


def test_a_failed_save_says_so_without_gits_words_and_is_sent_later(clones):
    run = clones / "run"
    (run / HISTORY).write_text("one\n")
    (clones / "hub").rename(clones / "away")
    assert ls.save_to_repo("main", run, wait=0) == "git fetch failed (code 128)"
    (clones / "away").rename(clones / "hub")
    assert ls.save_to_repo("main", run, wait=0) == "" and on_hub(clones) == "one\n"


@pytest.mark.parametrize("step", ["fetch", "worktree", "add", "commit", "push"])
def test_no_failed_step_is_called_saved(clones, monkeypatch, step):
    real = ls.subprocess.run

    def run(command, **k):
        if command[5] == step:
            return SimpleNamespace(returncode=1, stdout="", stderr="SECRET")
        return real(command, **k)

    (clones / "run" / HISTORY).write_text("one\n")
    monkeypatch.setattr(ls.subprocess, "run", run)
    assert ls.save_to_repo("main", clones / "run", wait=0) == f"git {step} failed (code 1)"


def last_step():
    """The workflow's own commands for the day's last save."""

    text = Path(".github/workflows/daily-content.yml").read_text()
    step = text[text.index("- name: Save stats history"):]
    script = step[step.index("run: |\n") + 7:step.index("\n      - name", 10)]
    return "\n".join(line[10:] for line in script.splitlines())


@pytest.mark.parametrize("already", [1, 2, 3])
def test_the_last_step_of_the_day_sends_what_a_failed_save_left(clones, already):
    """Of three videos the first `already` were saved at once. Someone else
    pushed in between, and more of the day's reports changed."""

    run, lines = clones / "run", ["one", "two", "three"]
    for n in range(1, already + 1):
        (run / HISTORY).write_text("\n".join(lines[:n]) + "\n")
        assert ls.save_to_repo("main", run, wait=0) == ""
    git(clones / "other", "pull", "-q")
    push_from_other(clones, HISTORY, on_hub(clones) + "theirs\n")
    (run / HISTORY).write_text("one\ntwo\nthree\n")
    (run / "stats/report.md").write_text("report")
    done = subprocess.run(["bash", "-e", "-c", last_step()], cwd=run, capture_output=True, text=True,
                          env={**os.environ, "BRANCH": "main", "PYTHONPATH": str(Path.cwd()),
                               "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"})
    assert done.returncode == 0, done.stderr
    assert sorted(on_hub(clones).split()) == ["one", "theirs", "three", "two"]
    assert on_hub(clones, "stats/report.md") == "report"


def test_any_trouble_while_saving_counts_as_not_saved(clones, monkeypatch):
    def full(**k):
        raise OSError("disk full")
    (clones / "run" / HISTORY).write_text("one\n")
    monkeypatch.setattr(ls.tempfile, "TemporaryDirectory", full)
    assert "OSError" in ls.save_to_repo("main", clones / "run", wait=0)


def test_a_subject_that_cannot_be_noted_stops_the_run(tmp_path, monkeypatch):
    def broken(*a):
        raise OSError("no")
    uploader, _, _ = batch(tmp_path, monkeypatch, tmp_path / "h.jsonl", remember=broken)
    assert len(uploader.ids) == 1


def test_posting_waits_for_a_save_that_failed(tmp_path, monkeypatch):
    history, answers = tmp_path / "h.jsonl", ["no network", "", "", "no network", "no network"]
    monkeypatch.setattr(ls, "save_to_repo", lambda branch: answers.pop(0) if answers else "gone")
    monkeypatch.setenv("SOVEN_SAVE_BRANCH", "main")
    uploader, _, _ = batch(tmp_path, monkeypatch, history)
    # 1: failed, saved before 2. 2: saved. 3: failed, and still failing before 4.
    assert len(uploader.ids) == 3


def test_every_posted_video_is_saved_at_once_and_only_in_the_daily_run(tmp_path, monkeypatch):
    saves, history = [], tmp_path / "h.jsonl"
    monkeypatch.setattr(ls, "save_to_repo", lambda branch: saves.append(
        (branch, len(performance.load_history(history)))) or "")
    monkeypatch.delenv("SOVEN_SAVE_BRANCH", raising=False)
    batch(tmp_path, monkeypatch, history)
    assert saves == []
    history.unlink()
    monkeypatch.setenv("SOVEN_SAVE_BRANCH", "main")
    batch(tmp_path, monkeypatch, history)
    assert saves == [("main", n) for n in range(1, 6)]


def test_a_long_video_is_saved_at_once_and_a_failed_save_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(ls, "LONG_HISTORY", tmp_path / "long.jsonl")
    monkeypatch.setattr(ls, "save_to_repo", lambda branch: "no network")
    monkeypatch.setenv("SOVEN_SAVE_BRANCH", "main")
    plan = SimpleNamespace(day=DAY, extra={}, journal=core.Journal("lost-sheep", tmp_path / "j",
                                                                   echo=lambda _: None))
    package = {"id": "L", "date": DAY.isoformat(), "format": "long", "angle": "gospel"}
    analyst(tmp_path).record(core.Item("L", {}, {}, {"package": package}), plan)
    assert len(performance.load_history(ls.LONG_HISTORY)) == 1
    assert "no network" in str(vars(plan.journal)) and "unsaved" not in plan.extra


def test_finishing_a_short_day_never_repeats_its_calendar_subjects(tmp_path):
    day = DAY + timedelta(days=1)
    a = analyst(tmp_path, day, [{"id": f"v{n}", "date": day.isoformat(), "angle": angle, **TAGS}
                                for n, angle in enumerate(("practice", "saint", "scripture"))])

    def down(url):
        raise OSError("down")

    plan = a.plan(a.empty(), "post", None, False)
    plan.learned, plan.journal = a.empty(), core.Journal("lost-sheep", tmp_path / "ops",
                                                          echo=lambda _: None)
    items = rs.SubjectResearcher("lost-sheep", calendar=Calendar(), get_json=down,
                                 ledger=tmp_path / "t.jsonl", backlog=tmp_path / "b.jsonl"
                                 ).discover(plan.batch + 2, plan.learned, plan)
    assert plan.batch == 2 and items == []


def test_a_post_that_leaves_no_line_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(performance, "record", lambda packages, path: 0)
    uploader, _, _ = batch(tmp_path, monkeypatch, tmp_path / "h.jsonl")
    assert len(uploader.ids) == 1


def test_backup_voice_videos_are_not_waited_for():
    posted = [{**v, "youtube_id": "x", "voice": "backup"} for v in videos(1)]
    assert ex.unmeasured(posted, [], "youtube", "youtube_data", 2, DAY) == (0, 0)
    assert ex.unmeasured([{**posted[0], "voice": "eren"}], [], "youtube",
                         "youtube_data", 2, DAY) == (1, 0)


@pytest.mark.parametrize("source, last_waiting", [("youtube_analytics", 11), ("youtube_data", 4),
                                                  ("buffer", 4)])
def test_waiting_ends_when_the_collector_gives_up(source, last_waiting):
    posted = [{**v, "youtube_id": "x"} for v in videos(1)]
    stale = {**evaluation(0, 0, new=True, state="pending"), "source": source}
    for days, waiting in ((last_waiting, True), (last_waiting + 1, False)):
        today = DAY + timedelta(days=days)
        assert ex.unmeasured(posted, [], "youtube", source, 2, today) == (
            (5, 0) if waiting else (0, 5))
        found = ex.results([stale], (), today)[0]
        assert (found["planned"], found["pending"]) == (1, int(waiting))


def test_kinds_posted_by_hand_that_day_are_not_repeated():
    by_hand = [{"id": "m", "date": DAY.isoformat(), "angle": "practice"}]
    assert "practice" not in [s["angle"] for s in ex.slots(by_hand, DAY, 14)[:5]]
    assert ex.slots(by_hand, DAY, 1)[0]["hook_style"] == ex.PLAN[0][1]     # the plan still starts


def test_direct_tiktok_posts_are_in_the_experiments_count(tmp_path):
    from soven.learning import store
    (tmp_path / "stats").mkdir()
    (tmp_path / HISTORY).write_text(json.dumps({"id": "a", "tiktok_publish_id": "t"}) + "\n"
                                    + json.dumps({"id": "b"}) + "\n")
    assert [v["id"] for v in store.videos("lost-sheep", tmp_path)] == ["a"]


def test_a_final_verdict_no_longer_moves_and_a_missing_main_result_is_said(tmp_path, monkeypatch):
    done = [{"id": f"v{n}", "date": (DAY + timedelta(days=n)).isoformat(), "angle": "saint", **TAGS}
            for n in range(ex.DAYS)]
    words = ["final: better, +69%"]
    row = {"platform": "tiktok", "source": "buffer", "age": 2, "old": [], "new": []}
    monkeypatch.setattr(ex, "results", lambda *a: [row])
    monkeypatch.setattr(ex, "verdict", lambda r, posting: words[0])
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)
    first = ex.report(done, [], now, tmp_path / "content-experiment.md")
    assert "final: better, +69% (fixed on 2027-01-20)" in first
    assert "nothing is decided without them **(main)**" in first
    words[0] = "final: better, +65%"
    later = ex.report(done, [], now + timedelta(days=1), tmp_path / "content-experiment.md")
    assert "+69%" in later and "+65%" not in later


def test_the_reports_cannot_clash_with_a_history_that_moved_on(clones):
    run, new = clones / "run", "stats/lost-sheep/repairs.jsonl"
    (run / HISTORY).write_text("one\n")
    (run / "stats/lost-sheep").mkdir()
    (run / new).write_text("late\n")
    assert ls.settle("main", run, wait=0) == ""
    (run / "stats/report.md").write_text("report")
    git(run, "add", "stats")
    assert git(run, "diff", "--cached", "--name-only").split() == ["stats/report.md"]
    git(clones / "other", "pull", "-q")
    push_from_other(clones, HISTORY, on_hub(clones) + "theirs\n")       # after the settling
    git(run, "commit", "-qm", "reports")
    git(run, "pull", "-q", "--rebase", "origin", "main")
    git(run, "push", "-q", "origin", "HEAD:main")
    assert on_hub(clones) == "one\ntheirs\n" and on_hub(clones, new) == "late\n"


def test_a_failure_without_words_is_still_a_failure(monkeypatch, tmp_path):
    def silent(*a, **k):
        raise RuntimeError()
    monkeypatch.setattr(ls.subprocess, "run", silent)
    assert ls.save_to_repo("main", tmp_path, wait=0)
    monkeypatch.setattr(ls.Path, "resolve", fail_with(OSError("gone")))
    assert "OSError" in ls.save_to_repo("main", tmp_path, wait=0)


def fail_with(error):
    def fail(*a, **k):
        raise error
    return fail


def test_a_short_youtube_got_days_later_is_not_compared():
    evaluations = [evaluation(0, 5, new=True), evaluation(1, 5, new=True),
                   evaluation(0, 5, new=True, platform="tiktok")]
    late = [{"id": "True0", "date": DAY.isoformat(), "youtube_at": "2027-01-06T13:30:00Z"}]
    counted = {r["platform"]: len(r["new"]) for r in ex.results(evaluations, late)}
    assert counted == {"youtube": 1, "tiktok": 1}

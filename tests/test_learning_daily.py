"""Stage 4: the daily run, its log, alerts, reports, dashboard, usage and
the read-only YouTube login."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from soven import usage
from soven.learning import daily, runs, store

NOW = datetime(2026, 12, 20, 5, 0, tzinfo=timezone.utc)


def history(base, channel, rows):
    rel = store.CHANNELS[channel]["histories"][0][0]
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


ROWS = [{"id": f"ls{i}", "date": f"2026-12-{10 + i:02d}", "hour": "13", "angle": "saint",
         "hook_style": "question" if i % 2 else "story moment", "title": f"Saint {i}",
         "hook": "h", "seconds": 50, "youtube_id": "", "posts": {"tiktok": f"b{i}"}}
        for i in range(8)]
AK_ROWS = [{"id": "ak1", "date": "2026-12-17", "hour": "13", "angle": "stoic", "title": "Seneca Bread",
            "hook": "h", "seconds": 55, "youtube_id": "", "posts": {"tiktok": "c1"}}]


class FakeBuffer:
    organization_id = "org"

    def __init__(self, nodes, broken=False):
        self.nodes, self.broken = nodes, broken

    def graphql(self, query, variables):
        if self.broken:
            raise RuntimeError("Buffer is down")
        return {"posts": {"edges": [{"node": n} for n in self.nodes],
                          "pageInfo": {"hasNextPage": False}}}


def nodes(prefix, rows, views=500):
    return [{"id": r["posts"]["tiktok"], "channelService": "tiktok",
             "sentAt": f"{r['date']}T13:00:00Z", "metricsUpdatedAt": "2026-12-20T04:00:00Z",
             "metrics": [{"type": "views", "value": views}]} for r in rows]


def setup(tmp_path, ls_broken=False):
    history(tmp_path, "lost-sheep", ROWS)
    history(tmp_path, "averageklips", AK_ROWS)
    return {"lost-sheep": {"buffer": FakeBuffer(nodes("b", ROWS), broken=ls_broken),
                           "youtube_api_key": "", "analytics": None,
                           "analytics_error": "stats login not connected"},
            "averageklips": {"buffer": FakeBuffer(nodes("c", AK_ROWS)), "youtube_api_key": "",
                             "analytics": None, "analytics_error": "stats login not connected"}}


def go(tmp_path, conns, now=NOW, ask=None, channels=None):
    return daily.run(channels, now=now, root=tmp_path / "learning", project_root=tmp_path,
                     conns=conns, ask=ask, clock=lambda: now)


def test_full_run_writes_everything(tmp_path, monkeypatch):
    monkeypatch.delenv("LEARNING_MODE", raising=False)
    finished = go(tmp_path, setup(tmp_path))
    root = tmp_path / "learning"
    for name in ("snapshots.jsonl", "evaluations.json", "learning.json", "learning-history.jsonl",
                 "briefs.jsonl", "report.md", "progress.jsonl"):
        assert (root / "lost-sheep" / name).exists(), name
    events = [r["event"] for r in store.read_jsonl(root / "runs.jsonl")]
    assert events == ["started", "finished"]
    assert finished["channels"]["lost-sheep"]["judged"] > 0
    report = (root / "lost-sheep" / "report.md").read_text()
    for section in ("1. Videos published", "2. Performance of each video", "3. Best",
                    "4. Worst", "5. What SOVEN learned", "6. What should change",
                    "7. What should remain unchanged", "8. Recommendations", "Data quality"):
        assert section in report
    assert "shadow mode" in report
    # These videos aren't on YouTube, so a missing stats login is no problem.
    assert finished["status"] == "ok" and not (root / "ALERT.md").exists()


def test_missing_stats_login_alerts_when_youtube_needs_it(tmp_path):
    rows = [{**ROWS[0], "youtube_id": "yt0", "date": "2026-12-12"}]
    history(tmp_path, "lost-sheep", rows)
    conns = {"lost-sheep": {"buffer": FakeBuffer(nodes("b", rows)), "youtube_api_key": "",
                            "analytics": None, "analytics_error": "stats login not connected"}}
    finished = go(tmp_path, conns, channels=["lost-sheep"])
    assert finished["status"] == "partial"
    alert = (tmp_path / "learning" / "ALERT.md").read_text()
    assert "watch time" in alert and "youtube data not configured" in alert


def test_brands_stay_apart_on_the_dashboard(tmp_path):
    go(tmp_path, setup(tmp_path))
    board = (tmp_path / "learning" / "dashboard.md").read_text()
    ls, ak = board.split("## YourDailyMindEater")[0], board.split("## YourDailyMindEater")[1]
    assert "## Lost Sheep Vision" in ls
    assert "Saint" not in ak
    ak_snaps = store.read_jsonl(tmp_path / "learning" / "averageklips" / "snapshots.jsonl")
    assert {s["video"] for s in ak_snaps} == {"ak1"}


def test_failed_collection_draws_no_conclusions(tmp_path):
    finished = go(tmp_path, setup(tmp_path, ls_broken=True))
    report = (tmp_path / "learning" / "lost-sheep" / "report.md").read_text()
    assert "Data problems today" in report and "buffer: failed" in report
    assert any("buffer failed" in a for a in finished["alerts"])
    assert not (tmp_path / "learning" / "lost-sheep" / "decisions.jsonl").exists()


def test_a_crash_is_logged_and_the_other_channel_still_runs(tmp_path, monkeypatch):
    conns = setup(tmp_path)
    real = daily.review_channel

    def boom(channel, *a, **k):
        if channel == "lost-sheep":
            raise RuntimeError("disk full")
        return real(channel, *a, **k)
    monkeypatch.setattr(daily, "review_channel", boom)
    finished = go(tmp_path, conns)
    assert finished["channels"]["lost-sheep"]["error"].endswith("disk full")
    assert "judged" in finished["channels"]["averageklips"]
    assert "crashed" in (tmp_path / "learning" / "ALERT.md").read_text()
    assert "failed for this channel" in (tmp_path / "learning" / "dashboard.md").read_text()


def test_missed_nights_and_crashed_runs_are_detected(tmp_path):
    root = tmp_path / "learning"
    store.append_jsonl(root / "runs.jsonl", [
        {"event": "started", "run_id": "a", "started": "2026-12-15T04:40:00+00:00"},
        {"event": "finished", "run_id": "a", "started": "2026-12-15T04:40:00+00:00",
         "finished": "2026-12-15T04:45:00+00:00", "status": "ok"},
        {"event": "started", "run_id": "b", "started": "2026-12-18T04:40:00+00:00"}])
    missed, recovery = runs.health(NOW, root=root)
    assert missed == ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19"]
    assert recovery and "never finished" in recovery[0]
    finished = go(tmp_path, setup(tmp_path))
    assert any("Missed nights" in a for a in finished["alerts"])
    assert finished["recovery"]


def test_no_claude_call_without_new_evidence(tmp_path):
    conns = setup(tmp_path)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return "- tiktok: story openings did better (ls0, ls2)."
    go(tmp_path, conns, ask=ask)
    go(tmp_path, conns, ask=ask, now=NOW + timedelta(hours=1))
    assert len(asked) <= 1


def test_alert_file_cleared_when_all_is_well(tmp_path):
    root = tmp_path / "learning"
    runs.write_alert(["x"], NOW, root)
    assert (root / "ALERT.md").exists()
    runs.write_alert([], NOW, root)
    assert not (root / "ALERT.md").exists()


def test_usage_records_tokens_and_cost(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_WORKFLOW", "Daily content")
    usage.reset()
    response = SimpleNamespace(model="claude-opus-5-5", usage=SimpleNamespace(
        input_tokens=1000, output_tokens=500, cache_read_input_tokens=0,
        cache_creation_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=2)))
    usage.record_claude(response, purpose="script", folder=tmp_path)
    rows = store.read_jsonl(next(tmp_path.glob("daily-content-*.jsonl")))
    assert rows[0]["cost_usd"] == round((1000 * 4 + 500 * 20) / 1e6 + 0.02, 6)
    assert usage.totals(folder=tmp_path, month=rows[0]["at"][:7])["calls"] == 1
    usage.record_claude(object(), folder=tmp_path)  # no usage: ignored, no error


def test_read_only_stats_login(monkeypatch):
    from soven.content import youtube_uploader as yu
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "id")
    stats_link = yu.sign_in_link("", "stats")
    assert "yt-analytics.readonly" in stats_link and "youtube.upload" not in stats_link
    publishing = yu.sign_in_link("")
    assert "youtube.upload" in publishing and "yt-analytics" not in publishing
    monkeypatch.delenv("CLIPS_YOUTUBE_STATS_REFRESH_TOKEN", raising=False)
    monkeypatch.setenv("YOUTUBE_STATS_REFRESH_TOKEN", "main-channel-token")
    import pytest
    # A second channel never borrows the first channel's stats login.
    with pytest.raises(RuntimeError):
        yu.load_credentials("CLIPS_", token="YOUTUBE_STATS_REFRESH_TOKEN")


def test_the_content_experiment_is_reported_for_lost_sheep_only(tmp_path, monkeypatch):
    go(tmp_path, setup(tmp_path))
    folder = tmp_path / "learning"
    assert "content experiment" in (folder / "lost-sheep" / "content-experiment.md").read_text()
    assert not (folder / "averageklips" / "content-experiment.md").exists()

    from soven.studio import lost_sheep_experiment
    monkeypatch.setattr(lost_sheep_experiment, "report", lambda *a: 1 / 0)
    finished = go(tmp_path, setup(tmp_path))
    assert "experiment report failed" in str(finished["alerts"])
    assert "judged" in finished["channels"]["lost-sheep"]      # the review itself still finished

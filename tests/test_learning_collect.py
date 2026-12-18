"""Stage 1: collection. Platform-separated snapshots, data states (never
zero for missing), publication times, ages and analytics windows."""

import json
from datetime import datetime, timezone

from soven.learning import collect, store

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)


def write_history(base, channel="lost-sheep"):
    rows = [
        {"id": "v1", "date": "2026-12-17", "hour": "13", "angle": "saint", "hook_style": "question",
         "title": "Why Saint X Fled?", "hook": "h", "seconds": 50.0, "youtube_id": "yt1",
         "posts": {"tiktok": "b1", "instagram": "b2"}},
        {"id": "v2", "date": "2026-12-18", "hour": "16", "angle": "scripture", "hook_style": "story moment",
         "title": "The Storm", "hook": "h", "seconds": 60.0, "youtube_id": "yt2",
         "posts": {"tiktok": "b3", "instagram": "b4"}},
        {"id": "old", "date": "2026-10-01", "hour": "13", "title": "Old", "youtube_id": "",
         "posts": {"tiktok": "b9"}},
    ]
    rel = store.CHANNELS[channel]["histories"][0][0]
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


class FakeBuffer:
    organization_id = "org"

    def __init__(self, nodes, broken=False):
        self.nodes, self.broken, self.calls = nodes, broken, 0

    def graphql(self, query, variables):
        self.calls += 1
        if self.broken:
            raise RuntimeError("Buffer is down")
        return {"posts": {"edges": [{"node": n} for n in self.nodes],
                          "pageInfo": {"hasNextPage": False}}}


NODES = [
    {"id": "b1", "channelService": "tiktok", "sentAt": "2026-12-17T13:02:00Z",
     "metricsUpdatedAt": "2026-12-20T04:00:00Z",
     "metrics": [{"type": "views", "value": 1200}, {"type": "averageTimeWatched", "value": 20},
                 {"type": "reactions", "value": 40}, {"type": "shares", "value": 3}]},
    {"id": "b2", "channelService": "instagram", "sentAt": "2026-12-17T13:03:00Z",
     "metrics": [{"type": "views", "value": 0}, {"type": "reactions", "value": 5}]},
    {"id": "b3", "channelService": "tiktok", "sentAt": "2026-12-18T16:00:00Z", "metrics": None},
]


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, items):
        self.items, self.calls = items, 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return FakeResponse({"items": [i for i in self.items if i["id"] in params["id"].split(",")]})


YT = [
    {"id": "yt1", "snippet": {"publishedAt": "2026-12-17T13:00:00Z"}, "status": {"privacyStatus": "public"},
     "statistics": {"viewCount": "900", "likeCount": "30", "commentCount": "2"},
     "contentDetails": {"duration": "PT50S"}},
    {"id": "yt2", "snippet": {"publishedAt": "2026-12-18T16:00:00Z"}, "status": {"privacyStatus": "private"},
     "statistics": {}, "contentDetails": {"duration": "PT1M"}},
]


class FakeAnalytics:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def reports(self):
        return self

    def query(self, **kw):
        self.queries.append(kw)
        ids = kw["filters"].split("==")[1].split(",")
        names = ["video"] + kw["metrics"].split(",")
        rows = [[v] + [self.rows[v].get(n, 0) for n in names[1:]] for v in ids if v in self.rows]
        self.result = {"columnHeaders": [{"name": n} for n in names], "rows": rows}
        return self

    def execute(self):
        return self.result


def run(tmp_path, **kw):
    write_history(tmp_path)
    return collect.collect("lost-sheep", now=NOW, root=tmp_path / "learning",
                           project_root=tmp_path, **kw)


def by(snaps, video, platform, source=None):
    return [s for s in snaps if s["video"] == video and s["platform"] == platform
            and (source is None or s["source"] == source)]


def test_buffer_platforms_are_separate_with_states(tmp_path):
    out = run(tmp_path, buffer=FakeBuffer(NODES))
    snaps = out["snapshots"]
    tiktok = by(snaps, "v1", "tiktok")[0]
    assert tiktok["metrics"]["views"] == {"state": "ready", "value": 1200}
    assert tiktok["metrics"]["retention_pct"]["value"] == 40.0  # 20s of 50s
    assert tiktok["metrics"]["subscribers_gained"]["state"] == "unavailable"
    assert tiktok["published_at"] == "2026-12-17T13:02:00+00:00"
    assert tiktok["published_source"] == "platform"
    assert tiktok["measured_at"] == "2026-12-20T04:00:00+00:00"
    assert 2.6 < tiktok["age_days"] < 2.7
    # Instagram's "0 views with likes" is not taken as zero.
    insta = by(snaps, "v1", "instagram")[0]
    assert insta["metrics"]["views"]["state"] == "unavailable"
    # No stats yet: pending, never 0.
    young = by(snaps, "v2", "tiktok")[0]
    assert young["metrics"]["views"]["state"] == "pending"
    assert "value" not in young["metrics"]["views"]
    # A post Buffer didn't return: pending.
    assert by(snaps, "v2", "instagram")[0]["metrics"]["views"]["state"] == "pending"
    # Too old to need measuring.
    assert not by(snaps, "old", "tiktok")
    assert out["platforms"]["buffer"]["state"] == "ok"
    saved = store.read_jsonl(tmp_path / "learning" / "lost-sheep" / "snapshots.jsonl")
    assert len(saved) == len(snaps)


def test_buffer_failure_is_reported_not_zeroed(tmp_path):
    out = run(tmp_path, buffer=FakeBuffer([], broken=True))
    assert out["platforms"]["buffer"]["state"] == "failed"
    assert not [s for s in out["snapshots"] if s["source"] == "buffer"]


def test_missing_connections_are_not_configured(tmp_path):
    out = run(tmp_path)
    assert out["platforms"]["buffer"]["state"] == "not_configured"
    assert out["platforms"]["youtube_data"]["state"] == "not_configured"


def test_youtube_data_snapshot_and_private_video_pending(tmp_path):
    out = run(tmp_path, youtube_api_key="k", session=FakeSession(YT))
    public = by(out["snapshots"], "v1", "youtube", "youtube_data")[0]
    assert public["metrics"]["views"]["value"] == 900
    assert public["metrics"]["saves"]["state"] == "unavailable"
    assert public["metrics"]["watch_hours"]["state"] == "pending"
    private = by(out["snapshots"], "v2", "youtube", "youtube_data")[0]
    assert private["metrics"]["views"]["state"] == "pending"


def test_analytics_waits_for_final_window(tmp_path):
    analytics = FakeAnalytics({"yt1": {"views": 800, "estimatedMinutesWatched": 300,
                                       "averageViewDuration": 22, "averageViewPercentage": 44.0,
                                       "likes": 30, "comments": 2, "shares": 4,
                                       "subscribersGained": 3}})
    # Dec 20: v1's 2-day window ends Dec 19; final only from Dec 22.
    out = run(tmp_path, youtube_api_key="k", session=FakeSession(YT), analytics=analytics)
    assert not by(out["snapshots"], "v1", "youtube", "youtube_analytics")
    later = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
    out = collect.collect("lost-sheep", now=later, root=tmp_path / "learning",
                          project_root=tmp_path, youtube_api_key="k",
                          session=FakeSession(YT), analytics=analytics)
    window = by(out["snapshots"], "v1", "youtube", "youtube_analytics")[0]
    assert window["checkpoint"] == 2
    assert window["window"] == {"start": "2026-12-17", "end": "2026-12-19"}
    assert window["metrics"]["retention_pct"]["value"] == 44.0
    assert window["metrics"]["subscribers_gained"]["value"] == 3
    assert window["metrics"]["returning_viewers"]["state"] == "unavailable"
    # Not asked twice for the same window.
    queries = len(analytics.queries)
    collect.collect("lost-sheep", now=later, root=tmp_path / "learning", project_root=tmp_path,
                    youtube_api_key="k", session=FakeSession(YT), analytics=analytics)
    assert len(analytics.queries) == queries


def test_analytics_missing_row_is_pending_then_unavailable(tmp_path):
    analytics = FakeAnalytics({})
    later = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
    write_history(tmp_path)
    out = collect.collect("lost-sheep", now=later, root=tmp_path / "learning",
                          project_root=tmp_path, youtube_api_key="k",
                          session=FakeSession(YT), analytics=analytics)
    assert by(out["snapshots"], "v1", "youtube", "youtube_analytics")[0][
        "metrics"]["views"]["state"] == "pending"
    much_later = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)
    out = collect.collect("lost-sheep", now=much_later, root=tmp_path / "learning",
                          project_root=tmp_path, youtube_api_key="k",
                          session=FakeSession(YT), analytics=analytics)
    states = {s["checkpoint"]: s["metrics"]["views"]["state"]
              for s in by(out["snapshots"], "v1", "youtube", "youtube_analytics")}
    assert states[2] == "unavailable" and states[7] == "pending"


def test_analytics_not_connected_is_reported(tmp_path):
    later = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
    write_history(tmp_path)
    out = collect.collect("lost-sheep", now=later, root=tmp_path / "learning",
                          project_root=tmp_path, youtube_api_key="k",
                          session=FakeSession(YT), analytics_error="stats login not connected")
    assert out["platforms"]["youtube_analytics"] == {
        "state": "not_configured", "detail": "stats login not connected"}


def test_channels_never_share_files(tmp_path):
    write_history(tmp_path, "lost-sheep")
    collect.collect("lost-sheep", now=NOW, root=tmp_path / "learning", project_root=tmp_path,
                    buffer=FakeBuffer(NODES))
    out = collect.collect("averageklips", now=NOW, root=tmp_path / "learning",
                          project_root=tmp_path, buffer=FakeBuffer(NODES))
    assert out["snapshots"] == []
    assert not (tmp_path / "learning" / "averageklips" / "snapshots.jsonl").exists()


def test_state_helpers_refuse_fake_values():
    import pytest
    with pytest.raises(ValueError):
        store.value("ready")
    assert store.number(store.value("pending", reason="x")) is None
    assert "value" not in store.value("unavailable", 5)


def test_scheduled_youtube_video_is_pending_not_missing():
    video = {"id": "v9", "channel": "lost-sheep", "format": "short", "date": "2026-12-20",
             "hour": "21", "youtube_id": "yt9"}
    snap = collect.youtube_snapshot(video, None, NOW)  # private until 21:00
    assert snap["metrics"]["views"]["state"] == "pending"
    old = {**video, "date": "2026-12-10"}
    assert collect.youtube_snapshot(old, None, NOW)["metrics"]["views"]["state"] == "unavailable"

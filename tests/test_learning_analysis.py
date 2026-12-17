"""Stage 2: analysis and persistent memory."""

from datetime import datetime, timedelta, timezone

import pytest

from soven.learning import analyze, memory, store

NOW = datetime(2026, 12, 31, 6, 0, tzinfo=timezone.utc)
START = datetime(2026, 11, 1, 14, 0, tzinfo=timezone.utc)


def snap(video, platform, published, age, views, source="buffer", retention=None, channel="lost-sheep"):
    metrics = {"views": store.value("ready", views) if views is not None
               else store.value("pending", reason="not yet")}
    if retention is not None:
        metrics["retention_pct"] = store.value("ready", retention)
    return {"video": video, "channel": channel, "format": "short", "platform": platform,
            "source": source, "published_at": store.iso(published), "published_source": "platform",
            "measured_at": store.iso(published + timedelta(days=age)), "age_days": age,
            "metrics": metrics}


def video(i, **traits):
    return {"id": f"v{i}", "channel": "lost-sheep", "format": "short", "title": f"T{i}",
            "angle": traits.get("angle", "saint"), "hook_style": traits.get("hook", "question"),
            "seconds": 50}


def build(n, views_of, platform="tiktok", traits_of=lambda i: {}):
    videos, snaps = [], []
    for i in range(n):
        published = START + timedelta(days=i)
        videos.append(video(i, **traits_of(i)))
        snaps.append(snap(f"v{i}", platform, published, 2.2, views_of(i)))
    return videos, snaps


def test_checkpoint_states():
    v = video(1)
    published = NOW - timedelta(days=1)
    ev = analyze.evaluate_one(v, "tiktok", "buffer", 2, [snap("v1", "tiktok", published, 1.0, 50)], NOW)
    assert ev["state"] == "pending" and "not reached" in ev["reason"]
    # Old enough, measured only before and after the window: not judged.
    published = NOW - timedelta(days=10)
    snaps = [snap("v1", "tiktok", published, 1.0, 50), snap("v1", "tiktok", published, 9.0, 400)]
    ev = analyze.evaluate_one(v, "tiktok", "buffer", 2, snaps, NOW)
    assert ev["state"] == "insufficient_data"
    # Reached the age but the stats haven't arrived: still pending, not zero.
    published = NOW - timedelta(days=2.5)
    ev = analyze.evaluate_one(v, "tiktok", "buffer", 2,
                              [snap("v1", "tiktok", published, 2.4, None)], NOW)
    assert ev["state"] == "pending" and "metrics" in ev
    # Ready: measured inside the window, with the time and age recorded.
    ev = analyze.evaluate_one(v, "tiktok", "buffer", 2,
                              [snap("v1", "tiktok", published, 2.4, 300)], NOW)
    assert ev["state"] == "ready" and ev["age_days"] == 2.4 and ev["measured_at"]


def test_platforms_and_sources_never_mix():
    videos, tiktok = build(10, lambda i: 100)
    _, youtube = build(10, lambda i: 100000, platform="youtube")
    evs = analyze.evaluate("lost-sheep", tiktok + youtube, videos, NOW)
    keys = analyze.groups(evs)
    assert ("tiktok", "buffer", "short", 2) in keys and ("youtube", "buffer", "short", 2) in keys
    for ev in evs:
        if ev.get("lift", {}).get("state") == "ready":
            # baselines are per platform: every TikTok video sits near its own median.
            assert ev["lift"]["baseline_views"] in (100, 100000)


def test_other_channels_snapshots_ignored():
    videos, snaps = build(3, lambda i: 100)
    for s in snaps:
        s["channel"] = "averageklips"
    assert analyze.evaluate("lost-sheep", snaps, videos, NOW) == []


def test_lift_needs_a_baseline():
    videos, snaps = build(8, lambda i: 100 * (i + 1))
    evs = [e for e in analyze.evaluate("lost-sheep", snaps, videos, NOW) if e["checkpoint"] == 2]
    assert evs[0]["lift"]["state"] == "insufficient_data"
    assert evs[7]["lift"]["state"] == "ready" and evs[7]["lift"]["baseline_n"] == 7


def test_mann_whitney():
    assert analyze.mann_whitney_p([1, 2, 3, 4, 5, 6], [11, 12, 13, 14, 15, 16]) < 0.01
    assert analyze.mann_whitney_p([1, 2, 3], [1, 2, 3]) > 0.5


def test_one_viral_video_is_not_a_rule():
    # "story moment" has one viral hit and otherwise ordinary videos.
    def views(i):
        if i == 20:
            return 500000
        return 100 + (i % 3)
    videos, snaps = build(40, views, traits_of=lambda i: {"hook": "story moment" if i % 4 == 0
                                                          else "question"})
    evs = analyze.evaluate("lost-sheep", snaps, videos, NOW)
    effects = analyze.trait_effects(evs, ("tiktok", "buffer", "short", 2))
    assert effects["hook_style"]["story moment"]["verdict"] != "better"


def test_consistent_winner_is_found():
    videos, snaps = build(40, lambda i: 400 + i if i % 2 == 0 else 100 + i,
                          traits_of=lambda i: {"hook": "story moment" if i % 2 == 0 else "question"})
    evs = analyze.evaluate("lost-sheep", snaps, videos, NOW)
    effects = analyze.trait_effects(evs, ("tiktok", "buffer", "short", 2))
    result = effects["hook_style"]["story moment"]
    assert result["verdict"] == "better" and result["p"] < 0.1 and result["robust"]


def test_small_groups_are_insufficient():
    videos, snaps = build(12, lambda i: 100 + i, traits_of=lambda i: {"angle": "rare" if i == 11 else "saint"})
    evs = analyze.evaluate("lost-sheep", snaps, videos, NOW)
    effects = analyze.trait_effects(evs, ("tiktok", "buffer", "short", 2))
    assert effects["angle"]["rare"]["state"] == "insufficient_data"


def test_title_patterns():
    assert analyze.title_pattern("Why Did He Flee?") == "question"
    assert analyze.title_pattern("3 Prayers for Fear") == "number"
    assert analyze.title_pattern("Seneca: Eat Stale Bread") == "name: claim"


# ---------- memory ----------

def learned(tmp_path, n=40):
    videos, snaps = build(n, lambda i: 400 + i if i % 2 == 0 else 100 + i,
                          traits_of=lambda i: {"hook": "story moment" if i % 2 == 0 else "question"})
    evs = analyze.evaluate("lost-sheep", snaps, videos, NOW)
    return evs, memory.build("lost-sheep", evs, NOW)


def test_history_is_never_erased(tmp_path):
    evs, data = learned(tmp_path)
    assert memory.save("lost-sheep", data, root=tmp_path)
    assert not memory.save("lost-sheep", data, root=tmp_path)  # unchanged: no duplicate
    evs2, data2 = learned(tmp_path, n=30)
    assert memory.save("lost-sheep", data2, root=tmp_path)
    history = store.read_jsonl(tmp_path / "lost-sheep" / "learning-history.jsonl")
    assert [h["version"] for h in history] == [data["version"], data2["version"]]


def test_brief_versions_and_evidence(tmp_path, monkeypatch):
    monkeypatch.delenv("LEARNING_MODE", raising=False)
    evs, data = learned(tmp_path)
    brief = memory.make_brief("lost-sheep", data)
    assert "story moment" in brief["text"] and "tiktok" in brief["text"]
    assert brief["evidence"] and brief["evidence"][0]["videos"]
    first = memory.save_brief("lost-sheep", brief, NOW, root=tmp_path)
    again = memory.save_brief("lost-sheep", brief, NOW, root=tmp_path)
    assert first["version"] == again["version"]
    assert len(store.read_jsonl(tmp_path / "lost-sheep" / "briefs.jsonl")) == 1
    # Shadow mode: production gets nothing.
    assert memory.production_brief("lost-sheep", root=tmp_path) == ""
    monkeypatch.setenv("LEARNING_MODE", "active")
    assert "story moment" in memory.production_brief("lost-sheep", root=tmp_path)


def test_summary_only_on_new_evidence(tmp_path):
    evs, data = learned(tmp_path)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return "- On tiktok, story openings held people (v0, v2)."
    assert memory.summarize("lost-sheep", evs, data, NOW, ask=ask, root=tmp_path) == 1
    assert memory.summarize("lost-sheep", evs, data, NOW, ask=ask, root=tmp_path) == 0
    assert len(asked) == 1
    lessons = store.read_jsonl(tmp_path / "lost-sheep" / "lessons.jsonl")
    assert lessons[0]["evidence"] and lessons[0]["learning_version"] == data["version"]


def test_knowledge_archives_instead_of_deleting(tmp_path, monkeypatch):
    from soven import knowledge
    monkeypatch.setattr(knowledge, "MAX_ENTRIES", 2)
    k = knowledge.Knowledge("lost-sheep", folder=tmp_path)
    for text in ("first lesson about saints", "second lesson about fasting",
                 "third lesson about storms at sea"):
        k.add("lesson", text)
    assert len(k.entries()) == 2
    archived = store.read_jsonl(k.archive_path)
    assert len(archived) == 1 and archived[0]["archived"]


@pytest.mark.parametrize("seconds,fmt,bucket", [(40, "short", "under 45s"), (700, "long", "8-12 min")])
def test_length_buckets(seconds, fmt, bucket):
    assert analyze.length_bucket(seconds, fmt) == bucket


def test_scheduled_video_is_pending_not_negative_age():
    published = NOW + timedelta(hours=3)
    ev = analyze.evaluate_one(video(1), "youtube", "youtube_data", 2,
                              [snap("v1", "youtube", published, -0.1, None)], NOW)
    assert ev["state"] == "pending" and "not live yet" in ev["reason"]

"""Stage 3: experiments, decisions, guardrails and rollback."""

from datetime import datetime, timedelta, timezone

import pytest

from soven.learning import __main__ as cli
from soven.learning import analyze, decisions, experiments, store

NOW = datetime(2026, 12, 31, 6, 0, tzinfo=timezone.utc)
START = datetime(2026, 11, 1, 14, 0, tzinfo=timezone.utc)


def evaluations(n, views_of, hook_of, platform="tiktok", pending_from=None):
    out = []
    for i in range(n):
        published = START + timedelta(days=i * 0.5)
        state = "ready"
        metrics = {"views": store.value("ready", views_of(i))}
        if pending_from is not None and i >= pending_from:
            state, metrics = "pending", {"views": store.value("pending", reason="late")}
        out.append({"video": f"v{i}", "channel": "lost-sheep", "format": "short",
                    "platform": platform, "source": "buffer", "checkpoint": 2, "state": state,
                    "reason": "" if state == "ready" else "Buffer hasn't collected stats yet",
                    "published_at": store.iso(published), "metrics": metrics,
                    "traits": {"hook_style": hook_of(i), "angle": "saint" if i % 3 else "scripture"}})
    return out


@pytest.fixture(autouse=True)
def shadow(monkeypatch):
    monkeypatch.delenv("LEARNING_MODE", raising=False)


def test_balanced_assignment(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_MODE", "active")
    experiments.create("lost-sheep", "hook_style", ["question", "story moment"], NOW, root=tmp_path)
    got = []
    for i in range(12):
        stratum = "saint" if i % 3 else "scripture"
        slot = ["08-14", "14-20", "20-24"][i % 3]
        got.append(experiments.assign("lost-sheep", f"v{i}", "short", stratum, slot, NOW,
                                      root=tmp_path))
    arms = [a for _, a in got]
    assert arms.count("question") == arms.count("story moment") == 6
    exp = experiments.load("lost-sheep", tmp_path)[0]
    for stratum in ("saint", "scripture"):
        mine = [a["arm"] for a in exp["assignments"] if a["stratum"] == stratum]
        assert abs(mine.count("question") - mine.count("story moment")) <= 1


def test_shadow_mode_never_assigns(tmp_path):
    experiments.create("lost-sheep", "hook_style", ["question", "story moment"], NOW,
                       design="randomized", root=tmp_path)
    assert experiments.assign("lost-sheep", "v1", "short", "saint", "08-14", NOW, root=tmp_path) is None


def test_one_experiment_per_format(tmp_path):
    a = experiments.create("lost-sheep", "hook_style", ["question", "story moment"], NOW, root=tmp_path)
    b = experiments.create("lost-sheep", "title_pattern", ["question", "statement"], NOW, root=tmp_path)
    assert a["id"] == b["id"]
    with pytest.raises(ValueError):
        experiments.create("lost-sheep", "daily_volume", ["5", "6"], NOW, root=tmp_path)


def test_provisional_then_supported_per_platform(tmp_path):
    exp = experiments.create("lost-sheep", "hook_style", ["question", "story moment"],
                             START - timedelta(days=1), root=tmp_path)
    few = evaluations(6, lambda i: 100, lambda i: "question" if i % 2 else "story moment")
    result = experiments.judge(exp, few)["tiktok/buffer/2"]
    assert result["state"] == "provisional" and result["winner"] is None
    many = evaluations(30, lambda i: 100 + i if i % 2 else 600 + i,
                       lambda i: "question" if i % 2 else "story moment")
    youtube = evaluations(30, lambda i: 100 + i, lambda i: "question" if i % 2 else "story moment",
                          platform="youtube")
    results = experiments.judge(exp, many + youtube)
    assert results["tiktok/buffer/2"]["state"] == "supported"
    assert results["tiktok/buffer/2"]["winner"] == "story moment"
    assert results["youtube/buffer/2"]["state"] != "supported"  # judged on its own


def test_no_winner_from_incomplete_data(tmp_path):
    exp = experiments.create("lost-sheep", "hook_style", ["question", "story moment"],
                             START - timedelta(days=1), root=tmp_path)
    evs = evaluations(40, lambda i: 100 + i if i % 2 else 600 + i,
                      lambda i: "question" if i % 2 else "story moment", pending_from=26)
    result = experiments.judge(exp, evs)["tiktok/buffer/2"]
    assert not result["complete"] and result["state"] == "provisional"
    assert "pending" in result["reason"]


def test_inconclusive_is_recorded(tmp_path):
    experiments.create("lost-sheep", "hook_style", ["question", "story moment"],
                       START - timedelta(days=1), root=tmp_path)
    flat = evaluations(60, lambda i: 100 + (i * 7) % 13, lambda i: "question" if i % 2 else "story moment")
    exps = experiments.update("lost-sheep", flat, NOW, root=tmp_path)
    assert exps[0]["status"] == "inconclusive"
    assert exps[0]["results"]["tiktok/buffer/2"]["arms"]["question"]["ready"] == 30
    events = [e["event"] for e in store.read_jsonl(tmp_path / "lost-sheep" / "experiments-history.jsonl")]
    assert events == ["created", "result", "ended"]


def test_guardrails():
    for key in ("daily_volume", "voice_id", "publish_hours", "branding", "monetization",
                "spending", "delete_video", "prefer_voice:other"):
        with pytest.raises(decisions.GuardrailError):
            decisions.check_key(key)
    decisions.check_key("prefer_hook_style:story moment")
    decisions.check_key("prefer_angle:planning a fast")  # forbidden words in a VALUE are fine


EVIDENCE = [{"group": ["tiktok", "buffer", "short", 2], "trait": "hook_style",
             "value": "story moment", "lift": 0.4, "n": 15, "rest_n": 15, "p": 0.01,
             "verdict": "better", "videos": ["v0", "v2"]}]


def test_shadow_proposes_but_never_applies(tmp_path):
    made = decisions.from_evidence("lost-sheep", EVIDENCE, NOW, "L1", "B1", root=tmp_path)
    assert len(made) == 1 and made[0]["after"] == decisions.BETTER
    assert decisions.settings("lost-sheep", tmp_path) == {}
    with pytest.raises(decisions.GuardrailError):
        decisions.apply("lost-sheep", made[0]["id"], NOW, by="auto", root=tmp_path)
    # Same evidence again: no duplicate proposal.
    assert decisions.from_evidence("lost-sheep", EVIDENCE, NOW, root=tmp_path) == []


def test_platform_disagreement_changes_nothing(tmp_path):
    against = [{**EVIDENCE[0], "group": ["youtube", "youtube_analytics", "short", 2],
                "verdict": "worse", "lift": -0.3}]
    assert decisions.from_evidence("lost-sheep", EVIDENCE + against, NOW, root=tmp_path) == []


def test_approve_and_rollback(tmp_path):
    made = decisions.from_evidence("lost-sheep", EVIDENCE, NOW, root=tmp_path)
    key = made[0]["key"]
    decisions.apply("lost-sheep", made[0]["id"], NOW, by="user", root=tmp_path)
    assert decisions.settings("lost-sheep", tmp_path)[key] == decisions.BETTER
    # Shadow: production still sees nothing.
    assert decisions.production_settings("lost-sheep", tmp_path) == {}
    decisions.rollback("lost-sheep", made[0]["id"], NOW + timedelta(hours=1), root=tmp_path)
    assert key not in decisions.settings("lost-sheep", tmp_path)
    states = decisions.all_decisions("lost-sheep", tmp_path)[made[0]["id"]]
    assert states["events"] == ["proposed", "applied", "reverted"]
    history = store.read_jsonl(tmp_path / "lost-sheep" / "settings-history.jsonl")
    assert len(history) == 2
    with pytest.raises(decisions.GuardrailError):
        decisions.rollback("lost-sheep", made[0]["id"], NOW, root=tmp_path)


def test_rollback_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    made = decisions.from_evidence("lost-sheep", EVIDENCE, NOW)
    assert cli.main(["approve", "lost-sheep", made[0]["id"]]) == 0
    assert decisions.settings("lost-sheep")[made[0]["key"]] == decisions.BETTER
    assert cli.main(["rollback", "lost-sheep", made[0]["id"]]) == 0
    assert made[0]["key"] not in decisions.settings("lost-sheep")
    assert "Rolled back" in capsys.readouterr().out
    assert cli.main(["rollback", "lost-sheep", "d-missing"]) == 1


def test_active_mode_applies_automatically(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_MODE", "active")
    made = decisions.from_evidence("lost-sheep", EVIDENCE, NOW, root=tmp_path)
    assert decisions.production_settings("lost-sheep", tmp_path)[made[0]["key"]] == decisions.BETTER


def test_observational_experiment_from_existing_rotation(tmp_path):
    evs = evaluations(10, lambda i: 100, lambda i: ["question", "story moment", "surprising fact"][i % 3])
    exp = experiments.ensure_observational("lost-sheep", evs, NOW, root=tmp_path)
    assert exp["design"] == "observational" and len(exp["arms"]) == 3
    assert exp["created"] == evs[0]["published_at"]
    assert experiments.ensure_observational("lost-sheep", evs, NOW, root=tmp_path) is None
    assert analyze  # module used by the experiments

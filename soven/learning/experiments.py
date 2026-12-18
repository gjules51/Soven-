"""
Experiments: change one thing, keep the rest, and let the numbers decide.

Each channel runs at most one experiment per format at a time, on ONE
variable (opening style, title shape, length, call to action, script
structure, thumbnail concept). Its result is judged separately on each
platform and source: an opening can win on TikTok and lose on YouTube.

    design "randomized"     (active mode) each new video is assigned an arm,
                            balanced by topic (stratum) and time slot, so
                            neither the subject nor the hour decides it
    design "observational"  (shadow mode) no assignments: the arms are the
                            variation that already happens (e.g. the opening
                            styles the writer rotates through). Weaker
                            evidence; reported as such

Per platform, each arm is compared with the control (analyze.compare):
    provisional   fewer than MIN_PER_ARM judged videos in an arm, or more than
                  MAX_PENDING_SHARE of the arm's due videos still pending
    supported     an arm passed every evidence guard against the control
    inconclusive  every arm reached MAX_PER_ARM and nothing passed: recorded
                  with its numbers, never thrown away

    experiments.json             current experiments (all, any status)
    experiments-history.jsonl    every event (created, assigned, result, ended)
"""

import hashlib
import math
from statistics import median

from soven import learning
from soven.learning import analyze, store
from soven.learning.store import PENDING, READY

VARIABLES = ("hook_style", "title_pattern", "length", "cta", "structure", "thumbnail")
MIN_PER_ARM = 8
MAX_PER_ARM = 24
MAX_PENDING_SHARE = 0.2


def _files(channel, root):
    folder = store.folder(channel, root)
    return folder / "experiments.json", folder / "experiments-history.jsonl"


def load(channel: str, root=None) -> list[dict]:
    return store.read_json(_files(channel, root)[0], default=[]) or []


def _save(channel: str, experiments: list, root=None) -> None:
    store.write_json(_files(channel, root)[0], experiments)


def _event(channel, kind, experiment, now, root=None, **detail):
    store.append_jsonl(_files(channel, root)[1], {
        "at": store.iso(now), "event": kind, "experiment": experiment["id"],
        "channel": channel, **detail})


def create(channel: str, variable: str, arms: list, now, fmt: str = "short",
           design: str | None = None, root=None) -> dict:
    """A new experiment, unless one is already running for this format."""

    if variable not in VARIABLES:
        raise ValueError(f"{variable} can't be experimented on")
    if len(arms) < 2:
        raise ValueError("an experiment needs a control and at least one other arm")
    experiments = load(channel, root)
    for exp in experiments:
        if exp["status"] == "running" and exp["format"] == fmt:
            return exp
    design = design or ("randomized" if learning.mode() == learning.ACTIVE else "observational")
    exp = {"id": f"x-{now:%Y%m%d}-{hashlib.sha256((variable + str(arms)).encode()).hexdigest()[:6]}",
           "channel": channel, "variable": variable, "arms": list(arms), "control": arms[0],
           "format": fmt, "design": design, "status": "running", "created": store.iso(now),
           "min_per_arm": MIN_PER_ARM, "max_per_arm": MAX_PER_ARM, "assignments": [],
           "results": {}}
    experiments.append(exp)
    _save(channel, experiments, root)
    _event(channel, "created", exp, now, root, variable=variable, arms=arms, design=design)
    return exp


def assign(channel: str, video_id: str, fmt: str, stratum: str, slot: str, now,
           root=None) -> tuple[str, str] | None:
    """(variable, arm) for a new video in a randomized experiment, balanced
    by stratum (topic), then overall, then time slot. None when nothing is
    running, the design is observational, or the mode is shadow."""

    if learning.mode() != learning.ACTIVE:
        return None
    experiments = load(channel, root)
    for exp in experiments:
        if exp["status"] != "running" or exp["format"] != fmt or exp["design"] != "randomized":
            continue
        done = exp["assignments"]
        rotation = len(done) % len(exp["arms"])

        def load_of(arm):
            return (sum(1 for a in done if a["arm"] == arm and a["stratum"] == stratum),
                    sum(1 for a in done if a["arm"] == arm),
                    sum(1 for a in done if a["arm"] == arm and a["slot"] == slot),
                    (exp["arms"].index(arm) - rotation) % len(exp["arms"]))
        arm = min(exp["arms"], key=load_of)
        done.append({"video": video_id, "arm": arm, "stratum": stratum, "slot": slot,
                     "at": store.iso(now)})
        _save(channel, experiments, root)
        _event(channel, "assigned", exp, now, root, video=video_id, arm=arm,
               stratum=stratum, slot=slot)
        return exp["variable"], arm
    return None


def members(exp: dict, evaluations: list) -> dict:
    """{video id: arm}."""

    if exp["design"] == "randomized":
        return {a["video"]: a["arm"] for a in exp["assignments"]}
    out = {}
    for ev in evaluations:
        if ev["format"] != exp["format"] or ev.get("published_at", "") < exp["created"]:
            continue
        arm = ev.get("traits", {}).get(exp["variable"])
        if arm in exp["arms"]:
            out[ev["video"]] = arm
    return out


def judge(exp: dict, evaluations: list) -> dict:
    """{group label: result} for every platform/source group of the
    experiment's format, at the format's first checkpoint."""

    arm_of = members(exp, evaluations)
    out = {}
    for key in analyze.groups(evaluations):
        platform, source, fmt, checkpoint = key
        if fmt != exp["format"] or checkpoint != min(
                c for (_, _, f, c) in analyze.groups(evaluations) if f == fmt):
            continue
        evs = [e for e in evaluations if analyze.group_key(e) == key and e["video"] in arm_of]
        arms = {}
        for arm in exp["arms"]:
            mine = [e for e in evs if arm_of[e["video"]] == arm]
            due = [e for e in mine if not (e["state"] == PENDING and "not reached" in e["reason"])]
            ready = [e for e in due if e["state"] == READY]
            views = [store.number(e["metrics"]["views"]) for e in ready]
            arms[arm] = {"assigned": len(mine), "due": len(due), "ready": len(ready),
                         "median_views": median(views) if views else None,
                         "logs": [math.log10(v + 1) for v in views]}
        control = arms[exp["control"]]
        comparisons, state = {}, "provisional"
        complete = all(a["due"] == 0 or (a["due"] - a["ready"]) / a["due"] <= MAX_PENDING_SHARE
                       for a in arms.values())
        enough = all(a["ready"] >= exp["min_per_arm"] for a in arms.values())
        for arm, data in arms.items():
            if arm == exp["control"]:
                continue
            comparisons[arm] = analyze.compare(data["logs"], control["logs"])
        winner = None
        if complete and enough:
            decided = [(arm, c) for arm, c in comparisons.items()
                       if c.get("verdict") in ("better", "worse")]
            better = [arm for arm, c in decided if c["verdict"] == "better"]
            if decided:
                state = "supported"
                winner = (max(better, key=lambda a: comparisons[a]["lift"]) if better
                          else exp["control"])
            elif all(a["ready"] >= exp["max_per_arm"] for a in arms.values()):
                state = "inconclusive"
        if not enough:
            reason = f"needs {exp['min_per_arm']} judged videos per arm"
        elif not complete:
            reason = "too many results still pending: no verdict on incomplete data"
        else:
            reason = ""
        out["/".join([platform, source, str(checkpoint)])] = {
            "state": state, "winner": winner, "complete": complete, "reason": reason,
            "arms": {a: {k: v for k, v in d.items() if k != "logs"} for a, d in arms.items()},
            "comparisons": comparisons}
    return out


def update(channel: str, evaluations: list, now, root=None) -> list[dict]:
    """Judge every running experiment; end it when every platform group is
    decided (supported or inconclusive). Results are kept for good."""

    experiments = load(channel, root)
    for exp in experiments:
        if exp["status"] != "running":
            continue
        results = judge(exp, evaluations)
        if results != exp.get("results"):
            exp["results"] = results
            _event(channel, "result", exp, now, root, results={
                g: {"state": r["state"], "winner": r["winner"]} for g, r in results.items()})
        if results and all(r["state"] in ("supported", "inconclusive") for r in results.values()):
            exp["status"] = ("concluded" if any(r["state"] == "supported" for r in results.values())
                             else "inconclusive")
            exp["ended"] = store.iso(now)
            _event(channel, "ended", exp, now, root, status=exp["status"])
    _save(channel, experiments, root)
    return experiments


def ensure_observational(channel: str, evaluations: list, now, root=None) -> dict | None:
    """Shadow mode: follow the opening styles the writer already rotates."""

    if any(e["status"] == "running" and e["format"] == "short" for e in load(channel, root)):
        return None
    styles = {}
    for ev in evaluations:
        if ev["format"] == "short" and ev.get("traits", {}).get("hook_style"):
            styles[ev["traits"]["hook_style"]] = styles.get(ev["traits"]["hook_style"], 0) + 1
    arms = [s for s, _ in sorted(styles.items(), key=lambda kv: -kv[1])][:4]
    if len(arms) < 2:
        return None
    first = min((e.get("published_at") or "" for e in evaluations), default="")
    exp = create(channel, "hook_style", arms, now, design="observational", root=root)
    if first and exp["created"] > first:
        # Observing what already happened is fine: start from the earliest video.
        experiments = load(channel, root)
        for x in experiments:
            if x["id"] == exp["id"]:
                x["created"] = first
        _save(channel, experiments, root)
        exp["created"] = first
    return exp

"""
Analysis: judge each video at fixed ages, on each platform separately,
against the same channel's own history on that platform.

    evaluation  one video x platform x source x checkpoint (age 2 and 7 days
                for Shorts, 7 and 28 for long videos). "ready" only when the
                views for that age actually arrived: from a measurement taken
                between N and N + TOLERANCE days, or YouTube Analytics' final
                window for exactly that age. Reaching the age is not enough.
    group       platform + source + format + checkpoint. Numbers are only
                ever compared inside one group: TikTok views are never set
                against YouTube views, Data API counts never against
                Analytics windows.
    lift        how a video did against the median of the group's previous
                BASELINE videos (log views), so a growing channel's newer
                videos aren't credited just for being newer.
    traits      topic, opening style, title shape, length, time slot,
                thumbnail... A trait value only counts as better or worse
                with at least MIN_GROUP videos on each side, a Mann-Whitney
                p below P_VALUE, a lift of at least MIN_LIFT, and the same
                answer with its single most extreme video removed (so one
                viral video can't make a rule).
"""

import math
import re
from statistics import median

from soven.learning import collect, store
from soven.learning.store import INSUFFICIENT, PENDING, READY, UNAVAILABLE

BASELINE = 30
MIN_BASELINE = 6
MIN_GROUP = 5
MIN_LIFT = 0.15
P_VALUE = 0.10
TRAITS = ("angle", "hook_style", "title_pattern", "length", "slot", "thumbnail",
          "cta", "structure", "voice")
TRAIT_LABELS = {"angle": "Topic / format", "hook_style": "Opening style",
                "title_pattern": "Title shape", "length": "Length", "slot": "Publish time (UTC)",
                "thumbnail": "Thumbnail", "cta": "Call to action", "structure": "Script structure",
                "voice": "Narrator"}


# ---------- traits ----------

def title_pattern(title: str) -> str:
    title = (title or "").strip()
    if not title:
        return ""
    if title.endswith("?") or re.match(r"(?i)^(why|how|what|who|when|where|is|can|do|does)\b", title):
        return "question"
    if re.search(r"\d", title):
        return "number"
    if ":" in title:
        return "name: claim"
    return "statement"


def length_bucket(seconds, fmt: str) -> str:
    if not seconds:
        return ""
    if fmt == "long":
        return "under 8 min" if seconds < 480 else "8-12 min" if seconds < 720 else "12 min+"
    return "under 45s" if seconds < 45 else "45-60s" if seconds < 60 else "60s+"


def slot(published_at: str) -> str:
    moment = store.parse_time(published_at)
    if not moment:
        return ""
    hour = moment.hour
    return "00-08" if hour < 8 else "08-14" if hour < 14 else "14-20" if hour < 20 else "20-24"


def traits_of(video: dict, published_at: str = "", seconds=None) -> dict:
    out = {
        "angle": video.get("angle") or video.get("kind") or "",
        "hook_style": video.get("hook_style") or "",
        "title_pattern": title_pattern(video.get("title", "")),
        "length": length_bucket(video.get("seconds") or seconds, video.get("format", "short")),
        "slot": slot(published_at),
    }
    if video.get("format") == "long" and "thumbnail" in video:
        out["thumbnail"] = "custom" if video.get("thumbnail") else "automatic"
    if video.get("voice"):
        out["voice"] = video["voice"]  # Eren or the backup: kept apart in the analysis
    for key in ("cta", "structure"):
        if video.get(key):
            out[key] = video[key]
    for key, arm in (video.get("experiments") or {}).items():
        out[f"exp:{key}"] = arm
    return {k: v for k, v in out.items() if v}


# ---------- evaluations ----------

def _latest_published(snaps: list) -> str:
    platform_times = [s["published_at"] for s in snaps
                      if s.get("published_source") == "platform" and s.get("published_at")]
    times = platform_times or [s["published_at"] for s in snaps if s.get("published_at")]
    return max(times) if times else ""


def evaluate_one(video, platform, source, checkpoint, snaps, now) -> dict:
    published_at = _latest_published(snaps)
    published = store.parse_time(published_at)
    age_now = collect.age_days(published, now)
    base = {"video": video["id"], "channel": video["channel"], "format": video["format"],
            "platform": platform, "source": source, "checkpoint": checkpoint,
            "published_at": published_at}

    def result(state, reason, snap=None):
        out = {**base, "state": state, "reason": reason}
        if snap:
            out.update(measured_at=snap["measured_at"], age_days=snap["age_days"],
                       metrics=snap["metrics"])
            if snap.get("window"):
                out["window"] = snap["window"]
        return out

    if age_now is None:
        return result(INSUFFICIENT, "publication time unknown")
    if age_now < 0:
        return result(PENDING, f"not live yet (scheduled for {published_at[:16].replace('T', ' ')} "
                               "UTC): checkpoint not reached")
    if age_now < checkpoint:
        return result(PENDING, f"{checkpoint}-day checkpoint not reached (age {age_now:.1f} days)")

    if source == "youtube_analytics":
        found = [s for s in snaps if s.get("checkpoint") == checkpoint]
        if not found:
            return result(PENDING, "YouTube Analytics window for this age isn't final yet")
        snap = found[-1]
    else:
        tolerance = collect.TOLERANCE.get(checkpoint, 2.0)
        inside = sorted((s for s in snaps if s.get("age_days") is not None
                         and checkpoint <= s["age_days"] <= checkpoint + tolerance),
                        key=lambda s: s["age_days"])
        usable = [s for s in inside if s["metrics"].get("views", {}).get("state") == READY]
        if usable:
            snap = usable[0]
        elif inside:
            snap = inside[-1]
        elif age_now <= checkpoint + tolerance:
            return result(PENDING, f"waiting for a measurement between {checkpoint} and "
                                   f"{checkpoint + tolerance:g} days")
        else:
            return result(INSUFFICIENT, f"no measurement between {checkpoint} and "
                                        f"{checkpoint + tolerance:g} days old (a missed night "
                                        "or late data): not judged at this age")
    views = snap["metrics"].get("views", {})
    if views.get("state") == READY:
        return result(READY, "", snap)
    return result(views.get("state", PENDING), views.get("reason", ""), snap)


def evaluate(channel: str, snapshots: list, videos: list, now) -> list[dict]:
    by_key = {}
    for snap in snapshots:
        if snap.get("channel") != channel:
            continue  # never cross channels
        by_key.setdefault((snap["video"], snap["platform"], snap["source"]), []).append(snap)
    seconds = {s["video"]: s.get("seconds") for s in snapshots if s.get("seconds")}
    evaluations = []
    for video in videos:
        for (vid, platform, source), snaps in sorted(by_key.items()):
            if vid != video["id"]:
                continue
            for checkpoint in collect.CHECKPOINTS.get(video["format"], ()):
                ev = evaluate_one(video, platform, source, checkpoint, snaps, now)
                ev["traits"] = traits_of(video, ev.get("published_at", ""), seconds.get(vid))
                ev["title"] = video.get("title", "")
                ev["hook"] = video.get("hook", "")
                evaluations.append(ev)
    add_lifts(evaluations)
    return evaluations


def group_key(ev: dict) -> tuple:
    return (ev["platform"], ev["source"], ev["format"], ev["checkpoint"])


def _log(views) -> float:
    return math.log10(max(0, views) + 1)


def add_lifts(evaluations: list) -> None:
    """Each ready video's views against the median of the same group's
    previous BASELINE ready videos (by publication time)."""

    groups = {}
    for ev in evaluations:
        if ev["state"] == READY:
            groups.setdefault(group_key(ev), []).append(ev)
    for evs in groups.values():
        evs.sort(key=lambda e: e.get("published_at", ""))
        for index, ev in enumerate(evs):
            before = evs[max(0, index - BASELINE):index]
            if len(before) < MIN_BASELINE:
                ev["lift"] = {"state": INSUFFICIENT,
                              "reason": f"only {len(before)} earlier videos to compare with"}
                continue
            base = median(_log(store.number(e["metrics"]["views"])) for e in before)
            rel = _log(store.number(ev["metrics"]["views"])) - base
            ev["lift"] = {"state": READY, "value": round(10 ** rel - 1, 3), "log": round(rel, 4),
                          "baseline_views": round(10 ** base - 1), "baseline_n": len(before)}
            ret = store.number(ev["metrics"].get("retention_pct", {}))
            prior = [store.number(e["metrics"].get("retention_pct", {})) for e in before]
            prior = [p for p in prior if p is not None]
            if ret is not None and len(prior) >= MIN_BASELINE:
                ev["lift"]["retention_points"] = round(ret - median(prior), 1)


# ---------- statistics ----------

def mann_whitney_p(a: list, b: list) -> float:
    """Two-sided p of a Mann-Whitney U test (normal approximation, ties
    corrected). Small samples are guarded by MIN_GROUP before this is used."""

    n1, n2 = len(a), len(b)
    if not n1 or not n2:
        return 1.0
    pooled = sorted([(x, 0) for x in a] + [(x, 1) for x in b])
    ranks, ties, i = [0.0] * len(pooled), 0.0, 0
    while i < len(pooled):
        j = i
        while j + 1 < len(pooled) and pooled[j + 1][0] == pooled[i][0]:
            j += 1
        rank = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[k] = rank
        size = j - i + 1
        ties += size ** 3 - size
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(ranks, pooled) if g == 0)
    u = r1 - n1 * (n1 + 1) / 2
    n = n1 + n2
    sigma = math.sqrt(n1 * n2 / 12 * ((n + 1) - ties / (n * (n - 1))))
    if sigma == 0:
        return 1.0
    z = (abs(u - n1 * n2 / 2) - 0.5) / sigma
    return round(max(0.0, min(1.0, math.erfc(max(z, 0) / math.sqrt(2)))), 4)


def compare(group: list, rest: list) -> dict:
    """Is `group` (log lifts) different from `rest`? With the guards above."""

    if len(group) < MIN_GROUP or len(rest) < MIN_GROUP:
        return {"state": INSUFFICIENT, "n": len(group), "rest_n": len(rest),
                "reason": f"needs {MIN_GROUP}+ videos on each side"}
    diff = median(group) - median(rest)
    lift = 10 ** diff - 1
    p = mann_whitney_p(group, rest)
    # Robust: the same answer without the single most extreme video.
    trimmed = sorted(group)[:-1] if diff > 0 else sorted(group)[1:]
    lift_trimmed = 10 ** (median(trimmed) - median(rest)) - 1
    robust = (lift_trimmed > MIN_LIFT / 2) if diff > 0 else (lift_trimmed < -MIN_LIFT / 2)
    if abs(lift) >= MIN_LIFT and p < P_VALUE and robust:
        verdict = "better" if lift > 0 else "worse"
    else:
        verdict = "no clear difference"
    return {"state": READY, "n": len(group), "rest_n": len(rest), "lift": round(lift, 3),
            "lift_without_extreme": round(lift_trimmed, 3), "p": p, "robust": robust,
            "verdict": verdict}


def trait_effects(evaluations: list, key: tuple) -> dict:
    """{trait: {value: compare(...) + retention}} for one group, using each
    video's lift (videos without a baseline yet are left out)."""

    evs = [e for e in evaluations if group_key(e) == key and e["state"] == READY
           and e.get("lift", {}).get("state") == READY]
    out = {}
    names = sorted({t for e in evs for t in e["traits"]} | set(TRAITS))
    for trait in names:
        values = {}
        for e in evs:
            if e["traits"].get(trait):
                values.setdefault(e["traits"][trait], []).append(e)
        if len(values) < 2:
            continue
        out[trait] = {}
        for val, members in values.items():
            rest = [e["lift"]["log"] for e in evs if e["traits"].get(trait)
                    and e["traits"][trait] != val]
            result = compare([e["lift"]["log"] for e in members], rest)
            points = [e["lift"].get("retention_points") for e in members
                      if e["lift"].get("retention_points") is not None]
            if len(points) >= MIN_GROUP:
                result["retention_points"] = round(median(points), 1)
            result["videos"] = sorted(e["video"] for e in members)
            out[trait][val] = result
    return out


def groups(evaluations: list) -> list[tuple]:
    return sorted({group_key(e) for e in evaluations})


def counts(evaluations: list, key: tuple) -> dict:
    out = {s: 0 for s in store.STATES}
    for e in evaluations:
        if group_key(e) == key:
            out[e["state"]] = out.get(e["state"], 0) + 1
    return out


__all__ = ["evaluate", "trait_effects", "compare", "mann_whitney_p", "groups", "counts",
           "UNAVAILABLE"]

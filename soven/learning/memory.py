"""
Memory: what a channel has learned, kept for good.

    learning.json           the current picture (rebuilt each run)
    learning-history.jsonl  every version of it, appended, never erased
    briefs.jsonl            every version of the writer's brief, with the
                            evidence behind each line
    lessons.jsonl           Claude's reading of WHY videos did well or badly,
                            written only when new judged videos arrived,
                            each with its evidence

Shadow mode: the brief is written but production doesn't read it
(production_brief() returns ""); in active mode the script prompts get it.
"""

import hashlib
import json

from soven import learning
from soven.learning import analyze, store
from soven.learning.store import READY

SUMMARY_MODEL = "claude-sonnet-5-5"
MIN_NEW_FOR_SUMMARY = 3


def _hash(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:10]


def _short(ev: dict) -> dict:
    return {"video": ev["video"], "title": ev.get("title", ""), "hook": ev.get("hook", ""),
            "views": store.number(ev["metrics"]["views"]),
            "retention_pct": store.number(ev["metrics"].get("retention_pct", {})),
            "lift": ev.get("lift", {}).get("value"), "published_at": ev.get("published_at"),
            "traits": ev.get("traits", {})}


def build(channel: str, evaluations: list, now) -> dict:
    groups = []
    for key in analyze.groups(evaluations):
        platform, source, fmt, checkpoint = key
        ready = [e for e in evaluations if analyze.group_key(e) == key and e["state"] == READY]
        views = [store.number(e["metrics"]["views"]) for e in ready]
        retention = [store.number(e["metrics"].get("retention_pct", {})) for e in ready]
        retention = [r for r in retention if r is not None]
        lifted = sorted((e for e in ready if e.get("lift", {}).get("state") == READY),
                        key=lambda e: e["lift"]["value"], reverse=True)
        ranked = lifted or sorted(ready, key=lambda e: store.number(e["metrics"]["views"]),
                                  reverse=True)
        groups.append({
            "platform": platform, "source": source, "format": fmt, "checkpoint": checkpoint,
            "counts": analyze.counts(evaluations, key),
            "median_views": sorted(views)[len(views) // 2] if views else None,
            "median_retention_pct": sorted(retention)[len(retention) // 2] if retention else None,
            "traits": analyze.trait_effects(evaluations, key),
            "best": [_short(e) for e in ranked[:3]],
            "worst": [_short(e) for e in ranked[-3:][::-1]] if len(ranked) > 3 else [],
            "ranked_by": "lift vs the channel's earlier videos" if lifted else "views (no baseline yet)",
        })
    body = {"channel": channel, "name": store.CHANNELS[channel]["name"], "groups": groups}
    return {**body, "version": f"{now:%Y-%m-%d}-{_hash(body)}", "updated": store.iso(now),
            "mode": learning.mode()}


def save(channel: str, data: dict, root=None) -> bool:
    """Write learning.json and append to the history when it changed."""

    folder = store.folder(channel, root)
    history = folder / "learning-history.jsonl"
    old = store.read_json(folder / "learning.json")
    store.write_json(folder / "learning.json", data)
    if old.get("version", "").split("-")[-1] == data["version"].split("-")[-1]:
        return False
    store.append_jsonl(history, data)
    return True


# ---------- the writer's brief ----------

def _pct(x) -> str:
    return f"{x * 100:+.0f}%"


def brief_lines(data: dict) -> tuple[list, list, list]:
    """(supported, provisional, evidence) lines; supported = passed every
    evidence guard in analyze.compare; provisional = a large difference that
    hasn't (yet) got enough evidence. Each platform stays separate."""

    supported, provisional, evidence = [], [], []
    for group in data.get("groups", []):
        where = (f"{group['platform']} {group['format']}s at {group['checkpoint']} days "
                 f"({group['source'].replace('_', ' ')})")
        for trait, values in group.get("traits", {}).items():
            label = analyze.TRAIT_LABELS.get(trait, trait).lower()
            for val, result in values.items():
                if result.get("state") != READY:
                    continue
                text = (f"{where}: {label} \"{val}\" got {_pct(result['lift'])} views vs the "
                        f"channel's other videos (n={result['n']} vs {result['rest_n']}, "
                        f"p={result['p']})")
                if result.get("retention_points") is not None:
                    text += f", retention {result['retention_points']:+.1f} points"
                ref = {"group": [group["platform"], group["source"], group["format"],
                                 group["checkpoint"]], "trait": trait, "value": val,
                       **{k: result[k] for k in ("lift", "n", "rest_n", "p", "verdict")},
                       "videos": result.get("videos", [])}
                if result["verdict"] in ("better", "worse"):
                    supported.append(text)
                    evidence.append(ref)
                elif abs(result["lift"]) >= analyze.MIN_LIFT:
                    provisional.append(text + " - not yet supported, keep testing")
    return supported, provisional, evidence


def make_brief(channel: str, data: dict) -> dict:
    supported, provisional, evidence = brief_lines(data)
    name = store.CHANNELS[channel]["name"]
    parts = [f"WHAT {name.upper()}'S OWN RESULTS SHOW (use it to choose topics, openings, "
             "titles, length, pacing, scenes and thumbnails; make NEW variations of what "
             "works, never copies of past scripts or videos):"]
    parts += [f"- {line}" for line in supported] or ["- Nothing has enough evidence yet."]
    if provisional:
        parts += ["Early signs only (not rules):"] + [f"- {line}" for line in provisional[:6]]
    text = "\n".join(parts)
    return {"text": text, "evidence": evidence, "learning_version": data["version"]}


def save_brief(channel: str, brief: dict, now, root=None) -> dict:
    folder = store.folder(channel, root)
    history = store.read_jsonl(folder / "briefs.jsonl")
    if history and history[-1]["text"] == brief["text"]:
        return history[-1]
    record = {**brief, "version": f"brief-{now:%Y-%m-%d}-{_hash(brief['text'])}",
              "created": store.iso(now), "mode": learning.mode()}
    store.append_jsonl(folder / "briefs.jsonl", record)
    return record


def current_brief(channel: str, root=None) -> dict:
    rows = store.read_jsonl(store.folder(channel, root) / "briefs.jsonl")
    return rows[-1] if rows else {}


def production_brief(channel: str, root=None) -> str:
    """What the script writer is given. Empty in shadow mode."""

    if learning.mode() != learning.ACTIVE:
        return ""
    try:
        return current_brief(channel, root).get("text", "")
    except Exception:
        return ""


# ---------- lessons (Claude), only on new evidence ----------

def new_ready(channel: str, evaluations: list, root=None) -> list:
    state = store.read_json(store.folder(channel, root) / "state.json")
    seen = set(state.get("summarized", []))
    return [e for e in evaluations if e["state"] == READY
            and f"{e['video']}|{e['platform']}|{e['source']}|{e['checkpoint']}" not in seen]


def summarize(channel: str, evaluations: list, data: dict, now, ask=None, root=None) -> int:
    """Ask Claude why the best beat the worst, per platform, only when at
    least MIN_NEW_FOR_SUMMARY new videos were judged. Returns lessons added."""

    fresh = new_ready(channel, evaluations, root)
    if len(fresh) < MIN_NEW_FOR_SUMMARY:
        return 0
    lines = []
    for group in data["groups"]:
        if not group["best"] or not group["worst"]:
            continue
        lines.append(f"{group['platform'].upper()} {group['format']}s at {group['checkpoint']} "
                     f"days ({group['ranked_by']}):")
        for label, rows in (("Best", group["best"]), ("Worst", group["worst"])):
            for r in rows:
                lines.append(f"  {label}: \"{r['title']}\" hook \"{r['hook']}\" views={r['views']} "
                             f"retention={r['retention_pct']} lift={r['lift']} traits={r['traits']}")
    if not lines:
        return 0
    prompt = (f"These are {store.CHANNELS[channel]['name']}'s own results, one platform at a "
              "time (never compare numbers across platforms). Give at most 4 short lessons "
              "about why the best videos beat the worst ones, each naming the platform and "
              "citing the videos. Say when the evidence is thin. One lesson per line, "
              "starting with '- '.\n\n" + "\n".join(lines))
    ask = ask or _ask_claude
    try:
        reply = ask(prompt)
    except Exception:
        return 0
    lessons = [line[2:].strip() for line in str(reply).splitlines() if line.startswith("- ")][:4]
    folder = store.folder(channel, root)
    store.append_jsonl(folder / "lessons.jsonl", [
        {"date": store.iso(now), "text": text, "learning_version": data["version"],
         "evidence": [f"{e['platform']}:{e['video']}@{e['checkpoint']}d" for e in fresh][:40],
         "mode": learning.mode()} for text in lessons])
    state = store.read_json(folder / "state.json")
    state["summarized"] = sorted(set(state.get("summarized", [])) | {
        f"{e['video']}|{e['platform']}|{e['source']}|{e['checkpoint']}" for e in fresh})
    store.write_json(folder / "state.json", state)
    return len(lessons)


def _ask_claude(prompt: str) -> str:
    from anthropic import Anthropic
    from soven import usage
    from soven.settings import settings

    if not settings.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY not set")
    client = Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=120.0, max_retries=2)
    response = client.messages.create(model=SUMMARY_MODEL, max_tokens=800,
                                      messages=[{"role": "user", "content": prompt}])
    usage.record_claude(response, purpose="learning_summary")
    return "".join(b.text for b in response.content if getattr(b, "type", "") == "text")

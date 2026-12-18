"""
Decisions: what the learning proposes to change, with its evidence, and
how to undo it.

Only content settings can ever change (ALLOWED). Publishing volume,
schedule, the Eren voice, branding, spending, monetization and deleting
videos are refused here in every mode (GuardrailError), so no learning
result can touch them.

    settings.json           the current learned settings (production reads
                            them only in active mode: production_settings())
    settings-history.jsonl  every version of settings.json
    decisions.jsonl         every decision event, append-only:
                            proposed -> applied -> reverted

Shadow mode: decisions are only PROPOSED. A proposal is applied when you
approve it (python -m soven.learning approve <channel> <id>) or, once you
switch LEARNING_MODE to active, automatically. Any applied decision can be
undone: python -m soven.learning rollback <channel> <id>.
"""

import hashlib

from soven import learning
from soven.learning import store

ALLOWED_PREFIXES = ("prefer_angle:", "prefer_hook_style:", "prefer_title_pattern:",
                    "prefer_length:", "prefer_thumbnail:", "prefer_cta:", "prefer_structure:")
FORBIDDEN = ("volume", "schedule", "voice", "brand", "monetiz", "spend", "plan", "delete",
             "publish_hours", "long_days", "daily_max", "daily_min", "channel_name")
TRAIT_KEYS = {"angle", "hook_style", "title_pattern", "length", "thumbnail", "cta", "structure"}
BETTER, WORSE = 1.3, 0.7


class GuardrailError(ValueError):
    pass


def check_key(key: str) -> None:
    name = key.split(":", 1)[0].lower()
    if any(word in name for word in FORBIDDEN) or not key.startswith(ALLOWED_PREFIXES):
        raise GuardrailError(f"the learning system may not change '{key}'")


def _paths(channel, root):
    folder = store.folder(channel, root)
    return folder / "settings.json", folder / "settings-history.jsonl", folder / "decisions.jsonl"


def settings(channel: str, root=None) -> dict:
    return store.read_json(_paths(channel, root)[0])


def production_settings(channel: str, root=None) -> dict:
    """The learned settings production uses: none in shadow mode."""

    return settings(channel, root) if learning.mode() == learning.ACTIVE else {}


def _write_settings(channel, values, reason, now, root):
    paths = _paths(channel, root)
    store.write_json(paths[0], values)
    store.append_jsonl(paths[1], {"at": store.iso(now), "settings": values, "reason": reason})


def all_decisions(channel: str, root=None) -> dict:
    """{id: current state}, folded from the event log."""

    out = {}
    for event in store.read_jsonl(_paths(channel, root)[2]):
        if event["event"] == "proposed":
            out[event["id"]] = {**event, "status": "proposed", "events": [event["event"]]}
        elif event["id"] in out:
            out[event["id"]]["status"] = event["event"]
            out[event["id"]]["events"].append(event["event"])
    return out


def propose(channel: str, key: str, after, evidence: list, now, why: str,
            learning_version: str = "", brief_version: str = "", root=None) -> dict | None:
    check_key(key)
    before = settings(channel, root).get(key, 1.0)
    for decision in all_decisions(channel, root).values():
        if decision["key"] == key and decision["after"] == after and \
                decision["status"] in ("proposed", "applied"):
            return None  # already proposed or in force
    if before == after:
        return None
    record = {"event": "proposed", "at": store.iso(now), "channel": channel, "key": key,
              "before": before, "after": after, "why": why, "evidence": evidence,
              "learning_version": learning_version, "brief_version": brief_version,
              "mode": learning.mode()}
    record["id"] = "d-" + hashlib.sha256(
        f"{channel}{key}{after}{record['at']}".encode()).hexdigest()[:8]
    store.append_jsonl(_paths(channel, root)[2], record)
    return record


def apply(channel: str, decision_id: str, now, by: str = "auto", root=None) -> dict:
    """Put a proposed decision in force. Automatic only in active mode;
    by="user" is your explicit approval."""

    decision = all_decisions(channel, root).get(decision_id)
    if not decision:
        raise KeyError(f"no decision {decision_id} for {channel}")
    check_key(decision["key"])
    if by != "user" and learning.mode() != learning.ACTIVE:
        raise GuardrailError("shadow mode: decisions apply only when you approve them")
    if decision["status"] != "proposed":
        raise GuardrailError(f"{decision_id} is {decision['status']}, not proposed")
    values = settings(channel, root)
    values[decision["key"]] = decision["after"]
    _write_settings(channel, values, f"applied {decision_id} ({by})", now, root)
    store.append_jsonl(_paths(channel, root)[2], {"event": "applied", "id": decision_id,
                                                  "at": store.iso(now), "by": by})
    return {**decision, "status": "applied"}


def rollback(channel: str, decision_id: str, now, root=None) -> dict:
    """Undo an applied decision: the setting goes back to its value before."""

    decision = all_decisions(channel, root).get(decision_id)
    if not decision:
        raise KeyError(f"no decision {decision_id} for {channel}")
    if decision["status"] != "applied":
        raise GuardrailError(f"{decision_id} is {decision['status']}: nothing to undo")
    values = settings(channel, root)
    if decision["before"] == 1.0:
        values.pop(decision["key"], None)
    else:
        values[decision["key"]] = decision["before"]
    _write_settings(channel, values, f"rolled back {decision_id}", now, root)
    store.append_jsonl(_paths(channel, root)[2], {"event": "reverted", "id": decision_id,
                                                  "at": store.iso(now)})
    return {**decision, "status": "reverted"}


def from_evidence(channel: str, evidence: list, now, learning_version: str = "",
                  brief_version: str = "", root=None) -> list[dict]:
    """Proposals from supported findings. A finding contradicted on another
    platform (better there, worse here) is held back, not averaged."""

    by_target = {}
    for ref in evidence:
        if ref["trait"] in TRAIT_KEYS and ref["verdict"] in ("better", "worse"):
            by_target.setdefault((ref["trait"], ref["value"]), []).append(ref)
    made = []
    for (trait, val), refs in sorted(by_target.items()):
        verdicts = {r["verdict"] for r in refs}
        if len(verdicts) > 1:
            continue  # platforms disagree: no change
        after = BETTER if "better" in verdicts else WORSE
        where = ", ".join(f"{r['group'][0]} {r['lift'] * 100:+.0f}% (n={r['n']}, p={r['p']})"
                          for r in refs)
        record = propose(channel, f"prefer_{trait}:{val}", after, refs, now,
                         f"{trait} \"{val}\" {'beat' if after > 1 else 'trailed'} the channel's "
                         f"other videos: {where}", learning_version, brief_version, root)
        if record:
            made.append(record)
    if learning.mode() == learning.ACTIVE:
        for record in made:
            apply(channel, record["id"], now, by="auto", root=root)
    return made

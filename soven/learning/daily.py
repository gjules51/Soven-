"""
The daily learning review, both channels, one after the other. Neither
channel's data is ever read while the other is processed.

    collect -> evaluate -> learning.json (+ history) -> brief (versioned)
    -> experiments -> proposed decisions -> lessons (only on new evidence)
    -> report + progress -> dashboard -> run log -> alert if needed

A platform whose collection failed today contributes no conclusions and
no decisions today. Exit code 1 when a channel's review crashed, so the
workflow (and GitHub's own failure email) shows it.
"""

import os
import sys

from soven import learning, usage
from soven.learning import (analyze, collect, decisions, experiments, memory, report, runs,
                            store)

ESSENTIAL = ("buffer", "youtube_data")


def connections(channel: str) -> dict:
    """Read-only connections for one channel. Never the publishing login."""

    info = store.CHANNELS[channel]
    out = {"buffer": None, "youtube_api_key": (os.getenv("YOUTUBE_API_KEY") or "").strip(),
           "analytics": None, "analytics_error": ""}
    key = os.getenv(info["buffer_env"])
    if key:
        from soven.content.buffer_poster import BufferPoster
        out["buffer"] = BufferPoster(api_key=key)
    try:
        from soven.content.youtube_stats import analytics_service
        out["analytics"] = analytics_service(info["youtube_prefix"], read_only_only=True)
    except Exception as error:
        out["analytics_error"] = (f"read-only stats login not connected "
                                  f"({info['youtube_prefix']}YOUTUBE_STATS_REFRESH_TOKEN): "
                                  f"{str(error)[:120]}")
    return out


def review_channel(channel: str, now, conn: dict, root=None, project_root=None,
                   ask=None) -> dict:
    folder = store.folder(channel, root)
    collected = collect.collect(channel, now=now, buffer=conn.get("buffer"),
                                youtube_api_key=conn.get("youtube_api_key", ""),
                                analytics=conn.get("analytics"),
                                analytics_error=conn.get("analytics_error", ""),
                                root=root, project_root=project_root,
                                session=conn.get("session"))
    status = collected["platforms"]
    failed_sources = {src for src, s in status.items() if s["state"] == "failed"}
    videos = store.videos(channel, project_root)
    snapshots = store.read_jsonl(folder / "snapshots.jsonl")
    evaluations = analyze.evaluate(channel, snapshots, videos, now)
    store.write_json(folder / "evaluations.json", evaluations)

    data = memory.build(channel, evaluations, now)
    memory.save(channel, data, root)
    brief = memory.save_brief(channel, memory.make_brief(channel, data), now, root)
    if learning.mode() == learning.SHADOW:
        experiments.ensure_observational(channel, evaluations, now, root)
    exps = experiments.update(channel, evaluations, now, root)
    usable = [ref for ref in brief.get("evidence", []) if ref["group"][1] not in failed_sources]
    proposals = decisions.from_evidence(channel, usable, now, data["version"],
                                        brief.get("version", ""), root)
    lessons = 0
    if not failed_sources and (ask or os.getenv("ANTHROPIC_API_KEY")):
        lessons = memory.summarize(channel, evaluations, data, now, ask=ask, root=root)
    progress = report.progress_rows(channel, evaluations, now, folder)
    open_proposals = [d for d in decisions.all_decisions(channel, root).values()
                      if d["status"] == "proposed"]

    alerts = []
    for src in ESSENTIAL:
        if status.get(src, {}).get("state") in ("failed", "not_configured"):
            alerts.append(f"{store.CHANNELS[channel]['name']}: {src.replace('_', ' ')} "
                          f"{status[src]['state'].replace('_', ' ')} ({status[src]['detail']})")
    if status.get("youtube_analytics", {}).get("state") in ("failed", "not_configured"):
        alerts.append(f"{store.CHANNELS[channel]['name']}: YouTube watch time and retention "
                      f"can't be collected ({status['youtube_analytics']['detail'][:160]})")
    if channel == "lost-sheep":
        try:
            from soven.studio import lost_sheep_experiment
            lost_sheep_experiment.report(videos, evaluations, now, folder / "content-experiment.md")
        except Exception as error:  # never costs the channel its review
            alerts.append(f"Lost Sheep Vision: the content experiment report failed ({error})")
    report.channel_report(channel, now, status, evaluations, data, brief, exps, proposals,
                          lessons, alerts, root)
    return {"status": status, "alerts": alerts, "progress": progress, "experiments": exps,
            "proposals": open_proposals,
            "judged": sum(1 for e in evaluations if e["state"] == store.READY),
            "learning_version": data["version"], "brief_version": brief.get("version")}


def run(channels=None, now=None, trigger="schedule", root=None, project_root=None,
        conns=None, ask=None, clock=store.now_utc) -> dict:
    now = now or clock()
    usage.reset()
    started = runs.start(trigger, now, root)
    missed, recovery = runs.health(now, started["run_id"], root)
    summaries, alerts, crashed = {}, [], 0
    for channel in channels or list(store.CHANNELS):
        try:
            conn = (conns or {}).get(channel) or connections(channel)
            summaries[channel] = review_channel(channel, now, conn, root, project_root, ask)
            alerts += summaries[channel]["alerts"]
        except Exception as error:
            crashed += 1
            summaries[channel] = {"error": f"{type(error).__name__}: {str(error)[:300]}"}
            alerts.append(f"{store.CHANNELS[channel]['name']}: the learning review crashed "
                          f"({summaries[channel]['error']})")
    if missed:
        alerts.append(f"Missed nights (no finished review): {', '.join(missed)}")
    status = ("failed" if crashed == len(summaries) else
              "partial" if crashed or alerts else "ok")
    finished = runs.finish(started, clock(), status,
                           {c: {k: v for k, v in s.items() if k in ("status", "error", "judged",
                                                                     "learning_version",
                                                                     "brief_version")}
                            for c, s in summaries.items()},
                           alerts, recovery, usage.calls(), usage.claude_calls(), root)
    report.dashboard(summaries, finished, now, root)
    runs.write_alert(alerts, now, root)
    return finished


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    channels = [a for a in argv if a in store.CHANNELS] or None
    trigger = os.getenv("GITHUB_EVENT_NAME") or "manual"
    finished = run(channels, trigger=trigger)
    print(f"Learning review ({learning.mode()} mode): {finished['status']}")
    for channel, info in finished["channels"].items():
        if info.get("error"):
            print(f"  {channel}: CRASHED {info['error']}")
            continue
        print(f"  {channel}: {info.get('judged', 0)} judged; " + "; ".join(
            f"{k} {v['state']}" for k, v in sorted(info.get("status", {}).items())))
    for alert in finished["alerts"]:
        print(f"  ALERT: {alert}")
    return 1 if finished["status"] == "failed" or any(
        i.get("error") for i in finished["channels"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())

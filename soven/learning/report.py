"""
Reports: a daily report per channel and one dashboard of both.

    stats/learning/<channel>/report.md   newest day first, 30 days kept
    stats/learning/<channel>/progress.jsonl
                                         the success measures, per platform,
                                         recorded every day (never erased)
    stats/learning/dashboard.md          both brands side by side; each
                                         section reads only its own channel

When a platform's data could not be collected, its section says so and
draws no conclusions from it: a failed collection never shows up as a
quiet day.
"""

from datetime import timedelta
from pathlib import Path
from statistics import median

from soven import learning
from soven.learning import analyze, store
from soven.learning.store import READY

DAYS_KEPT = 30
FAILED = ("failed", "not_configured")
SOURCE_OF = {"buffer": "buffer", "youtube_data": "youtube_data",
             "youtube_analytics": "youtube_analytics"}


def _fmt(metric, digits=0, suffix=""):
    if not isinstance(metric, dict):
        return "-"
    if metric.get("state") != READY:
        return {"pending": "pending", "unavailable": "n/a",
                "insufficient_data": "too few"}.get(metric.get("state"), "-")
    v = metric["value"]
    return (f"{v:,.{digits}f}" if isinstance(v, float) else f"{v:,}") + suffix


def _group_label(g) -> str:
    return (f"{g['platform']} {g['format']}s, {g['checkpoint']} days "
            f"({g['source'].replace('_', ' ')})")


def progress_rows(channel: str, evaluations: list, now, folder: Path) -> list[dict]:
    """Medians of the last 14 days of judged videos vs the 14 before, per group."""

    rows = []
    cut = store.iso(now - timedelta(days=14))
    cut2 = store.iso(now - timedelta(days=28))
    for key in analyze.groups(evaluations):
        evs = [e for e in evaluations if analyze.group_key(e) == key and e["state"] == READY]
        row = {"date": store.iso(now), "platform": key[0], "source": key[1], "format": key[2],
               "checkpoint": key[3]}
        for metric in ("views", "retention_pct", "avg_watch_seconds", "subscribers_gained",
                       "shares", "saves", "watch_hours", "followers_gained"):
            for label, lo, hi in (("recent", cut, "9999"), ("before", cut2, cut)):
                vals = [store.number(e["metrics"].get(metric, {})) for e in evs
                        if lo <= e.get("published_at", "") < hi]
                vals = [v for v in vals if v is not None]
                row[f"{metric}_{label}"] = round(median(vals), 2) if vals else None
                row[f"{metric}_{label}_n"] = len(vals)
        rows.append(row)
    milestone = store.read_json(store.PROJECT_ROOT / "stats" / channel / "youtube.json")
    for row in rows:
        row["subscribers"] = milestone.get("subscribers")
        row["watch_hours_365"] = milestone.get("watch_hours_365")
    store.append_jsonl(folder / "progress.jsonl", rows)
    return rows


def _trend(row, metric) -> str:
    new, old = row.get(f"{metric}_recent"), row.get(f"{metric}_before")
    if new is None:
        return "-"
    if old is None or row.get(f"{metric}_before_n", 0) < 3 or row.get(f"{metric}_recent_n", 0) < 3:
        return f"{new:,.0f} (too few to compare)"
    change = (new - old) / old * 100 if old else 0
    return f"{new:,.0f} ({change:+.0f}% vs prior 14 days)"


def channel_report(channel: str, now, status: dict, evaluations: list, data: dict,
                   brief: dict, exps: list, proposals: list, lessons: int, alerts: list,
                   root=None) -> str:
    folder = store.folder(channel, root)
    name = store.CHANNELS[channel]["name"]
    failed = {src for src, s in status.items() if s["state"] in FAILED}
    day = (now - timedelta(hours=12)).date()
    lines = [f"## {now:%Y-%m-%d} ({learning.mode()} mode, {now:%H:%M} UTC)", ""]
    if failed:
        lines += ["**Data problems today - no conclusions are drawn from these:**", ""]
        lines += [f"- {src.replace('_', ' ')}: {status[src]['state'].replace('_', ' ')} "
                  f"({status[src]['detail']})" for src in sorted(failed)] + [""]

    # 1. Videos published
    published = sorted({e["video"]: e for e in evaluations
                        if (e.get("published_at") or "")[:10] == day.isoformat()}.values(),
                       key=lambda e: e.get("published_at", ""))
    lines += [f"### 1. Videos published ({day.isoformat()})", ""]
    if published:
        for e in published:
            platforms = sorted({x["platform"] for x in evaluations if x["video"] == e["video"]})
            lines.append(f"- {e.get('title') or e['video']} ({', '.join(platforms)})")
    else:
        lines.append("- None recorded for this day.")
    lines.append("")

    # 2. Performance of each video (newly judged, plus recent states)
    # One line per video and platform: its latest judged age, else its next one.
    latest = {}
    for e in evaluations:
        if e.get("published_at", "") < store.iso(now - timedelta(days=9)):
            continue
        key = (e["video"], e["platform"], e["source"])
        best = latest.get(key)
        rank = (e["state"] == READY, e["checkpoint"] if e["state"] == READY else -e["checkpoint"])
        if best is None or rank > best[0]:
            latest[key] = (rank, e)
    recent = [e for _, e in latest.values()]
    lines += ["### 2. Performance of each video", "",
              "Judged only at fixed ages (Shorts 2 and 7 days, long videos 7 and 28). Each "
              "platform is compared only with itself.", "",
              "| Video | Platform (source) | Age | State | Views | % watched | Likes | Shares | "
              "Saves | Subs | vs usual |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in sorted(recent, key=lambda e: (e.get("published_at", ""), e["platform"]), reverse=True)[:60]:
        m = e.get("metrics", {})
        lift = e.get("lift", {})
        vs = (f"{lift['value'] * 100:+.0f}%" if lift.get("state") == READY else
              "too few" if lift else "-")
        state = e["state"].replace("_", " ")
        if e["state"] != READY and e.get("reason"):
            state += f": {e['reason'][:60]}"
        title = (e.get("title") or e["video"]).replace("|", "/")[:50]
        lines.append(f"| {title} | {e['platform']} ({e['source'].replace('_', ' ')}) | "
                     f"{e['checkpoint']}d | {state} | {_fmt(m.get('views'))} | "
                     f"{_fmt(m.get('retention_pct'), 1, '%')} | {_fmt(m.get('likes'))} | "
                     f"{_fmt(m.get('shares'))} | {_fmt(m.get('saves'))} | "
                     f"{_fmt(m.get('subscribers_gained'))} | {vs} |")
    lines.append("")

    # 3 and 4. Best and worst, per platform
    for number, label, key in (("3", "Best-performing", "best"), ("4", "Worst-performing", "worst")):
        lines += [f"### {number}. {label} videos (per platform)", ""]
        shown = False
        for g in data.get("groups", []):
            if g["source"] in failed or not g[key]:
                continue
            top = g[key][0]
            lines.append(f"- **{_group_label(g)}:** \"{top['title']}\" - {top['views']:,} views"
                         + (f", {top['lift'] * 100:+.0f}% vs usual" if top.get("lift") is not None
                            else "") + f" (ranked by {g['ranked_by']})")
            shown = True
        if not shown:
            lines.append("- Not enough judged videos yet.")
        lines.append("")

    # 5. What SOVEN learned
    supported = [ln[2:] for ln in brief.get("text", "").splitlines()
                 if ln.startswith("- ") and "Nothing has enough" not in ln
                 and "not yet supported" not in ln]
    lines += ["### 5. What SOVEN learned", ""]
    lines += [f"- {s}" for s in supported] or ["- No finding has enough evidence yet "
                                               f"(needs {analyze.MIN_GROUP}+ judged videos per "
                                               "side, p < 0.10, and to survive removing the most "
                                               "extreme video)."]
    if lessons:
        lines.append(f"- {lessons} new written lesson(s) in lessons.jsonl (Claude, from today's "
                     "new results).")
    lines += ["", f"Brief version {brief.get('version', '-')} "
              f"({'used by production' if learning.mode() == learning.ACTIVE else 'shadow: not used by production'}).", ""]

    # 6. What should change
    lines += ["### 6. What should change", ""]
    if proposals:
        verb = "applied" if learning.mode() == learning.ACTIVE else "proposed, waiting for your approval"
        lines += [f"- `{p['id']}` ({verb}): {p['why']}" for p in proposals]
    else:
        lines.append("- No new change proposed today.")
    lines.append("")

    # 7. What should remain unchanged
    lines += ["### 7. What should remain unchanged", ""]
    steady = []
    for g in data.get("groups", []):
        for trait, values in g.get("traits", {}).items():
            for val, r in values.items():
                if r.get("verdict") == "no clear difference" and r.get("n", 0) >= analyze.MIN_GROUP:
                    steady.append(f"{_group_label(g)}: {analyze.TRAIT_LABELS.get(trait, trait).lower()} "
                                  f"\"{val}\" (n={r['n']}): no clear difference, so no reason to change it")
    lines += [f"- {s}" for s in steady[:8]] or ["- Keep the current approach: nothing has shown "
                                                "a supported reason to change yet."]
    lines.append("")

    # 8. Recommendations for the next cycle
    lines += ["### 8. Recommendations for the next publishing cycle", ""]
    for exp in exps:
        if exp["status"] != "running":
            continue
        lines.append(f"- Experiment `{exp['id']}` ({exp['design']}) on {exp['variable']}: "
                     f"{', '.join(exp['arms'])}.")
        for group, r in exp.get("results", {}).items():
            arms = ", ".join(f"{a} {d['ready']} judged" for a, d in r["arms"].items())
            lines.append(f"    - {group}: {r['state']}" + (f", winner {r['winner']}" if r['winner'] else "")
                         + (f" ({r['reason']})" if r.get("reason") else "") + f"; {arms}")
    provisional = [ln[2:] for ln in brief.get("text", "").splitlines() if "not yet supported" in ln]
    lines += [f"- Watch: {p}" for p in provisional[:4]]
    lines += [f"- Fix: {a}" for a in alerts]
    if lines[-1] == "":
        lines.append("- Keep publishing as planned; the next judgments arrive as videos reach 2 days.")
    lines.append("")

    # Data quality
    lines += ["### Data quality", "",
              "| Platform (source) | Ready | Pending | Unavailable | Too little data |",
              "|---|---|---|---|---|"]
    for key in analyze.groups(evaluations):
        c = analyze.counts(evaluations, key)
        lines.append(f"| {key[0]} {key[2]}s at {key[3]}d ({key[1].replace('_', ' ')}) | "
                     f"{c['ready']} | {c['pending']} | {c['unavailable']} | {c['insufficient_data']} |")
    lines += ["", "Collection: " + "; ".join(f"{k.replace('_', ' ')} {v['state']} ({v['detail']})"
                                             for k, v in sorted(status.items())), ""]

    path = folder / "report.md"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    sections = [s for s in old.split("\n## ")[1:] if not s.startswith(f"{now:%Y-%m-%d}")]
    header = [f"# {name}: daily learning report", "",
              "Newest first. Each platform is judged on its own; missing data is shown as "
              "pending or n/a, never as zero (soven/learning).", ""]
    path.write_text("\n".join(header) + "\n" + "\n".join(lines).rstrip() + "\n"
                    + "".join("\n## " + s for s in sections[:DAYS_KEPT - 1]), encoding="utf-8")
    return str(path)


def dashboard(summaries: dict, run: dict, now, root=None) -> Path:
    """summaries = {channel: {"status", "progress", "experiments", "proposals"}}."""

    lines = ["# SOVEN learning dashboard", "",
             f"Updated {now:%Y-%m-%d %H:%M} UTC, {learning.mode()} mode. Last run: "
             f"{run.get('status', '?')}. Each brand is shown on its own; numbers are never "
             "added up across brands or platforms.", ""]
    for channel, s in summaries.items():
        lines += [f"## {store.CHANNELS[channel]['name']}", ""]
        if s.get("error"):
            lines += [f"**The review failed for this channel: {s['error']}**", ""]
            continue
        lines += ["| Platform (source) | Judged at | Median views, last 14 days | "
                  "% watched | Subs gained | Shares |", "|---|---|---|---|---|---|"]
        for row in s.get("progress", []):
            lines.append(f"| {row['platform']} {row['format']}s ({row['source'].replace('_', ' ')}) | "
                         f"{row['checkpoint']} days | {_trend(row, 'views')} | "
                         f"{_trend(row, 'retention_pct')} | {_trend(row, 'subscribers_gained')} | "
                         f"{_trend(row, 'shares')} |")
        if not s.get("progress"):
            lines.append("| - | - | no judged videos yet | - | - | - |")
        first = (s.get("progress") or [{}])[0]
        if first.get("subscribers") is not None or first.get("watch_hours_365") is not None:
            lines += ["", f"YouTube: {first.get('subscribers') or '?'} subscribers, "
                      f"{first.get('watch_hours_365') or '?'} watch hours in 365 days "
                      f"(Partner Program progress: stats/{channel}/youtube.md)."]
        running = [e for e in s.get("experiments", []) if e["status"] == "running"]
        lines += ["", f"Experiments running: {len(running)}; open proposals: "
                  f"{len(s.get('proposals', []))}; data: " + ", ".join(
                      f"{k.replace('_', ' ')} {v['state']}" for k, v in sorted(s.get("status", {}).items())), ""]
    path = Path(root or store.ROOT) / "dashboard.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path

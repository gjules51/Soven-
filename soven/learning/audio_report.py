"""
How music, mood, art style, length and category line up with what viewers did.
Run by hand; it only reads:

    python -m soven.learning.audio_report [out.md]

Each platform and source is judged on its own. A number that isn't in yet is
left out, never counted as zero. These are patterns, not causes.
"""

import json
import sys
from pathlib import Path
from statistics import median

from soven.content import audio, performance
from soven.learning import analyze, store

METRICS = (("avg_watch_seconds", "Avg view (s)"), ("retention_pct", "% viewed"),
           ("likes", "Likes"), ("shares", "Shares"),
           ("subscribers_gained", "Subs gained"))
GROUPS = (("Music mood", "mood"), ("Music style", "style"), ("Track", "track"),
          ("Art style", "art"), ("Video length", "length"),
          ("Content category", "category"))
CHECKPOINTS = (2, 7)          # days after posting
FEW = 5                       # fewer videos than this: too few to read anything


def style_of(track: str) -> str:
    if track.startswith("Ambient - "):
        return "ambient (generated)"
    if track.startswith("Bach"):
        return "organ"
    return "chant / choir" if track else ""


def traits(video: dict, known: dict) -> dict:
    track = video.get("music") or ""
    seconds = video.get("seconds") or 0
    return {"track": track, "style": style_of(track),
            "mood": known.get(track, {}).get("mood", ""),   # the track's mood
            "art": video.get("art") or "",
            "length": analyze.length_bucket(seconds, "short") if seconds else "",
            "category": video.get("angle") or ""}


def rows(videos: list, evaluations: list, known: dict) -> list:
    by_id = {v["id"]: v for v in videos}
    out = []
    for ev in evaluations:
        video = by_id.get(ev.get("video"))
        if not video or ev.get("format") != "short" or ev.get("checkpoint") not in CHECKPOINTS:
            continue
        metrics = ev.get("metrics") or {}
        values = {key: metrics[key]["value"] for key, _ in METRICS
                  if store.ready(metrics.get(key, {}))}
        if values:
            out.append({"view": (ev["platform"], ev.get("source", ""), ev["checkpoint"]),
                        "values": values, **traits(video, known)})
    return out


def report(videos: list, evaluations: list, known: dict) -> str:
    data = rows(videos, evaluations, known)
    recorded = sum(1 for v in videos if v.get("music"))
    lines = ["# Music and style against viewer response", "",
             f"Videos with a recorded track: {recorded} of {len(videos)}.",
             f"Medians. (n) = videos with that number. * = under {FEW}: too few to read.",
             "Mood is the chosen track's mood.", ""]
    for view in sorted({r["view"] for r in data}):
        here = [r for r in data if r["view"] == view]
        lines += [f"## {view[0]} ({view[1]}), day {view[2]}", ""]
        for title, key in GROUPS:
            names = sorted({r[key] for r in here if r[key]})
            if not names:
                lines += [f"### {title}: not recorded on these videos yet", ""]
                continue
            lines += [f"### {title}", "",
                      "| | " + " | ".join(label for _, label in METRICS) + " |",
                      "|---" * (len(METRICS) + 1) + "|"]
            for name in names:
                cells = []
                for metric, _ in METRICS:
                    found = [r["values"][metric] for r in here
                             if r[key] == name and metric in r["values"]]
                    cells.append(f"{median(found):g} ({len(found)}{'*' if len(found) < FEW else ''})"
                                 if found else "n/a")
                lines.append(f"| {name} | " + " | ".join(cells) + " |")
            lines.append("")
    if not data:
        lines.append("No measured videos yet.")
    return "\n".join(lines) + "\n"


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    videos = [json.loads(l) for l in
              Path(performance.HISTORY).read_text(encoding="utf-8").splitlines() if l.strip()]
    path = Path(store.folder("lost-sheep")) / "evaluations.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    text = report(videos, saved if isinstance(saved, list) else saved.get("evaluations", []),
                  audio.catalog())
    if args:
        Path(args[0]).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

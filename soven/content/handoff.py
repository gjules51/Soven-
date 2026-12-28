"""
A package for posting one video by hand with a trending sound added inside the
app. Nothing is posted, scheduled, held back or changed by this.

    python -m soven.content.handoff --picture p.png --voice v.mp3 \\
        --package script.json --platform tiktok --out folder

It makes a video with the narration and no music, and a sheet naming the sound.
"""

import argparse
import json
from pathlib import Path

from soven.content import audio
from soven.content.video_builder import SHORT, build_video
from soven.content.visuals import Visual

NEEDED = ("track", "platform", "url", "evidence", "found")


def latest_trend(platform: str, path=audio.TRENDS) -> dict | None:
    found = [t for t in audio.trends(path) if t.get("platform") == platform]
    return max(found, key=lambda t: t.get("found", "")) if found else None


def sheet(trend: dict, script: dict, video_name: str) -> str:
    missing = [k for k in NEEDED if not trend.get(k)]
    if missing:
        raise ValueError(f"The trend entry lacks: {', '.join(missing)}")
    tags = " ".join(f"#{t}" for t in script.get("tags") or [])
    return "\n".join([
        f"# Post by hand: {script.get('title', '(no title)')}", "",
        f"Video (narration only, no music): {video_name}", "",
        "## Sound to add inside the app",
        f"- Sound: {trend['track']}",
        f"- Artist: {trend.get('artist') or 'not stated by the source'}",
        f"- Platform: {trend['platform']}",
        f"- Source: {trend['url']}",
        f"- Trend evidence: {trend['evidence']}",
        f"- Found on: {trend['found']}", "",
        "## Before you post",
        "- Open the source and check it says what is written above.",
        "- Use the sound only if the app offers it for your account (business",
        "  accounts are limited to the commercial library).",
        "- Keep the sound quiet enough that the narration is clear.",
        "- Post it only if this video is not already posted on that app.", "",
        "## Caption", script.get("description", ""), tags, ""])


def build(picture, voice_audio, script: dict, trend: dict, out, narration="",
          words=None, layout=SHORT) -> Path:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"{trend.get('platform', 'video')}-voice-only.mp4"
    text = sheet(trend, script, name)          # refuse before rendering
    build_video(voice_audio, [Visual(Path(picture), "image", "", scene=True)],
                narration, out / name, layout, out / "work", music=None, words=words)
    (out / f"{trend['platform']}-handoff.md").write_text(text, encoding="utf-8")
    return out / name


def main(argv=None):
    parser = argparse.ArgumentParser(description="Voice-only video for posting by hand")
    for name in ("picture", "voice", "package", "platform", "out"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    script = package.get("script", package)
    trend = latest_trend(args.platform)
    if not trend:
        print(f"No sourced trend is recorded for {args.platform}.")
        return 1
    spoken = f"{script.get('hook', '')} {script.get('narration', '')}".strip()
    print(build(args.picture, args.voice, script, trend, args.out, narration=spoken))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

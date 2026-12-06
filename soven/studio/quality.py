"""
Checks on a finished video file, shared by both channels' quality agents.
Uses ffprobe/ffmpeg (already needed to make the videos).
"""

import json
import re
import subprocess
from pathlib import Path

MAX_BYTES = 250 * 1024 * 1024   # under every platform's upload limit
QUIET_DB = -45.0                 # mean loudness below this = no real sound
MAX_BLACK_SHARE = 0.4            # more of the video black than this = broken


def probe(path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-300:] or "ffprobe failed")
    return json.loads(result.stdout)


def loudness_and_black(path) -> tuple[float | None, float]:
    """Mean loudness (dB) and seconds of black picture."""

    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-vf", "blackdetect=d=0.5:pix_th=0.08", "-af", "volumedetect",
         "-f", "null", "-"], capture_output=True, text=True)
    text = result.stderr
    volume = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", text)
    mean = None
    if volume:
        mean = float("-inf") if volume.group(1) == "-inf" else float(volume.group(1))
    black = sum(float(d) for d in re.findall(r"black_duration:([\d.]+)", text))
    return mean, black


def video_problems(path, width: int, height: int, min_seconds: float,
                   max_seconds: float, probe_fn=probe,
                   measure_fn=loudness_and_black) -> list[str]:
    """Everything wrong with a finished video ([] = fine)."""

    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return ["The video file is missing or empty."]
    problems = []
    if path.stat().st_size > MAX_BYTES:
        problems.append(f"File too big ({path.stat().st_size // 2**20} MB).")
    try:
        info = probe_fn(path)
    except Exception as error:
        return problems + [f"Video can't be read: {error}"]
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        problems.append("No picture in the file.")
    elif (video.get("width"), video.get("height")) != (width, height):
        problems.append(f"Wrong size {video.get('width')}x{video.get('height')} "
                        f"(should be {width}x{height}).")
    if not any(s.get("codec_type") == "audio" for s in streams):
        problems.append("No sound in the file.")
    seconds = float((info.get("format") or {}).get("duration") or 0)
    if not min_seconds <= seconds <= max_seconds:
        problems.append(f"Length {seconds:.0f}s is outside {min_seconds:.0f}-{max_seconds:.0f}s.")
    if problems:
        return problems
    try:
        mean, black = measure_fn(path)
    except Exception:
        return problems
    if mean is not None and mean < QUIET_DB:
        problems.append(f"Almost silent (average {mean:.0f} dB).")
    if seconds and black / seconds > MAX_BLACK_SHARE:
        problems.append(f"{black / seconds:.0%} of the video is black.")
    return problems

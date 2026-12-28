"""
Measures what each track in music/ sounds like under a Short (its first 35 s,
with the same slow-and-echo effect SOVEN applies). Numbers only: it can't tell
whether a track is moving or fits a story. Needs ffmpeg.

    python tools/measure_music.py [out.md]
"""

import array
import math
import subprocess
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from soven.content import audio, music  # noqa: E402

RATE, SECONDS = 8000, 35


def samples(track) -> array.array:
    effect = "" if music.made_as_is(track) else music.HEAVENLY
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(track), "-af", f"aresample=44100,{effect}anull",
         "-t", str(SECONDS), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
        capture_output=True, check=True).stdout
    return array.array("h", raw[:len(raw) // 2 * 2])


def levels(data, window: float) -> list:
    size = int(RATE * window)
    return [10 * math.log10(sum(x * x for x in data[i:i + size]) / size / 32768 ** 2 + 1e-10)
            for i in range(0, len(data) - size + 1, size)]


def measure(data) -> dict:
    seconds = levels(data, 1.0)
    typical = median(seconds)
    body = sorted(seconds[2:])
    short = levels(data, 0.1)
    onsets = sum(1 for a, b in zip(short, short[1:]) if b - a > 4)
    crossings = sum(1 for a, b in zip(data, data[1:]) if (a < 0) != (b < 0))
    return {
        "range_db": body[int(len(body) * 0.95)] - body[int(len(body) * 0.10)],
        "jump_db": max((b - a for a, b in zip(seconds[2:], seconds[3:])), default=0.0),
        "start_db": median(seconds[:3]) - typical,
        "attacks": onsets * 60 / (len(data) / RATE),
        "brightness": crossings * RATE / 2 / len(data),
    }


def flags(found: dict, mood: str) -> list:
    out = []
    if found["start_db"] < -10:
        out.append("very quiet first seconds")
    if found["jump_db"] > 8:
        out.append("sudden rise")
    if found["range_db"] > 14:
        out.append("large swells")
    if mood in ("tender", "solemn") and found["attacks"] > 40:
        out.append(f"busy for a {mood} track")
    return out


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    known = audio.catalog()
    lines = ["# Music measurements (first 35 seconds)", "",
             "Range: loud minus quiet. Jump: biggest rise in one second. Start: first",
             "3 s against the typical level. Attacks: sharp new sounds a minute.",
             "Brightness: rough pitch of the sound in Hz. Flags are prompts to listen.", "",
             "| Track | Mood | Range dB | Jump dB | Start dB | Attacks/min | Brightness | Flags |",
             "|---|---|---|---|---|---|---|---|"]
    for track in music.tracks():
        found = measure(samples(track))
        mood = known.get(track.name, {}).get("mood", "")
        lines.append(f"| {track.stem} | {mood} | {found['range_db']:.0f} | {found['jump_db']:.0f} "
                     f"| {found['start_db']:+.0f} | {found['attacks']:.0f} "
                     f"| {found['brightness']:.0f} | {', '.join(flags(found, mood)) or '-'} |")
    text = "\n".join(lines) + "\n"
    if args:
        Path(args[0]).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

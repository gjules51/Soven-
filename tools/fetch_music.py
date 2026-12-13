"""Download the tracks listed in music/tracks.txt (Lost Sheep) and
music/<channel>/tracks.txt (each other channel's own music) that aren't
there yet. Each list downloads into its own folder.

A line may end with a fourth part, a credit line (CC BY tracks): it is
saved next to the track as <name>.txt so it lands in the video description.

Waits and retries when the site says "too many requests" (HTTP 429).
Usage: python tools/fetch_music.py
"""

import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MUSIC = Path(__file__).resolve().parent.parent / "music"
HEADERS = {"User-Agent": "SovenMusicFetch/1.0 (https://github.com/gjules51/Soven-)"}


def entries(list_file=MUSIC / "tracks.txt"):
    for line in list_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            parts = [part.strip() for part in line.split("|")]
            name, url = parts[0], parts[2]
            credit = parts[3] if len(parts) > 3 else ""
            yield name, url, credit


def download(url, tries=6):
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            return urllib.request.urlopen(request, timeout=180).read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == tries - 1:
                raise
            time.sleep(30 * (attempt + 1))


def lists():
    yield MUSIC / "tracks.txt"
    yield from sorted(MUSIC.glob("*/tracks.txt"))


def main():
    failed = 0
    for list_file in lists():
        for name, url, credit in entries(list_file):
            out = list_file.parent / name
            note = out.with_suffix(".txt")
            if credit and not note.exists():
                note.write_text(credit + "\n")
            if out.exists():
                continue
            try:
                out.write_bytes(download(url))
                print(f"got  {out.relative_to(MUSIC)} ({out.stat().st_size // 1024} KB)", flush=True)
            except Exception as error:
                failed += 1
                print(f"FAIL {name}: {error}", flush=True)
            time.sleep(5)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

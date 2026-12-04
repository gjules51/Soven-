"""Download the tracks listed in music/tracks.txt that aren't there yet.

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
            name, _license, url = (part.strip() for part in line.split("|"))
            yield name, url


def download(url, tries=6):
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            return urllib.request.urlopen(request, timeout=180).read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == tries - 1:
                raise
            time.sleep(30 * (attempt + 1))


def main():
    failed = 0
    for name, url in entries():
        out = MUSIC / name
        if out.exists():
            continue
        try:
            out.write_bytes(download(url))
            print(f"got  {name} ({out.stat().st_size // 1024} KB)", flush=True)
        except Exception as error:
            failed += 1
            print(f"FAIL {name}: {error}", flush=True)
        time.sleep(5)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

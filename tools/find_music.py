"""Search Openverse for free background music and add it to a channel's
tracks.txt, ready for tools/fetch_music.py to download.

Only CC0, public domain and CC BY music is taken (safe on a monetized
channel). CC BY tracks get their credit line saved with them.

Usage:
    python tools/find_music.py "calm piano" --channel averageklips --count 3
    python tools/find_music.py "choir chant" --channel lost-sheep --dry-run

--channel lost-sheep uses music/tracks.txt; any other name uses
music/<channel>/tracks.txt (created if missing).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from soven.content import openverse  # noqa: E402

MUSIC = Path(__file__).resolve().parent.parent / "music"

HEADER = """# Free tracks for this channel. One per line:
#   file name | license | download link | credit (only for CC BY)
# Run the "Fetch music" workflow on GitHub after adding a line.
"""


def list_file(channel: str) -> Path:
    if channel in ("", "lost-sheep", "lostsheep"):
        return MUSIC / "tracks.txt"
    return MUSIC / channel / "tracks.txt"


def known(path: Path) -> set:
    """Names and links already in the list, so nothing is added twice."""

    if not path.exists():
        return set()
    seen = set()
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            parts = [p.strip() for p in line.split("|")]
            seen.update(parts[:1] + parts[2:3])
    return seen


def line_for(track: dict) -> str:
    parts = [track["name"], track["license"], track["url"]]
    if track["credit"]:
        parts.append(track["credit"].replace("|", "/"))
    return " | ".join(parts)


def main(argv=None, search=openverse.search_music):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("query")
    parser.add_argument("--channel", default="averageklips")
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would be added, change nothing")
    args = parser.parse_args(argv)

    path = list_file(args.channel)
    seen = known(path)
    found = [t for t in search(args.query, limit=args.count * 3)
             if t["name"] not in seen and t["url"] not in seen][: args.count]

    if not found:
        print("No new tracks found. Try other words.")
        return 1

    lines = [line_for(t) for t in found]
    for line in lines:
        print(("would add  " if args.dry_run else "added  ") + line)

    if not args.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = path.read_text() if path.exists() else HEADER
        if not text.endswith("\n"):
            text += "\n"
        path.write_text(text + "\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

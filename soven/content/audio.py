"""
SOVEN audio intelligence

    catalog   music/catalog.json: for each track its mood, where it came from
              and whether it is cleared on each platform
    pick      a track that fits the script's mood; without a catalog or a
              match, the old rotation (soven.content.music.pick_track)
    trends    a dated log of sounds reported as rising, each with the web page
              it came from. They are ideas for a person to add inside the app:
              a trending song is never mixed into a video file.

    python -m soven.content.audio research          (uses paid web search)
    python -m soven.content.audio search "choir"
"""

import json
import re
import sys
from datetime import date as date_type
from pathlib import Path

from soven.content.music import MUSIC_DIR, music_volume, pick_track, tracks

CATALOG = "catalog.json"
TRENDS = Path(__file__).resolve().parents[2] / "stats" / "research" / "audio-trends.jsonl"
MOODS = ("solemn", "tender", "hopeful", "majestic")
PLATFORMS = ("youtube", "instagram", "tiktok", "facebook")
CLEARED = ("yes", "plan")   # "plan": rests on a paid plan's commercial terms


def catalog(folder=MUSIC_DIR) -> dict:
    """{file name: entry}. Empty when the folder has no catalog."""

    path = Path(folder) / CATALOG
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cleared(entry: dict) -> bool:
    """One video file goes everywhere, so a track must be cleared everywhere."""

    return all(entry.get("platforms", {}).get(p) in CLEARED for p in PLATFORMS)


def pick(video_id: str, mood: str = "", folder=MUSIC_DIR):
    """The same video always gets the same track; the day's videos of one
    mood take different ones."""

    known = catalog(folder)
    mood = (mood or "").strip().lower()
    fits = [t for t in tracks(folder)
            if known.get(t.name, {}).get("mood") == mood and cleared(known[t.name])]
    if not fits or music_volume() <= 0:
        return pick_track(video_id, folder)
    day, _, slot = video_id.rpartition("-")
    try:
        start = date_type.fromisoformat(day[:10]).toordinal()
    except ValueError:
        start = 0
    return fits[(start + (int(slot) if slot.isdigit() else 0)) % len(fits)]


# ---------- trends ----------

QUESTION = """Search the web for music and sounds that are gaining traction right
now on TikTok, Instagram Reels and YouTube Shorts for Christian, philosophy,
storytelling, motivational and cinematic animation videos. Prefer ones still
rising over ones that already peaked. Today is {today}.
Reply with ONLY a JSON list. Each item: {{"track": "", "artist": "",
"platform": "tiktok|instagram|youtube", "evidence": "what the page says",
"url": "the page you read it on"}}. Include only what a page you found states.
Give no numbers the page does not give. An empty list is a good answer."""


def checked_trends(text: str, links: list, today: str) -> list:
    """Keeps only entries that name a page the search actually returned."""

    match = re.search(r"\[.*\]", text or "", re.DOTALL)
    try:
        items = json.loads(match.group(0)) if match else []
    except ValueError:
        return []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        row = {k: str(item.get(k) or "").strip()[:300]
               for k in ("track", "artist", "platform", "evidence", "url")}
        row["platform"] = row["platform"].lower()
        if (row["track"] and row["evidence"] and row["url"] in links
                and row["platform"] in PLATFORMS):
            out.append({"found": today, **row})
    return out


def trends(path=TRENDS) -> list:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def search(word: str, path=TRENDS) -> list:
    word = word.lower()
    return [t for t in trends(path)
            if any(word in str(v).lower() for v in t.values())]


def research(ask=None, path=TRENDS, today="") -> list:
    """One day's trend search; adds what has a source to the log. The log's
    dated entries are each sound's history."""

    today = today or date_type.today().isoformat()
    if ask is None:
        from soven.web import ClaudeWebSearch
        ask = ClaudeWebSearch().ask
    found = ask(QUESTION.format(today=today))
    seen = {(t["found"], t["platform"], t["track"].lower()) for t in trends(path)}
    new = [t for t in checked_trends(found.text, found.links, today)
           if (t["found"], t["platform"], t["track"].lower()) not in seen]
    if new:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            for row in new:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return new


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    rows = (research() if args[:1] == ["research"]
            else search(args[1]) if args[:1] == ["search"] and len(args) > 1
            else None)
    if rows is None:
        print(__doc__)
        return 1
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    print(f"{len(rows)} result(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

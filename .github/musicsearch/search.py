"""One-time, read-only: list free ambient tracks."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soven.content import openverse

for query in ("ambient pad", "ambient drone meditation", "sacred ambient", "calm atmospheric", "ethereal ambient"):
    try:
        for t in openverse.search_music(query, limit=5):
            print("TRACK", query, "|", t["name"], "|", t["license"], "|", t["url"], "|", t.get("credit", ""), "|", t.get("duration", ""), t.get("source", ""))
    except Exception as error:
        print("TRACK failed", query, type(error).__name__)

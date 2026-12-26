import sys, tempfile, shutil, json
from datetime import datetime, date, timezone
from pathlib import Path
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from types import SimpleNamespace as N
from soven.content import performance
from soven.content.buffer_poster import BufferPoster
from soven.content.youtube_uploader import YouTubeUploader, build_metadata
from soven.content.video_builder import media_duration
from soven.studio import core, lost_sheep as ls, lost_sheep_repair as rp

def off(*a, **k): raise SystemExit("posting is switched off")
tube, buffer = YouTubeUploader(), BufferPoster()
tube.service                                      # signs in
buffer.post = off
rp.PER_DAY = 2
ask = buffer.graphql
def only_questions(query, variables=None):
    assert "mutation" not in query
    return ask(query, variables)
buffer.graphql = only_questions
def pretend(path, package, privacy, publish_at):
    body = build_metadata(package, privacy=privacy, publish_at=publish_at)
    print("WOULD UPLOAD", package["id"], publish_at, Path(path).stat().st_size, Path(path).read_bytes()[4:8],
          body["status"]["privacyStatus"], body["snippet"]["title"], len(body["snippet"]["description"]))
    return "pretend-" + package["id"]
tube.upload = pretend
tmp = Path(tempfile.mkdtemp()); shutil.copytree(root / "stats", tmp / "stats")
history, longs = tmp / "stats/videos.jsonl", tmp / "stats/lost-sheep/long-videos.jsonl"
ls.LONG_HISTORY = longs
pub = ls.LostSheepPublisher("lost-sheep", tube, buffer, limits=N(cap=lambda *a: 6))
pub.extras = lambda *a: None
day = datetime.now(timezone.utc).date()
before = history.read_bytes()
found = rp.check(pub, day, history, longs)
print("CHECK", {k: v for k, v in found.items() if k != "uploads"}, "history untouched:", history.read_bytes() == before)
def plan(target):
    p = core.Plan("lost-sheep", day, target, 0, 0, "", "post", False, [], {}, extra={"long_day": False})
    p.journal = core.Journal("lost-sheep", tmp / "ops", echo=print)
    return p
there = rp.youtube_videos(tube.service, "")
uploads = tube.service.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
print("LISTED", len(there), "YouTube counts", tube.service.playlistItems().list(part="id", playlistId=uploads, maxResults=1).execute().get("pageInfo"), "long unknown:", sum(v["long"] is None for v in there))
missed = performance.load_history(rp.missed_file(history))
todo = rp.waiting(performance.load_history(history), missed, day.isoformat())
print("ROOM today with 5 still to make:", rp.youtube_room(plan(5), performance.load_history(history), performance.load_history(longs), 6, there), "| in all:", len(there), "| waiting:", len(todo))
for v, w, post in todo:
    text = ask(rp.FILE, {"id": post})["post"]["text"].partition(rp.TAGS)
    assert text[1] and rp.key(text[0]) == rp.key(v["title"]), v["id"]
print("every waiting Short's words match Buffer's post; private or other uploads with these titles:",
      [(v["title"], v["live"]) for v in there if rp.key(v["title"]) in {rp.key(t[0]["title"]) for t in todo}])
print("SENT", rp.retry(pub, plan(0), lambda: "", history, longs))
print("SENT again", rp.retry(pub, plan(0), lambda: "", history, longs))
print(performance.repairs_file(history).read_text())

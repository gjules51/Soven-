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
print("CHECK", {k: v for k, v in found.items()}, "history untouched:", history.read_bytes() == before)
def plan(target):
    p = core.Plan("lost-sheep", day, target, 0, 0, "", "post", False, [], {}, extra={"long_day": False})
    p.journal = core.Journal("lost-sheep", tmp / "ops", echo=print)
    return p
print("ROOM on a normal day", rp.youtube_room(plan(0), [{"date": day.isoformat(), "youtube_id": str(i)} for i in range(5)], [], 6))
print("SENT", rp.retry(pub, plan(5), history, longs))
print("SENT again", rp.retry(pub, plan(5), history, longs))
print("left:", len(rp.waiting(performance.load_history(history), buffer.services(), performance.load_history(rp.missed_file(history)))))

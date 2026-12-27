"""One-time: post an already-public Short to the Facebook Page only."""
import sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soven.content.buffer_poster import BufferPoster
from soven.studio import lost_sheep_repair as rp

SOURCE = "6b30e1467ef1858d8508396b"  # TikTok post of 2026-12-27-short-1

buffer = BufferPoster(services="facebook")
assert buffer.services() == {"facebook"}, "Facebook isn't connected"
post = buffer.graphql(rp.FILE, {"id": SOURCE})["post"]
title = post["text"].partition(rp.TAGS)[0]
since = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT00:00:00Z")
there = [p for p in rp.buffer_posts(buffer, since) if rp.key(p["title"]) == rp.key(title)]
if there:
    post_id = there[0]["id"]
    print("already on Facebook, not posting again")
else:
    files = [a["source"] for a in post["assets"] if a["mimeType"].startswith("video/")]
    assert len(files) == 1
    with tempfile.TemporaryDirectory() as folder:
        path = rp.download(files[0], Path(folder) / "short.mp4")
        post_id = buffer.post(path, {"format": "short", "title": title, "script": {}},
                              caption=post["text"])["facebook"]
print("TITLE", title)
print("POST", post_id)
for _ in range(30):
    state = buffer.post_status(post_id)
    if state["status"] in ("sent", "error"):
        break
    time.sleep(10)
print("STATUS", state["status"], state.get("externalLink") or "",
      (state.get("error") or {}).get("message", ""))

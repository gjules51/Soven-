"""
Lost Sheep: what was really posted, and the platforms that were missed.

check() runs before the day's videos are made. It asks Buffer and YouTube
what they have from the last days and adds what the history lacks, so a run
that stopped between posting and saving is not posted again.

retry() runs after them. A Short that one platform didn't take is sent to
that platform again, with the file Buffer still keeps, a few a day and never
above YouTube's daily limit. It asks the platform first whether it already
has the Short, and doesn't send it when that can't be answered.

    stats/lost-sheep/missed.jsonl   the texts of Shorts a platform didn't take
    stats/lost-sheep/repairs.jsonl  what was filled in later (performance.py
                                    adds it to the history when that is read)
"""

import json
import re
import tempfile
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

from soven.content import performance

DAYS = 7                   # how far back check() looks
PER_DAY = 3                # late Shorts a day, at most
TIMES = ((13, 30), (16, 30), (19, 30), (22, 30))   # UTC, between the day's own
LONG_SECONDS = 185         # a Short is at most 3 minutes
OURS = "made with the help of AI. Scripture and the lives of the saints"  # every description
TAGS = ("#orthodox ", "#orthodoxchristian ")                              # every caption
TEXTS = ("title", "description", "tags", "scripture_quote", "scripture_reference")
KEPT = ("id", "date", "format", "angle", "credits", "disclosure", "category_id",
        "base_tags", "ai_generated")

POSTS = """
query Posts($org: OrganizationId!, $since: DateTime!, $after: String) {
  posts(first: 50, after: $after, input: {
    organizationId: $org, filter: { createdAt: { start: $since } }
  }) {
    edges { node { id channelService status text createdAt dueAt sentAt error { message } } }
    pageInfo { hasNextPage endCursor }
  }
}"""

FILE = "query Post($id: PostId!) { post(input: { id: $id }) { assets { mimeType source } } }"


def key(title: str) -> str:
    """A title as the platforms keep it: YouTube's own ending and cut are left out."""

    text = re.sub(r"#shorts\s*$", "", (title or "").strip(), flags=re.I)
    return re.sub(r"[\W_]+", " ", text.lower()).strip()[:80]


def _append(path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------- what the platforms have ----------

def buffer_posts(buffer, since: str) -> list[dict]:
    """Our posts created since then: {id, service, status, title, at, error}."""

    found, after = [], None
    for _ in range(20):
        data = buffer.graphql(POSTS, {"org": buffer.organization_id, "since": since,
                                      "after": after})["posts"]
        for node in (edge["node"] for edge in data.get("edges") or []):
            text = (node.get("text") or "") + " "
            if node.get("status") == "draft" or not all(tag in text.lower() for tag in TAGS):
                continue  # not posted, or not one of SOVEN's captions
            found.append({"id": node["id"], "service": (node.get("channelService") or "").lower(),
                          "status": node.get("status"), "title": text.split(" #", 1)[0].strip(),
                          "at": node.get("dueAt") or node.get("sentAt") or node["createdAt"],
                          "error": (node.get("error") or {}).get("message", "")})
        page = data.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            return found
        after = page.get("endCursor")
    raise RuntimeError("Buffer has more posts than expected")


def youtube_videos(service) -> list[dict]:
    """Our latest 50 uploads, live or scheduled: {id, title, at, long}."""

    from soven.learning.collect import _duration_seconds

    channel = service.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    page = service.playlistItems().list(
        part="contentDetails", maxResults=50,
        playlistId=channel["contentDetails"]["relatedPlaylists"]["uploads"]).execute()
    ids = [i["contentDetails"]["videoId"] for i in page.get("items", [])]
    if not ids:
        return []
    items = service.videos().list(part="snippet,status,contentDetails",
                                  id=",".join(ids)).execute().get("items", [])
    found = []
    for item in items:
        snippet, status = item["snippet"], item["status"]
        if OURS not in " ".join(snippet.get("description", "").split()):
            continue  # not made by SOVEN
        if status.get("privacyStatus") != "public" and not status.get("publishAt"):
            continue  # a private test
        found.append({"id": item["id"], "title": snippet["title"],
                      "at": status.get("publishAt") or snippet["publishedAt"],
                      "long": (_duration_seconds(item.get("contentDetails", {})
                                                 .get("duration", "")) or 0) > LONG_SECONDS})
    return found


# ---------- compare ----------

def compare(shorts: list[dict], longs: list[dict], posts: list[dict],
            videos: list[dict]) -> dict:
    """{"repairs", "shorts", "longs", "notes"}: the lines the history lacks.
    A title is never used twice (quality control sees to that), so it says
    which video a post belongs to."""

    known = {key(v.get("title")): v for v in shorts + longs if v.get("title")}
    ids = {i for v in shorts for i in (v.get("posts") or {}).values()} | {
        v["youtube_id"] for v in shorts + longs if v.get("youtube_id")}
    out = {"repairs": [], "shorts": [], "longs": [], "notes": []}
    lost = {}
    for post in posts:
        if post["status"] == "error":
            out["notes"].append(f"Buffer couldn't publish \"{post['title'][:60]}\" on "
                                f"{post['service']}: {post['error'][:120] or 'no reason given'}")
        if post["id"] in ids:
            continue
        video = known.get(key(post["title"]))
        if video is None:
            if post["status"] != "error":
                lost.setdefault(key(post["title"]), []).append(post)
        elif (video.get("posts") or {}).get(post["service"]):
            out["notes"].append(f"{video['id']} seems to be on {post['service']} twice")
        elif post["status"] != "error":
            out["repairs"].append({"id": video["id"], "posts": {post["service"]: post["id"]}})
    for item in videos:
        if item["id"] in ids:
            continue
        video = known.get(key(item["title"]))
        if video is None:
            lost.setdefault(key(item["title"]), []).append({**item, "service": "youtube"})
        elif video.get("youtube_id"):
            out["notes"].append(f"{video['id']} seems to be on YouTube twice")
        else:
            out["repairs"].append({"id": video["id"], "youtube_id": item["id"]})
    taken = {v["id"] for v in shorts + longs}
    for places in lost.values():
        at, title = min(p["at"] for p in places), places[0]["title"]
        youtube = next((p["id"] for p in places if p["service"] == "youtube"), "")
        row = {"date": at[:10], "title": re.sub(r"\s*#shorts\s*$", "", title, flags=re.I),
               "youtube_id": youtube, "characters": 0, "recovered": True}
        if any(p.get("long") for p in places):
            new = f"{at[:10]}-long"
            row = {"id": new, "kind": "", **row}
            if new not in taken:
                out["longs"].append(row)
        else:
            n = 1
            while f"{at[:10]}-short-{n}" in taken:
                n += 1
            new = f"{at[:10]}-short-{n}"
            out["shorts"].append({
                "id": new, "hour": at[11:13], "angle": "", "subject": row["title"],
                "hook_style": "", "hook": "", "seconds": 0, **row,
                "posts": {p["service"]: p["id"] for p in places if p["service"] != "youtube"}})
        taken.add(new)
    return out


def check(publisher, day: date_type, history=performance.HISTORY, long_history=None) -> dict:
    """Ask the platforms and add what the history lacks. A platform that
    can't be asked is named in "notes" and the other one still counts."""

    from soven.studio import lost_sheep

    long_history = long_history or lost_sheep.LONG_HISTORY
    since = (day - timedelta(days=DAYS)).isoformat()
    posts, videos, notes = [], [], []
    if publisher.buffer:
        try:
            posts = buffer_posts(publisher.buffer, since + "T00:00:00Z")
        except Exception as error:
            notes.append(f"Couldn't check the history against Buffer: {str(error)[:160]}")
    if publisher.uploader:
        try:
            videos = [v for v in youtube_videos(publisher.uploader.service) if v["at"] >= since]
        except Exception as error:
            notes.append(f"Couldn't check the history against YouTube: {type(error).__name__}")
    found = compare(performance.load_history(history), performance.load_history(long_history),
                    posts, videos)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for row in found["repairs"]:
        _append(performance.repairs_file(history), {**row, "at": now})
        notes.append(f"{row['id']} was on a platform the history didn't know of; added.")
    for path, rows in ((history, found["shorts"]), (long_history, found["longs"])):
        for row in rows:
            _append(path, row)
            notes.append(f"{row['id']} (\"{row['title'][:60]}\") was posted but missing from "
                         "the history; added.")
    return {**found, "notes": found["notes"] + notes}


# ---------- try again ----------

def missed_file(history=performance.HISTORY) -> Path:
    return performance.repairs_file(history).with_name("missed.jsonl")


def note_missed(package: dict, services, history=performance.HISTORY) -> bool:
    """Keep the texts of a posted Short that not every platform took."""

    if package.get("format") != "short":
        return False
    posted = {s for s, i in (package.get("buffer") or {}).items()
              if not str(i).startswith("error")}
    if package.get("youtube_id") and set(services) <= posted:
        return False
    if not posted:
        return False  # Buffer has no copy of the file to send again
    script = package.get("script") or {}
    _append(missed_file(history), {**{k: package[k] for k in KEPT if package.get(k)},
                                   "script": {k: script[k] for k in TEXTS if script.get(k)}})
    return True


def times(now: datetime) -> list[str]:
    """Free moments between the day's own posts, today's and tomorrow's."""

    out = []
    for n in range(2):
        for hour, minute in TIMES:
            at = (now + timedelta(days=n)).replace(hour=hour, minute=minute, second=0,
                                                   microsecond=0)
            if at > now + timedelta(minutes=45):
                out.append(at.isoformat().replace("+00:00", "Z"))
    return out


def download(url: str, path: Path, session=None) -> Path:
    """The Short's file from Buffer's storage, whole."""

    host = urlparse(url)
    if host.scheme != "https" or not re.search(r"(^|\.)(buffer\.com|amazonaws\.com)$",
                                               host.hostname or ""):
        raise RuntimeError("the file isn't at Buffer")
    if session is None:
        import requests
        session = requests.Session()
    with session.get(url, stream=True, timeout=60) as response:
        if response.status_code in (403, 404, 410):
            raise FileNotFoundError("Buffer no longer has the file")
        response.raise_for_status()
        size = 0
        with open(path, "wb") as handle:
            for chunk in response.iter_content(1 << 20):
                size += handle.write(chunk)
    expected = int(response.headers.get("content-length") or 0)
    if not size or (expected and size != expected):
        raise RuntimeError("the file from Buffer isn't whole")
    return path


def waiting(shorts: list[dict], services, missed: list[dict]) -> list[tuple]:
    """[(video, its texts, platform)], newest first."""

    texts = {m["id"]: m for m in missed}
    out = []
    for video in sorted(shorts, key=lambda v: (v["date"], v["id"]), reverse=True):
        posts = video.get("posts") or {}
        if video["id"] not in texts or video.get("file_gone") or not posts:
            continue
        if not video.get("youtube_id"):
            out.append((video, texts[video["id"]], "youtube"))
        out += [(video, texts[video["id"]], s) for s in sorted(services) if not posts.get(s)
                and not (s == "tiktok" and video.get("tiktok_publish_id"))]
    return out


def youtube_room(plan, shorts, longs, cap) -> int:
    """Uploads left today, with today's own videos and the long one kept free."""

    day = plan.day.isoformat()
    used = sum(1 for v in shorts + longs if v.get("youtube_id")
               and (v.get("youtube_late") or v.get("date")) == day)
    today = sum(1 for v in shorts if v.get("date") == day)
    long_due = plan.extra.get("long_day") and not any(v.get("date") == day for v in longs)
    return max(0, (cap if cap is not None else PER_DAY)
               - used - max(0, plan.target - today) - bool(long_due))


def retry(publisher, plan, history=performance.HISTORY, long_history=None,
          save=None, now=None, fetch=download) -> int:
    """Send what a platform missed. Returns how many were sent."""

    from soven.studio import lost_sheep

    journal = plan.journal
    if lost_sheep.must_stop(plan) or not publisher.buffer:
        return 0
    shorts = performance.load_history(history)
    longs = performance.load_history(long_history or lost_sheep.LONG_HISTORY)
    services = publisher.buffer.services()
    todo = waiting(shorts, services, performance.load_history(missed_file(history)))
    room = youtube_room(plan, shorts, longs,
                        publisher.limits.cap("youtube", plan.day) if publisher.limits else None)
    if not publisher.uploader or plan.allowance.get("youtube", 1) <= 0:
        room = 0
    todo = [t for t in todo if t[2] != "youtube" or room]
    if not todo:
        return 0
    now = now or datetime.now(timezone.utc)
    on_youtube = on_buffer = None
    free, sent = times(now), 0
    for video, texts, platform in todo:
        if sent >= PER_DAY or sent >= len(free):
            break
        if platform == "youtube" and not room:
            continue
        name = f"{video['id']} on {platform}"
        try:
            # Whether it is there already, asked once for the whole round.
            if platform == "youtube":
                if on_youtube is None:
                    on_youtube = youtube_videos(publisher.uploader.service)
                there = next((v["id"] for v in on_youtube
                              if key(v["title"]) == key(video["title"])), "")
            else:
                if on_buffer is None:
                    first = min(t[0]["date"] for t in todo)
                    on_buffer = buffer_posts(publisher.buffer, (
                        date_type.fromisoformat(first) - timedelta(days=2)).isoformat()
                        + "T00:00:00Z")
                there = next((p["id"] for p in on_buffer if p["service"] == platform
                              and key(p["title"]) == key(video["title"])), "")
            late = {}
            if not there:
                post = publisher.buffer.graphql(FILE, {
                    "id": next(iter(video["posts"].values()))})["post"] or {}
                source = next((a["source"] for a in post.get("assets") or []
                               if a.get("source") and "video" in (a.get("mimeType") or "")), "")
                if not source:
                    raise FileNotFoundError("Buffer no longer has the file")
                package = {**texts, "status": "approved"}
                with tempfile.TemporaryDirectory() as folder:
                    path = fetch(source, Path(folder) / f"{video['id']}.mp4")
                    if platform == "youtube":
                        there = publisher.uploader.upload(
                            path, package, privacy=publisher.privacy, publish_at=free[sent])
                        late = {"youtube_late": free[sent][:10]}
                        room -= 1
                    else:
                        reply = publisher.buffer.post(path, package, due_at=free[sent],
                                                      only={platform})[platform]
                        if str(reply).startswith("error"):
                            raise RuntimeError(reply)
                        there = reply
                sent += 1
        except FileNotFoundError as error:
            _append(performance.repairs_file(history), {"id": video["id"], "file_gone": True})
            journal.attention(f"{name} can't be sent again: {error}.")
            continue
        except Exception as error:
            journal.attention(f"{name} was tried again and failed: {str(error)[:160]}")
            if platform == "youtube":
                room = 0  # a login or a limit: the next one would fail too
            continue
        row = {"id": video["id"], "at": now.isoformat(timespec="seconds"), **late,
               **({"youtube_id": there} if platform == "youtube"
                  else {"posts": {platform: there}})}
        try:
            _append(performance.repairs_file(history), row)
            problem = save() if save else ""
        except OSError as error:
            problem = f"it couldn't be written down ({type(error).__name__})"
        if late or platform != "youtube":
            journal.note("sent again", video["id"], f"{platform}: {there}")
        if platform == "youtube" and late:
            publisher.extras(there, {**texts}, plan, SimpleNamespace(id=video["id"]))
        if problem:
            # Not lost: the next run finds it on the platform by its title.
            journal.attention(f"{name} was sent again but not saved yet: {problem}")
            break
    return sent

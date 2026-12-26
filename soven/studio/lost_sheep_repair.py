"""
Lost Sheep: what was really posted, and the Shorts YouTube missed.

check() runs before the day's videos are made. It asks Buffer and YouTube
what they have from the last days and adds what the history lacks, so a run
that stopped between posting and saving is not posted again.

retry() runs after them, in the normal daily run only. A Short that TikTok or
Instagram got and YouTube didn't is uploaded to YouTube on a later day, with
the file Buffer still keeps. It would rather leave a Short out than post one
twice or with the wrong words:
  - never on the day it failed: by the next day YouTube's own list shows
    whether that upload arrived after all;
  - never when YouTube has anything with its title, public or not and however
    old, or when YouTube's list isn't complete;
  - the words were saved with Buffer's post ID, and Buffer's post must start
    with the same title;
  - the try is saved to the repo before the upload starts;
  - at most PER_DAY a day, inside YouTube's limit, after today's own videos.
A post that TikTok or Instagram refuses is reported, not sent again.

    stats/lost-sheep/missed.jsonl   the words of Shorts YouTube didn't get
    stats/lost-sheep/repairs.jsonl  what was filled in later (performance.py
                                    adds it to the history when that is read)
"""

import json
import re
import tempfile
from collections import Counter
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

from soven.content import performance

DAYS = 7                   # how far back check() looks
PER_DAY = 3                # late Shorts a day, at most
TIMES = ((13, 30), (16, 30), (19, 30), (22, 30))   # UTC, between the day's own
PAGES = 40                 # of 50 uploads: the whole channel, for a long time
OLDEST = 60                # days; a Short missed longer ago stays missed
LONG_SECONDS = 185         # a Short is at most 3 minutes
OURS = "made with the help of AI. Scripture and the lives of the saints"  # every description
TAGS = " #orthodox #orthodoxchristian"        # every caption: title, these, more tags
TEXTS = ("title", "description", "tags", "scripture_quote", "scripture_reference")
KEPT = ("id", "date", "format", "angle", "credits", "disclosure", "category_id",
        "ai_generated")

POSTS = """
query Posts($org: OrganizationId!, $since: DateTime!, $after: String) {
  posts(first: 50, after: $after, input: {
    organizationId: $org, filter: { createdAt: { start: $since } }
  }) {
    edges { node { id channelId channelService status text createdAt dueAt sentAt error { message } } }
    pageInfo { hasNextPage endCursor }
  }
}"""

FILE = "query Post($id: PostId!) { post(input: { id: $id }) { text assets { mimeType source } } }"


class Told(RuntimeError):
    """A failure in this file's own words."""


class Gone(Told):
    """The file no longer exists; trying again won't help."""


def key(title: str) -> str:
    """A whole title as YouTube keeps it, without the ending SOVEN adds."""

    text = " ".join((title or "").split()).casefold()
    return text.removesuffix("#shorts").strip()


def why(error) -> str:
    """For the journal, which is public: this file's own words, else only the
    kind of error. Another service's words could hold anything."""

    if isinstance(error, Told):
        return str(error)[:160]
    code = getattr(getattr(error, "resp", None), "status", None) or getattr(
        getattr(error, "response", None), "status_code", None)
    return type(error).__name__ + (f" {code}" if str(code).isdigit() else "")


def _append(path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------- what the platforms have ----------

def buffer_posts(buffer, since: str) -> list[dict]:
    """Our posts created since then: {id, service, status, title, at, error}."""

    found, after, ours = [], None, {c["id"] for c in buffer.channels()}
    for _ in range(20):
        data = buffer.graphql(POSTS, {"org": buffer.organization_id, "since": since,
                                      "after": after})["posts"]
        for node in (edge["node"] for edge in data.get("edges") or []):
            title, tags, _ = (node.get("text") or "").partition(TAGS)
            if node.get("status") == "draft" or not tags or node.get("channelId") not in ours:
                continue  # not posted, or not one of SOVEN's captions
            found.append({"id": node["id"], "service": (node.get("channelService") or "").lower(),
                          "status": node.get("status"), "title": title.strip(),
                          "at": node.get("dueAt") or node.get("sentAt") or node["createdAt"],
                          "error": (node.get("error") or {}).get("message", "")})
        page = data.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            return found
        after = page.get("endCursor")
    raise Told("Buffer has more posts than expected")


def youtube_videos(service, since: str) -> list[dict]:
    """Everything uploaded since that day, whoever made it and whether or not
    it is public: {id, title, at, uploaded, long, ours, live}. All of it, or
    an error: half a list would look like missing videos. long is None when
    YouTube doesn't say how long it is; since "" is the whole channel."""

    from soven.learning.collect import _duration_seconds

    channel = service.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    found, token, totals = {}, None, set()
    for _ in range(PAGES):
        page = service.playlistItems().list(part="contentDetails,snippet", maxResults=50,
                                            playlistId=uploads, pageToken=token).execute()
        added = {i["contentDetails"]["videoId"]: i["snippet"]["publishedAt"]
                 for i in page["items"]}
        totals.add((page.get("pageInfo") or {}).get("totalResults"))
        if not added and (token or page.get("nextPageToken") or totals != {0}):
            raise Told("YouTube's list has an empty page")
        items = service.videos().list(part="snippet,status,contentDetails",
                                      id=",".join(added)).execute().get("items", []) if added else []
        if {i["id"] for i in items} != set(added):
            raise Told("YouTube didn't describe every video")
        for item in items:
            seconds = _duration_seconds((item.get("contentDetails") or {}).get("duration", ""))
            snippet, status = item["snippet"], item["status"]
            found[item["id"]] = {
                "id": item["id"], "title": snippet["title"], "uploaded": added[item["id"]][:10],
                "at": status.get("publishAt") or snippet["publishedAt"],
                "ours": OURS in " ".join(snippet.get("description", "").split()),
                "live": status.get("privacyStatus") == "public" or bool(status.get("publishAt")),
                "long": seconds > LONG_SECONDS if seconds else None}
        token = page.get("nextPageToken")
        if len(totals) != 1 or None in totals or not token and totals != {len(found)}:
            raise Told(f"YouTube's list has {len(found)} videos, but it counts "
                       f"{' or '.join(sorted(map(str, totals)))}")
        if not token or min(added.values()) < since:
            return list(found.values())
    raise Told("the channel has more videos than expected")


# ---------- compare ----------

def _apart(one: str, other: str) -> int:
    return (date_type.fromisoformat(other[:10]) - date_type.fromisoformat(one[:10])).days


def near(video: dict, at: str, youtube=False) -> bool:
    """Posted on the video's own days, or, on YouTube, those of its late try."""

    days = [video["date"]]
    if youtube and video.get("youtube_tried") and not video.get("youtube_id"):
        days.append(video["youtube_tried"])
    return any(-1 <= _apart(day, at) <= 2 for day in days)


def compare(shorts: list[dict], longs: list[dict], posts: list[dict],
            videos: list[dict], recent: str = "", older: list[dict] = ()) -> dict:
    """{"repairs", "shorts", "longs", "notes"}: the lines the history lacks.
    A post belongs to the video with exactly its title, posted the same days.
    Anything less certain is only named. recent: failed posts from that day
    on are named. older: videos from before, that only make a title unsure."""

    ids = {i for v in shorts for i in (v.get("posts") or {}).values()} | {
        v["youtube_id"] for v in shorts + longs if v.get("youtube_id")}
    out = {"repairs": [], "shorts": [], "longs": [], "notes": []}
    lost = {}

    def same(item, history, youtube=False):
        """(the video, sure): the one with this title, posted these days."""

        found = [v for v in history if key(v.get("title")) == key(item["title"])]
        if not found:
            return None, True
        return found[-1], len(found) == 1 and near(found[-1], item["at"], youtube)

    # Titles that came more than once from one platform, on YouTube whoever
    # made it and whether or not it is public.
    seen = Counter([(p["service"], key(p["title"])) for p in posts if p["status"] != "error"]
                   + [("youtube", key(v["title"])) for v in [*videos, *older]])
    double = {k for k, n in seen.items() if n > 1}

    def add_lost(kind, item, name):
        group = lost.setdefault((kind, key(item["title"])), [])
        twin = (item["service"], key(item["title"])) in double
        if twin or any(abs(_apart(g["at"], item["at"])) > 2 for g in group):
            out["notes"].append(f"{name} has the title of another post, so it isn't certain "
                                "which one belongs in the history: was it posted twice?")
        if not group or not twin and all(abs(_apart(g["at"], item["at"])) <= 2 for g in group):
            group.append({**item, "id": "" if twin else item["id"]})   # posted, but which one?

    for post in posts:
        name = f"\"{post['title'][:60]}\" on {post['service']}"
        if post["status"] == "error":
            if post["at"] >= recent:
                out["notes"].append(f"Buffer couldn't publish {name}; Buffer shows why.")
            continue
        if post["id"] in ids:
            continue
        video, sure = same(post, shorts)
        if video is None:
            add_lost("short", post, name)
        elif not sure or (video.get("posts") or {}).get(post["service"]) or (
                post["service"], key(post["title"])) in double:
            out["notes"].append(f"{name} isn't in the history, but another post with this title "
                                f"is ({video['id']}): was it posted twice?")
        else:
            out["repairs"].append({"id": video["id"], "posts": {post["service"]: post["id"]}})
    for item in videos:
        if item["id"] in ids or not item["ours"] or not item["live"]:
            continue
        name = f"\"{item['title'][:60]}\" on YouTube"
        if item["long"] is None:
            out["notes"].append(f"{name} isn't in the history, and YouTube doesn't say yet how "
                                "long it is.")
            continue
        video, sure = same(item, longs if item["long"] else shorts, True)
        if video is None:
            add_lost("long" if item["long"] else "short", {**item, "service": "youtube"}, name)
        elif not sure or video.get("youtube_id") or item["long"] or (
                "youtube", key(item["title"])) in double:
            out["notes"].append(f"{name} isn't in the history, but another with this title is "
                                f"({video['id']}): was it posted twice?")
        else:
            out["repairs"].append({"id": video["id"], "youtube_id": item["id"],
                                   "uploaded": item["uploaded"], "publish_at": item["at"]})
    taken = {v["id"] for v in shorts + longs}
    for places in lost.values():
        at, title = min(p["at"] for p in places), places[0]["title"]
        youtube = next((p["id"] for p in places if p["service"] == "youtube"), "")
        uploaded = next((p["uploaded"] for p in places if p["service"] == "youtube"), "")
        live_at = next((p["at"] for p in places if p["service"] == "youtube"), "")
        row = {"date": at[:10], "title": re.sub(r"\s*#shorts\s*$", "", title, flags=re.I),
               "youtube_id": youtube, "characters": 0, "recovered": True,
               **({"youtube_uploaded": uploaded} if uploaded else {}),
               **({"youtube_at": live_at} if youtube and live_at[:10] > at[:10] else {})}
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
                "posts": {p["service"]: p["id"] for p in places
                          if p["service"] != "youtube" and p["id"]}})
        taken.add(new)
    return out


def check(publisher, day: date_type, history=performance.HISTORY, long_history=None) -> dict:
    """Ask the platforms and add what the history lacks. A platform that
    can't be asked is named in "notes" and the other one still counts.
    "uploads" is what YouTube has from these days."""

    from soven.studio import lost_sheep

    long_history = long_history or lost_sheep.LONG_HISTORY
    since = (day - timedelta(days=DAYS)).isoformat()
    posts, videos, notes = [], [], []
    if publisher.buffer:
        try:
            posts = buffer_posts(publisher.buffer, since + "T00:00:00Z")
        except Exception as error:
            notes.append(f"Couldn't check the history against Buffer: {why(error)}")
    if publisher.uploader:
        try:
            videos = youtube_videos(publisher.uploader.service, since)
        except Exception as error:
            notes.append(f"Couldn't check the history against YouTube: {why(error)}")
    found = compare(performance.load_history(history), performance.load_history(long_history),
                    posts, [v for v in videos if v["at"] >= since], (day - timedelta(days=1)).isoformat(),
                    [v for v in videos if v["at"] < since])
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for row in found["repairs"]:
        _append(performance.repairs_file(history), {**row, "at": now})
        notes.append(f"{row['id']} was on a platform the history didn't know of; added.")
    for path, rows in ((history, found["shorts"]), (long_history, found["longs"])):
        for row in rows:
            _append(path, row)
            notes.append(f"{row['id']} (\"{row['title'][:60]}\") was posted but missing from "
                         "the history; added.")
    return {**found, "notes": found["notes"] + notes, "uploads": videos}


# ---------- try again ----------

def missed_file(history=performance.HISTORY) -> Path:
    return performance.repairs_file(history).with_name("missed.jsonl")


def note_missed(package: dict, history=performance.HISTORY) -> bool:
    """Keep the words of a posted Short that YouTube didn't take."""

    posts = {s: i for s, i in (package.get("buffer") or {}).items()
             if not str(i).startswith("error")}
    if package.get("format") != "short" or package.get("youtube_id") or not posts:
        return False  # without a post, Buffer has no copy of the file
    script = package.get("script") or {}
    _append(missed_file(history), {**{k: package[k] for k in KEPT if package.get(k)},
                                   "posts": posts, "failed": datetime.now(timezone.utc)
                                   .date().isoformat(),
                                   "script": {k: script[k] for k in TEXTS if script.get(k)}})
    return True


def times(now: datetime, taken=()) -> list[str]:
    """Free moments between the day's own posts, today's and tomorrow's."""

    out = []
    for n in range(2):
        for hour, minute in TIMES:
            at = (now + timedelta(days=n)).replace(hour=hour, minute=minute, second=0,
                                                   microsecond=0)
            text = at.isoformat().replace("+00:00", "Z")
            if at > now + timedelta(minutes=45) and text not in taken:
                out.append(text)
    return out


def download(url: str, path: Path, session=None) -> Path:
    """The Short's file from Buffer's storage, whole."""

    host = urlparse(url)
    if host.scheme != "https" or not re.search(r"(^|\.)(buffer\.com|amazonaws\.com)$",
                                               host.hostname or ""):
        raise Told("the file isn't at Buffer")
    if session is None:
        import requests
        session = requests.Session()
    with session.get(url, stream=True, timeout=60) as response:
        if response.status_code in (404, 410):
            raise Gone("Buffer no longer has the file")
        if response.status_code != 200:
            raise Told(f"Buffer's storage answered {response.status_code}")
        size = 0
        with open(path, "wb") as handle:
            for chunk in response.iter_content(1 << 20):
                size += handle.write(chunk)
    expected = int(response.headers.get("content-length") or 0)
    if not size or (expected and size != expected):
        raise Told("the file from Buffer isn't whole")
    return path


def waiting(shorts: list[dict], missed: list[dict], today: str) -> list[tuple]:
    """[(video, its words, Buffer's post)], newest first: earlier days only,
    and only when the words are certainly this video's. A line that can't be
    read is left out; the others still count."""

    out = []
    for video in shorts:
        for words in missed:
            try:
                post = next((i for s, i in words["posts"].items()
                             if i and video["posts"].get(s) == i), "")
                if (post and words["id"] == video["id"] and not video.get("youtube_id")
                        and not video.get("file_gone")
                        and 0 < _apart(video["date"], today) <= OLDEST
                        and words.get("failed", "") < today      # made for an earlier day
                        and key(words["script"]["title"]) == key(video["title"])):
                    out.append((video, words, post))
                    break
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
    return sorted(out, key=lambda t: (t[0]["date"], t[0]["id"]), reverse=True)


def used_today(shorts, longs, day: str, there=()) -> int:
    """YouTube uploads of this day: from the history and from YouTube's list
    (there). One whose answer never came counts too: it may have arrived."""

    known = {v["youtube_id"] for v in shorts + longs if v.get("youtube_id")
             and (v.get("youtube_uploaded") or v.get("date")) == day}
    unsure = sum(1 for v in shorts if not v.get("youtube_id")
                 and day in (v.get("youtube_tried"), v.get("date")))
    return unsure + len(known | {v["id"] for v in there if v["uploaded"] == day})


def youtube_room(plan, shorts, longs, cap, there=()) -> int:
    """Uploads left today, with today's own videos and the long one kept free."""

    day = plan.day.isoformat()
    today = sum(1 for v in shorts if v.get("date") == day)
    long_due = plan.extra.get("long_day") and not any(v.get("date") == day for v in longs)
    return max(0, (cap if cap is not None else PER_DAY) - used_today(shorts, longs, day, there)
               - max(0, plan.target - today) - bool(long_due))


def retry(publisher, plan, save, history=performance.HISTORY, long_history=None,
          now=None, fetch=download) -> int:
    """Upload what YouTube missed. Returns how many were uploaded. save()
    puts the written lines in the repo and returns "" when they are there;
    without it nothing is uploaded."""

    from soven.content.youtube_uploader import build_metadata
    from soven.studio import lost_sheep

    journal, day = plan.journal, plan.day.isoformat()
    clock = (lambda: now) if now else (lambda: datetime.now(timezone.utc))
    if not save or lost_sheep.must_stop(plan) or not (publisher.buffer and publisher.uploader) \
            or publisher.privacy != "public" or plan.allowance.get("youtube", 1) <= 0 \
            or clock().date() != plan.day:
        return 0
    shorts = performance.load_history(history)
    longs = performance.load_history(long_history or lost_sheep.LONG_HISTORY)
    todo = waiting(shorts, performance.load_history(missed_file(history)), day)
    if not todo:
        return 0
    first = min(video["date"] for video, _, _ in todo)
    try:
        there = youtube_videos(publisher.uploader.service, "")
        ids = {v["id"] for v in there}
        for since in ("", first):   # the whole channel, and the days that matter
            known = [v["youtube_id"] for v in shorts + longs
                     if v.get("youtube_id")
                     and since <= (v.get("youtube_uploaded") or v.get("date", "")) < day]
            if sum(i in ids for i in known) < 0.8 * len(known):   # a few may have been deleted
                raise Told("it lacks videos that are in the history")
    except Exception as error:
        journal.attention(f"Shorts YouTube missed weren't tried: its list couldn't be used "
                          f"({why(error)}).")
        return 0

    def write(video, **row) -> str:
        """"" when the line is in the repo."""
        try:
            _append(performance.repairs_file(history), {"id": video["id"], **row})
        except OSError as error:
            return f"it couldn't be written down ({why(error)})"
        return save()

    taken = {v["youtube_id"] for v in shorts + longs if v.get("youtube_id")}
    for video, _, _ in list(todo):
        found = [v for v in there if key(v["title"]) == key(video["title"])]
        alone = sum(key(v.get("title")) == key(video["title"]) for v in shorts + longs) == 1
        if not found and alone:
            continue
        todo = [t for t in todo if t[0] is not video]   # whatever it is: not again
        match = found[0] if len(found) == 1 and alone else None
        if match and match["ours"] and match["live"] and match["long"] is False \
                and match["id"] not in taken and near(video, match["at"], True):
            write(video, youtube_id=match["id"], uploaded=match["uploaded"],
                  publish_at=match["at"])
        else:
            journal.attention(f"{video['id']} isn't uploaded to YouTube later: another with its "
                              "title is there that may not be this one, or isn't public.")
    tried = sum(1 for v in shorts if v.get("youtube_tried") == day)
    room = youtube_room(plan, shorts, longs,
                        publisher.limits.cap("youtube", plan.day) if publisher.limits else None,
                        there)
    room = min(room, plan.allowance.get("youtube", room))   # knows of tries with no line anywhere
    free = times(clock(), {v.get(k) for v in shorts for k in ("youtube_at", "youtube_tried_at")} | {
        v["at"].replace(".000Z", "Z") for v in there})
    left, sent = max(0, min(room, PER_DAY - tried)), 0
    silent = 0
    for video, words, post_id in todo:
        if left <= 0 or not free:
            break
        if video.get("youtube_tried") == day:
            continue
        name = f"{video['id']} (\"{video['title'][:60]}\")"
        started = False
        try:
            post = publisher.buffer.graphql(FILE, {"id": post_id})["post"] or {}
            title, tags, _ = (post.get("text") or "").partition(TAGS)
            if not tags or key(title) != key(video["title"]):
                raise Told("Buffer's post doesn't have this title")
            files = [a.get("source") for a in post.get("assets") or []
                     if (a.get("mimeType") or "video/").startswith("video/")]
            if len(files) != 1 or not files[0]:
                raise Told(f"Buffer's post has {len(files)} video files, not 1")
            with tempfile.TemporaryDirectory() as folder:
                path, at = fetch(files[0], Path(folder) / "short.mp4"), free[0]
                try:
                    build_metadata({**words, "status": "approved"}, privacy="public",
                                   publish_at=at)
                except Exception:
                    raise Told("its saved words can't be used") from None
                if clock().date() != plan.day:   # the uploads would count for tomorrow
                    break
                started = True
                problem = write(video, tried=day, at=at)
                if problem:
                    raise Told(f"the try couldn't be saved first: {problem}")
                if clock().date() != plan.day:   # saving can take minutes
                    break
                left, free = left - 1, free[1:]
                video_id = publisher.uploader.upload(
                    path, {**words, "status": "approved"}, privacy="public", publish_at=at)
        except Exception as error:
            if isinstance(error, Gone):
                write(video, file_gone=True)
            journal.attention(f"{name} couldn't be uploaded to YouTube later: {why(error)}")
            if started:
                break  # a login or a limit: the next one would fail too
            silent += not isinstance(error, Told)
            if silent >= 2:
                break  # Buffer doesn't answer; each wait takes minutes
            continue   # only this one's file or post
        sent += 1
        journal.note("late on YouTube", video["id"], video_id)
        problem = write(video, youtube_id=video_id, uploaded=day, publish_at=at)
        if problem:  # not lost: the next run finds it on YouTube by its title
            journal.attention(f"{name} is on YouTube now, but that isn't saved yet: {problem}")
            break
        publisher.extras(video_id, dict(words), plan, SimpleNamespace(id=video["id"]))
    return sent

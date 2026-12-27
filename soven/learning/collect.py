"""
Collection: measure each published video on each platform.

Every measurement (a "snapshot") records the platform, the source, the
video's publication time as the platform reports it, the exact time of
measurement and the video's age then. Metrics carry a state (store.py):
nothing missing is ever written as zero.

Sources, all read-only:
    YouTube Data API (YOUTUBE_API_KEY): views, likes, comments, publish time,
        public or not. 1 quota unit per 50 videos.
    YouTube Analytics API (the read-only stats login): for each age
        checkpoint, the numbers for exactly that window (publish day to
        publish day + N): views, watch time, average view duration and %,
        likes, comments, shares, subscribers gained; long videos also try
        thumbnail impressions and click-through rate. Asked only once the
        window is final (ANALYTICS_LAG_DAYS after it ends).
    Buffer (TikTok, Instagram, and YouTube posts made through Buffer):
        whatever stats Buffer returns for the post (views, average watch
        time, likes, comments, shares, saves, ...).

Videos are measured daily while they are young enough to reach a
checkpoint (TRACK_DAYS); after that the record is complete.
"""

from datetime import timedelta

from soven import usage
from soven.learning import store
from soven.learning.store import INSUFFICIENT, PENDING, READY, UNAVAILABLE, value

CHECKPOINTS = {"short": (2, 7), "long": (7, 28)}          # ages (days) judged
TOLERANCE = {2: 1.5, 7: 3.0, 28: 7.0}                     # a snapshot counts up to N + this
TRACK_DAYS = {"short": 7 + 3, "long": 28 + 7}
ANALYTICS_LAG_DAYS = 3        # YouTube Analytics numbers settle about 2-3 days late
ANALYTICS_GIVE_UP_DAYS = 7    # no row this long after a final window: unavailable
BUFFER_PENDING_DAYS = 7       # no Buffer stats after this: unavailable
SCHEDULED_GRACE_DAYS = 1      # a YouTube video the API can't see yet: pending this long

METRICS = ("views", "avg_watch_seconds", "retention_pct", "completion_rate", "likes",
           "comments", "shares", "saves", "subscribers_gained", "followers_gained",
           "profile_visits", "impressions", "ctr", "returning_viewers", "watch_hours")

# What each platform's sources can never give per video.
YOUTUBE_NEVER = {
    "saves": "YouTube doesn't report saves",
    "followers_gained": "YouTube counts subscribers (subscribers_gained)",
    "profile_visits": "YouTube doesn't report channel-page visits per video",
    "returning_viewers": "YouTube doesn't give returning viewers per video through the API",
    "completion_rate": "YouTube's API gives % watched, not a completion rate",
}
BUFFER_NAMES = {
    "views": "views", "averageTimeWatched": "avg_watch_seconds", "reactions": "likes",
    "likes": "likes", "comments": "comments", "shares": "shares", "saves": "saves",
    "impressions": "impressions", "reach": "reach", "follows": "followers_gained",
    "newFollowers": "followers_gained", "profileVisits": "profile_visits",
    "completionRate": "completion_rate", "fullVideoWatchedRate": "completion_rate",
}
NOT_FROM_BUFFER = {"subscribers_gained", "watch_hours", "ctr", "returning_viewers"}

BUFFER_POSTS = """
query Posts($org: OrganizationId!, $after: String) {
  posts(first: 100, after: $after, input: {
    organizationId: $org, filter: { status: [sent] }
  }) {
    edges { node { id channelService sentAt %s metrics { type value } } }
    pageInfo { hasNextPage endCursor }
  }
}"""


# ---------- time ----------

def published_time(video: dict, platform_time: str = ""):
    """(datetime, source): the platform's own timestamp when there is one,
    else the history's day and hour (approximate)."""

    moment = store.parse_time(platform_time)
    if moment:
        return moment, "platform"
    day = video.get("date")
    if not day:
        return None, "unknown"
    hour = str(video.get("hour") or "12").zfill(2)[:2]
    return store.parse_time(f"{day}T{hour}:00:00+00:00"), "history (approximate)"


def age_days(published, measured) -> float | None:
    if not published:
        return None
    return round((measured - published).total_seconds() / 86400, 3)


def tracked(video: dict, published, now) -> bool:
    age = age_days(published, now)
    return age is not None and age <= TRACK_DAYS.get(video.get("format") or "short", 10)


# ---------- Buffer ----------

def buffer_posts(poster, days: int = 45, now=None) -> dict:
    """{post id: {"service", "sent_at", "updated_at", "metrics": {type: value} or None}}"""

    now = now or store.now_utc()
    start = store.iso(now - timedelta(days=days))
    found, after, fields = {}, None, "metricsUpdatedAt"
    for _ in range(15):
        try:
            usage.count("buffer")
            data = poster.graphql(BUFFER_POSTS % fields, {"org": poster.organization_id,
                                                          "after": after})["posts"]
        except Exception:
            if fields:  # an older Buffer schema without metricsUpdatedAt
                fields = ""
                continue
            raise
        edges = data.get("edges") or []
        recent = 0
        for edge in edges:
            node = edge["node"]
            sent = node.get("sentAt") or ""
            if sent and sent < start:
                continue
            recent += 1
            metrics = node.get("metrics")
            found[node["id"]] = {
                "service": str(node.get("channelService") or "").lower(),
                "sent_at": sent,
                "updated_at": node.get("metricsUpdatedAt") or "",
                "metrics": {m["type"]: m["value"] for m in metrics} if metrics else None,
            }
        page = data.get("pageInfo") or {}
        if not page.get("hasNextPage") or (edges and not recent):
            break
        after = page.get("endCursor")
    return found


def _num(raw):
    try:
        return float(raw) if "." in str(raw) else int(raw)
    except (TypeError, ValueError):
        return None


def buffer_snapshot(video: dict, platform: str, post_id: str, post: dict | None, now) -> dict:
    published, source = published_time(video, (post or {}).get("sent_at", ""))
    measured = store.parse_time((post or {}).get("updated_at")) or now
    if measured > now:
        measured = now
    age = age_days(published, measured)
    metrics = {}
    if post is None:
        reason = "Buffer hasn't returned this post yet"
        metrics = {m: value(PENDING, reason=reason) for m in METRICS}
    elif post["metrics"] is None:
        late = age is not None and age > BUFFER_PENDING_DAYS
        state = UNAVAILABLE if late else PENDING
        reason = ("Buffer returned no stats for this post" if late
                  else "Buffer hasn't collected stats yet")
        metrics = {m: value(state, reason=reason) for m in METRICS}
    else:
        raw = post["metrics"]
        for buffer_name, name in BUFFER_NAMES.items():
            if buffer_name in raw and _num(raw[buffer_name]) is not None and name in METRICS:
                metrics[name] = value(READY, _num(raw[buffer_name]))
        engaged = sum((store.number(metrics.get(k)) or 0)
                      for k in ("likes", "comments", "shares", "saves"))
        if store.number(metrics.get("views")) == 0 and engaged > 0:
            metrics["views"] = value(UNAVAILABLE, reason=(
                f"{platform} reported 0 views with {engaged} interactions "
                "(a known gap in stats through Buffer)"))
        seconds = video.get("seconds") or 0
        watch = store.number(metrics.get("avg_watch_seconds"))
        if watch is not None and seconds:
            metrics["retention_pct"] = value(READY, round(min(100.0, 100 * watch / seconds), 1),
                                             "average watch time / video length")
        for name in METRICS:
            if name in metrics:
                continue
            why = (f"{platform} doesn't report this" if name in NOT_FROM_BUFFER
                   else f"Buffer doesn't report this for {platform}")
            metrics[name] = value(UNAVAILABLE, reason=why)
    return {"video": video["id"], "channel": video["channel"], "format": video["format"],
            "platform": platform, "source": "buffer", "post_id": post_id,
            "published_at": store.iso(published) if published else "",
            "published_source": source, "measured_at": store.iso(measured), "age_days": age,
            "metrics": metrics, "raw": (post or {}).get("metrics") or {}}


# ---------- YouTube ----------

def _duration_seconds(text: str) -> float | None:
    import re
    match = re.fullmatch(r"P(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text or "")
    if not match or not text:
        return None
    hours, minutes, seconds = (int(x or 0) for x in match.groups())
    return float(hours * 3600 + minutes * 60 + seconds)


def youtube_videos(ids: list, api_key: str, session=None) -> dict:
    """{id: {"published_at", "privacy", "views", "likes", "comments", "seconds"}};
    a number YouTube hides is None."""

    if session is None:
        import requests
        session = requests.Session()
    found = {}
    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]
        usage.count("youtube_data_units")
        response = session.get("https://www.googleapis.com/youtube/v3/videos", params={
            "part": "snippet,statistics,status,contentDetails", "id": ",".join(batch),
            "key": api_key}, timeout=30)
        response.raise_for_status()
        for item in response.json().get("items", []):
            stats = item.get("statistics", {})
            found[item["id"]] = {
                "published_at": item.get("snippet", {}).get("publishedAt", ""),
                "privacy": item.get("status", {}).get("privacyStatus", ""),
                "views": _num(stats["viewCount"]) if "viewCount" in stats else None,
                "likes": _num(stats["likeCount"]) if "likeCount" in stats else None,
                "comments": _num(stats["commentCount"]) if "commentCount" in stats else None,
                "seconds": _duration_seconds(item.get("contentDetails", {}).get("duration", "")),
            }
    return found


def youtube_snapshot(video: dict, item: dict | None, now) -> dict:
    published, source = published_time(video, (item or {}).get("published_at", ""))
    age = age_days(published, now)
    metrics = {}
    if item is None and (age is None or age < SCHEDULED_GRACE_DAYS):
        # A scheduled upload stays private until it goes live, and the public
        # API can't see private videos: not missing, just not out yet.
        metrics = {m: value(PENDING, reason="scheduled or just published: not visible "
                            "to the public API yet") for m in METRICS}
    elif item is None:
        metrics = {m: value(UNAVAILABLE, reason="YouTube didn't return this video "
                            "(deleted, or private to the API)") for m in METRICS}
    elif item.get("privacy") != "public":
        metrics = {m: value(PENDING, reason=f"not public yet ({item.get('privacy')})")
                   for m in METRICS}
    else:
        for name in ("views", "likes", "comments"):
            raw = item.get(name)
            metrics[name] = (value(READY, raw) if raw is not None
                             else value(UNAVAILABLE, reason="hidden on this video"))
        for name in METRICS:
            if name in metrics:
                continue
            if name in YOUTUBE_NEVER:
                metrics[name] = value(UNAVAILABLE, reason=YOUTUBE_NEVER[name])
            else:
                metrics[name] = value(PENDING, reason="comes from YouTube Analytics "
                                      "at the age checkpoints")
    return {"video": video["id"], "channel": video["channel"], "format": video["format"],
            "platform": "youtube", "source": "youtube_data", "post_id": video.get("youtube_id"),
            "published_at": store.iso(published) if published else "",
            "published_source": source, "measured_at": store.iso(now), "age_days": age,
            "seconds": (item or {}).get("seconds"), "metrics": metrics}


ANALYTICS_METRICS = ("views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                     "likes,comments,shares,subscribersGained")
LONG_EXTRA = "videoThumbnailImpressions,videoThumbnailImpressionsClickRate"


def window_for(published, checkpoint: int):
    """(start day, end day) of an age checkpoint, in calendar days."""

    start = published.date()
    return start, start + timedelta(days=checkpoint)


def windows_due(video: dict, published, now, done: set) -> list:
    """Checkpoints whose analytics window is final and not yet measured."""

    due = []
    for checkpoint in CHECKPOINTS.get(video["format"], ()):
        if (video["id"], checkpoint) in done:
            continue
        start, end = window_for(published, checkpoint)
        if now.date() >= end + timedelta(days=ANALYTICS_LAG_DAYS):
            due.append((checkpoint, start, end))
    return due


def analytics_snapshot(video: dict, published, source: str, checkpoint: int, start, end,
                       row: dict | None, extra: dict | None, extra_error: str,
                       now) -> dict:
    metrics = {}
    if row is None:
        give_up = now.date() >= end + timedelta(days=ANALYTICS_LAG_DAYS + ANALYTICS_GIVE_UP_DAYS)
        state = UNAVAILABLE if give_up else PENDING
        reason = "YouTube Analytics has no row for this window" + ("" if give_up else " yet")
        metrics = {m: value(state, reason=reason) for m in METRICS}
    else:
        minutes = row.get("estimatedMinutesWatched")
        metrics = {
            "views": value(READY, int(row.get("views") or 0)),
            "watch_hours": value(READY, round(float(minutes or 0) / 60, 2)),
            "avg_watch_seconds": value(READY, float(row.get("averageViewDuration") or 0)),
            "retention_pct": value(READY, round(float(row.get("averageViewPercentage") or 0), 1)),
            "likes": value(READY, int(row.get("likes") or 0)),
            "comments": value(READY, int(row.get("comments") or 0)),
            "shares": value(READY, int(row.get("shares") or 0)),
            "subscribers_gained": value(READY, int(row.get("subscribersGained") or 0)),
        }
        if video["format"] == "long":
            if extra and "videoThumbnailImpressions" in extra:
                metrics["impressions"] = value(READY, int(extra["videoThumbnailImpressions"] or 0))
                metrics["ctr"] = value(READY, round(float(
                    extra.get("videoThumbnailImpressionsClickRate") or 0), 2))
            else:
                why = extra_error or "YouTube Analytics gave no impressions for this video"
                metrics["impressions"] = value(UNAVAILABLE, reason=why)
                metrics["ctr"] = value(UNAVAILABLE, reason=why)
        for name in METRICS:
            if name not in metrics:
                metrics[name] = value(UNAVAILABLE, reason=YOUTUBE_NEVER.get(
                    name, "YouTube Analytics gives this only for long videos"))
    return {"video": video["id"], "channel": video["channel"], "format": video["format"],
            "platform": "youtube", "source": "youtube_analytics",
            "post_id": video.get("youtube_id"), "checkpoint": checkpoint,
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "published_at": store.iso(published), "published_source": source,
            "measured_at": store.iso(now), "age_days": float(checkpoint),
            "metrics": metrics}


def _analytics_rows(analytics, ids, start, end, metrics) -> dict:
    usage.count("youtube_analytics")
    report = analytics.reports().query(
        ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
        metrics=metrics, dimensions="video", filters="video==" + ",".join(ids),
        maxResults=200).execute()
    names = [h["name"] for h in report.get("columnHeaders", [])]
    return {row[0]: dict(zip(names[1:], row[1:])) for row in report.get("rows") or []}


# ---------- one channel ----------

def collect(channel: str, now=None, buffer=None, youtube_api_key: str = "",
            analytics=None, analytics_error: str = "", root=None,
            project_root=None, session=None) -> dict:
    """Measure the channel's young videos on every platform and append the
    snapshots. Returns {"snapshots": [...], "platforms": {platform: status}}
    where status is {"state": "ok" | "failed" | "not_configured", "detail"}."""

    now = now or store.now_utc()
    folder = store.folder(channel, root)
    videos = store.videos(channel, project_root)
    snapshots, status = [], {}
    done = {(s["video"], s.get("checkpoint")) for s in
            store.read_jsonl(folder / "snapshots.jsonl")
            if s.get("source") == "youtube_analytics"
            and s.get("metrics", {}).get("views", {}).get("state") in (READY, UNAVAILABLE)}

    # Buffer: TikTok, Instagram (and YouTube posts made through Buffer).
    wanted = [(v, service, pid) for v in videos
              for service, pid in (v.get("posts") or {}).items()
              if service != "facebook"]  # not learned from yet (see fetch_metrics)
    if wanted:
        if buffer is None:
            status["buffer"] = {"state": "not_configured",
                                "detail": f"{store.CHANNELS[channel]['buffer_env']} not set"}
        else:
            try:
                posts = buffer_posts(buffer, now=now)
                count = 0
                for video, service, post_id in wanted:
                    post = posts.get(post_id)
                    platform = (post or {}).get("service") or service
                    published, _ = published_time(video, (post or {}).get("sent_at", ""))
                    if not tracked(video, published, now):
                        continue
                    snapshots.append(buffer_snapshot(video, platform, post_id, post, now))
                    count += 1
                status["buffer"] = {"state": "ok", "detail": f"{count} posts measured"}
            except Exception as error:
                status["buffer"] = {"state": "failed", "detail": str(error)[:300]}

    # YouTube direct uploads.
    # (a Short YouTube got on a later day than the others: by that day)
    on_youtube = [{**v, "date": v["youtube_at"][:10], "hour": v["youtube_at"][11:13]}
                  if v.get("youtube_at") else v for v in videos if v.get("youtube_id")]
    if on_youtube:
        items = {}
        if not youtube_api_key:
            status["youtube_data"] = {"state": "not_configured", "detail": "YOUTUBE_API_KEY not set"}
        else:
            try:
                young = [v for v in on_youtube if tracked(v, published_time(v)[0], now)
                         or any(k not in done for k in
                                ((v["id"], c) for c in CHECKPOINTS[v["format"]]))]
                items = youtube_videos([v["youtube_id"] for v in young], youtube_api_key,
                                       session=session)
                count = 0
                for video in young:
                    item = items.get(video["youtube_id"])
                    published, _ = published_time(video, (item or {}).get("published_at", ""))
                    if tracked(video, published, now):
                        snapshots.append(youtube_snapshot(video, item, now))
                        count += 1
                status["youtube_data"] = {"state": "ok", "detail": f"{count} videos measured"}
            except Exception as error:
                status["youtube_data"] = {"state": "failed", "detail": str(error)[:300]}

        # Analytics windows, only when final.
        due = []
        for video in on_youtube:
            item = items.get(video["youtube_id"])
            if items and (item is None or item.get("privacy") != "public"):
                continue
            published, source = published_time(video, (item or {}).get("published_at", ""))
            if published:
                for checkpoint, start, end in windows_due(video, published, now, done):
                    due.append((video, published, source, checkpoint, start, end))
        if due and analytics is None:
            status["youtube_analytics"] = {"state": "not_configured", "detail": analytics_error
                                           or "read-only stats login not connected"}
        elif due:
            try:
                groups = {}
                for entry in due:
                    groups.setdefault((entry[4], entry[5], entry[0]["format"]), []).append(entry)
                count = 0
                for (start, end, fmt), entries in groups.items():
                    ids = [e[0]["youtube_id"] for e in entries]
                    rows = _analytics_rows(analytics, ids, start, end, ANALYTICS_METRICS)
                    extra, extra_error = {}, ""
                    if fmt == "long":
                        try:
                            extra = _analytics_rows(analytics, ids, start, end, LONG_EXTRA)
                        except Exception as error:
                            extra_error = f"impressions not available: {str(error)[:120]}"
                    for video, published, source, checkpoint, s, e in entries:
                        snapshots.append(analytics_snapshot(
                            video, published, source, checkpoint, s, e,
                            rows.get(video["youtube_id"]), extra.get(video["youtube_id"]),
                            extra_error, now))
                        count += 1
                status["youtube_analytics"] = {"state": "ok",
                                               "detail": f"{count} checkpoint windows measured"}
            except Exception as error:
                status["youtube_analytics"] = {"state": "failed", "detail": str(error)[:300]}

    store.append_jsonl(folder / "snapshots.jsonl", snapshots)
    return {"snapshots": snapshots, "platforms": status}


__all__ = ["collect", "CHECKPOINTS", "TOLERANCE", "METRICS", "INSUFFICIENT"]

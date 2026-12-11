"""
AVERAGEKLIPS: high-volume streamer clips (20 a day).

    research    ClipScout: the most-viewed fresh clips from streamers live
                right now and from the games everyone is watching (Twitch,
                Kick; YouTube Gaming trends add names), ranked by what has
                worked on this account, max CLIPS_MAX_PER_STREAMER a day
    production  ClipEditor: hook (Claude, in the kind that works), vertical
                split-screen with gameplay below, word-by-word captions
    quality     ClipInspector: size, length, sound, black frames, hook text
    publishing  ClipPublisher: TikTok, Instagram, YouTube Shorts through the
                clips Buffer account, spread through the day, under each
                platform's daily limit (YouTube: 3 through Buffer). With a
                YouTube login for the channel (CLIPS_YOUTUBE_REFRESH_TOKEN),
                clips past Buffer's 3 go straight to YouTube, so every
                clip is on YouTube (youtube_api=20 a day)
    analytics   ClipAnalyst: views and watch time from Buffer, how many a
                day (CLIPS_DAILY_MIN..CLIPS_DAILY_MAX), report

Runs in batches (CLIPS_BATCH_HOURS_UTC, default 11,13,...,22): each batch makes
its share of what's left of the day's target, so clips are fresh.

    python -m soven.studio averageklips            # this batch
    python -m soven.studio averageklips --list     # show the picks only
    python -m soven.studio averageklips --build    # make videos, don't post
    python -m soven.studio averageklips --now      # post 3 right away (test)
"""

import json
import os
import re
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from soven.content import clip_learning, clips
from soven.studio.core import (
    AnalyticsAgent, Item, Operator, Plan, PlatformLimits, ProductionAgent,
    PublishingAgent, QualityAgent, ResearchAgent, Verdict, OPS_DIR, batch_size,
    batches_left, env_int, is_limit_error, parse_window, spread_slots,
)
from soven.studio import review
from soven.studio.quality import video_problems

CHANNEL = "averageklips"
# Buffer can no longer post to YouTube, so every YouTube Short is uploaded
# directly. A new (verified) channel is refused after about 8-10 uploads a
# day; raise youtube_api with CLIPS_DAILY_CAPS as the channel grows.
# TikTok refused posts for 24 hours after 19 came through apps in a day, and
# its views stopped. Now only the best 3 a day go to TikTok, and they're sent
# to the Buffer phone app to publish by hand (CLIPS_TIKTOK_MODE=notification),
# so they're normal app posts; set CLIPS_TIKTOK_MODE=automatic to auto-post.
DEFAULT_CAPS = {"youtube": 0, "youtube_api": 10, "tiktok": 3}


def tiktok_by_hand() -> set:
    mode = (os.getenv("CLIPS_TIKTOK_MODE") or "notification").strip().lower()
    return {"tiktok"} if mode == "notification" else set()
DIRECT = "youtube_api"  # results/posts key for direct YouTube uploads
# Matches the cron in streamer-clips.yml.
BATCH_HOURS = "11,13,15,17,19,21,22"
YOUTUBE_PREFIX = "CLIPS_"  # CLIPS_YOUTUBE_REFRESH_TOKEN etc.
NOW_TEST_COUNT = 3


def _today_entries(history, day_iso: str) -> list[dict]:
    return [e for e in history
            if (e.get("day") or e.get("date")) == day_iso and e.get("posts")]


class ClipScout(ResearchAgent):
    summary = ("Finds the most-viewed fresh clips from trending streamers and "
               "trending games on Twitch and Kick, ranked by what works here.")

    def discover(self, count, learned, plan):
        sources = clips.default_sources()
        if not sources:
            raise RuntimeError("No clip sources: add TWITCH_CLIENT_ID/TWITCH_CLIENT_SECRET "
                               "or allow Kick in CLIPS_SOURCES.")
        posted = clips.load_posted()
        today = plan.extra.get("streamers_today", Counter())
        per_streamer = env_int("CLIPS_MAX_PER_STREAMER", 2)
        picks = clips.pick_clips(sources, count + len(today), posted,
                                 trend_names=clips.youtube_trend_names(),
                                 learned=learned)
        items = []
        for clip in picks:
            if today[clip.broadcaster_login.lower()] >= per_streamer:
                continue
            kind = clips.clip_kind(clip)
            items.append(Item(clip.id, clip, clip_learning.traits(clip, kind), {
                "kind": kind,
                "label": f"{clip.site} {clip.broadcaster} ({clip.game}) {clip.views:,} views, "
                         f"{clip.seconds:.0f}s, via {clip.origin}: {clip.title} {clip.url}"}))
        return items[:count]


class ClipEditor(ProductionAgent):
    summary = "Makes the vertical split-screen video with a hook and word-by-word captions."

    def __init__(self, channel):
        super().__init__(channel)
        self._router = False

    def router(self):
        if self._router is False:
            self._router = None
            if os.getenv("ANTHROPIC_API_KEY"):
                from soven.runtime import create_runtime
                self._router = create_runtime().router
        return self._router

    def produce(self, item, plan):
        clip = item.subject
        learned = plan.learned
        style = learned.hook_style(item.data["index"], plan.batch, plan.day)
        hook = clips.write_hook(clip, self.router(), style, learned.hook_note())
        title = clips.write_title(clip, hook, self.router(),
                                  getattr(learned, "competitor_note", ""))
        work = clips.DATA_DIR / "work" / clip.id
        raw = clips.download(clip, work / "source.mp4")
        background = clips.background_for(clip, work) if clips.wants_split(clip) else None
        video = clips.make_vertical(raw, clips.VIDEO_DIR / f"{clip.id}.mp4", hook, clip,
                                    work, background=background,
                                    words=clips.transcribe(raw, work))
        item.data.update(hook=hook, title=title, style=style, video=str(video),
                         background=str(background) if background else None,
                         layout="split" if background else "full")
        item.traits.update(layout=item.data["layout"], hook_style=style)
        plan.journal.note("made", item.id, f"{item.data['layout']}, {style} hook: {hook}"
                                           + (f" | title: {title}" if title != hook else ""))
        return item


class ClipInspector(QualityAgent):
    summary = "Checks every clip video and its hook before it can be posted."

    def inspect(self, item, plan):
        problems = video_problems(item.data["video"], clips.WIDTH, clips.HEIGHT,
                                  clips.MIN_CLIP_SECONDS - 1, clips.MAX_CLIP_SECONDS + 2)
        hook = (item.data.get("hook") or "").strip()
        if not hook:
            problems.append("No hook text.")
        elif len(hook) > 90:
            problems.append("Hook too long to read on screen.")
        if any(re.search(p, hook, re.IGNORECASE) for p in clips.BLOCKED_TITLE_WORDS):
            problems.append("Hook has a blocked word.")
        if "[MOCK" in hook or "[BACKUP" in hook:
            problems.append("Hook came from a test provider, not a real AI.")
        return Verdict(not problems, problems)


class ClipPublisher(PublishingAgent):
    summary = "Posts to TikTok, Instagram and YouTube Shorts through Buffer, under daily limits."

    def __init__(self, channel, poster, limits, youtube=None):
        super().__init__(channel)
        self.poster, self.limits, self.youtube = poster, limits, youtube

    def ready(self):
        return self.poster is not None

    def publish(self, item, slot, plan):
        clip = item.subject
        due = plan.slots[slot] if slot < len(plan.slots) else None
        only = plan.services_for(self.poster.services())
        skipped = self.poster.services() - only
        if skipped:
            plan.journal.note("held back", item.id,
                              f"{', '.join(sorted(skipped))}: daily limit reached")
        results = self.poster.post(
            item.data["video"], {}, due_at=due, only=only,
            caption=clips.caption(clip, item.data["hook"], item.data.get("title")),
            title=clips.shorts_title(clip, item.data["hook"], item.data.get("title")),
            youtube_category="24" if clips.is_talk(clip) else "20",
            notify=tiktok_by_hand())
        results = dict(results)
        if self.youtube is not None and not _ok(results.get("youtube")) \
                and plan.allowance.get(DIRECT, 0) > 0:
            results[DIRECT] = self.upload_direct(item, due)
            plan.journal.note("direct", item.id, f"YouTube upload: {results[DIRECT]}")
        used = plan.extra.setdefault("used", Counter())
        for service, result in results.items():
            if str(result).startswith("error") and is_limit_error(result):
                if service != DIRECT:  # the API quota is shared with Lost Sheep
                    self.limits.hit(service, used[service], plan.day)  # when the
                plan.allowance[service] = 0  # project is: what's left varies
                plan.journal.note("limit", item.id,
                                  f"{service} refused after {used[service]} today: {result}")
            elif not str(result).startswith("error"):
                used[service] += 1
        item.data["due"] = due
        return results

    def upload_direct(self, item, due) -> str:
        clip = item.subject
        try:
            return self.youtube.upload_with(item.data["video"], youtube_body(
                clip, item.data["hook"], due, clock=datetime.now(timezone.utc),
                title=item.data.get("title")))
        except Exception as error:
            return f"error: {error}"


def _ok(result) -> bool:
    return result is not None and not str(result).startswith("error")


def youtube_body(clip, hook, due=None, clock=None, title=None) -> dict:
    """The YouTube video resource for a clip uploaded directly: same title
    and caption as through Buffer; a future go-live time is kept by
    uploading it private with publishAt."""

    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    clock = clock or datetime.now(timezone.utc)
    if due:
        when = datetime.fromisoformat(due.replace("Z", "+00:00"))
        if when > clock:
            status.update(privacyStatus="private", publishAt=due)
    tags = [t for t in (clip.broadcaster, clip.game, clip.site, "clips", "shorts") if t]
    return {"snippet": {"title": clips.shorts_title(clip, hook, title),
                        "description": clips.caption(clip, hook, title)[:5000],
                        "tags": tags,
                        "categoryId": "24" if clips.is_talk(clip) else "20"},
            "status": status}


class ClipAnalyst(AnalyticsAgent):
    summary = "Learns from views and watch time, sets the daily volume, writes the report."

    def __init__(self, channel, poster, limits, history=clip_learning.HISTORY,
                 report_path=clip_learning.REPORT, clock=None, direct=False):
        super().__init__(channel)
        self.poster, self.limits, self.direct = poster, limits, direct
        self.history, self.report_path = history, report_path
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def learn(self):
        if self.poster is None:
            return self.empty()
        return clip_learning.learn(self.poster, self.history)

    def empty(self):
        return clip_learning.Learned([])

    def plan(self, learned, mode, count, now):
        moment = self.clock()
        day = moment.date()
        low = env_int("CLIPS_DAILY_MIN", 15)
        high = max(low, env_int("CLIPS_DAILY_MAX", 20))
        target, reason = review.full_volume(CHANNEL, low, high)
        today = _today_entries(clip_learning.performance.load_history(self.history),
                               day.isoformat())
        done = len(today)
        hours = [int(h) for h in (os.getenv("CLIPS_BATCH_HOURS_UTC") or BATCH_HOURS).split(",")
                 if h.strip().isdigit()]
        left = batches_left(hours, moment)
        if count:
            batch, reason = count, f"asked for {count}"
        elif now:
            batch, reason = NOW_TEST_COUNT, "post-now test"
        else:
            batch = batch_size(target, done, left)
            reason += f"; {left} run(s) left today"
        window = parse_window(os.getenv("CLIPS_WINDOW_UTC") or "13-28")
        slots = ([None] * batch if now
                 else spread_slots(day, max(target, done + batch), done, batch, window, moment))
        used = Counter(s for e in today for s in e["posts"])
        allowance = {}
        services = set(self.poster.services()) if self.poster else set()
        if self.direct:
            services.add(DIRECT)
        for service in services:
            cap = self.limits.cap(service, day)
            if cap is not None:
                remaining = max(0, cap - used[service])
                allowance[service] = remaining if now else batch_size(remaining, 0, left)
        try:
            sent = self.sent_status(moment) if mode == "post" else {}
        except Exception as error:
            sent = {"problems": [f"Couldn't check whether recent posts went out: {error}"]}
        for service in sent.get("paused", {}):
            allowance[service] = 0
        streamers = Counter((e.get("streamer") or "").lower() for e in today)
        return Plan(CHANNEL, day, target, done, batch, reason, mode, now, slots, allowance,
                    extra={"used": used, "streamers_today": streamers, "sent": sent})

    def record(self, item, plan):
        clip = item.subject
        from soven.content.video_builder import media_duration
        try:
            seconds = media_duration(item.data["video"])
        except Exception:
            seconds = min(clip.seconds, clips.MAX_CLIP_SECONDS)
        clip_learning.record(clip_learning.entry_for(
            clip, item.data["kind"], item.data["hook"], item.data["style"], seconds,
            item.data.get("due"), item.results, item.data["layout"],
            day=plan.day.isoformat()), self.history)
        posted = clips.load_posted()
        posted[clip.id] = plan.day.isoformat()
        clips.save_posted(posted)
        clips.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (clips.DATA_DIR / f"{clip.id}.json").write_text(json.dumps(
            {**asdict(clip), **{k: v for k, v in item.data.items() if k != "index"},
             "buffer": item.results}, indent=1))

    def sent_status(self, moment, limit=40) -> dict:
        """Did the last day's Buffer posts actually go out? Buffer accepts a
        post and can fail it later (e.g. TikTok refusing it).
        Returns {"problems": [...], "paused": {service: reason}}: a service
        that refused a post in the last 24 hours for posting too much is
        paused (TikTok asks for 24 hours)."""

        result = {"problems": [], "paused": {}}
        if self.poster is None or not hasattr(self.poster, "post_status"):
            return result
        since = moment - timedelta(hours=36)
        recent = []
        for e in clip_learning.performance.load_history(self.history):
            try:
                when = datetime.fromisoformat(f"{e.get('date')}T{e.get('hour') or '00'}:00+00:00")
            except ValueError:
                continue
            if since <= when <= moment + timedelta(hours=1):
                recent += [(s, pid, when) for s, pid in (e.get("posts") or {}).items()
                           if s != DIRECT]
        failed, checked = Counter(), Counter()
        for service, post_id, when in recent[-limit:]:
            try:
                post = self.poster.post_status(post_id)
            except Exception:
                continue
            checked[service] += 1
            if post.get("error") or str(post.get("status", "")).lower() in ("error", "failed"):
                message = (post.get("error") or {}).get("message") or post.get("status")
                failed[(service, message)] += 1
                if is_limit_error(message) and when >= moment - timedelta(hours=24):
                    result["paused"][service] = message
        result["problems"] = [
            f"{service}: {n} of the last {checked[service]} posts failed in Buffer: {message}"
            for (service, message), n in failed.items()]
        return result

    def report(self, learned, plan):
        sent = plan.extra.get("sent") or {}
        if plan.journal:
            for problem in sent.get("problems", []):
                plan.journal.attention(problem)
            for service in sent.get("paused", {}):
                plan.journal.attention(f"{service} paused for this run: it refused posts "
                                       "in the last 24 hours for posting too much.")
        made = plan.done + (plan.journal.count("published") if plan.journal else 0)
        clip_learning.report(learned, self.report_path, extra=[
            f"**Today:** {made} of {plan.target} posted. Daily volume: {plan.reason}.",
            ""])


def direct_youtube():
    """The channel's own YouTube login, when it has one (else None)."""

    from soven.content import youtube_uploader
    if not youtube_uploader.has_login(YOUTUBE_PREFIX):
        return None
    if not youtube_uploader.check(YOUTUBE_PREFIX):
        return None
    return youtube_uploader.YouTubeUploader(prefix=YOUTUBE_PREFIX)


def build(poster=None, connect=True, youtube=None) -> Operator:
    if poster is None and connect:
        poster = clips.buffer_account()
    if youtube is None and connect:
        youtube = direct_youtube()
    limits = PlatformLimits(OPS_DIR / f"{CHANNEL}-limits.json", DEFAULT_CAPS,
                            "CLIPS_DAILY_CAPS")
    return Operator(CHANNEL, ClipScout(CHANNEL), ClipEditor(CHANNEL),
                    ClipInspector(CHANNEL), ClipPublisher(CHANNEL, poster, limits, youtube),
                    ClipAnalyst(CHANNEL, poster, limits, direct=youtube is not None))


def main(args) -> int:
    if clips.is_paused():
        print("Paused (CLIPS_PAUSED).")
        return 0
    mode = "list" if args.list else "build" if args.build else "post"
    operator = build(connect=mode == "post")
    return operator.run(mode, args.count, args.now)

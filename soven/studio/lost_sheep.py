"""
LOST SHEEP: meaningful Orthodox Christian videos (5 a day).

    research    SubjectResearcher (research.py): the day's saint, readings and
                feast from the Orthodox calendar, plus subjects it discovers
                and grounds in real texts (Church Fathers, lives of the
                saints, scripture study, Christian philosophy, reflections);
                never repeats a subject within a year
    production  SermonMaker: Claude writes from the sources only, the
                fact-checker sends back bad drafts, then voice, painted
                scenes (visual storytelling), music, video
    quality     LostSheepInspector: the fact-check again on the final script,
                no repeated titles, and the video itself (size, length,
                sound, black frames)
    publishing  LostSheepPublisher: YouTube (scheduled), TikTok, Instagram
                and Facebook through Buffer, under YouTube's daily upload quota
    analytics   LostSheepAnalyst: views and watch time per format, how many a
                day (LOST_SHEEP_DAILY_MIN..LOST_SHEEP_DAILY_MAX), report

Long YouTube videos (8-12 minutes) on LOST_SHEEP_LONG_DAYS (default Sunday
and Wednesday): Sunday is the Gospel of the day, Wednesday (and any other day)
the full life of a saint of the day. --long makes one on any day.

    python -m soven.studio lost-sheep                # today
    python -m soven.studio lost-sheep --list         # show today's subjects
    python -m soven.studio lost-sheep --build        # make videos, don't post
    python -m soven.studio lost-sheep --date 2026-12-06 --long
"""

import json
import os
import re
import subprocess
import tempfile
import time
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.content import clip_learning, performance
from soven.studio.core import (
    AnalyticsAgent, Item, Operator, Plan, PlatformLimits, ProductionAgent,
    PublishingAgent, QualityAgent, Verdict, OPS_DIR, env_int, is_limit_error,
)
from soven.studio import lost_sheep_experiment as experiment, lost_sheep_repair as repair, review
from soven.studio.quality import video_problems
from soven.studio.research import FOLDER, PILLARS, SubjectResearcher

CHANNEL = "lost-sheep"
REPORT = FOLDER / "report.md"
LONG_HISTORY = FOLDER / "long-videos.jsonl"
CREDITS = FOLDER / "voice-credits.jsonl"   # the balance after each day's run

# YouTube's default API quota (10,000 units a day) covers 6 uploads.
DEFAULT_CAPS = {"youtube": 6}

LONG_DAYS = "sun,wed"   # LOST_SHEEP_LONG_DAYS
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def is_long_day(day: date_type) -> bool:
    days = (os.getenv("LOST_SHEEP_LONG_DAYS") or LONG_DAYS).lower()
    return WEEKDAYS[day.weekday()] in {d.strip()[:3] for d in days.split(",") if d.strip()}


def long_kind(day: date_type) -> str:
    """Sunday: the Gospel of the day. Any other day: a saint's life."""
    return "gospel" if day.weekday() == 6 else "life"

FEATURES = {
    "angle": "Formats",
    "hook_style": "Kinds of opening",
    "length": "Video length",
    "hour": "Posting hour (UTC)",
}


# Long videos always go into a playlist. Shorts too when
# YOUTUBE_SHORTS_PLAYLISTS=1: each costs 50 of the 10,000 daily quota units,
# which the uploads (1,600 each) nearly use up at 6 videos a day.
LONG_PLAYLISTS = {"gospel": "Gospel Sundays", "life": "Lives of the Saints"}


def shorts_playlists() -> bool:
    return (os.getenv("YOUTUBE_SHORTS_PLAYLISTS") or "").strip().lower() in ("1", "true", "yes")


SAVED = ("stats/videos.jsonl", "stats/lost-sheep/long-videos.jsonl",
         "stats/lost-sheep/topics.jsonl", "stats/lost-sheep/repairs.jsonl",
         "stats/lost-sheep/missed.jsonl")    # what a later run needs to not repeat a post


def save_to_repo(branch: str, folder=".", wait=5) -> str:
    """Put the posting history in the repo now. "" when it is there, else
    which step failed (never git's own words: the journal is public).

    The daily run happens on a computer that is erased afterwards, so a video
    only counts as posted for the next run once its line is in the repo. The
    missing lines are added to a separate copy of the newest version, so
    nothing here can clash with, or pick up, any other change."""

    def git(*args, where=folder):
        done = subprocess.run(
            ["git", "-c", "user.name=github-actions[bot]", "-c",
             "user.email=41898282+github-actions[bot]@users.noreply.github.com", *args],
            cwd=where, capture_output=True, text=True, timeout=60,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if done.returncode:
            raise RuntimeError(f"git {args[0]} failed (code {done.returncode})")

    def attempt(copy):
        git("fetch", "origin", branch)
        git("worktree", "add", "--detach", str(copy), "FETCH_HEAD")
        changed = []
        for name in SAVED:
            if not (folder / name).exists():
                continue
            there = (copy / name).read_text(encoding="utf-8") if (copy / name).exists() else ""
            known = set(there.splitlines())
            new = [line for line in (folder / name).read_text(encoding="utf-8").splitlines()
                   if line.strip() and line not in known]
            if new:
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                (copy / name).write_text(there + ("\n" if there and not there.endswith("\n") else "")
                                         + "\n".join(new) + "\n", encoding="utf-8")
                changed.append(name)
        if changed:
            git("add", "--", *changed, where=copy)
            git("commit", "-m", "Stats history: video posted", where=copy)
            git("push", "origin", f"HEAD:refs/heads/{branch}", where=copy)

    def once():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            copy = Path(temp) / "copy"
            try:
                attempt(copy)
            finally:
                try:
                    git("worktree", "remove", "--force", str(copy))
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    pass  # the folder goes anyway

    try:
        folder = Path(folder).resolve()
    except OSError as error:
        return f"the folder can't be read ({type(error).__name__})"
    problem = ""
    for n in range(3):
        if n:
            time.sleep(wait * n)
        try:
            once()
            return ""
        except subprocess.TimeoutExpired as error:
            problem = f"git took too long ({error.timeout:.0f}s)"
        except RuntimeError as error:
            problem = str(error) or "git failed"
        except Exception as error:  # whatever it is, it isn't saved
            problem = f"the copy couldn't be made ({type(error).__name__})"
    return problem


def settle(branch: str, folder=".", wait=5) -> str:
    """Before the day's last save: the history goes in on its own, and is then
    left out of this copy's changes, so the reports can't clash with it."""

    problem = save_to_repo(branch, folder, wait)
    if not problem:
        for name in SAVED:
            if not (Path(folder) / name).exists():
                continue
            def git(*args):
                return subprocess.run(["git", *args], cwd=folder, capture_output=True,
                                      timeout=60).returncode
            if git("cat-file", "-e", f"HEAD:{name}"):
                (Path(folder) / name).unlink()     # new today, and in the repo now
            elif git("checkout", "HEAD", "--", name):
                return "git checkout failed"
    return problem


def must_stop(plan) -> str:
    """Why nothing more may be posted in this run, or "". A save that failed
    is tried once more first: the trouble may have passed."""

    if plan.extra.get("unsaved"):
        return f"{plan.extra['unsaved']} was posted but couldn't be fully saved to the history"
    if plan.extra.get("unpushed"):
        problem = save_to_repo(os.environ["SOVEN_SAVE_BRANCH"])
        if problem:
            return f"{plan.extra['unpushed']} was posted but isn't in the repo yet: {problem}"
        plan.extra.pop("unpushed")
    return ""


def credit_forecast(status: dict | None, videos: list[dict], day: date_type,
                    balances=(), backup: bool = True) -> dict:
    """How long the voice credits last. Daily use comes from the account's own
    balance over the last days (it includes failed videos and everything else
    on the account); until 3 days of balances exist, from what the last 14
    days' posted videos were billed. {} when the balance can't be read."""

    if not status:
        return {}
    since = (day - timedelta(days=14)).isoformat()
    seen = [b for b in balances if since < b.get("date", "") < day.isoformat()
            and b.get("resets") == status.get("resets") and b.get("used", 0) <= status["used"]]
    spent = {}
    for v in videos:
        if since < v.get("date", "") <= day.isoformat() and v.get("characters"):
            spent[v["date"]] = spent.get(v["date"], 0) + v["characters"]
    per_day, basis = (round(sum(spent.values()) / len(spent)) if spent else 0), "posted videos only"
    if seen:
        first = min(seen, key=lambda b: b["date"])
        days = (day - date_type.fromisoformat(first["date"])).days
        if days >= 3:
            per_day, basis = round((status["used"] - first["used"]) / days), "whole account"
    out = {**status, "per_day": per_day, "basis": basis}
    text = f"{status['left']:,} of {status['limit']:,} left"
    if per_day:
        out["days"] = status["left"] // per_day
        text += f", about {out['days']} days at {per_day:,} a day ({basis})"
    text += f" (resets {status.get('resets') or '?'})"
    try:
        until = (date_type.fromisoformat(status.get("resets") or "") - day).days
    except ValueError:
        until = None
    out["short"] = bool(per_day and until is not None and out["days"] < until)
    if out["short"]:
        text += ". They run out before the reset: " + (
            "the backup voice then takes over" if backup else "no videos can be made after that")
    return {**out, "text": text}


def playlist_for(package: dict) -> str | None:
    angle = package.get("angle", "")
    if package.get("format") == "long":
        return LONG_PLAYLISTS.get(angle, "Lives of the Saints")
    if shorts_playlists() and angle in PILLARS:
        return f"{PILLARS[angle]['label']} | Shorts"
    return None


def record_long(path, package: dict) -> None:
    """A long video's line in long-videos.jsonl (for YouTube stats)."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "id": package["id"], "date": package["date"], "kind": package.get("angle", ""),
            "title": (package.get("script") or {}).get("title", ""),
            "youtube_id": package.get("youtube_id", ""),
            "characters": package.get("narration_characters") or 0,
            "voice": package.get("voice") or "eren",
            "thumbnail": bool(package.get("thumbnail_set")),
            "playlist": package.get("playlist", ""),
        }, ensure_ascii=False) + "\n")


def length_bucket(seconds: float) -> str:
    if not seconds:
        return ""
    if seconds < 45:
        return "under 45s"
    if seconds < 60:
        return "45-60s"
    return "60s+"


def spread_hours(hours: list[int], count: int) -> list[int]:
    """At least count posting hours: fills the biggest gaps first."""

    hours = sorted(set(h for h in hours if 0 <= h <= 23)) or [13]
    while len(hours) < count:
        if len(hours) == 1:
            hours.append(min(23, hours[0] + 5) if hours[0] < 23 else hours[0] - 5)
            hours.sort()
            continue
        gap, index = max((hours[i + 1] - hours[i], i) for i in range(len(hours) - 1))
        if gap < 2:
            break
        hours.insert(index + 1, hours[index] + gap // 2)
    return hours


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


class SermonMaker(ProductionAgent):
    summary = ("Writes from the sources only (fact-checked, rewritten when "
               "blocked), then voice, painted scenes, music and video.")

    def __init__(self, channel, router, workroot=None):
        super().__init__(channel)
        self.router = router
        self.workroot = workroot
        self.pipeline = None
        self.voice = self.finder = None
        self.warned = False
        self.earlier = []

    def _setup(self, plan):
        if self.pipeline is None:
            from soven.content.pipeline import ContentPipeline
            from soven.knowledge import Knowledge
            # what the results taught, kept between runs (soven/knowledge.py)
            insights = "\n\n".join(n for n in (getattr(plan.learned, "note", ""),
                                               Knowledge(self.channel).note()) if n)
            self.pipeline = ContentPipeline(self.router, insights=insights)

    def write(self, item, plan) -> dict:
        self._setup(plan)
        fmt = item.data.get("fmt", "short")
        index = item.data.get("index", 0)
        style = plan.learned.hook_style(index, plan.batch, plan.day) if fmt == "short" else ""
        style = item.data.get("hook_style") or style
        slot = "long" if fmt == "long" else f"short-{plan.done + index + 1}"
        calls = len(getattr(self.router, "routing_history", None) or [])
        package = self.pipeline._make(
            item.data["pack"], plan.day, fmt, item.data["angle"], slot,
            earlier=self.earlier if fmt == "short" else None, hook_style=style,
            brief=item.data.get("brief", ""), subject=item.subject)
        if item.data.get("experiment"):
            package["experiments"] = {experiment.TAG: "yes"}
        self._note_writer(package, plan, calls)
        item.data["package"] = package
        return package

    def _note_writer(self, package, plan, calls):
        """Which AI wrote it, from the calls made for this script only."""

        history = getattr(self.router, "routing_history", None) or []
        writer = next((h.get("provider", "") for h in reversed(history[calls:])
                       if h.get("status") == "success"), "")
        if not writer:
            return
        package["writer"] = writer
        if writer != "anthropic" and not self.warned:
            self.warned = True
            def why(entries):
                return next((h["error"] for h in reversed(entries)
                             if h.get("provider") == "anthropic" and h.get("error")), "")
            earlier = why(history[:calls])
            reason = why(history[calls:]) or (
                f"no details, but an earlier call failed: {earlier}" if earlier else "no details")
            plan.journal.attention(f"Claude didn't write today's script ({writer} did): "
                                   f"{reason[:160]}")

    def produce(self, item, plan):
        stop = must_stop(plan)
        if stop:  # nothing more will be posted: don't pay for it
            raise RuntimeError(f"stopped: {stop}")
        if getattr(self.voice, "out_of_credits", False):
            # Don't pay for a script that can't be narrated.
            from soven.content.voice import OUT_OF_CREDITS
            plan.journal.attention(OUT_OF_CREDITS)
            raise RuntimeError(OUT_OF_CREDITS)
        package = self.write(item, plan)
        if package["status"] != "approved":
            return item  # quality control turns it down with the reasons
        if self.voice is None:
            from soven.content.visuals import VisualFinder
            from soven.content.voice import log_credits, narrator
            self.voice = narrator("lost-sheep")
            log_credits(" at the start")
            self.finder = VisualFinder()
        from soven.content import daily_run
        workroot = self.workroot or daily_run.OUTPUT_DIR.parent / "work"
        from soven.content.pixel_art import PAINTING, STAINED_GLASS
        long_video = package.get("format") == "long"
        package["art"] = "painting" if long_video else "stained glass"
        use_style = getattr(self.finder, "use_style", None)  # test stand-ins have none
        if use_style:
            use_style(PAINTING if long_video else STAINED_GLASS)
        pictures = SeenPictures(self.finder)
        video = daily_run.produce(package, self.voice, pictures, workroot)
        if package.get("format") == "short" and not pictures.painted:
            package["pictures"] = "stock"
            plan.journal.attention(f"{package['id']}: no painted scenes could be made (is the "
                                   "OpenAI account out of credit?), so it uses stock pictures.")
        if package.get("voice") == "backup":
            from soven.content.voice import BACKUP_NOTE
            plan.journal.attention(f"{package['id']}: " + BACKUP_NOTE.format(
                reason=package.get("voice_note", "")[:160]))
        package["video_path"] = item.data["video"] = str(video)
        self.pipeline.save(package)
        self.earlier.append(package["script"])
        plan.journal.note("made", item.id, f"{item.data['angle']}: "
                                           f"{package['script'].get('title', '')}")
        return item


class LostSheepInspector(QualityAgent):
    summary = "Fact-checks the final script against its sources and checks the video."

    def __init__(self, channel, history=performance.HISTORY):
        super().__init__(channel)
        self.history = history

    def inspect(self, item, plan):
        from soven.content.safety import ContentSafety
        from soven.content.script_writer import Script

        package = item.data.get("package") or {}
        if package.get("status") != "approved":
            return Verdict(False, [f"script {package.get('status', 'missing')}"]
                           + list(package.get("problems") or []))
        script = package["script"]
        problems = list(ContentSafety().review(Script(**script), item.data["pack"]).problems)
        long_form = package.get("format") == "long"
        if not long_form:
            titles = {_normal(v.get("title")) for v in performance.load_history(self.history)}
            if _normal(script.get("title")) in titles:
                problems.append("Same title as an earlier video.")
        size = (1920, 1080, 240, 1500) if long_form else (1080, 1920, 15, 179)
        problems += video_problems(item.data.get("video", ""), *size)
        return Verdict(not problems, problems)


class LostSheepPublisher(PublishingAgent):
    summary = "Posts to YouTube (scheduled) and TikTok/Instagram/Facebook through Buffer."

    def __init__(self, channel, uploader=None, buffer=None, tiktok=None, limits=None,
                 privacy="public", playlists=None):
        super().__init__(channel)
        self.uploader, self.buffer, self.tiktok = uploader, buffer, tiktok
        self.limits, self.privacy = limits, privacy
        # package -> playlist title (or None); see playlist_for below.
        self.playlists = playlists or playlist_for
        self.warned = set()

    def _warn_once(self, plan, key, text):
        if key not in self.warned and plan.journal:
            self.warned.add(key)
            plan.journal.attention(text)

    def extras(self, video_id, package, plan, item):
        """Thumbnail and playlist after a YouTube upload. A failure here
        never undoes the upload; a login without the permission is reported
        once."""

        from soven.content.youtube_uploader import is_scope_error

        reconnect = ("YouTube login can only upload: run get_youtube_token.py"
                     f"{' --clips' if self.channel != CHANNEL else ''} again to "
                     "allow playlists and thumbnails.")
        if package.get("thumbnail") and hasattr(self.uploader, "set_thumbnail"):
            try:
                self.uploader.set_thumbnail(video_id, package["thumbnail"])
                package["thumbnail_set"] = True
            except Exception as error:
                if is_scope_error(error):
                    self._warn_once(plan, "scope", reconnect)
                else:
                    self._warn_once(plan, "thumb", f"Custom thumbnail refused by YouTube "
                                    f"({str(error)[:160]}). Custom thumbnails need a "
                                    "phone-verified channel (youtube.com/verify).")
        title = self.playlists(package)
        if title and hasattr(self.uploader, "add_to_playlist"):
            try:
                self.uploader.add_to_playlist(video_id, title)
                package["playlist"] = title
            except Exception as error:
                if is_scope_error(error):
                    self._warn_once(plan, "scope", reconnect)
                else:
                    plan.journal.note("playlist", item.id, f"{title}: {str(error)[:160]}")

    def ready(self):
        return any((self.uploader, self.buffer, self.tiktok))

    def youtube_open(self, plan, short: bool) -> bool:
        """Whether YouTube's daily limit leaves room for this one. The long
        video has its own place, kept free by the plan."""

        return plan.allowance.get("youtube", 1) > 0 or not short and bool(
            self.channel != CHANNEL or plan.extra.get("long_kept"))

    def publish(self, item, slot, plan):
        stop = must_stop(plan)
        if stop:
            raise RuntimeError(f"stopped: {stop}, so posting more could repeat it")
        from soven.content import daily_run

        package = item.data["package"]
        video = Path(item.data["video"])
        short = package["format"] == "short"
        if plan.now:
            publish_at = None
        elif short:
            publish_at = plan.slots[slot] if slot < len(plan.slots) else None
        else:
            publish_at = daily_run.schedule_for(package, 0)
        package["publish_at"] = publish_at
        plan.extra["public"] = self.privacy == "public" and not plan.now
        results = {}

        if self.uploader and self.youtube_open(plan, short):
            try:
                video_id = self.uploader.upload(video, package, privacy=self.privacy,
                                                publish_at=publish_at)
                package["youtube_id"] = results["youtube"] = video_id
                self.extras(video_id, package, plan, item)
            except Exception as error:
                results["youtube"] = f"error: {error}"
                if self.channel == CHANNEL and short and "youtube" in plan.allowance:
                    plan.allowance["youtube"] -= 1   # it may have arrived all the same
                if is_limit_error(error) and self.limits:
                    self.limits.hit("youtube", plan.extra.get("youtube_used", 0), plan.day)
                    plan.allowance["youtube"] = 0
                    if self.channel == CHANNEL and re.search(
                            r"quotaExceeded|uploadLimitExceeded", str(error)):   # not a hiccup
                        plan.extra.pop("long_kept", None)   # nor the long video
                    plan.journal.note("limit", item.id, f"youtube: {error}")
            if self.channel == CHANNEL and not short and not plan.extra.pop("long_kept", 0) \
                    and "youtube" in plan.allowance:
                plan.allowance["youtube"] -= 1       # core counts the Shorts
        elif self.uploader:
            plan.journal.note("held back", item.id, "youtube: daily upload quota")

        if self.buffer and short:
            try:
                posted = self.buffer.post(video, package, due_at=publish_at)
                package["buffer"] = posted
                results.update(posted)
            except Exception as error:
                package["buffer_error"] = results["buffer"] = f"error: {error}"

        if self.tiktok and short:
            try:
                package["tiktok_publish_id"] = results["tiktok"] = self.tiktok.upload(
                    video, package)
            except Exception as error:
                package["tiktok_error"] = results["tiktok"] = f"error: {error}"

        if not str(results.get("youtube", "error")).startswith("error"):
            plan.extra["youtube_used"] = plan.extra.get("youtube_used", 0) + 1
        try:
            Path(package["path"]).write_text(json.dumps(package, indent=2, ensure_ascii=False))
        except OSError as error:
            if self.channel != CHANNEL:
                raise
            # It is live: a full disk must not make it look unposted.
            plan.journal.attention(f"{package['id']} was posted, but its file couldn't be "
                                   f"saved: {error}")
        return results


class SeenPictures:
    """The picture finder, remembering whether the chosen ones were painted."""

    def __init__(self, finder):
        self.finder, self.painted = finder, False

    def gather(self, *args, **kwargs):
        found = self.finder.gather(*args, **kwargs)
        self.painted = any(getattr(v, "scene", False) for v in found)
        return found


class LostSheepAnalyst(AnalyticsAgent):
    unsaved = ""     # a posted video whose line couldn't be written
    uploads = ()     # what YouTube itself has from these days (repair.check)

    summary = "Learns which formats and openings hold people, sets the daily volume, reports."

    def __init__(self, channel, buffer, limits, researcher, day=None,
                 history=performance.HISTORY, report_path=REPORT, long_day=False,
                 router=None, youtube=None):
        super().__init__(channel)
        self.youtube = youtube  # the channel's YouTube login, for its stats
        self.router = router  # for turning results into lessons (soven/knowledge.py)
        self.buffer, self.limits, self.researcher = buffer, limits, researcher
        self.day = day
        self.history, self.report_path = history, report_path
        self.long_day = long_day

    def _learned(self, scored):
        for video in scored:
            video.setdefault("length", length_bucket(video.get("seconds") or 0))
        learned = clip_learning.Learned(scored, features=FEATURES, pick_keys=("angle",),
                                        hook_styles=performance.HOOK_STYLES, channel=CHANNEL)
        from soven.learning.memory import production_brief
        learned.note = "\n\n".join(n for n in (performance.insights_note(scored),
                                                 learned.recipe.get("hook_rules", ""),
                                                 learned.competitor_note,
                                                 # the learning system's brief: empty
                                                 # until LEARNING_MODE is "active"
                                                 production_brief(CHANNEL)) if n)
        return learned

    def learn(self):
        if self.buffer is None:
            return self.empty()
        videos = performance.load_history(self.history)
        scored = performance.score(videos, performance.fetch_metrics(self.buffer)) \
            if videos else []
        print(f"Learning from {len(scored)} Lost Sheep videos with stats")
        from soven.knowledge import Knowledge
        Knowledge(self.channel).distil(
            self.router, scored,
            lambda v: f"\"{v.get('title', '')}\" ({v.get('angle', '')}, "
                      f"{v.get('hook_style') or '?'} opening \"{v.get('hook', '')}\", "
                      f"{v.get('seconds') or '?'}s)",
            "Lost Sheep, an Eastern Orthodox Christian channel of short videos")
        return self._learned(scored)

    def empty(self):
        return self._learned([])

    def plan(self, learned, mode, count, now):
        day = self.day or datetime.now(timezone.utc).date()
        low = env_int("LOST_SHEEP_DAILY_MIN", 5)
        high = max(low, env_int("LOST_SHEEP_DAILY_MAX", 5))
        target, reason = review.full_volume(CHANNEL, low, high)
        videos = performance.load_history(self.history)
        today = [v for v in videos if v.get("date") == day.isoformat()]
        done = len(today)
        if count:
            batch, reason = count, f"asked for {count}"
        elif now:
            batch, reason = 1, "post-now test"
        else:
            batch = max(0, target - done)
        hours = spread_hours([int(h) for h in (
            os.getenv("SOVEN_PUBLISH_HOURS_UTC") or "12,15,18,21,23").split(",")
            if h.strip().isdigit()], done + batch)
        from soven.content.daily_run import publish_time
        slots = [publish_time(day, hours[(done + i) % len(hours)]) for i in range(batch)]
        allowance, long_kept = {}, 0
        cap = self.limits.cap("youtube", day) if self.limits else None
        if cap is not None:
            used = repair.used_today(videos, performance.load_history(LONG_HISTORY),
                                     day.isoformat(), self.uploads)
            long_kept = int(self.long_day and cap > used)
            allowance["youtube"] = max(0, cap - used - long_kept)
        # Only scheduled videos are part of the experiment, not --count or --now runs.
        mix = [] if count or now else experiment.slots(videos, day, batch)
        return Plan(CHANNEL, day, target, done, batch, reason, mode, now, slots,
                    allowance, extra={"youtube_used": 0, "experiment": mix,
                                      "long_kept": long_kept,
                                      "posted_kinds": {v.get("angle") for v in today}})

    def record(self, item, plan):
        """The history is what stops a second run from posting the day again,
        so when a line can't be saved nothing more is posted this run, and
        the run ends red."""

        package = item.data["package"]
        try:
            if package.get("format") == "long":
                record_long(LONG_HISTORY, package)
            elif performance.record([package], self.history) != 1:
                raise RuntimeError("nothing was written")
            if package.get("format") != "long":  # so the subject isn't told again
                self.researcher.remember(item.subject, plan.day)
        except Exception:
            plan.extra["unsaved"] = self.unsaved = package["id"]
            raise
        finally:
            try:  # so YouTube can get it later, if it was meant to
                if not self.unsaved and plan.extra.get("public"):
                    repair.note_missed(package, self.history)
            except Exception as error:
                plan.journal.attention(f"{package['id']}: its texts couldn't be kept for "
                                       f"another try ({type(error).__name__}).")
            branch = os.getenv("SOVEN_SAVE_BRANCH")  # only set in the daily run on GitHub
            if branch:
                plan.extra["unpushed"] = package["id"]   # until it is known to be there
            problem = save_to_repo(branch) if branch else ""
            if not problem:
                plan.extra.pop("unpushed", None)
            else:  # tried again before the next video, which waits for it
                plan.journal.attention(f"{package['id']} was posted, but the history couldn't "
                                       f"be saved to the repo yet: {problem}")

    def youtube_report(self):
        if self.youtube is None:
            return
        from soven.content import youtube_stats
        videos = performance.load_history(self.history) + [
            {**v, "format": "long"} for v in performance.load_history(LONG_HISTORY)]
        videos = [{**v, "date": v["youtube_at"][:10]} if v.get("youtube_at") else v
                  for v in videos]    # as late as YouTube got it
        youtube_stats.update("Lost Sheep", videos, FOLDER, self.youtube)

    def voice_credits(self, day) -> dict:
        from soven.content.voice import backup_enabled, credit_status

        status = credit_status()
        found = credit_forecast(
            status, performance.load_history(self.history)
            + performance.load_history(LONG_HISTORY), day, performance.load_history(CREDITS),
            backup=backup_enabled() and bool(os.getenv("OPENAI_API_KEY")))
        if status:
            CREDITS.parent.mkdir(parents=True, exist_ok=True)
            with open(CREDITS, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"date": day.isoformat(), **{
                    k: status[k] for k in ("used", "limit", "resets")}}) + "\n")
        return found

    def report(self, learned, plan):
        made = plan.done + (plan.journal.count("published") if plan.journal else 0)
        formats = ", ".join(f"{PILLARS[k]['label']} {v:.2f}" for k, v in sorted(
            learned.effects.get("angle", {}).items(), key=lambda kv: -kv[1])
            if k in PILLARS) or "not enough stats yet"
        self.youtube_report()
        credits = self.voice_credits(plan.day)
        if credits.get("short") and plan.journal:
            plan.journal.attention(f"Voice credits: {credits['text']}.")
        clip_learning.report(
            learned, self.report_path, title="Lost Sheep: what's working",
            platforms="TikTok + Instagram + Facebook", extra=[
                f"**Today:** {made} of {plan.target} posted. Daily volume: {plan.reason}.",
                f"**Voice credits:** {credits.get('text') or 'balance not readable'}.",
                "", f"**Formats (1.00 = average):** {formats}", ""])


def patient_session():
    """Buffer's answers have a time limit: a silent one must not hold the day."""

    import requests

    class Session(requests.Session):
        def request(self, *args, timeout=None, **kwargs):
            return super().request(*args, timeout=timeout or (15, 300), **kwargs)
    return Session()


def build(day=None, privacy="public", connect=True, long_day=False, router=None):
    """The five Lost Sheep agents and their operator. connect=False builds
    without logging in anywhere (list and build runs)."""

    uploader = buffer = tiktok = None
    journal_notes = []
    if connect:
        from soven.content import buffer_poster, tiktok_uploader, youtube_uploader
        if youtube_uploader.check():
            uploader = youtube_uploader.YouTubeUploader()
        else:
            journal_notes.append("YouTube login failed: posting to the other apps only.")
        if buffer_poster.enabled():
            buffer = buffer_poster.BufferPoster(session=patient_session())
            try:
                print("Buffer channels:", ", ".join(sorted(buffer.services())) or "none")
            except Exception as error:
                journal_notes.append(f"Buffer couldn't be reached ({repair.why(error)}): "
                                     "TikTok and Instagram are left out.")
                buffer = None
            if buffer and not buffer.services():
                journal_notes.append("No Buffer channel is connected.")
                buffer = None
        if not (buffer and "tiktok" in buffer.services()):
            if tiktok_uploader.enabled() and tiktok_uploader.check():
                tiktok = tiktok_uploader.TikTokUploader()
    if router is None:
        from soven.studio.lost_sheep_ai import router as own_router
        router = own_router()

    limits = PlatformLimits(OPS_DIR / f"{CHANNEL}-limits.json", DEFAULT_CAPS,
                            "LOST_SHEEP_DAILY_CAPS")
    researcher = SubjectResearcher(CHANNEL, router=router)
    operator = Operator(
        CHANNEL, researcher, SermonMaker(CHANNEL, router), LostSheepInspector(CHANNEL),
        LostSheepPublisher(CHANNEL, uploader, buffer, tiktok, limits, privacy),
        LostSheepAnalyst(CHANNEL, buffer, limits, researcher, day, long_day=long_day,
                         router=router, youtube=uploader))
    for note in journal_notes:
        operator.journal.attention(note)
    return operator


def make_long(operator: Operator, plan: Plan, mode: str) -> bool:
    """The long video (the Sunday Gospel, or a saint's life on other days):
    same production, checks and publishing as the Shorts."""

    researcher = operator.research
    calendar_day = researcher.calendar.get_day(plan.day)
    kind = long_kind(plan.day)
    if kind == "life" and not calendar_day.stories:
        operator.journal.attention("Saint's-life video skipped: no lives of the saints "
                                   "in today's calendar.")
        return False
    item = Item(f"long-{kind}-{plan.day.isoformat()}",
                {"pillar": kind, "title": calendar_day.title, "found_by": "calendar"},
                {"angle": kind},
                {"pack": calendar_day, "angle": kind, "fmt": "long", "index": 0})
    journal = operator.journal
    if mode == "post" and not operator.publishing.youtube_open(plan, False):
        journal.attention("The long video wasn't made: YouTube's daily limit is used up.")
        return False
    try:
        operator.production.produce(item, plan)
    except Exception as error:
        journal.note("failed", item.id, f"production: {error}")
        return False
    verdict = operator.quality.inspect(item, plan)
    if not verdict.passed:
        journal.note("rejected", item.id, "; ".join(verdict.problems))
        return False
    if mode == "build":
        journal.note("built", item.id, item.data["video"])
        return True
    results = operator.publishing.publish(item, 0, plan)
    journal.note("published", item.id, results)
    if str(results.get("youtube", "error")).startswith("error"):
        return False
    operator.analytics.record(item, plan)
    return True


def finish_day(operator: Operator, plan: Plan, long_video=None) -> bool:
    """After the Shorts: the long video, then what YouTube missed."""

    plan.extra["long_day"] = bool(long_video)
    fine = True
    try:
        if long_video:
            fine = long_video(plan)
    finally:
        branch = os.getenv("SOVEN_SAVE_BRANCH")
        try:
            repair.retry(operator.publishing, plan,
                         (lambda: save_to_repo(branch)) if branch else None)
        except Exception as error:
            plan.journal.attention(f"Late uploads stopped: {repair.why(error)}")
    return fine


def main(args) -> int:
    from soven.content.pipeline import is_paused

    if is_paused():
        print("Paused (SOVEN_CONTENT_PAUSED).")
        return 0
    day = (date_type.fromisoformat(args.date) if args.date
           else datetime.now(timezone.utc).date())
    mode = "list" if args.list else "build" if args.build else "post"
    long_day = bool(args.long or is_long_day(day)) and mode != "list" and not args.now
    if long_day and mode == "post" and any(
            v.get("date") == day.isoformat() for v in performance.load_history(LONG_HISTORY)):
        print(f"The long video for {day} is already posted.")
        long_day = False
    operator = build(day, args.privacy, connect=mode == "post", long_day=long_day)
    if mode == "post":  # what a stopped run posted counts as posted
        try:
            found = repair.check(operator.publishing, day)
            notes, operator.analytics.uploads = found["notes"], found["uploads"]
            branch = os.getenv("SOVEN_SAVE_BRANCH")
            problem = save_to_repo(branch) if branch and notes else ""
        except Exception as error:
            notes, problem = [], repair.why(error)
        for note in notes + ([f"Checking the history: {problem}"] if problem else []):
            operator.journal.attention(note)
        if long_day and any(v.get("date") == day.isoformat()
                            for v in performance.load_history(LONG_HISTORY)):
            long_day = operator.analytics.long_day = False
    long_video = (lambda plan: make_long(operator, plan, mode)) if long_day else None
    # Late uploads only in the normal daily run, never in one started by hand
    # for a date, a number of videos, a test or another visibility.
    normal = mode == "post" and args.privacy == "public" and not (
        args.now or args.long or args.date) and args.count is None
    if normal and not long_video and not operator.publishing.ready():
        normal = False   # nothing to upload with; a finished day stays green
    after = (lambda plan: finish_day(operator, plan, long_video)) if normal else long_video
    code = operator.run(mode, args.count, args.now, after=after)
    if operator.analytics.unsaved:
        print(f"{operator.analytics.unsaved} is live but not fully in the history. Add it by hand "
              "before running this day again, or it may be posted twice.")
        return 1
    return code

"""
SOVEN Daily Run

The whole daily job, start to finish:

    calendar -> scripts (Claude) -> safety -> voice (Eren, ElevenLabs) -> visuals
    -> video (FFmpeg) -> YouTube upload, scheduled through the day
    -> TikTok, Instagram and Facebook through Buffer (when BUFFER_API_KEY is set)
    -> TikTok post with TikTok's own API (when its secrets are set and Buffer
       has no TikTok channel)

Usage:
    python -m soven.content.daily_run                    # today, upload
    python -m soven.content.daily_run --no-upload        # build videos only
    python -m soven.content.daily_run --date 2026-12-06 --long

Settings (environment variables):
    SOVEN_CONTENT_PAUSED=1        kill switch, nothing runs
    SOVEN_PUBLISH_HOURS_UTC       when the 3 Shorts go live, default "13,18,23"
    SOVEN_LONG_PUBLISH_HOUR_UTC   when the Sunday video goes live, default "16"
"""

import argparse
import os
import sys
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.content.pipeline import ContentPipeline, OUTPUT_DIR, is_paused
from soven.content.video_builder import LONG, SHORT, build_video
from soven.content.visuals import VisualFinder
from soven.content.voice import narrator
from soven.logger import logger

VIDEO_DIR = OUTPUT_DIR.parent / "videos"


def publish_time(day: date_type, hour: int) -> str | None:
    """RFC 3339 publish time, or None if that hour already passed."""

    moment = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)

    if moment <= datetime.now(timezone.utc) + timedelta(minutes=15):
        return None

    return moment.isoformat().replace("+00:00", "Z")


def schedule_for(package: dict, short_index: int) -> str | None:
    day = date_type.fromisoformat(package["date"])

    if package["format"] == "long":
        hour = int(os.getenv("SOVEN_LONG_PUBLISH_HOUR_UTC") or "16")
    else:
        # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
        hours = [int(h) for h in (
            os.getenv("SOVEN_PUBLISH_HOURS_UTC") or "13,18,23").split(",")]
        hour = hours[short_index % len(hours)]

    return publish_time(day, hour)


def produce(package: dict, voice, finder, workroot: Path, music_dir=None) -> Path:
    """Build the MP4 for one approved package. music_dir: the channel's own
    music folder (default music/, Lost Sheep's)."""

    script = package["script"]
    long_form = package["format"] == "long"
    layout = LONG if long_form else SHORT
    work = workroot / package["id"]

    # A long video pauses after its opening line; a Short runs straight on.
    joiner = "\n\n" if long_form else " "
    spoken = f"{script['hook']}{joiner}{script['narration']}".strip()
    audio = voice.synthesize(spoken, work / "voice.mp3")
    if getattr(voice, "last_characters", None) is not None:
        package["narration_characters"] = voice.last_characters
    package["voice"] = getattr(voice, "last_voice", "") or "eren"
    if package["voice"] == "backup":
        package["voice_note"] = getattr(voice, "last_backup_reason", "")

    visuals = finder.gather(script, work / "visuals",
                            portrait=not long_form, long_form=long_form)
    if not visuals:
        # Never post a black-screen video: fail this one instead.
        raise RuntimeError("No pictures could be made, so this video was not posted.")
    package["credits"] = [v.credit for v in visuals if v.credit]

    if long_form:
        # Custom thumbnail: the opening picture plus 2-4 big words.
        from soven.content.youtube_uploader import make_thumbnail
        words = (script.get("thumbnail_text") or script.get("icon_subject")
                 or script.get("title") or "")
        try:
            package["thumbnail"] = str(make_thumbnail(
                visuals[0].path, words, work / "thumbnail.jpg"))
        except Exception as error:
            logger.error(f"{package['id']}: thumbnail failed ({error}); "
                         "YouTube will pick a frame instead")

    out = VIDEO_DIR / f"{package['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)

    from soven.content.audio import pick
    from soven.content.music import MUSIC_DIR, track_credit

    music = pick(package["id"], script.get("mood", ""), music_dir or MUSIC_DIR)
    if music:
        package["music"] = music.name
        if track_credit(music):
            package["credits"].append(track_credit(music))

    # Captions show the words as read aloud, timed to the voice.
    return build_video(audio, visuals, getattr(voice, "last_spoken", "") or spoken,
                       out, layout, work / "build", music=music,
                       words=getattr(voice, "last_words", None) or None)


def main(argv=None):
    parser = argparse.ArgumentParser(description="SOVEN daily content run")
    parser.add_argument("--date", help="YYYY-MM-DD, default today (UTC)")
    parser.add_argument("--long", action="store_true",
                        help="also make the long video even if not Sunday")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--tiktok-only", action="store_true",
                        help="test: make one Short and post it to TikTok only")
    parser.add_argument("--buffer-only", action="store_true",
                        help="test: make one Short and post it through Buffer only")
    parser.add_argument("--privacy", default="public",
                        choices=["public", "unlisted", "private"])
    args = parser.parse_args(argv)

    if is_paused():
        print("Paused (SOVEN_CONTENT_PAUSED).")
        return 0

    test_only = args.tiktok_only or args.buffer_only

    uploader = None
    if not args.no_upload and not test_only:
        from soven.content.youtube_uploader import YouTubeUploader, check
        # Test the YouTube login first, so a bad login stops the run before
        # spending money on scripts, voices and videos.
        if not check():
            return 1
        uploader = YouTubeUploader()

    buffer = None
    if not args.no_upload and not args.tiktok_only:
        from soven.content import buffer_poster
        # Buffer is optional too: a Buffer problem never stops YouTube.
        if buffer_poster.enabled() and buffer_poster.check():
            buffer = buffer_poster.BufferPoster()
        elif args.buffer_only:
            if not buffer_poster.enabled():
                print("Buffer test stopped: add the BUFFER_API_KEY secret.")
            return 1

    tiktok = None
    if not args.no_upload and not args.buffer_only:
        from soven.content import tiktok_uploader
        # TikTok is optional: only used once its secrets are set, and a
        # TikTok problem never stops the YouTube uploads.
        if buffer and "tiktok" in buffer.services() and not args.tiktok_only:
            print("TikTok goes through Buffer.")
        elif tiktok_uploader.enabled() and tiktok_uploader.check():
            tiktok = tiktok_uploader.TikTokUploader()
        elif args.tiktok_only:
            if not tiktok_uploader.enabled():
                print("TikTok test stopped: add the TIKTOK_CLIENT_KEY, "
                      "TIKTOK_CLIENT_SECRET and TIKTOK_REFRESH_TOKEN secrets.")
            return 1

    from soven.runtime import create_runtime

    day = (date_type.fromisoformat(args.date) if args.date
           else datetime.now(timezone.utc).date())

    # Learn from how earlier Shorts did on TikTok and Instagram.
    insights, hook_styles = "", None
    if buffer:
        from soven.content import performance
        try:
            insights, hook_styles = performance.learn(buffer, day)
        except Exception as error:
            logger.error(f"Could not read video stats: {error}")

    pipeline = ContentPipeline(create_runtime().router, insights=insights,
                               hook_styles=hook_styles)
    packages = pipeline.run_day(day, include_long=True if args.long else None)
    if test_only:
        # One approved Short is enough for a test post.
        packages = [p for p in packages
                    if p["format"] == "short" and p["status"] == "approved"][:1]

    voice = narrator("lost-sheep")
    finder = VisualFinder()

    workroot = OUTPUT_DIR.parent / "work"
    failures = 0
    short_index = 0

    for package in packages:
        if package["status"] != "approved":
            print(f"[skip] {package['id']}: {package['status']} {package.get('problems')}")
            failures += 1
            continue

        try:
            video = produce(package, voice, finder, workroot)
            package["video_path"] = str(video)
            print(f"[built] {package['id']}: {video}")

            # Same go-live time on every app (None = right away; tests post now).
            publish_at = None if test_only else schedule_for(package, short_index)

            if uploader:
                video_id = uploader.upload(
                    video, package, privacy=args.privacy, publish_at=publish_at,
                )
                package.update(youtube_id=video_id, publish_at=publish_at)
                print(f"[uploaded] {package['id']}: https://youtu.be/{video_id}"
                      f" (goes live {publish_at or 'now'})")

            if buffer and package["format"] == "short":
                try:
                    results = buffer.post(video, package, due_at=publish_at)
                    package["buffer"] = results
                    for service, result in results.items():
                        print(f"[{service}] {package['id']}: {result}")
                except Exception as error:
                    logger.error(f"{package['id']} Buffer failed: {error}")
                    package["buffer_error"] = str(error)
                    if args.buffer_only:
                        failures += 1  # a failed Buffer test must show red

            if tiktok and package["format"] == "short":
                try:
                    publish_id = tiktok.upload(video, package)
                    package["tiktok_publish_id"] = publish_id
                    print(f"[tiktok] {package['id']}: posted ({publish_id})")
                except Exception as error:
                    logger.error(f"{package['id']} TikTok failed: {error}")
                    package["tiktok_error"] = str(error)
                    if args.tiktok_only:
                        failures += 1  # a failed TikTok test must show red
        except Exception as error:
            logger.error(f"{package['id']} failed: {error}")
            package["error"] = str(error)
            failures += 1
        finally:
            if package["format"] == "short":
                short_index += 1
            pipeline.save(package)

    if buffer and not test_only:
        from soven.content import performance
        try:
            saved = performance.record(packages)
            print(f"Saved {saved} Shorts to the stats history.")
        except Exception as error:
            logger.error(f"Could not save the stats history: {error}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

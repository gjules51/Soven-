"""
The jobs the GitHub workflows used to run, step for step.

Each Step lists exactly the credentials and settings its workflow step got
(tests/test_local_jobs.py checks this against the workflow files while they
still exist). A step never sees any other credential: the publishing logins
never reach the review, and the read-only stats logins never reach posting.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field

PY = sys.executable


@dataclass
class Step:
    name: str                       # the workflow step it replaces
    command: list
    secrets: tuple = ()
    settings: tuple = ()            # env name == setting name
    mapped: dict = field(default_factory=dict)    # env name -> setting name
    defaults: dict = field(default_factory=dict)  # env name -> value when the setting is blank
    fixed: dict = field(default_factory=dict)     # env name -> literal value
    always: bool = False            # run even if an earlier step failed
    allow_fail: bool = False        # a failure here doesn't fail the job


@dataclass
class Job:
    name: str
    steps: list
    timeout_minutes: int
    publishes: bool = False
    save_paths: tuple = ()          # committed after the run (stats history)
    save_message: str = ""
    learning_alert: bool = False    # notify when the learning review needs attention
    schedule_utc: str = ""          # "HH:MM", the old cron time; "" = manual only
    workflow: str = ""              # the .github/workflows file it replaces
    pause_variable: str = ""        # GitHub variable that stops that workflow posting


VOICE_AND_LOOK = ("ELEVENLABS_VOICE_NAME", "ELEVENLABS_MODEL", "ELEVENLABS_CHUNK_CHARS",
                  "YOUTUBE_SHORTS_PLAYLISTS")
STYLE = ("SOVEN_VISUAL_STYLE", "SOVEN_IMAGE_MODEL", "SOVEN_IMAGE_QUALITY", "SOVEN_MUSIC_VOLUME")
PRODUCTION_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY",
                   "PEXELS_API_KEY", "OPENVERSE_TOKEN", "YOUTUBE_API_KEY")
REVIEW_KEYS = ("BUFFER_API_KEY", "BUFFER_CLIPS_API_KEY", "YOUTUBE_API_KEY", "ANTHROPIC_API_KEY")


def daily_content(date="", count="", long=False, build=False,
                  tiktok_test=False, buffer_test=False) -> Job:
    """Lost Sheep (was .github/workflows/daily-content.yml)."""

    if tiktok_test:
        command = [PY, "-m", "soven.content.daily_run", "--tiktok-only"]
    elif buffer_test:
        command = [PY, "-m", "soven.content.daily_run", "--buffer-only"]
    else:
        command = [PY, "-m", "soven.studio", "lost-sheep"]
        if date:
            command += ["--date", str(date)]
        if count:
            command += ["--count", str(count)]
        if long:
            command.append("--long")
        if build:
            command.append("--build")
    step = Step(
        "Make and upload today's videos", command,
        secrets=PRODUCTION_KEYS + (
            "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
            "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN",
            "BUFFER_API_KEY"),
        settings=VOICE_AND_LOOK + STYLE + (
            "TIKTOK_PRIVACY", "BUFFER_SERVICES", "SOVEN_CONTENT_PAUSED",
            "SOVEN_PUBLISH_HOURS_UTC", "SOVEN_MUSIC_EFFECT",
            "LOST_SHEEP_DAILY_MIN", "LOST_SHEEP_DAILY_MAX", "LOST_SHEEP_DAILY_CAPS",
            "LOST_SHEEP_LONG_DAYS"),
    )
    saves = not (build or tiktok_test or buffer_test)
    return Job("daily-content", [step], timeout_minutes=150, publishes=not build,
               save_paths=("stats",) if saves else (),
               save_message="Stats history: videos posted {date}",
               schedule_utc="09:17", workflow="daily-content.yml",
               pause_variable="SOVEN_CONTENT_PAUSED")


AVERAGEKLIPS_MODES = ("post", "list", "build", "post-now")


def averageklips(mode="post", count="", long=False) -> Job:
    """Averageklips / YourDailyMindEater (was .github/workflows/averageklips.yml)."""

    if mode not in AVERAGEKLIPS_MODES:
        raise ValueError(f"mode must be one of {AVERAGEKLIPS_MODES}")
    command = [PY, "-m", "soven.studio", "averageklips"]
    if count:
        command += ["--count", str(count)]
    if long:
        command.append("--long")
    command += {"list": ["--list"], "build": ["--build"], "post-now": ["--now"]}.get(mode, [])
    step = Step(
        "Make and post today's videos", command,
        secrets=PRODUCTION_KEYS + (
            "BUFFER_CLIPS_API_KEY", "CLIPS_YOUTUBE_CLIENT_ID", "CLIPS_YOUTUBE_CLIENT_SECRET",
            "CLIPS_YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"),
        settings=VOICE_AND_LOOK + STYLE + (
            "BUFFER_CLIPS_SERVICES", "AVERAGEKLIPS_PAUSED", "AVERAGEKLIPS_DAILY_MIN",
            "AVERAGEKLIPS_DAILY_MAX", "AVERAGEKLIPS_DAILY_CAPS",
            "AVERAGEKLIPS_PUBLISH_HOURS_UTC", "AVERAGEKLIPS_LONG_DAYS", "AVERAGEKLIPS_NAME",
            "SOVEN_WEB_SEARCH_USES"),
        mapped={"SOVEN_LONG_PUBLISH_HOUR_UTC": "AVERAGEKLIPS_LONG_PUBLISH_HOUR_UTC"},
        fixed={"SOVEN_MUSIC_EFFECT": "none"},  # philosophy music isn't slowed into church reverb
    )
    return Job("averageklips", [step], timeout_minutes=100,
               publishes=mode in ("post", "post-now"),
               save_paths=() if mode == "list" else
               ("stats/averageklips", "stats/knowledge", "stats/ops", "stats/usage"),
               save_message="Averageklips stats {date}",
               schedule_utc="10:41", workflow="averageklips.yml",
               pause_variable="AVERAGEKLIPS_PAUSED")


def daily_review() -> Job:
    """End-of-day review + learning review (was .github/workflows/daily-review.yml).
    Read-only: never gets a publishing login."""

    review = Step(
        "Review both channels", [PY, "-m", "soven.studio.review"],
        secrets=REVIEW_KEYS,
        settings=("AVERAGEKLIPS_DAILY_MIN", "AVERAGEKLIPS_DAILY_MAX",
                  "LOST_SHEEP_DAILY_MIN", "LOST_SHEEP_DAILY_MAX"),
    )
    learning = Step(
        "Learning review", [PY, "-m", "soven.learning", "run"],
        secrets=REVIEW_KEYS[:3] + (
            "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
            "CLIPS_YOUTUBE_CLIENT_ID", "CLIPS_YOUTUBE_CLIENT_SECRET",
            "YOUTUBE_STATS_REFRESH_TOKEN", "CLIPS_YOUTUBE_STATS_REFRESH_TOKEN",
            "ANTHROPIC_API_KEY"),
        settings=("LEARNING_MODE",),
        defaults={"LEARNING_MODE": "shadow"},
        always=True,
    )
    return Job("daily-review", [review, learning], timeout_minutes=25,
               save_paths=("stats/ops", "stats/learning", "stats/usage"),
               save_message="End-of-day review {date}", learning_alert=True,
               schedule_utc="04:37", workflow="daily-review.yml")


def buffer_status(post_ids="", account="main") -> Job:
    """Buffer diagnostics (was .github/workflows/buffer-status.yml). Saves nothing."""

    flag = ["--clips"] if account == "clips" else []
    bp = [PY, "-m", "soven.content.buffer_poster"]
    if post_ids == "review":
        commands = [[PY, "-m", "soven.studio.review"]]
    elif post_ids == "channels":
        commands = [bp + ["channels"] + flag]
    elif not post_ids or post_ids.startswith("stats"):
        rest = post_ids[len("stats"):].strip()
        commands = [bp + ["stats"] + ([rest] if rest else []) + flag]
    elif account == "clips":
        commands = [bp + ["status", post_ids, "--clips"]]
    else:
        commands = [bp + ["check"], bp + ["status", post_ids]]
    steps = [Step("Check posts", c, secrets=REVIEW_KEYS) for c in commands]
    return Job("buffer-status", steps, timeout_minutes=15, workflow="buffer-status.yml")


def fetch_music() -> Job:
    """Download tracks in music/**/tracks.txt (was .github/workflows/fetch-music.yml)."""

    step = Step("Fetch tracks", [PY, "tools/fetch_music.py"], allow_fail=True)
    return Job("fetch-music", [step], timeout_minutes=30, save_paths=("music",),
               save_message="Add background music tracks", workflow="fetch-music.yml")


def find_music(query, channel="averageklips", count="3") -> Job:
    """Search Openverse and download (was .github/workflows/find-music.yml)."""

    search = Step("Search Openverse",
                  [PY, "tools/find_music.py", query, "--channel", channel, "--count", str(count)],
                  secrets=("OPENVERSE_TOKEN",))
    fetch = Step("Fetch tracks", [PY, "tools/fetch_music.py"], allow_fail=True)
    return Job("find-music", [search, fetch], timeout_minutes=30, save_paths=("music",),
               save_message="Add music found on Openverse", workflow="find-music.yml")


SCHEDULED = {"daily-review": daily_review, "daily-content": daily_content,
             "averageklips": averageklips}


def all_settings() -> list:
    """Every setting name any job reads (the former GitHub Actions variables)."""

    names = set()
    for job in (daily_content(), averageklips(), daily_review()):
        for step in job.steps:
            names.update(step.settings)
            names.update(step.mapped.values())
    return sorted(names)

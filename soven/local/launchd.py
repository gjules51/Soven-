"""
Schedule the daily jobs with launchd (macOS's own scheduler).

The workflows ran at fixed UTC times; launchd uses local time, so install
converts them for this Mac's current UTC offset. Run `install` again after a
daylight-saving change (`status` tells you when). If the Mac is asleep at
the time, launchd runs the job when it wakes; a publishing run that starts
more than 2 hours late posts nothing (its past go-live slots would all post
at once) and shows a notification instead.

Installing is refused until SOVEN_LOCAL_PUBLISHING=1 (after cutover), so
the Mac and GitHub never both post the same day.
"""

from __future__ import annotations

import datetime as dt
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from soven.local import config as config_mod
from soven.local.jobs import SCHEDULED
from soven.local.runner import PROJECT_ROOT, log_dir

AGENTS = Path.home() / "Library" / "LaunchAgents"
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def label(job: str) -> str:
    return f"com.soven.{job}"


def local_time(utc_hhmm: str, now=None) -> tuple:
    now = now or dt.datetime.now().astimezone()
    hour, minute = (int(x) for x in utc_hhmm.split(":"))
    utc = dt.datetime.combine(now.date(), dt.time(hour, minute), tzinfo=dt.timezone.utc)
    local = utc.astimezone(now.tzinfo)
    return local.hour, local.minute


def plist(job: str, python: str = sys.executable, root: Path = PROJECT_ROOT, now=None) -> dict:
    utc = SCHEDULED[job]().schedule_utc
    hour, minute = local_time(utc, now)
    logs = log_dir()
    return {
        "Label": label(job),
        "ProgramArguments": [python, "-m", "soven.local", "run", job, "--scheduled"],
        "WorkingDirectory": str(root),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "EnvironmentVariables": {"PATH": PATH, "SOVEN_SCHEDULE_UTC": utc},
        "StandardOutPath": str(logs / f"launchd-{job}.log"),
        "StandardErrorPath": str(logs / f"launchd-{job}.log"),
        "ProcessType": "Standard",
    }


def _launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def install(config=None, dry_run=False, out=print) -> int:
    config = config_mod.load() if config is None else config
    if not dry_run and not config_mod.enabled(config, "SOVEN_LOCAL_PUBLISHING"):
        out("Refusing to schedule: set SOVEN_LOCAL_PUBLISHING=1 in config/soven.local.env "
            "only after the GitHub publishing workflows are turned off.")
        return 2
    if not dry_run and sys.platform != "darwin":
        out("launchd is macOS only.")
        return 2
    domain = f"gui/{os.getuid()}"
    for job in SCHEDULED:
        data = plist(job)
        text = plistlib.dumps(data).decode()
        cal = data["StartCalendarInterval"]
        out(f"{label(job)}: daily at {cal['Hour']:02d}:{cal['Minute']:02d} local "
            f"({data['EnvironmentVariables']['SOVEN_SCHEDULE_UTC']} UTC)")
        if dry_run:
            out(text)
            continue
        AGENTS.mkdir(parents=True, exist_ok=True)
        log_dir().mkdir(parents=True, exist_ok=True)
        path = AGENTS / f"{label(job)}.plist"
        _launchctl("bootout", f"{domain}/{label(job)}")
        path.write_text(text)
        result = _launchctl("bootstrap", domain, str(path))
        if result.returncode != 0:
            out(f"  launchctl bootstrap failed: {result.stderr.strip()}")
            return 1
    return 0


def uninstall(out=print) -> int:
    domain = f"gui/{os.getuid()}"
    for job in SCHEDULED:
        path = AGENTS / f"{label(job)}.plist"
        _launchctl("bootout", f"{domain}/{label(job)}")
        if path.exists():
            path.unlink()
        out(f"Removed {label(job)}")
    return 0


def status(out=print) -> int:
    stale = False
    for job in SCHEDULED:
        path = AGENTS / f"{label(job)}.plist"
        if not path.exists():
            out(f"{label(job)}: not installed")
            continue
        installed = plistlib.loads(path.read_bytes())
        want = plist(job)["StartCalendarInterval"]
        have = installed.get("StartCalendarInterval")
        note = "" if want == have else "  <- UTC offset changed: run `launchd install` again"
        stale |= bool(note)
        out(f"{label(job)}: {have['Hour']:02d}:{have['Minute']:02d} local{note}")
    return 1 if stale else 0

"""
Run a job on this Mac the way its GitHub workflow did.

- One copy of a job at a time (file lock, like the workflows' `concurrency`).
- Each step gets only its own credentials from the Keychain, for that
  process only; every other SOVEN credential is blanked, so a stray .env
  can't leak one in.
- Output goes to the terminal and ~/Library/Logs/SOVEN/, with every
  credential value replaced by [NAME].
- Afterwards the job's stats are committed and pushed to GitHub (backup),
  as the workflows did.
- Failures and learning alerts show a macOS notification.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from soven.local import config as config_mod
from soven.local.credentials import CREDENTIALS, Store
from soven.local.jobs import Job, Step

PROJECT_ROOT = config_mod.PROJECT_ROOT
STATE_DIR = PROJECT_ROOT / "data" / "local"
MAX_LATE_MINUTES = 120  # both channels' first go-live slot is ~2.3 h after their run


def log_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "SOVEN"
    return PROJECT_ROOT / "logs" / "local"


class Redactor:
    def __init__(self, secrets: dict):
        # Longest first, so a value inside another is still caught.
        self.pairs = sorted(((v, k) for k, v in secrets.items() if v and len(v) >= 6),
                            key=lambda p: -len(p[0]))

    def __call__(self, text: str) -> str:
        for value, name in self.pairs:
            if value in text:
                text = text.replace(value, f"[{name}]")
        return text


def step_env(step: Step, secrets: dict, config: dict, base=None) -> dict:
    """The environment for one step, mirroring its workflow `env:` block."""

    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k not in CREDENTIALS}
    env.update({name: "" for name in CREDENTIALS})      # blank, so .env can't fill them
    env.update({name: secrets.get(name, "") for name in step.secrets})
    for name in step.settings:
        env[name] = config.get(name, "") or step.defaults.get(name, "")
    for env_name, setting in step.mapped.items():
        env[env_name] = config.get(setting, "") or step.defaults.get(env_name, "")
    env.update(step.fixed)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def notify(title: str, message: str, run=subprocess.run) -> None:
    if sys.platform != "darwin":
        return
    quote = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    script = f"display notification {quote(message[:200])} with title {quote(title)}"
    try:
        run(["osascript", "-e", script], check=False, capture_output=True, timeout=10)
    except Exception:
        pass


class Lock:
    def __init__(self, name: str):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.path = STATE_DIR / f"{name}.lock"
        self.handle = None

    def __enter__(self):
        self.handle = open(self.path, "w")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.handle.close()
            raise RuntimeError(f"{self.path.stem} is already running.")
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()


class Runner:
    def __init__(self, store=None, config=None, popen=subprocess.Popen,
                 git=None, notifier=notify, out=None, root: Path = PROJECT_ROOT, gh=None):
        self.store = store or Store()
        self.config = config_mod.load() if config is None else config
        self.popen = popen
        self.git = git or self._git
        self.notify = notifier
        self.out = out or sys.stdout
        self.root = root
        self.gh = gh or self._gh
        self._synced = False

    # ---- helpers -------------------------------------------------------
    def _git(self, *args, check=False):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True,
                              text=True, check=check)

    def say(self, text: str, log=None) -> None:
        print(text, file=self.out, flush=True)
        if log:
            log.write(text + "\n")
            log.flush()

    def _run_step(self, step: Step, env: dict, redact, log, deadline: float) -> int:
        self.say(f"\n== {step.name}: {' '.join(Path(c).name if i == 0 else c for i, c in enumerate(step.command))}", log)
        process = self.popen(step.command, cwd=self.root, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
        timed_out = []

        def stop():
            timed_out.append(True)
            process.kill()

        timer = threading.Timer(max(1.0, deadline - time.monotonic()), stop)
        timer.daemon = True
        timer.start()
        try:
            for line in process.stdout:
                self.say(redact(line.rstrip("\n")), log)
            code = process.wait()
        finally:
            timer.cancel()
        if timed_out:
            self.say(f"Job timed out after {self.timeout_note}; stopped.", log)
            return 124
        return code

    def _sync(self, log) -> bool:
        """Pick up the latest code and stats before running (fast-forward only).
        The stats history is what tells a channel how much it already posted
        today, so a publishing run must not start from a stale copy."""

        if not (self.root / ".git").exists():
            return False
        result = self.git("pull", "--ff-only", "--quiet")
        if result.returncode != 0:
            self.say("Could not fast-forward from GitHub; the local copy may be stale.", log)
            return False
        return True

    def github_paused(self, job: Job) -> bool:
        """True when GitHub can't publish this job: its workflow is retired, or
        the workflow's pause variable is set (read with your own `gh` login)."""

        if not job.workflow or not (self.root / ".github" / "workflows" / job.workflow).exists():
            return True
        if not job.pause_variable:
            return False
        try:
            result = self.gh("variable", "get", job.pause_variable)
        except Exception:
            return False
        return result.returncode == 0 and result.stdout.strip().lower() in ("1", "true", "yes", "on")

    def _gh(self, *args):
        return subprocess.run(["gh", *args], cwd=self.root, capture_output=True, text=True,
                              timeout=30)

    def publishing_guard(self, job: Job, sync: bool, scheduled: bool,
                         confirm_github_paused: bool, log, now=None) -> int:
        """0 when it's safe to publish; otherwise an exit code, nothing posted.
        Guards against duplicate posts and against bursts of off-schedule posts."""

        if not sync:
            self.say("Refusing to publish with --no-sync: today's stats history from GitHub "
                     "is what prevents posting the same day twice.", log)
            return 3
        if not self._synced:
            self.say("Refusing to publish: could not update today's stats history from "
                     "GitHub, so this run could repeat posts already made today.", log)
            return 3
        if not (self.github_paused(job) or (confirm_github_paused and not scheduled)):
            self.say(f"Refusing to publish: GitHub's {job.workflow} still exists and "
                     f"{job.pause_variable} isn't confirmed as 1 on GitHub, so both could post. "
                     "Set it on GitHub (or pass --confirm-github-paused for a manual run).", log)
            return 4
        if scheduled and job.schedule_utc:
            now = now or dt.datetime.now(dt.timezone.utc)
            hour, minute = (int(x) for x in job.schedule_utc.split(":"))
            due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if due > now:
                due -= dt.timedelta(days=1)
            late = (now - due).total_seconds() / 60
            if late > MAX_LATE_MINUTES:
                self.say(f"Refusing to publish: this scheduled run started {late / 60:.1f} h late "
                         "(the Mac was asleep or off). Go-live times already past would all post "
                         "at once. Run it by hand if you still want today's posts.", log)
                return 5
        return 0

    def _save(self, job: Job, log) -> bool:
        paths = [p for p in job.save_paths if (self.root / p).exists()]
        if not paths:
            return True
        for path in paths:
            self.git("add", "-A", path)
        if self.git("diff", "--cached", "--quiet").returncode == 0:
            return True
        message = job.save_message.format(date=dt.datetime.now(dt.timezone.utc).date().isoformat())
        if self.git("commit", "-m", message, "--", *paths).returncode != 0:
            self.say("Could not commit stats.", log)
            return False
        if not config_mod.enabled(self.config, "SOVEN_GIT_PUSH"):
            self.say("Stats committed locally (SOVEN_GIT_PUSH=0).", log)
            return True
        for attempt in range(3):
            if (self.git("pull", "--rebase", "--autostash", "--quiet").returncode == 0
                    and self.git("push", "--quiet").returncode == 0):
                self.say("Stats saved and backed up to GitHub.", log)
                return True
            time.sleep(5)
        self.say("Stats committed, but the push to GitHub failed; it will go with the next run.", log)
        return False

    # ---- the job -------------------------------------------------------
    def run(self, job: Job, allow_publish: bool = False, sync: bool = True,
            scheduled: bool = False, confirm_github_paused: bool = False, now=None) -> int:
        if job.publishes and not (allow_publish or
                                  config_mod.enabled(self.config, "SOVEN_LOCAL_PUBLISHING")):
            self.say(f"{job.name} would publish, but this Mac isn't the publisher yet "
                     "(SOVEN_LOCAL_PUBLISHING is off). Pause the GitHub workflow first, then "
                     "rerun with --allow-publish, or use a build-only mode.")
            return 2

        log_dir().mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        log_path = log_dir() / f"{job.name}_{stamp}.log"
        with Lock(job.name), open(log_path, "w") as log:
            os.chmod(log_path, 0o600)
            self.say(f"SOVEN {job.name} — log: {log_path}", log)
            self._synced = self._sync(log) if sync else False
            if job.publishes:
                code = self.publishing_guard(job, sync, scheduled, confirm_github_paused, log, now)
                if code:
                    self.notify(f"SOVEN {job.name}: nothing posted", "See " + str(log_path))
                    return code
            needed = sorted({s for step in job.steps for s in step.secrets})
            secrets = self.store.load(needed)
            missing = [n for n in needed if not secrets[n]]
            if missing:
                self.say("Not in Keychain (left blank, as an unset GitHub secret was): "
                         + ", ".join(missing), log)
            redact = Redactor(secrets)
            deadline = time.monotonic() + job.timeout_minutes * 60
            self.timeout_note = f"{job.timeout_minutes} minutes"

            failed, learning_failed = [], False
            for step in job.steps:
                if failed and not step.always:
                    self.say(f"\n== {step.name}: skipped (an earlier step failed)", log)
                    continue
                code = self._run_step(step, step_env(step, secrets, self.config), redact, log, deadline)
                if code != 0:
                    self.say(f"{step.name} exited with {code}", log)
                    if step.name == "Learning review":
                        learning_failed = True
                    if not step.allow_fail:
                        failed.append(step.name)

            if job.learning_alert and (learning_failed or
                                       (self.root / "stats/learning/ALERT.md").exists()):
                self.notify("SOVEN learning review needs attention",
                            "See stats/learning/ALERT.md and " + str(log_path))
            saved = self._save(job, log) if job.save_paths else True
            if failed:
                self.notify(f"SOVEN {job.name} failed", ", ".join(failed) + f" — {log_path}")
                self.say(f"\nFAILED: {', '.join(failed)}", log)
                return 1
            self.say(f"\nDone{'' if saved else ' (stats not pushed)'}.", log)
            return 0

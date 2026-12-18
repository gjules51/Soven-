"""Local publishing: Keychain store, config, runner, connect, verify, launchd.
No network, no real Keychain."""

import datetime as dt
import io
import subprocess
import sys
import types

import pytest

from soven.local import config as config_mod
from soven.local import connect, credentials, launchd, runner, verify
from soven.local.jobs import Job, Step

SECRET = "1//super-secret-refresh-token"


class FakeKeychain:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get_password(self, service, name):
        assert service == "SOVEN"
        return self.values.get(name)

    def set_password(self, service, name, value):
        self.values[name] = value

    def delete_password(self, service, name):
        del self.values[name]


def store(values=None):
    return credentials.Store(FakeKeychain(values))


# ---- credentials -------------------------------------------------------------

def test_store_round_trip_and_unknown_names():
    s = store()
    s.set("TIKTOK_REFRESH_TOKEN", ' "abc" \n')
    assert s.get("TIKTOK_REFRESH_TOKEN") == "abc"
    assert s.load(["TIKTOK_REFRESH_TOKEN", "BUFFER_API_KEY"]) == {
        "TIKTOK_REFRESH_TOKEN": "abc", "BUFFER_API_KEY": ""}
    with pytest.raises(credentials.CredentialError):
        s.get("SOMETHING_ELSE")
    with pytest.raises(credentials.CredentialError):
        s.set("BUFFER_API_KEY", "  ")
    assert s.delete("TIKTOK_REFRESH_TOKEN") and not s.delete("TIKTOK_REFRESH_TOKEN")


def test_refuses_anything_but_the_macos_keychain(monkeypatch):
    plaintext = type("PlaintextKeyring", (), {"__module__": "keyrings.alt.file"})()
    monkeypatch.setitem(sys.modules, "keyring", types.SimpleNamespace(get_keyring=lambda: plaintext))
    monkeypatch.delenv("SOVEN_KEYRING_ANY", raising=False)
    with pytest.raises(credentials.CredentialError, match="only in the macOS Keychain"):
        credentials.Store().get("BUFFER_API_KEY")


def test_plaintext_warnings(tmp_path):
    (tmp_path / ".env").write_text(f"BUFFER_API_KEY={SECRET}\nSOVEN_ENV=dev\n")
    (tmp_path / "youtube_token.json").write_text("{}")
    warnings = credentials.plaintext_warnings(tmp_path)
    assert len(warnings) == 2 and "BUFFER_API_KEY" in warnings[0]
    assert all(SECRET not in w for w in warnings)


# ---- config ------------------------------------------------------------------

def test_config_refuses_credentials_and_misplaced_switches(tmp_path):
    shared, local = tmp_path / "soven.env", tmp_path / "soven.local.env"
    shared.write_text("SOVEN_PUBLISH_HOURS_UTC=12,15\n")
    local.write_text("SOVEN_LOCAL_PUBLISHING=1\nSOVEN_PUBLISH_HOURS_UTC=9\n")
    cfg = config_mod.load(shared, local)
    assert cfg["SOVEN_PUBLISH_HOURS_UTC"] == "9" and config_mod.enabled(cfg, "SOVEN_LOCAL_PUBLISHING")
    assert config_mod.enabled(config_mod.load(tmp_path / "x", tmp_path / "y"), "SOVEN_GIT_PUSH")

    shared.write_text("BUFFER_API_KEY=abc\n")
    with pytest.raises(config_mod.ConfigError, match="credential"):
        config_mod.load(shared, local)
    shared.write_text("SOVEN_LOCAL_PUBLISHING=1\n")
    with pytest.raises(config_mod.ConfigError, match="this Mac only"):
        config_mod.load(shared, local)


# ---- runner ------------------------------------------------------------------

class FakeGit:
    def __init__(self, staged=True, push_ok=True):
        self.calls, self.staged, self.push_ok = [], staged, push_ok

    def __call__(self, *args, **kw):
        self.calls.append(args)
        code = 0
        if args[:2] == ("diff", "--cached"):
            code = 1 if self.staged else 0
        if args[0] == "push" and not self.push_ok:
            code = 1
        return subprocess.CompletedProcess(args, code, "", "")


def make_runner(tmp_path, monkeypatch, values=None, cfg=None, git=None):
    monkeypatch.setattr(runner, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(runner, "log_dir", lambda: tmp_path / "logs")
    (tmp_path / "stats").mkdir(exist_ok=True)
    (tmp_path / ".git").mkdir(exist_ok=True)
    notes, out = [], io.StringIO()
    r = runner.Runner(store=store(values), config={"SOVEN_GIT_PUSH": "1", **(cfg or {})},
                      git=git or FakeGit(), notifier=lambda t, m: notes.append(t), out=out,
                      root=tmp_path)
    return r, notes, out


def py(code):
    return [sys.executable, "-c", code]


def test_runner_gives_step_its_secret_and_hides_it_in_output(tmp_path, monkeypatch):
    r, notes, out = make_runner(tmp_path, monkeypatch, {"BUFFER_API_KEY": SECRET,
                                                        "TIKTOK_REFRESH_TOKEN": "other-secret-123"})
    job = Job("t", [Step("show", py(
        "import os; print('key', os.environ['BUFFER_API_KEY']); "
        "print('tiktok', repr(os.environ['TIKTOK_REFRESH_TOKEN']))"),
        secrets=("BUFFER_API_KEY",))], timeout_minutes=1,
        save_paths=("stats",), save_message="Stats {date}")
    assert r.run(job, sync=False) == 0
    text = out.getvalue()
    assert "key [BUFFER_API_KEY]" in text and SECRET not in text
    assert "tiktok ''" in text                              # not this step's credential
    logs = list((tmp_path / "logs").glob("t_*.log"))
    assert logs and SECRET not in logs[0].read_text()
    assert (logs[0].stat().st_mode & 0o777) == 0o600
    calls = r.git.calls
    assert ("add", "-A", "stats") in calls and ("push", "--quiet") in calls
    assert not notes


def test_publishing_job_refused_until_this_mac_is_the_publisher(tmp_path, monkeypatch):
    r, _, out = make_runner(tmp_path, monkeypatch)
    job = Job("pub", [Step("x", py("print('posted')"))], timeout_minutes=1, publishes=True)
    assert r.run(job) == 2 and "posted" not in out.getvalue()
    assert r.run(job, allow_publish=True) == 0 and "posted" in out.getvalue()
    r2, _, out2 = make_runner(tmp_path, monkeypatch, cfg={"SOVEN_LOCAL_PUBLISHING": "1"})
    assert r2.run(job) == 0


def test_failed_step_skips_the_rest_but_always_steps_and_save_run(tmp_path, monkeypatch):
    r, notes, out = make_runner(tmp_path, monkeypatch)
    job = Job("f", [Step("one", py("raise SystemExit(3)")),
                    Step("two", py("print('two ran')")),
                    Step("Learning review", py("print('learning ran')"), always=True)],
              timeout_minutes=1, save_paths=("stats",), save_message="m")
    assert r.run(job, sync=False) == 1
    text = out.getvalue()
    assert "two: skipped" in text and "learning ran" in text and "two ran" not in text
    assert ("add", "-A", "stats") in r.git.calls
    assert notes == ["SOVEN f failed"]


def test_learning_alert_notifies(tmp_path, monkeypatch):
    r, notes, _ = make_runner(tmp_path, monkeypatch)
    (tmp_path / "stats" / "learning").mkdir(parents=True)
    (tmp_path / "stats" / "learning" / "ALERT.md").write_text("x")
    job = Job("rev", [Step("Learning review", py("pass"))], timeout_minutes=1, learning_alert=True)
    assert r.run(job, sync=False) == 0
    assert notes == ["SOVEN learning review needs attention"]


def test_no_push_when_disabled_and_lock_blocks_second_copy(tmp_path, monkeypatch):
    r, _, out = make_runner(tmp_path, monkeypatch, cfg={"SOVEN_GIT_PUSH": "0"})
    job = Job("s", [Step("x", py("pass"))], timeout_minutes=1, save_paths=("stats",), save_message="m")
    assert r.run(job, sync=False) == 0
    assert ("push", "--quiet") not in r.git.calls and "committed locally" in out.getvalue()
    with runner.Lock("s"):
        with pytest.raises(RuntimeError, match="already running"):
            r.run(job, sync=False)


def test_timeout_kills_a_silent_step(tmp_path, monkeypatch):
    r, _, out = make_runner(tmp_path, monkeypatch)
    job = Job("slow", [Step("x", py("import time; time.sleep(30)"))], timeout_minutes=0)
    assert r.run(job, sync=False) == 1 and "timed out" in out.getvalue()


# ---- connect -----------------------------------------------------------------

class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.content, self.text = body, status, b"x", ""

    def json(self):
        return self.body


class Session:
    def __init__(self, body):
        self.body, self.calls = body, []

    def post(self, url, data=None, **kw):
        self.calls.append((url, data))
        return Resp(self.body)


def test_connect_youtube_saves_to_keychain_only(capsys):
    s = store({"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "csecret"})
    session = Session({"refresh_token": SECRET})
    links = []
    name = connect.connect_youtube("averageklips", "stats", store=s, session=session,
                                   ask=lambda p: "http://localhost/?code=4/abc&scope=x",
                                   open_link=links.append)
    assert name == "CLIPS_YOUTUBE_STATS_REFRESH_TOKEN"
    assert s.get(name) == SECRET
    assert "yt-analytics.readonly" in links[0] and "client_id=cid" in links[0]
    assert session.calls[0][1]["code"] == "4/abc" and session.calls[0][1]["client_secret"] == "csecret"
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_connect_needs_client_credentials_first():
    with pytest.raises(credentials.CredentialError, match="YOUTUBE_CLIENT_ID"):
        connect.connect_youtube("lost-sheep", store=store(), ask=None, open_link=None)
    with pytest.raises(credentials.CredentialError, match="TIKTOK_CLIENT_KEY"):
        connect.connect_tiktok(store=store(), ask=None, open_link=None)


def test_connect_tiktok_saves_to_keychain(capsys):
    s = store({"TIKTOK_CLIENT_KEY": "key", "TIKTOK_CLIENT_SECRET": "sec"})
    session = Session({"refresh_token": SECRET, "scope": "video.publish", "error": {"code": "ok"}})
    connect.connect_tiktok(store=s, session=session, ask=lambda p: " code1 ", open_link=lambda l: None)
    assert s.get("TIKTOK_REFRESH_TOKEN") == SECRET
    assert session.calls[0][1]["code"] == "code1"
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


# ---- verify ------------------------------------------------------------------

def test_verify_runs_each_check_with_only_its_credentials_and_redacts():
    values = {name: f"secret-value-{name}" for name in credentials.CREDENTIALS}
    seen = []

    def run(command, env=None, **kw):
        seen.append((command[-1], {k for k, v in env.items() if k in credentials.CREDENTIALS and v}))
        return subprocess.CompletedProcess(command, 0, f"ok {env.get('BUFFER_API_KEY', '')}\n", "")

    lines = []
    assert verify.verify_all(store=store(values), config={}, out=lines.append, run=run)
    checks = dict(seen)
    assert checks["youtube-lost-sheep-stats"] == {"YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
                                                  "YOUTUBE_STATS_REFRESH_TOKEN"}
    assert checks["buffer-averageklips"] == {"BUFFER_CLIPS_API_KEY"}
    assert all("secret-value" not in line for line in lines)
    assert any("[BUFFER_API_KEY]" in line for line in lines)


# ---- launchd -----------------------------------------------------------------

def test_launchd_plist_uses_local_time_for_the_old_utc_schedule(tmp_path):
    new_york = dt.datetime(2026, 12, 18, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=-5)))
    data = launchd.plist("daily-content", python="/venv/bin/python", root=tmp_path, now=new_york)
    assert data["StartCalendarInterval"] == {"Hour": 4, "Minute": 17}   # 09:17 UTC
    assert data["ProgramArguments"] == ["/venv/bin/python", "-m", "soven.local", "run",
                                        "daily-content", "--scheduled"]
    assert data["EnvironmentVariables"]["SOVEN_SCHEDULE_UTC"] == "09:17"
    assert not any(name in str(data) for name in credentials.CREDENTIALS)


def test_launchd_install_refused_before_cutover():
    lines = []
    assert launchd.install(config={"SOVEN_LOCAL_PUBLISHING": "0"}, out=lines.append) == 2
    assert "Refusing" in lines[0]

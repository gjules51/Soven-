"""Local-first migration: Buffer stays the Instagram/TikTok route, for both
channels, with Keychain credentials, the right account per channel, the same
post settings, and no duplicate or interrupted posts. No network."""

import datetime as dt
import io
import re
import subprocess
import sys
from pathlib import Path

import pytest

from soven.content import buffer_poster as bp
from soven.content.tiktok_uploader import build_caption
from soven.local import channels as ch
from soven.local import jobs, runner, verify
from soven.local.credentials import CREDENTIALS, Store
from soven.local.runner import step_env
from soven.studio import averageklips as ak
from soven.studio import core
from soven.studio import lost_sheep as ls

ROOT = Path(__file__).resolve().parent.parent


class FakeKeychain:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get_password(self, service, name):
        return self.values.get(name)

    def set_password(self, service, name, value):
        self.values[name] = value

    def delete_password(self, service, name):
        del self.values[name]


def all_stored(**overrides):
    values = {name: f"kc-{name.lower()}-value" for name in CREDENTIALS}
    values.update(overrides)
    return Store(FakeKeychain({k: v for k, v in values.items() if v}))


def chan(service, name="acct", disconnected=False, locked=False, paused=False, cid=None):
    return {"id": cid or f"c-{service}", "name": name, "service": service,
            "isDisconnected": disconnected, "isLocked": locked, "isQueuePaused": paused}


class FakePoster:
    organization_id = "org"

    def __init__(self, found):
        self.found = found

    def graphql(self, query, variables=None):
        assert "channels(" in query  # verification only reads
        return {"channels": self.found}


# ---- 1. Buffer verification, both accounts ------------------------------------

HEALTHY = [chan("instagram", "lostsheep.vision"), chan("tiktok", "lostsheep.vision")]


@pytest.mark.parametrize("channel_id", ["lost-sheep", "averageklips"])
def test_buffer_account_with_instagram_and_tiktok_passes(channel_id):
    env = {"SOVEN_EXPECT_DIRECT_YOUTUBE": "1"}
    ok, lines = verify.buffer_report(channel_id, FakePoster(HEALTHY), env)
    assert ok, lines
    assert "instagram: ok (lostsheep.vision)" in lines and "tiktok: ok (lostsheep.vision)" in lines
    assert lines[-1].startswith(ch.CHANNELS[channel_id].name)


@pytest.mark.parametrize("channel_id", ["lost-sheep", "averageklips"])
@pytest.mark.parametrize("found,problem", [
    ([chan("tiktok")], "instagram: FAIL not connected"),
    ([chan("instagram")], "tiktok: FAIL not connected"),
    ([chan("instagram", disconnected=True), chan("tiktok")], "instagram: FAIL disconnected or locked"),
    ([chan("instagram"), chan("tiktok", locked=True)], "tiktok: FAIL disconnected or locked"),
    ([chan("instagram", paused=True), chan("tiktok")], "instagram: FAIL queue paused"),
])
def test_buffer_account_problems_fail_verification(channel_id, found, problem):
    ok, lines = verify.buffer_report(channel_id, FakePoster(found), {"SOVEN_EXPECT_DIRECT_YOUTUBE": "1"})
    assert not ok
    assert any(line.startswith(problem) for line in lines), lines


def test_a_services_setting_that_drops_instagram_fails():
    env = {"BUFFER_SERVICES": "tiktok"}
    ok, lines = verify.buffer_report("lost-sheep", FakePoster(HEALTHY), env)
    assert not ok and any("instagram: FAIL not in BUFFER_SERVICES" in line for line in lines)


def test_one_connected_channel_of_a_service_is_enough():
    found = HEALTHY + [chan("instagram", "old", disconnected=True, cid="c-old")]
    assert verify.buffer_report("lost-sheep", FakePoster(found), {})[0]


def test_averageklips_buffer_youtube_follows_direct_login():
    # With its own YouTube login, Buffer must not post YouTube (no doubles)...
    ok, lines = verify.buffer_report("averageklips", FakePoster(HEALTHY), {"SOVEN_EXPECT_DIRECT_YOUTUBE": "1"})
    assert ok and not any(line.startswith("youtube") for line in lines)
    # ...without it, Buffer's YouTube channel is part of the route and must be there.
    ok, lines = verify.buffer_report("averageklips", FakePoster(HEALTHY), {"SOVEN_EXPECT_DIRECT_YOUTUBE": "0"})
    assert not ok and any(line.startswith("youtube: FAIL") for line in lines)


def test_verify_runs_both_buffer_accounts_with_only_their_own_key():
    seen = {}

    def run(command, env=None, **kw):
        name = command[-1]
        seen[name] = ({k for k in CREDENTIALS if env.get(k)}, env.get("SOVEN_EXPECT_DIRECT_YOUTUBE"))
        return subprocess.CompletedProcess(command, 0, "x: ok\nsummary\n", "")

    lines = []
    assert verify.verify_all(store=all_stored(), config={}, out=lines.append, run=run)
    assert seen["buffer-lost-sheep"] == ({"BUFFER_API_KEY"}, None)
    assert seen["buffer-averageklips"] == ({"BUFFER_CLIPS_API_KEY"}, "1")


# ---- 2. Buffer credentials come from the Keychain only ------------------------

def test_preflight_passes_with_everything_in_keychain(tmp_path):
    ok, lines = verify.preflight(all_stored(), root=tmp_path, environ={})
    assert ok, lines
    assert any("Lost Sheep Vision: Buffer (BUFFER_API_KEY)" in l and l.startswith("PASS") for l in lines)
    assert any("YourDailyMindEater: Buffer (BUFFER_CLIPS_API_KEY)" in l and l.startswith("PASS") for l in lines)


@pytest.mark.parametrize("missing,channel", [("BUFFER_API_KEY", "Lost Sheep Vision"),
                                             ("BUFFER_CLIPS_API_KEY", "YourDailyMindEater")])
def test_preflight_fails_when_a_buffer_key_is_not_in_keychain(tmp_path, missing, channel):
    ok, lines = verify.preflight(all_stored(**{missing: ""}), root=tmp_path, environ={})
    assert not ok
    assert any(l.startswith("FAIL") and channel in l and missing in l for l in lines)


def test_preflight_fails_on_plaintext_buffer_key(tmp_path):
    (tmp_path / ".env").write_text("BUFFER_CLIPS_API_KEY=plain-text-key-123\n")
    ok, lines = verify.preflight(all_stored(), root=tmp_path, environ={})
    assert not ok and any("plaintext" in l and "BUFFER_CLIPS_API_KEY" in l for l in lines)
    assert not any("plain-text-key-123" in l for l in lines)


def test_shell_exported_buffer_key_is_never_used(tmp_path):
    shell = {"BUFFER_API_KEY": "from-the-shell", "PATH": "/bin"}
    ok, lines = verify.preflight(all_stored(), root=tmp_path, environ=shell)
    assert any("ignored" in l and "BUFFER_API_KEY" in l for l in lines)
    step = jobs.daily_content().steps[0]
    env = step_env(step, all_stored().load(step.secrets), {}, base=shell)
    assert env["BUFFER_API_KEY"] == "kc-buffer_api_key-value"
    assert env["BUFFER_CLIPS_API_KEY"] == ""


def test_dotenv_cannot_refill_a_blanked_buffer_key(tmp_path):
    """soven/settings.py calls load_dotenv(): it must not fill in credentials the
    runner deliberately left blank for a step."""

    dotenv = tmp_path / ".env"
    dotenv.write_text("BUFFER_CLIPS_API_KEY=from-dotenv\n")
    step = jobs.daily_content().steps[0]
    env = step_env(step, {}, {}, base={"PATH": "/usr/bin:/bin"})
    code = ("import os, sys; from dotenv import load_dotenv; load_dotenv(sys.argv[1]); "
            "print(repr(os.environ['BUFFER_CLIPS_API_KEY']))")
    out = subprocess.run([sys.executable, "-c", code, str(dotenv)], env=env,
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out == "''"


# ---- 3. Channel-to-credential mapping ------------------------------------------

def publishing_step(channel):
    job = {"daily-content": jobs.daily_content, "averageklips": jobs.averageklips}[channel.job]()
    return job, job.steps[0]


@pytest.mark.parametrize("channel", ch.CHANNELS.values(), ids=lambda c: c.id)
def test_each_channel_gets_its_own_buffer_and_youtube_login_only(channel):
    other = next(c for c in ch.CHANNELS.values() if c is not channel)
    job, step = publishing_step(channel)
    assert channel.buffer_key in step.secrets and channel.youtube_publishing in step.secrets
    assert other.buffer_key not in step.secrets
    assert other.youtube_publishing not in step.secrets
    assert channel.buffer_services in step.settings
    assert job.pause_variable == channel.pause_variable
    assert verify.CHECKS[f"buffer-{channel.id}"] == (channel.buffer_key,)
    assert channel.youtube_publishing in verify.CHECKS[f"youtube-{channel.id}-publishing"]


def test_mapping_defaults_match_the_publishing_code(monkeypatch):
    assert ch.LOST_SHEEP.buffer_default == bp.DEFAULT_SERVICES
    made = {}

    class Capture:
        def __init__(self, **kw):
            made.update(kw)

        def channels(self):
            return [chan("instagram")]

    monkeypatch.setattr(bp, "BufferPoster", Capture)
    monkeypatch.setenv("BUFFER_CLIPS_API_KEY", "clips-key")
    monkeypatch.delenv("BUFFER_CLIPS_SERVICES", raising=False)
    ak.buffer_account(direct_youtube=False)
    assert made["services"] == ch.YOURDAILYMINDEATER.buffer_default
    assert made["api_key"] == "clips-key"


@pytest.mark.parametrize("channel", ch.CHANNELS.values(), ids=lambda c: c.id)
def test_publisher_code_picks_the_mapped_buffer_key(channel, monkeypatch):
    """Run the real account selection with the environment the runner builds."""

    _, step = publishing_step(channel)
    values = {name: f"value-of-{name}" for name in step.secrets}
    for key, value in step_env(step, values, {}, base={}).items():
        monkeypatch.setenv(key, value)
    if channel is ch.LOST_SHEEP:
        headers = bp.BufferPoster().headers          # what lost_sheep.build uses
    else:
        made = {}
        monkeypatch.setattr(bp, "BufferPoster", lambda **kw: made.update(kw) or
                            type("P", (), {"channels": lambda self: [chan("tiktok")]})())
        ak.buffer_account(direct_youtube=True)
        headers = {"Authorization": f"Bearer {made['api_key']}"}
        assert "youtube" not in made["services"]
    assert headers["Authorization"] == f"Bearer value-of-{channel.buffer_key}"


def test_review_reads_both_buffer_accounts_for_statistics():
    for step in jobs.daily_review().steps:
        assert {"BUFFER_API_KEY", "BUFFER_CLIPS_API_KEY"} <= set(step.secrets)


# ---- 4/5. Buffer stays the route; post settings and failure isolation ----------

class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.text = body, status, ""

    def json(self):
        return self.body


class FakeBufferAPI:
    def __init__(self, found, fail=()):
        self.found, self.fail, self.created = found, fail, []

    def post(self, url, json=None, data=None, headers=None):
        if url == bp.UPLOADS:
            return Resp({"id": "asset1", "status": "ready"}, 201)
        query, variables = json["query"], json["variables"]
        if "organizations" in query:
            return Resp({"data": {"account": {"organizations": [{"id": "org"}]}}})
        if "channels(" in query:
            return Resp({"data": {"channels": self.found}})
        assert "createPost" in query, "only createPost may change anything in Buffer"
        post = variables["input"]
        self.created.append(post)
        service = next(c["service"] for c in self.found if c["id"] == post["channelId"])
        if service in self.fail:
            return Resp({"data": {"createPost": {"message": "Queue limit"}}})
        return Resp({"data": {"createPost": {"post": {"id": "p-" + service}}}})


def short_video(tmp_path):
    path = tmp_path / "short.mp4"
    path.write_bytes(b"0" * 100)
    return path


LOST_SHEEP_PACKAGE = {"format": "short", "title": "St Nicholas",
                      "script": {"title": "Saint Nicholas, the secret giver",
                                 "tags": ["saint nicholas", "charity", "a", "b", "c", "d", "e"]}}
MIND_PACKAGE = {"format": "short", "base_tags": ak.BASE_TAGS,
                "script": {"title": "Seneca taught Nero", "tags": ["seneca", "stoic"]}}


@pytest.mark.parametrize("package,base", [(LOST_SHEEP_PACKAGE, ["orthodox", "orthodoxchristian", "faith"]),
                                          (MIND_PACKAGE, ak.BASE_TAGS)])
def test_buffer_posts_keep_caption_reel_settings_ai_label_and_schedule(tmp_path, package, base):
    api = FakeBufferAPI(HEALTHY)
    poster = bp.BufferPoster(session=api, api_key="k", sleep=lambda s: None)
    due = "2026-12-20T15:00:00Z"
    results = poster.post(short_video(tmp_path), package, due_at=due)
    assert results == {"instagram": "p-instagram", "tiktok": "p-tiktok"}

    caption = build_caption(package)
    hashtags = [w for w in caption.split() if w.startswith("#")]
    assert caption.startswith(package["script"]["title"])
    assert hashtags[:len(base)] == ["#" + t for t in base] and len(hashtags) <= 8
    assert len(caption) <= 2200

    by_service = {next(c["service"] for c in HEALTHY if c["id"] == p["channelId"]): p for p in api.created}
    for post in by_service.values():
        assert post["text"] == caption
        assert post["mode"] == "customScheduled" and post["dueAt"] == due
        assert post["schedulingType"] == "automatic"
        assert post["aiAssisted"] is True
        assert post["assets"] == [{"video": {"id": "asset1"}}]
    assert by_service["instagram"]["metadata"] == {
        "instagram": {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": True}}
    assert by_service["tiktok"]["metadata"] == {"tiktok": {"isAiGenerated": True}}


def test_post_now_runs_share_immediately_without_due_time(tmp_path):
    api = FakeBufferAPI(HEALTHY)
    bp.BufferPoster(session=api, api_key="k").post(short_video(tmp_path), LOST_SHEEP_PACKAGE)
    assert all(p["mode"] == "shareNow" and "dueAt" not in p for p in api.created)


def test_one_buffer_service_failing_does_not_stop_the_other(tmp_path):
    api = FakeBufferAPI(HEALTHY, fail=("tiktok",))
    results = bp.BufferPoster(session=api, api_key="k").post(short_video(tmp_path), MIND_PACKAGE)
    assert results["instagram"] == "p-instagram" and results["tiktok"].startswith("error:")


class FakeYouTube:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def upload(self, video, package, privacy="public", publish_at=None):
        self.calls.append(publish_at)
        if self.fail:
            raise RuntimeError("quota")
        return "yt1"


class FakeBuffer:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def post(self, video, package, due_at=None):
        self.calls.append(due_at)
        if self.fail:
            raise RuntimeError("buffer down")
        return {"instagram": "b-ig", "tiktok": "b-tt"}


def publish_short(tmp_path, uploader, buffer, slot="2026-12-20T15:00:00Z"):
    package = {"id": "s1", "date": "2026-12-20", "format": "short", "path": str(tmp_path / "p.json"),
               "script": {"title": "T"}}
    item = core.Item("s1", {}, {}, {"package": package, "video": str(tmp_path / "v.mp4")})
    plan = core.Plan("lost-sheep", dt.date(2026, 12, 20), 1, 0, 1, "", slots=[slot],
                     journal=core.Journal("t", tmp_path, echo=lambda *_: None))
    return ls.LostSheepPublisher("lost-sheep", uploader, buffer).publish(item, 0, plan), package


def test_youtube_and_buffer_share_the_same_go_live_time(tmp_path):
    youtube, buffer = FakeYouTube(), FakeBuffer()
    results, package = publish_short(tmp_path, youtube, buffer)
    assert youtube.calls == buffer.calls == ["2026-12-20T15:00:00Z"]
    assert results == {"youtube": "yt1", "instagram": "b-ig", "tiktok": "b-tt"}
    assert package["buffer"] == {"instagram": "b-ig", "tiktok": "b-tt"}


def test_youtube_failure_does_not_stop_instagram_and_tiktok(tmp_path):
    results, _ = publish_short(tmp_path, FakeYouTube(fail=True), FakeBuffer())
    assert results["youtube"].startswith("error") and results["instagram"] == "b-ig"


def test_buffer_failure_does_not_stop_youtube(tmp_path):
    results, package = publish_short(tmp_path, FakeYouTube(), FakeBuffer(fail=True))
    assert results["youtube"] == "yt1" and package["buffer_error"].startswith("error")


def test_no_direct_instagram_route_exists_yet():
    """Direct Instagram publishing is a future enhancement, not part of this change."""

    assert not list((ROOT / "soven").rglob("instagram_uploader.py"))
    assert not any(name.startswith("INSTAGRAM") or "INSTAGRAM" in name for name in CREDENTIALS)
    source = "\n".join(p.read_text() for p in (ROOT / "soven" / "local").glob("*.py"))
    assert "graph.instagram.com" not in source and "graph.facebook.com" not in source


# ---- 6. No duplicate posts, no interrupted queues ------------------------------

class Git:
    def __init__(self, pull_ok=True):
        self.pull_ok, self.calls = pull_ok, []

    def __call__(self, *args, **kw):
        self.calls.append(args)
        code = 0 if (args[0] != "pull" or self.pull_ok) else 1
        if args[:2] == ("diff", "--cached"):
            code = 0
        return subprocess.CompletedProcess(args, code, "", "")


def gh_reporting(value=None, fail=False):
    def gh(*args):
        return subprocess.CompletedProcess(args, 1 if fail else 0, f"{value}\n", "")
    return gh


def guarded_runner(tmp_path, monkeypatch, workflow=True, gh=None, pull_ok=True):
    monkeypatch.setattr(runner, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(runner, "log_dir", lambda: tmp_path / "logs")
    (tmp_path / ".git").mkdir(exist_ok=True)
    if workflow:
        (tmp_path / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".github" / "workflows" / "daily-content.yml").write_text("on: push\n")
    out, notes = io.StringIO(), []
    r = runner.Runner(store=Store(FakeKeychain()), config={"SOVEN_LOCAL_PUBLISHING": "1"},
                      git=Git(pull_ok), gh=gh or gh_reporting("1"),
                      notifier=lambda t, m: notes.append(t), out=out, root=tmp_path)
    return r, out, notes


def posting_job():
    job = jobs.daily_content()
    job.steps = [jobs.Step("Make and upload today's videos", [sys.executable, "-c", "print('POSTED')"])]
    job.save_paths = ()
    return job


ON_TIME = dt.datetime(2026, 12, 20, 9, 20, tzinfo=dt.timezone.utc)


def test_publishes_when_github_is_paused_and_history_is_current(tmp_path, monkeypatch):
    r, out, _ = guarded_runner(tmp_path, monkeypatch)
    assert r.run(posting_job(), scheduled=True, now=ON_TIME) == 0 and "POSTED" in out.getvalue()


@pytest.mark.parametrize("kwargs,code,why", [
    ({"sync": False}, 3, "--no-sync"),
    ({}, 3, "could not update"),                       # pull fails below
])
def test_refuses_to_publish_from_stale_stats_history(tmp_path, monkeypatch, kwargs, code, why):
    r, out, notes = guarded_runner(tmp_path, monkeypatch, pull_ok=False)
    assert r.run(posting_job(), **kwargs) == code
    assert why in out.getvalue() and "POSTED" not in out.getvalue()
    assert notes == ["SOVEN daily-content: nothing posted"]


@pytest.mark.parametrize("gh", [gh_reporting("0"), gh_reporting("", fail=True), gh_reporting("")])
def test_refuses_while_github_workflow_could_still_post(tmp_path, monkeypatch, gh):
    r, out, _ = guarded_runner(tmp_path, monkeypatch, gh=gh)
    assert r.run(posting_job(), scheduled=True, now=ON_TIME) == 4
    assert "SOVEN_CONTENT_PAUSED" in out.getvalue() and "POSTED" not in out.getvalue()


def test_manual_confirmation_only_for_manual_runs(tmp_path, monkeypatch):
    r, out, _ = guarded_runner(tmp_path, monkeypatch, gh=gh_reporting("", fail=True))
    assert r.run(posting_job(), scheduled=True, confirm_github_paused=True, now=ON_TIME) == 4
    assert r.run(posting_job(), confirm_github_paused=True) == 0


def test_retired_workflow_needs_no_pause_check(tmp_path, monkeypatch):
    r, _, _ = guarded_runner(tmp_path, monkeypatch, workflow=False, gh=gh_reporting("", fail=True))
    assert r.run(posting_job(), scheduled=True, now=ON_TIME) == 0


def test_late_scheduled_run_does_not_burst_post(tmp_path, monkeypatch):
    r, out, _ = guarded_runner(tmp_path, monkeypatch)
    late = dt.datetime(2026, 12, 20, 13, 30, tzinfo=dt.timezone.utc)   # 09:17 job, 4.2 h late
    assert r.run(posting_job(), scheduled=True, now=late) == 5 and "POSTED" not in out.getvalue()
    assert r.run(posting_job(), now=late) == 0                         # by hand is still possible


def test_build_only_runs_are_not_blocked(tmp_path, monkeypatch):
    r, out, _ = guarded_runner(tmp_path, monkeypatch, gh=gh_reporting("0"), pull_ok=False)
    job = jobs.daily_content(build=True)
    job.steps = [jobs.Step("build", [sys.executable, "-c", "print('BUILT')"])]
    assert r.run(job, sync=False) == 0 and "BUILT" in out.getvalue()


def test_studio_counts_posts_already_made_today():
    """The guard above relies on this: a second run the same day makes only what's left."""

    source = (ROOT / "soven" / "studio" / "lost_sheep.py").read_text()
    assert "batch = max(0, target - done)" in source


def test_nothing_can_cancel_queued_posts_or_disconnect_buffer():
    sources = {p: p.read_text() for p in (ROOT / "soven").rglob("*.py")}
    mutations = {m for text in sources.values() for m in re.findall(r"mutation\s+(\w+)", text)}
    assert mutations == {"CreatePost"}
    for path, text in sources.items():
        for word in ("deletePost", "disconnectChannel", "pauseQueue", "updatePost"):
            assert word not in text, f"{word} in {path}"
    deleters = [p.name for p, t in sources.items() if "videos().delete" in t]
    assert deleters == ["verify.py"]   # only the private test-publish video it just made

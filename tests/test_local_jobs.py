"""Local jobs give each step exactly what its GitHub workflow step got."""

import re
from pathlib import Path

import pytest
yaml = pytest.importorskip("yaml")

from soven.local import jobs
from soven.local.credentials import CREDENTIALS
from soven.local.runner import step_env

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
EXPR = re.compile(r"^\$\{\{\s*(secrets|vars|inputs|github)\.(\w+)\s*(?:\|\|\s*'([^']*)')?\s*\}\}$")


def workflow_env(filename, step_name):
    data = yaml.safe_load((WORKFLOWS / filename).read_text())
    for job in data["jobs"].values():
        for step in job["steps"]:
            if step.get("name") == step_name:
                return step.get("env") or {}
    raise AssertionError(f"{step_name} not in {filename}")


def expected(env):
    secrets, settings, mapped, defaults, fixed = set(), set(), {}, {}, {}
    for name, value in env.items():
        match = EXPR.match(str(value).strip())
        if not match:
            fixed[name] = str(value)
            continue
        kind, source, default = match.groups()
        if kind == "secrets":
            assert name == source
            secrets.add(name)
        elif kind == "vars":
            if name == source:
                settings.add(name)
            else:
                mapped[name] = source
            if default:
                defaults[name] = default
    return secrets, settings, mapped, defaults, fixed


CASES = [
    (jobs.daily_content(), "Make and upload today's videos"),
    (jobs.averageklips(), "Make and post today's videos"),
    (jobs.daily_review(), "Review both channels"),
    (jobs.daily_review(), "Learning review"),
    (jobs.buffer_status(post_ids="abc"), "Check posts"),
    (jobs.find_music("piano"), "Search Openverse"),
]


@pytest.mark.parametrize("job,step_name", CASES, ids=lambda c: getattr(c, "name", c))
def test_step_matches_its_workflow(job, step_name):
    path = WORKFLOWS / job.workflow
    if not path.exists():
        pytest.skip("workflow retired")
    step = next(s for s in job.steps if s.name == step_name)
    secrets, settings, mapped, defaults, fixed = expected(workflow_env(job.workflow, step_name))
    assert set(step.secrets) == secrets
    assert set(step.settings) == settings
    assert step.mapped == mapped
    assert step.defaults == defaults
    assert step.fixed == fixed


def test_review_never_gets_a_publishing_login():
    for step in jobs.daily_review().steps:
        assert not {"YOUTUBE_REFRESH_TOKEN", "CLIPS_YOUTUBE_REFRESH_TOKEN",
                    "TIKTOK_REFRESH_TOKEN"} & set(step.secrets)


def test_commands_match_workflow_inputs():
    assert jobs.daily_content(date="2026-12-20", count=2, long=True, build=True).steps[0].command[1:] == \
        ["-m", "soven.studio", "lost-sheep", "--date", "2026-12-20", "--count", "2", "--long", "--build"]
    assert jobs.daily_content(tiktok_test=True).steps[0].command[-1] == "--tiktok-only"
    assert jobs.averageklips(mode="post-now", count=1).steps[0].command[-3:] == ["--count", "1", "--now"]
    assert jobs.averageklips(mode="list").save_paths == ()
    assert not jobs.averageklips(mode="build").publishes
    assert not jobs.daily_content(build=True).publishes
    assert jobs.daily_content(buffer_test=True).save_paths == ()
    assert [s.command[-2:] for s in jobs.buffer_status(post_ids="x1").steps] == \
        [["soven.content.buffer_poster", "check"], ["status", "x1"]]
    assert jobs.buffer_status(post_ids="stats a,b", account="clips").steps[0].command[-3:] == \
        ["stats", "a,b", "--clips"]


def test_step_env_blanks_every_other_credential():
    step = jobs.daily_review().steps[1]
    base = {"PATH": "/bin", "YOUTUBE_REFRESH_TOKEN": "leaked-from-shell", "LEARNING_MODE": "x"}
    secrets = {name: f"value-{name}" for name in CREDENTIALS}
    env = step_env(step, secrets, {"LEARNING_MODE": ""}, base=base)
    assert env["PATH"] == "/bin"
    assert env["YOUTUBE_REFRESH_TOKEN"] == ""          # not this step's, and not from the shell
    assert env["YOUTUBE_STATS_REFRESH_TOKEN"] == "value-YOUTUBE_STATS_REFRESH_TOKEN"
    assert env["LEARNING_MODE"] == "shadow"            # blank setting -> workflow default
    assert all(name in env for name in CREDENTIALS)


def test_averageklips_mapping_and_fixed_values():
    env = step_env(jobs.averageklips().steps[0], {}, {"AVERAGEKLIPS_LONG_PUBLISH_HOUR_UTC": "17",
                                                      "SOVEN_MUSIC_EFFECT": "church"}, base={})
    assert env["SOVEN_LONG_PUBLISH_HOUR_UTC"] == "17"
    assert env["SOVEN_MUSIC_EFFECT"] == "none"


def test_settings_file_lists_every_setting():
    text = (Path(__file__).resolve().parent.parent / "config" / "soven.env").read_text()
    listed = {line.split("=")[0] for line in text.splitlines() if line and not line.startswith("#")}
    assert listed == set(jobs.all_settings())

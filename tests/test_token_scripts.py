"""Local connect scripts: tokens go to a secret or .env, never to output."""

import stat
import subprocess

import pytest

import get_tiktok_token
import get_youtube_token
from soven.content import token_store

TOKEN = "1//secret-refresh-token-value"


class Run:
    def __init__(self, code=0, stderr=""):
        self.calls, self.code, self.stderr = [], code, stderr

    def __call__(self, command, **kw):
        self.calls.append((command, kw))
        return subprocess.CompletedProcess(command, self.code, "", self.stderr)


def test_github_secret_is_sent_on_stdin_not_argv():
    run = Run()
    token_store.save_to_github("YOUTUBE_REFRESH_TOKEN", TOKEN, "me/repo", run=run)
    command, kw = run.calls[0]
    assert command == ["gh", "secret", "set", "YOUTUBE_REFRESH_TOKEN", "--repo", "me/repo"]
    assert TOKEN not in " ".join(command)
    assert kw["input"] == TOKEN


def test_github_failure_does_not_reveal_token():
    with pytest.raises(RuntimeError) as err:
        token_store.save_to_github("X", TOKEN, run=Run(1, "HTTP 404: Not Found\nmore"))
    assert "404" in str(err.value) and TOKEN not in str(err.value)


def test_env_file_is_private_and_replaces_old_value(tmp_path):
    env = tmp_path / ".env"
    env.write_text('A=1\nTIKTOK_REFRESH_TOKEN="old"\nexport TIKTOK_REFRESH_TOKEN="dup"\n')
    token_store.save_to_env(env, "TIKTOK_REFRESH_TOKEN", TOKEN)
    assert env.read_text() == f'A=1\nTIKTOK_REFRESH_TOKEN="{TOKEN}"\n'
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


@pytest.mark.parametrize("channel,access,name", [
    ("averageklips", "publishing", "CLIPS_YOUTUBE_REFRESH_TOKEN"),
    ("averageklips", "stats", "CLIPS_YOUTUBE_STATS_REFRESH_TOKEN"),
    ("lost-sheep", "publishing", "YOUTUBE_REFRESH_TOKEN"),
    ("lost-sheep", "stats", "YOUTUBE_STATS_REFRESH_TOKEN"),
])
def test_youtube_script_saves_right_secret_and_hides_token(monkeypatch, capsys, channel, access, name):
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "cid")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "csecret")
    saved = []
    code = get_youtube_token.main(
        ["--channel", channel, "--access", access],
        ask=lambda prompt: "http://localhost/?code=abc",
        open_link=lambda link: None,
        exchange=lambda address, prefix: TOKEN,
        store=lambda *a: saved.append(a) or "GitHub secret " + a[0],
    )
    assert code == 0
    assert saved[0][:3] == (name, TOKEN, "github")
    out = capsys.readouterr()
    assert TOKEN not in out.out + out.err


def test_youtube_script_needs_client_credentials(monkeypatch, capsys):
    for n in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
              "CLIPS_YOUTUBE_CLIENT_ID", "CLIPS_YOUTUBE_CLIENT_SECRET"):
        monkeypatch.setenv(n, "")
    assert get_youtube_token.main(["--channel", "averageklips"], ask=None, open_link=None) == 1
    assert "CLIPS_YOUTUBE_CLIENT_ID" in capsys.readouterr().err


def test_tiktok_script_saves_secret_and_hides_token(monkeypatch, capsys):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "key")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "secret")
    saved = []
    code = get_tiktok_token.main(
        ["--save", "env"],
        ask=lambda prompt: "the-code",
        open_link=lambda link: None,
        exchange=lambda c: {"refresh_token": TOKEN, "scope": "video.upload"},
        store=lambda *a: saved.append(a) or "somewhere",
    )
    assert code == 0
    assert saved[0][:3] == ("TIKTOK_REFRESH_TOKEN", TOKEN, "env")
    out = capsys.readouterr()
    assert TOKEN not in out.out + out.err

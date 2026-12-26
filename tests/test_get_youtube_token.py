"""The YouTube login is made on the owner's computer and never shown."""

import importlib
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("google_auth_oauthlib")
tool = importlib.import_module("get_youtube_token")


@pytest.mark.parametrize("flags, name, prefix, scope", [
    ([], "YOUTUBE_REFRESH_TOKEN", "", "youtube.upload"),
    (["--stats"], "YOUTUBE_STATS_REFRESH_TOKEN", "", "yt-analytics.readonly"),
    (["--clips"], "CLIPS_YOUTUBE_REFRESH_TOKEN", "CLIPS_", "youtube.upload"),
    (["--clips", "--stats"], "CLIPS_YOUTUBE_STATS_REFRESH_TOKEN", "CLIPS_", "yt-analytics.readonly")])
def test_each_login_goes_to_its_own_name(tmp_path, monkeypatch, capsys, flags, name, prefix, scope):
    env, seen = tmp_path / ".env", {}
    env.write_text(f'{prefix}YOUTUBE_CLIENT_ID="id"\n{prefix}YOUTUBE_CLIENT_SECRET="s"\n')

    def flow(config, scopes):
        seen.update(id=config["installed"]["client_id"], scopes=scopes)
        return SimpleNamespace(run_local_server=lambda **k: SimpleNamespace(refresh_token="tok-1"))
    monkeypatch.setattr(tool.InstalledAppFlow, "from_client_config", flow)
    monkeypatch.setattr(sys, "argv", ["x", "--env-file", str(env), *flags])
    assert tool.main() == 0
    assert f'{name}="tok-1"' in env.read_text().splitlines()
    assert seen["id"] == "id" and scope in seen["scopes"][0]
    assert "tok-1" not in capsys.readouterr().out

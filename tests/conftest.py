"""Keep tests independent of the live stats the workflows commit
(stats/ops/*-focus.json, *-competitors.json)."""

import pytest


@pytest.fixture(autouse=True)
def isolated_ops(tmp_path_factory, monkeypatch):
    from soven.content import clips
    from soven.studio import competitors

    folder = tmp_path_factory.mktemp("ops")
    monkeypatch.setattr(competitors, "OPS_DIR", folder)
    monkeypatch.setattr(clips, "FOCUS_FILE", folder / "averageklips-focus.json")
    return folder

"""Keep tests independent of the live files the workflows commit
(stats/ops/*-focus.json, *-competitors.json, stats/knowledge, the
channels' histories) and of the network: tests never write to the
repository and never search the web."""

import pytest


@pytest.fixture(autouse=True)
def isolated_ops(tmp_path_factory, monkeypatch):
    from soven import knowledge
    from soven.studio import averageklips, competitors

    folder = tmp_path_factory.mktemp("ops")
    monkeypatch.setattr(competitors, "OPS_DIR", folder)
    monkeypatch.setattr(knowledge, "FOLDER", folder / "knowledge")
    for name in ("HISTORY", "LEDGER", "BACKLOG", "REPORT", "LIVES_LEDGER", "LONG_HISTORY"):
        monkeypatch.setattr(averageklips, name, folder / "averageklips" / f"{name.lower()}")
    monkeypatch.setenv("SOVEN_WEB_OFF", "1")
    return folder

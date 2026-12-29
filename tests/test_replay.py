from soven.trading import replay


def t(k, exit_price=101.0):
    return [(1, 100.0, exit_price, k, k + 30, "trail")]


def test_cap_takes_earliest_then_symbol_order():
    by_symbol = {"TSLA": {"d": t(60)}, "AMD": {"d": t(30)}, "QQQ": {"d": t(30)}, "SPY": {"d": t(30)}}
    assert [s for s, _ in replay.capped(by_symbol, 3)["d"]] == ["AMD", "QQQ", "SPY"]
    assert [s for s, _ in replay.capped(by_symbol, 4)["d"]][-1] == "TSLA"


def test_report_counts_only_since_date():
    text = replay.markdown({"QQQ": {"2026-11-30": t(30), "2026-12-01": t(30, 99.0)}}, 3, 40.0, "2026-12-01")
    assert "Trades: 1, winners: 0" in text

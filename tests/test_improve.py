from soven.trading import daytrade, improve
from tests.test_daytrade import arrays, rising

SIGMA = [0.001] * 390


def run(prices, rules=improve.Rules(), up=True):
    a = arrays(prices)
    return improve.trade(a, daytrade.vwap_path(a), SIGMA, 100.0, rules, [up] * 390)


def test_each_rule_changes_entries():
    assert run(rising())[3] == 30 and run(rising())[4] == improve.CLOSE_OUT
    assert run(rising(), improve.Rules(market=True), up=False) is None
    assert run(rising(), improve.Rules(last_entry=30)) is None
    assert run([100.0] * 391) is None


def test_stop_applies():
    t = run(rising()[:40] + [99.0] * 351)
    assert abs(t[2] - t[1] * 0.99) < 1e-9 and t[4] < 60

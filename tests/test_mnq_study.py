from soven.trading import daytrade, mnq_signals, mnq_study
from tests.test_mnq_signals import wave

SIGMA = [0.001] * 390


def run(day, rules=mnq_study.Rules()):
    a = daytrade.to_arrays(day)
    return mnq_study.trades(a, daytrade.vwap_path(a), SIGMA, 100.0, rules)


def test_current_rules_match_the_live_alerts():
    for day in (wave(True), wave(False)):
        events, _, _ = mnq_signals.replay(day.reg, mnq_study.CLOSE_OUT, SIGMA, 100.0, 3)
        opens = [(e.k, 1 if e.action == "BUY" else -1) for e in events if e.action in ("BUY", "SELL SHORT")]
        assert [(t[3], t[0]) for t in run(day)] == opens


def test_entry_cap_and_stop():
    assert len(run(wave(True), mnq_study.Rules(max_entries=1))) == 1
    assert all(abs(t[2] / t[1] - 1) <= 0.0051 for t in run(wave(True), mnq_study.Rules(stop=0.005)) if (t[2] - t[1]) * t[0] < 0)

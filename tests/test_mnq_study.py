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


def test_target_takes_profit_and_small_account_table_builds():
    plain = run(wave(True))[0]
    hit = run(wave(True), mnq_study.Rules(target=0.0005))[0]
    assert hit[4] <= plain[4] and abs((hit[2] / hit[1] - 1) * hit[0] - 0.0005) < 1e-9
    a = daytrade.to_arrays(wave(True))
    data = {"2026-01-02": (a, daytrade.vwap_path(a), SIGMA, 100.0)}
    assert "$50 stop, $150 target" in mnq_study.small_account(data, months=1)

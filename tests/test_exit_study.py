"""Exit study: hard stop and take-profit on the paper rules (synthetic data, no network)."""

from soven.trading import exit_study
from tests.test_daytrade import arrays, ctx, rising


def test_no_stop_rides_trend_to_1555():
    (t,) = exit_study.trade(arrays(rising()), ctx(sigma=0.001))
    assert t[0] == 1 and t[3] == 30 and t[4] == exit_study.CLOSE_OUT and t[5] == "close"


def test_target_takes_profit_early():
    (t,) = exit_study.trade(arrays(rising()), ctx(sigma=0.001), target=0.01)
    assert t[5] == "target" and abs(t[2] - t[1] * 1.01) < 1e-9 and t[4] < 200


def test_hard_stop_fires_between_checks():
    prices = rising()[:40] + [99.0] * 351          # breaks out, enters at 10:00, then drops at 10:10
    (t,) = exit_study.trade(arrays(prices), ctx(sigma=0.001), stop=0.005)
    assert t[5] == "stop" and t[4] < 60
    assert abs(t[2] - t[1] * 0.995) < 1e-9                           # filled at the stop price
    (base,) = exit_study.trade(arrays(prices), ctx(sigma=0.001))
    assert base[5] == "trail" and base[4] == 60                      # without a stop: out at 10:30


def test_flat_day_no_trade():
    assert exit_study.trade(arrays([100.0] * 391), ctx(sigma=0.001)) == []

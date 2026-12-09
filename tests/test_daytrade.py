"""Day-trading strategy lab (synthetic data, no network)."""

from datetime import date, timedelta

from soven.trading import daytrade, reversal
from soven.trading.daytrade import Arrays, Context, DayResult
from tests.test_reversal import flat_day, history, minute


def arrays(prices, volume=1000.0):
    prices = prices + [prices[-1]] * (391 - len(prices))
    return Arrays("2024-02-01", prices[:-1], [max(a, b) + 0.01 for a, b in zip(prices, prices[1:])],
                  [min(a, b) - 0.01 for a, b in zip(prices, prices[1:])], prices[1:], [volume] * 390)


def ctx(prior_close=100.0, sigma=0.002):
    day = flat_day(date(2024, 2, 1))
    return Context(prior_close, [sigma] * 390, history(), day)


def rising(step=0.01, start=100.0):
    return [round(start + step * k, 4) for k in range(391)]


def test_orb_follows_first_candle_to_10r_target():
    a = arrays(rising())
    (side, entry, exit_price, k0, k1), = daytrade.orb(a, ctx())
    risk = entry - min(a.l[:5])
    assert side == 1 and k0 == 5 and k1 < 389
    assert abs(exit_price - (entry + 10 * risk)) < 1e-9
    assert daytrade.orb(arrays(rising(-0.01)), ctx(), long_only=True) == []


def test_orb_stop_at_first_candle_low():
    prices = rising()[:20] + [99.0] * 380
    (side, entry, exit_price, _, _), = daytrade.orb(arrays(prices), ctx())
    assert side == 1 and abs(exit_price - (100.0 - 0.01)) < 1e-9      # first candle low


def test_vwap_trend_long_in_uptrend_and_flat_long_only_in_downtrend():
    up = daytrade.vwap_trend(arrays(rising()), ctx())
    assert len(up) == 1 and up[0][0] == 1
    assert daytrade.vwap_trend(arrays(rising(-0.01)), ctx(), long_only=True) == []


def test_noise_enters_on_breakout_at_half_hour():
    trades = daytrade.noise(arrays(rising()), ctx(sigma=0.001))
    assert trades and trades[0][0] == 1 and trades[0][3] == 30     # 10:00
    assert daytrade.noise(arrays([100.0] * 391), ctx(sigma=0.001)) == []


def test_confluence_needs_orb_agreement():
    # first candle down, then a strong rally: noise goes long, ORB says short -> no trade
    prices = [100.0, 99.9, 99.8, 99.7, 99.6, 99.5] + [round(99.5 + 0.02 * k, 4) for k in range(1, 386)]
    assert daytrade.noise(arrays(prices), ctx(sigma=0.001))
    assert daytrade.confluence(arrays(prices), ctx(sigma=0.001)) == []


def test_costs_and_small_account():
    r = daytrade.trade_return((1, 100.0, 101.0, 0, 1))
    assert abs(r - (0.01 - 0.0002)) < 1e-12
    days = [DayResult("2024-01-02", 0.01, 1, 0.01), DayResult("2024-01-03", 0.0, 0, None),
            DayResult("2024-01-04", -0.01, 2, -0.005)]
    acc = daytrade.small_account(days, 40.0)
    assert acc["trades"] == 2 and abs(acc["end"] - 40 * 1.01 * 0.995) < 0.01
    m = daytrade.metrics(days)
    assert m["days"] == 3 and m["days_traded"] == 2

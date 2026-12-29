"""Prop-firm evaluation simulator (synthetic P&L, no network)."""

from soven.trading import prop_sim
from soven.trading.prop_sim import Rules


def days(values):
    return [(f"2024-01-{i + 1:02d}", v) for i, v in enumerate(values)]


def test_pass_needs_target_and_consistency():
    rules = Rules()
    assert prop_sim.evaluate(days([1000, 1000, 1000]), 0, rules)[:2] == ("pass", 3)
    # one big day is more than half the profit: keep trading until it is not
    assert prop_sim.evaluate(days([2500, 600, 0, 2000]), 0, rules)[:2] == ("pass", 4)


def test_trailing_loss_follows_best_balance_then_stops_at_start():
    rules = Rules()
    assert prop_sim.evaluate(days([500, -2400]), 0, rules)[0] == "fail"         # 500 - 2000 = -1500 floor
    assert prop_sim.evaluate(days([-1900, 100, 1000]), 0, rules)[0] == "open"
    assert prop_sim.evaluate(days([2900, -1900]), 0, rules)[0] == "open"        # floor stops at the start (0)


def test_dollars_scale_costs_and_daily_cap():
    rules = Rules()
    out = prop_sim.dollars([("d", 1.0, 1), ("e", -20.0, 1)], 2, rules)
    assert out[0][1] == 1.0 * 41 * 2 * 2 - 2 * 2.5
    assert out[1][1] == -rules.daily_loss


def test_funded_phase():
    rules = Rules(funded_days=3)
    assert prop_sim.funded(days([100, 100, 100]), 0, rules) == ("alive", 270.0)
    assert prop_sim.funded(days([-2100, 0, 0]), 0, rules) == ("blown", 0.0)
    assert prop_sim.funded(days([100]), 0, rules)[0] == "short"


def test_brake_shrinks_size_after_losses():
    rules = Rules()
    size = prop_sim.BRAKES["3, then 1 after -$1000"]
    # -$6 of QQQ: the first day at 3 MNQ, the second at 1 once the account is $1000 down
    rows = [("a", -6.0, 0), ("b", -6.0, 0)]
    assert prop_sim.day_pnl(rows[0], size, 0, rules) == -1000.0              # daily cap
    assert prop_sim.day_pnl(rows[1], size, 1000, rules) == -6.0 * 82
    assert prop_sim.evaluate(rows, 0, rules, size)[0] == "open"
    assert prop_sim.evaluate(rows, 0, rules, lambda dd: 3)[0] == "fail"

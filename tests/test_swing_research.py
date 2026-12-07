"""Tests for portfolio selection methods and point-in-time universe research."""

import random
from datetime import date, datetime, timedelta

from soven.trading.bars import Bar
from soven.trading.fetch import universe
from soven.trading.swing import Indicators
from soven.trading.swing_engine import EXITS, RANKERS, PortfolioRules, entry_signal, simulate_stock
from soven.trading.swing_portfolio import (correlation, curve_stats, precompute_candidates,
                                           run_portfolio)
from soven.trading.swing_research import (choose_best, coverage, load_membership, point_in_time,
                                          research, todays_members)


def days(n, start=date(2019, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def walk(seed, n=700, drift=0.0004, vol=0.015):
    rng, price, bars = random.Random(seed), 100.0, []
    for d in days(n):
        o = price * (1 + rng.gauss(0, 0.005))
        c = o * (1 + rng.gauss(drift, vol))
        bars.append(Bar(datetime.combine(d, datetime.min.time()), o, max(o, c) * 1.005, min(o, c) * 0.995, c, 1_000_000))
        price = c
    return bars


def market(n_stocks=8, seed=3):
    spy = walk(seed * 1000)
    return {f"S{k}": walk(seed * 1000 + k + 1) for k in range(n_stocks)}, spy


# ---- rankers -------------------------------------------------------------------

def test_every_ranker_scores_a_signal():
    stocks, spy = market()
    for symbol, bars in stocks.items():
        ind = Indicators.of(bars)
        for i in range(250, len(bars)):
            if entry_signal("pullback", symbol, bars, ind, i, None):
                for name in RANKERS:
                    c = entry_signal("pullback", symbol, bars, ind, i, None, name, {"spy_return_126": 0.05})
                    assert isinstance(c.rank, float)
                low_vol = entry_signal("pullback", symbol, bars, ind, i, None, "low-vol")
                assert abs(low_vol.rank - ind.atr14[i] / bars[i].close) < 1e-12
                return
    raise AssertionError("no signal in test data")


def test_default_ranking_unchanged_from_stage_1():
    stocks, spy = market()
    bars = stocks["S1"]
    ind = Indicators.of(bars)
    for i in range(250, len(bars)):
        default = entry_signal("pullback", "S1", bars, ind, i, None)
        if default:
            assert default.rank == entry_signal("pullback", "S1", bars, ind, i, None, "rsi").rank
        base = entry_signal("baseline", "S1", bars, ind, i, None)
        if base:
            assert base.rank == entry_signal("baseline", "S1", bars, ind, i, None, "random").rank


# ---- portfolio -------------------------------------------------------------------

def test_precomputed_signals_give_identical_portfolio():
    stocks, spy = market()
    rule = EXITS["connors-stop"]
    direct = run_portfolio(stocks, spy, "pullback+spy", rule)
    shared = run_portfolio(stocks, spy, "pullback+spy", rule,
                           candidates_by_day=precompute_candidates(stocks, spy, "pullback+spy"))
    assert direct.equity == shared.equity and len(direct.trades) == len(shared.trades)


def test_correlation():
    a = {f"d{i}": float(i % 7) for i in range(60)}
    b = {k: 2 * v + 1 for k, v in a.items()}
    c = {k: -v for k, v in a.items()}
    window = list(a)
    assert abs(correlation(a, b, window) - 1) < 1e-9
    assert abs(correlation(a, c, window) + 1) < 1e-9
    assert correlation(a, b, window[:10]) is None       # too few days


def test_correlation_cap_skips_twins():
    stocks, spy = market(4)
    stocks["TWIN"] = [Bar(b.time, b.open, b.high, b.low, b.close, b.volume) for b in stocks["S0"]]
    capped = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], ranker="random",
                           max_correlation=0.7)
    assert capped.skipped_correlated > 0
    held_together = 0
    open_by_day = {}
    for t in capped.trades:
        open_by_day.setdefault(t.symbol, []).append((t.entry_day, t.exit_day))
    for a0, a1 in open_by_day.get("S0", []):
        for b0, b1 in open_by_day.get("TWIN", []):
            held_together += a0 < b1 and b0 < a1
    assert held_together == 0


def test_eligibility_limits_entries_not_exits():
    stocks, spy = market()
    cutoff = days(700)[400].isoformat()
    only_early = lambda symbol, day: day < cutoff     # noqa: E731
    result = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"], eligible=only_early)
    assert result.trades
    assert all(t.entry_day <= (date.fromisoformat(cutoff) + timedelta(days=5)).isoformat() for t in result.trades)
    trades = simulate_stock("S1", stocks["S1"], "baseline", EXITS["connors"], eligible=only_early)
    assert trades and all(t.day <= (date.fromisoformat(cutoff) + timedelta(days=5)).isoformat() for t in trades)


def test_segment_stats_chain_to_the_whole():
    stocks, spy = market()
    result = run_portfolio(stocks, spy, "baseline", EXITS["connors-stop"])
    mid = result.equity[len(result.equity) // 2][0]
    first, last = result.equity[0][0], result.equity[-1][0]
    whole = result.stats_between(first, last)
    a = result.stats_between(first, mid)
    b = result.stats_between((date.fromisoformat(mid) + timedelta(days=1)).isoformat(), last)
    assert abs((1 + a["total_return"]) * (1 + b["total_return"]) - (1 + whole["total_return"])) < 1e-3
    assert a["trades"] + b["trades"] == whole["trades"]


def test_curve_stats():
    flat = curve_stats([("a", 100), ("b", 100)], 100)
    assert flat["total_return"] == 0 and flat["max_drawdown"] == 0
    dip = curve_stats([("a", 90), ("b", 99)], 100)
    assert dip["max_drawdown"] == 0.1 and dip["total_return"] == -0.01


# ---- selection rule ---------------------------------------------------------------

def run_with(is_sharpe):
    return {"in_sample": {"sharpe": is_sharpe}}


def test_choose_best_requires_beating_baseline_in_3_of_4_exits():
    exits = ["a", "b", "c", "d"]
    runs = {("baseline", e): run_with(0.5) for e in exits}
    runs.update({("steady", e): run_with(0.6) for e in exits})
    runs.update({("spiky", "a"): run_with(3.0), ("spiky", "b"): run_with(0.1),
                 ("spiky", "c"): run_with(0.1), ("spiky", "d"): run_with(0.1)})
    best, qualified, _ = choose_best(runs, ["steady", "spiky"], exits)
    assert best == "steady" and qualified          # spiky has the higher average but fails 3/4
    runs.update({("steady", e): run_with(0.4) for e in exits})
    best, qualified, _ = choose_best(runs, ["steady", "spiky"], exits)
    assert best == "spiky" and not qualified


# ---- membership -------------------------------------------------------------------

def test_membership_point_in_time_and_todays_members(tmp_path):
    path = tmp_path / "m.csv"
    path.write_text("# note\nsymbol,start,end\nOLD,2015-01-01,2020-01-01\nNEW,2021-06-01,\n"
                    "BACK,2015-01-01,2017-01-01\nBACK,2019-01-01,\n")
    spells = load_membership(path)
    pit, now = point_in_time(spells), todays_members(spells)
    assert pit("OLD", "2019-12-31") and not pit("OLD", "2020-01-01")
    assert not pit("NEW", "2021-05-31") and pit("NEW", "2026-01-01")
    assert pit("BACK", "2016-05-01") and not pit("BACK", "2018-05-01") and pit("BACK", "2020-05-01")
    assert now("NEW", "2016-01-01") and now("BACK", "2018-05-01") and not now("OLD", "2016-01-01")
    calendar = ["2019-12-30", "2019-12-31", "2020-01-02"]
    stocks = {"OLD": [Bar(datetime(2019, 12, 30), 1, 1, 1, 1, 1)]}
    cov = coverage(stocks, {"OLD": spells["OLD"], "GONE": [("2019-01-01", "2020-01-01")]}, calendar)
    assert cov["member_days_covered"] == 0.25 and cov["missing_examples"] == ["GONE"]


def test_sp500_universe_file_is_bundled():
    symbols = universe("sp500")
    assert len(symbols) > 700 and "symbol" not in symbols
    assert {"AAPL", "BRK.B", "FB", "META"} <= set(symbols)


# ---- end to end --------------------------------------------------------------------

def test_research_report_end_to_end(tmp_path):
    import csv
    stocks, spy = market(6)
    folder = tmp_path / "daily"
    folder.mkdir()
    for name, bars in {"SPY": spy, **stocks}.items():
        with open(folder / f"{name}.csv", "w", newline="") as handle:
            w = csv.writer(handle)
            w.writerow(["time", "open", "high", "low", "close", "volume"])
            for b in bars:
                w.writerow([b.time.date().isoformat(), b.open, b.high, b.low, b.close, b.volume])
    members = tmp_path / "m.csv"
    members.write_text("symbol,start,end\nS0,2015-01-01,\nS1,2015-01-01,2020-03-01\nS2,2020-01-01,\nGONE,2015-01-01,2019-06-01\n")
    text, data = research(folder, ["connors-stop", "target-2r"], folder, members, log=lambda *_: None)
    for heading in ("## Phase 1", "Best method", "Out-of-sample", "Capacity", "quintile", "## Phase 2",
                    "point-in-time", "today's members"):
        assert heading in text
    assert data["coverage"]["missing_examples"] == ["GONE"]


def test_untradable_stocks_are_skipped_for_strategy_and_baseline():
    from soven.trading.swing_engine import tradable
    stocks, spy = market()
    bars = stocks["S0"]
    ind = Indicators.of(bars)
    i = 300
    assert tradable(bars, i, bars[i].close, ind.atr14[i])
    thin = [Bar(b.time, b.open, b.high, b.low, b.close, 100) for b in bars]          # $10k a day
    assert not tradable(thin, i, thin[i].close, ind.atr14[i])
    assert not tradable(bars, i, 4.99, ind.atr14[i])                                 # penny stock
    assert not tradable(bars, i, bars[i].close, bars[i].close * 0.001)               # frozen data
    assert entry_signal("baseline", "S0", thin, Indicators.of(thin), i, None) is None


def test_audit_flags_one_day_jumps():
    from soven.trading.swing_research import audit
    stocks, _ = market(2)
    bars = list(stocks["S1"])
    bars[400] = Bar(bars[400].time, 1, 1, 1, bars[399].close * 3, 1)
    stocks["S1"] = bars
    assert [row[0] for row in audit(stocks)] == ["S1"]


def test_clean_series_keeps_the_members_piece():
    from soven.trading.swing_research import clean_series
    bars = walk(5, n=600)
    reused = [Bar(b.time, b.open * 40, b.high * 40, b.low * 40, b.close * 40, b.volume) for b in bars[300:]]
    joined = bars[:300] + reused                     # another company takes the ticker over
    early = [(bars[0].day.isoformat(), bars[299].day.isoformat())]
    assert clean_series(joined, early) == bars[:300]
    late = [(bars[350].day.isoformat(), "9999-12-31")]
    assert clean_series(joined, late) == reused
    assert clean_series(bars, early) == bars          # nothing to cut
    assert clean_series(joined, [("2030-01-01", "9999-12-31")]) == []


def test_position_is_sold_when_the_data_ends():
    stocks, spy = market(3)
    stocks["S0"] = stocks["S0"][:450]                # acquired: no bars after day 450
    result = run_portfolio(stocks, spy, "baseline", EXITS["connors"], ranker="random")
    ended = [t for t in result.trades if t.exit_reason == "data end"]
    for t in ended:
        assert t.symbol == "S0" and t.exit_day == stocks["S0"][-1].day.isoformat()
    last_day = stocks["S0"][-1].day.isoformat()
    open_after = [t for t in result.trades if t.symbol == "S0" and t.exit_day > last_day]
    assert not open_after

"""
SKEPTIC: downloads the prices again, reruns QUANT's test, then opens the
locked newest 30%, once. Six gates; one failure is a KILL; every verdict stays
in desk/ledger.jsonl and no idea gets a second exam.

    RERUN     the same result from newly downloaded prices, within 1%
    COSTS     profitable at double costs on the old 70% and the locked 30%
    UNSEEN    yearly Sharpe of at least 0.5 on the locked 30%
    LUCK      t-score above 3.0, or higher once many ideas have been tried
    DEFLATED  deflated Sharpe ratio of at least 0.95
    SIZE      at least 100 trades, and both halves of the history profitable

If an idea already fails RERUN or COSTS on the old 70%, the locked data stays
unopened. LUCK and DEFLATED use the whole history (Harvey, Liu & Zhu 2016;
Bailey & Lopez de Prado 2014).
"""

import math
from statistics import NormalDist

from .quant import COST_MULTIPLE, day_sharpe, days_a_year, moments, simulate, split_point, total

NORMAL = NormalDist()
EULER = 0.5772156649015329
MIN_SHARPE, MIN_T, MIN_DEFLATED, MIN_TRADES = 0.5, 3.0, 0.95, 100


def luck_bar(tried: int) -> float:
    """3.0, or the 5% bar shared between every idea tried if that is higher."""

    return max(MIN_T, NORMAL.inv_cdf(1 - 0.05 / max(tried, 1) / 2))


def deflated_sharpe(returns: list, tried_sharpes: list) -> float:
    """Chance that the true Sharpe beats the best one luck alone would show
    after this many tries. All Sharpes are per day."""

    n, tries = len(returns), len(tried_sharpes)
    sharpe = day_sharpe(returns)
    _, sd, skew, kurt = moments(returns)
    if n < 30 or not sd:
        return 0.0
    best_by_luck = 0.0
    if tries > 1:
        # with few tries their spread is unreliable: assume at least pure noise
        spread = math.sqrt(max(moments(tried_sharpes)[1] ** 2, 1 / n))
        best_by_luck = spread * ((1 - EULER) * NORMAL.inv_cdf(1 - 1 / tries)
                                 + EULER * NORMAL.inv_cdf(1 - 1 / (tries * math.e)))
    shape = 1 - skew * sharpe + (kurt - 1) / 4 * sharpe ** 2
    return NORMAL.cdf((sharpe - best_by_luck) * math.sqrt(n - 1) / math.sqrt(max(shape, 1e-9)))


def yearly(returns: list, year: int) -> float:
    return (1 + total(returns)) ** (year / len(returns)) - 1 if returns else 0.0


def beyond_holding(returns: list, held: list) -> float:
    """t-score of what the rule earned beyond its share of the market's own
    move (regression alpha). Not a gate: a rule can pass all six just because
    its market rose, and this number shows it. About 2 or more is some
    evidence of skill, 3 is good."""

    n = len(returns)
    mx, my = sum(held) / n, sum(returns) / n
    sxx = sum((x - mx) ** 2 for x in held)
    if n < 30 or not sxx:
        return 0.0
    beta = sum((x - mx) * (y - my) for x, y in zip(held, returns)) / sxx
    alpha = my - beta * mx
    left = sum((y - alpha - beta * x) ** 2 for x, y in zip(held, returns)) / (n - 2)
    return alpha / math.sqrt(left * (1 / n + mx ** 2 / sxx)) if left else 0.0


def close_enough(a: float, b: float) -> bool:
    """Within 1% of the final account value, and the same to 1 in 100 trades."""

    return abs(a - b) <= 0.01 * abs(1 + b)


def examine(desk, limits, prices, trial: dict) -> dict:
    """The verdict for one trials.csv row, appended to the ledger."""

    market, idea = trial["market"], trial["idea"]
    if any(v["idea"] == idea for v in desk.read("ledger.jsonl")):
        raise ValueError(f"{idea} already had its exam")
    kind, setting = limits.kind(market), float(trial["setting"])
    setting = int(setting) if setting.is_integer() else setting
    year = days_a_year(kind)
    cost = limits.cost(market) * COST_MULTIPLE
    tried = [float(t["day_sharpe"]) for t in desk.read_csv("trials.csv")]

    bars = prices.get(market, kind, fresh=True).research()
    split = next((i for i, d in enumerate(bars.dates) if d > trial["last_day_seen"]), len(bars))
    again = simulate(bars.cut(split), trial["rule"], setting, limits, cost)

    numbers = {"ideas_tried": len(tried), "trades": len(again.profits),
               "old_return": round(total(again.returns), 4)}
    failed = []
    if not (close_enough(total(again.returns), float(trial["net_return"]))
            and abs(len(again.profits) - int(trial["trades"])) <= int(trial["trades"]) / 100):
        failed.append("RERUN: a new download did not reproduce QUANT's result within 1%")
    if total(again.returns) <= 0:
        failed.append(f"COSTS: {total(again.returns):.1%} on the old 70% at double costs")

    opened = not failed
    if opened:
        full = simulate(bars, trial["rule"], setting, limits, cost)
        r = full.returns
        unseen = r[len(r) - (len(bars) - split):]
        held_all = [b / a - 1 for a, b in zip(bars.close[-len(r) - 1:], bars.close[-len(r):])]
        held = held_all[-len(unseen):]
        sharpe = day_sharpe(unseen) * math.sqrt(year)
        t = day_sharpe(r) * math.sqrt(len(r))
        bar = luck_bar(len(tried))
        deflated = deflated_sharpe(r, tried)
        halves = total(r[:len(r) // 2]), total(r[len(r) // 2:])
        numbers.update(
            trades=len(full.profits), locked_from=bars.dates[split], locked_return=round(total(unseen), 4),
            locked_sharpe=round(sharpe, 2), holding_sharpe=round(day_sharpe(held) * math.sqrt(year), 2),
            locked_yearly=round(yearly(unseen, year), 4), holding_yearly=round(yearly(held, year), 4),
            beyond_holding_t=round(beyond_holding(r, held_all), 2),
            t_score=round(t, 2), t_needed=round(bar, 2), deflated=round(deflated, 3))
        if total(unseen) <= 0:
            failed.append(f"COSTS: {total(unseen):.1%} on the locked 30% at double costs")
        if sharpe < MIN_SHARPE:
            failed.append(f"UNSEEN: Sharpe {sharpe:.2f} on the locked 30%, needs {MIN_SHARPE}")
        if t <= bar:
            failed.append(f"LUCK: t-score {t:.2f}, needs {bar:.2f} after {len(tried)} ideas")
        if deflated < MIN_DEFLATED:
            failed.append(f"DEFLATED: {deflated:.2f}, needs {MIN_DEFLATED}")
        if len(full.profits) < MIN_TRADES:
            failed.append(f"SIZE: {len(full.profits)} trades, needs {MIN_TRADES}")
        if min(halves) <= 0:
            failed.append("SIZE: one half of the history lost money")
    verdict = {"idea": idea, "market": market, "rule": trial["rule"], "setting": setting,
               "verdict": "KILL" if failed else "PASS",
               "reason": failed[0] if failed else "all six gates passed", "failed": failed,
               "locked_data_opened": opened, "numbers": numbers, "source": bars.source}
    return desk.append("ledger.jsonl", verdict)

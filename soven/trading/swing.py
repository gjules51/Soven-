"""
Swing-trading backtester: daily bars, trades held for days instead of minutes.

Long only. One open trade per stock at a time. Signals are taken at the close;
entry is the next day's open. Each day the stop is checked before the target
(if a day touches both, it counts as a stop). A gap through the stop fills at
the open. Trades still open after max_hold days are closed at that day's close.

Strategies
- pullback:   uptrend (close above the 50- and 200-day averages) with a sharp
              2-day dip (RSI(2) under 10).
- breakout:   close at a new 20-day high on 1.5x normal volume, above the
              200-day average.
- ema-bounce: rising 20-day EMA in an uptrend; the day dips to the EMA and
              closes back above it, green.
- baseline:   buys whenever it has no position, no signal at all. It shows what
              simply being long these stocks earned; a real edge must beat it.
Each also has a "+spy" version that only buys while SPY is above its 200-day
average.

Stops are 2x the 14-day average true range (ATR) below the entry signal;
targets are reward_r times that risk.

Run:  python -m soven.trading.swing data/daily/*.csv --market data/daily/SPY.csv
"""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from soven.trading.backtest import (COMPARE_REWARDS, MIN_TRADES_FOR_VERDICT, Trade, grade,
                                    summary_table)
from soven.trading.bars import Bar, load_csv
from soven.trading.strategy import MIN_REWARD_R

DEFAULT_MAX_HOLD = 15
STOP_ATR = 2.0


# ---- indicators --------------------------------------------------------

def sma(values: list[float], length: int) -> list[float | None]:
    out, total = [], 0.0
    for i, value in enumerate(values):
        total += value
        if i >= length:
            total -= values[i - length]
        out.append(total / length if i >= length - 1 else None)
    return out


def ema(values: list[float], length: int) -> list[float | None]:
    out, k, current = [], 2 / (length + 1), None
    for i, value in enumerate(values):
        if i == length - 1:
            current = sum(values[:length]) / length
        elif i >= length:
            current = value * k + current * (1 - k)
        out.append(current)
    return out


def atr(bars: list[Bar], length: int = 14) -> list[float | None]:
    ranges = []
    for i, bar in enumerate(bars):
        prev = bars[i - 1].close if i else bar.close
        ranges.append(max(bar.high - bar.low, abs(bar.high - prev), abs(bar.low - prev)))
    return sma(ranges, length)


def rsi(values: list[float], length: int = 2) -> list[float | None]:
    out, gain, loss = [None], 0.0, 0.0
    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        up, down = max(change, 0.0), max(-change, 0.0)
        if i <= length:
            gain += up / length
            loss += down / length
        else:
            gain = (gain * (length - 1) + up) / length
            loss = (loss * (length - 1) + down) / length
        if i < length:
            out.append(None)
        else:
            out.append(100.0 if loss == 0 else 100 - 100 / (1 + gain / loss))
    return out


@dataclass
class Indicators:
    sma50: list
    sma200: list
    ema20: list
    atr14: list
    rsi2: list
    high20: list     # highest high of the 20 days BEFORE each day
    vol20: list      # average volume of the 20 days BEFORE each day
    sma5: list = None  # for Connors' exit (close above the 5-day average)

    @classmethod
    def of(cls, bars: list[Bar]) -> "Indicators":
        closes = [bar.close for bar in bars]
        volumes = [bar.volume for bar in bars]
        high20 = [max(b.high for b in bars[i - 20:i]) if i >= 20 else None for i in range(len(bars))]
        vol_avg = sma(volumes, 20)
        return cls(sma(closes, 50), sma(closes, 200), ema(closes, 20), atr(bars), rsi(closes),
                   high20, [None] + vol_avg[:-1], sma(closes, 5))


# ---- entry rules -------------------------------------------------------

def pullback(bars, ind, i) -> bool:
    return (ind.sma200[i] is not None and ind.rsi2[i] is not None
            and bars[i].close > ind.sma200[i] and bars[i].close > ind.sma50[i]
            and ind.rsi2[i] < 10)


def breakout(bars, ind, i) -> bool:
    return (ind.sma200[i] is not None and ind.high20[i] is not None and ind.vol20[i]
            and bars[i].close > ind.high20[i] and bars[i].close > ind.sma200[i]
            and bars[i].volume > 1.5 * ind.vol20[i])


def ema_bounce(bars, ind, i) -> bool:
    if i < 5 or ind.sma200[i] is None or ind.ema20[i - 5] is None:
        return False
    bar = bars[i]
    return (bar.close > ind.sma200[i] and ind.ema20[i] > ind.ema20[i - 5]
            and bar.low <= ind.ema20[i] < bar.close and bar.close > bar.open)


def any_day(bars, ind, i) -> bool:
    """Baseline: buy whenever flat, no signal. A strategy must beat this to have an edge."""
    return ind.sma200[i] is not None   # same warm-up as the others, so the dates match


RULES = {"pullback": pullback, "breakout": breakout, "ema-bounce": ema_bounce, "baseline": any_day}
STRATEGIES = list(RULES) + [f"{name}+spy" for name in RULES]


def market_ok_days(market: list[Bar] | None) -> set | None:
    """Days SPY closed above its 200-day average."""
    if not market:
        return None
    average = sma([bar.close for bar in market], 200)
    return {bar.day for bar, avg in zip(market, average) if avg is not None and bar.close > avg}


# ---- simulation --------------------------------------------------------

def simulate(bars: list[Bar], strategy: str, reward_r: float, max_hold: int = DEFAULT_MAX_HOLD,
             slippage: float = 0.0005, market_days: set | None = None) -> list[Trade]:
    """slippage is a fraction of price per side (0.0005 = 0.05%)."""
    if reward_r < MIN_REWARD_R:
        raise ValueError(f"reward_r {reward_r} is below the {MIN_REWARD_R}R minimum")
    name = strategy.removesuffix("+spy")
    rule, use_market = RULES[name], strategy.endswith("+spy")
    if use_market and market_days is None:
        raise ValueError(f"{strategy} needs SPY daily bars (--market)")
    ind = Indicators.of(bars)
    trades, i = [], 0
    while i < len(bars) - 1:
        if (ind.atr14[i] and rule(bars, ind, i)
                and (not use_market or bars[i].day in market_days)):
            trade, exit_index = _trade(bars, i, ind.atr14[i], reward_r, max_hold, slippage)
            if trade:
                trades.append(trade)
                i = exit_index + 1     # one trade at a time per stock
                continue
        i += 1
    return trades


def _trade(bars, signal, atr_value, reward_r, max_hold, slippage):
    stop = bars[signal].close - STOP_ATR * atr_value
    entry = bars[signal + 1].open * (1 + slippage)
    risk = entry - stop
    if risk <= 0:
        return None, signal
    target = entry + risk * reward_r
    last = min(len(bars) - 1, signal + max_hold)
    exit_price, reason, exit_index = None, "time", last
    for j in range(signal + 1, last + 1):
        bar = bars[j]
        if bar.low <= stop:
            exit_price, reason, exit_index = min(bar.open, stop), "stop", j
            break
        if bar.high >= target:
            exit_price, reason, exit_index = max(bar.open, target), "target", j
            break
    if exit_price is None:
        exit_price = bars[last].close
    exit_price *= (1 - slippage)
    return Trade(
        day=bars[signal + 1].day.isoformat(), side="long", entry=round(entry, 4),
        stop=round(stop, 4), target=round(target, 4), exit=round(exit_price, 4),
        exit_reason=reason, r=round((exit_price - entry) / risk, 4),
    ), exit_index


# ---- reporting ---------------------------------------------------------

def compare(per_stock_bars: dict[str, list[Bar]], strategies=STRATEGIES, rewards=COMPARE_REWARDS,
            max_hold: int = DEFAULT_MAX_HOLD, market: list[Bar] | None = None,
            slippage: float = 0.0005, train_fraction: float = 0.7):
    market_days = market_ok_days(market)
    all_days = sorted({bar.day for bars in per_stock_bars.values() for bar in bars})
    cut = all_days[int(len(all_days) * train_fraction)].isoformat() if all_days else ""

    per_stock, pooled = {}, {}
    for stock, bars in per_stock_bars.items():
        rows = []
        for strategy in strategies:
            for reward in rewards:
                trades = simulate(bars, strategy, reward, max_hold, slippage, market_days)
                out = [t for t in trades if t.day >= cut]
                rows.append({"strategy": strategy, "reward_r": reward,
                             "all": asdict(grade(trades, reward)),
                             "out_of_sample": asdict(grade(out, reward))})
                entry = pooled.setdefault((strategy, reward), {"trades": [], "out": []})
                entry["trades"] += trades
                entry["out"] += out
        per_stock[stock] = rows

    combined = [
        {"strategy": strategy, "reward_r": reward,
         "all": asdict(grade(data["trades"], reward)),
         "out_of_sample": asdict(grade(data["out"], reward))}
        for (strategy, reward), data in pooled.items()
    ]
    combined.sort(key=lambda row: (row["all"]["trades"] >= MIN_TRADES_FOR_VERDICT,
                                   row["all"]["expectancy_r"]), reverse=True)
    return combined, per_stock, cut


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backtest swing strategies on daily bars.")
    parser.add_argument("csv", nargs="+", help="Daily bars: time,open,high,low,close,volume")
    parser.add_argument("--strategy", nargs="+", default=STRATEGIES, choices=STRATEGIES)
    parser.add_argument("--market", help="SPY daily bars CSV for the +spy strategies")
    parser.add_argument("--reward-r", type=float, nargs="+", default=list(COMPARE_REWARDS))
    parser.add_argument("--max-hold", type=int, default=DEFAULT_MAX_HOLD, help="Days")
    parser.add_argument("--slippage", type=float, default=0.0005, help="Fraction of price per side")
    parser.add_argument("--json", help="Also write full results to this JSON file")
    args = parser.parse_args(argv)

    market = load_csv(args.market) if args.market else None
    strategies = [s for s in args.strategy if market or not s.endswith("+spy")]
    if len(strategies) < len(args.strategy):
        print("No --market file: skipping the +spy strategies.")
    per_stock_bars = {Path(path).stem: load_csv(path) for path in args.csv}
    combined, per_stock, cut = compare(per_stock_bars, strategies, args.reward_r,
                                       args.max_hold, market, args.slippage)

    first = min((bars[0].day for bars in per_stock_bars.values() if bars), default="")
    last = max((bars[-1].day for bars in per_stock_bars.values() if bars), default="")
    print(f"\n== ALL STOCKS COMBINED ({len(per_stock)} stocks, {first} to {last}, "
          f"hold up to {args.max_hold} days, out-of-sample from {cut}) — best first ==")
    print(summary_table(combined).replace("  eod%", " time%"))
    for stock, rows in per_stock.items():
        print(f"\n== {stock} ==")
        print(summary_table(rows).replace("  eod%", " time%"))

    if args.json:
        Path(args.json).write_text(json.dumps({"combined": combined, "per_stock": per_stock}, indent=2))


if __name__ == "__main__":
    main()

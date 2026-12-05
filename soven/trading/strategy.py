"""
Intraday entry rules.

OpeningRangeBreakout: mark the high/low of the first N bars of the session.
Go long when a bar closes above the range high while price is above VWAP and
volume is above its session average; go short on the mirror image. The stop
sits on the other side of the range (or at a capped distance), and the target
is reward_r times the risk (1.2R by default).
"""

from dataclasses import dataclass

from soven.trading.bars import Bar


@dataclass(frozen=True)
class Signal:
    index: int          # bar that triggered; entry happens at the next bar's open
    side: str           # "long" or "short"
    stop: float
    reward_r: float


@dataclass
class OpeningRangeBreakout:
    range_bars: int = 6            # 6 x 5-minute bars = first 30 minutes
    reward_r: float = 1.2
    max_stop_fraction: float = 0.6  # stop no further than 60% of the range width
    volume_filter: bool = True
    vwap_filter: bool = True
    last_entry_bar: int = 48       # no new trades after ~4 hours into the session

    def signal(self, session: list[Bar]) -> Signal | None:
        if len(session) <= self.range_bars + 1:
            return None

        opening = session[: self.range_bars]
        range_high = max(bar.high for bar in opening)
        range_low = min(bar.low for bar in opening)
        width = range_high - range_low
        if width <= 0:
            return None

        cum_pv = sum(_typical(bar) * bar.volume for bar in opening)
        cum_vol = sum(bar.volume for bar in opening)

        last = min(len(session) - 1, self.last_entry_bar)
        for index in range(self.range_bars, last):
            bar = session[index]
            cum_pv += _typical(bar) * bar.volume
            cum_vol += bar.volume
            vwap = cum_pv / cum_vol if cum_vol else bar.close
            avg_volume = cum_vol / (index + 1)

            if self.volume_filter and bar.volume < avg_volume:
                continue

            if bar.close > range_high and (not self.vwap_filter or bar.close > vwap):
                stop = max(range_low, bar.close - width * self.max_stop_fraction)
                return Signal(index, "long", stop, self.reward_r)

            if bar.close < range_low and (not self.vwap_filter or bar.close < vwap):
                stop = min(range_high, bar.close + width * self.max_stop_fraction)
                return Signal(index, "short", stop, self.reward_r)

        return None


def _typical(bar: Bar) -> float:
    return (bar.high + bar.low + bar.close) / 3

"""
Intraday entry rules.

Every strategy produces candidate signals bar by bar; optional filters can
veto them. The first candidate that passes every filter is the day's trade.

Strategies
- OpeningRangeBreakout: mark the high/low of the first 30 minutes; trade a
  close outside that range in the direction of VWAP, on above-average volume.
- VwapPullback: in a stock trending above (or below) a rising (falling) VWAP,
  buy (sell) the first bar that dips to VWAP and closes back on the trend side.

Filters
- GapFilter: only trade "stocks in play" — gapped at least min_gap from the
  prior close on heavy opening volume — and only in the gap's direction.
- MarketTrendFilter: only go long when SPY is above its VWAP, short when below.

Targets are reward_r times the risk (2R default; never below MIN_REWARD_R).
"""

from dataclasses import dataclass, field

from soven.trading.bars import Bar

MIN_REWARD_R = 1.5   # never take a trade paying less than 1.5x the risk
DEFAULT_REWARD_R = 2.0


@dataclass(frozen=True)
class Signal:
    index: int          # bar that triggered; entry happens at the next bar's open
    side: str           # "long" or "short"
    stop: float
    reward_r: float


@dataclass
class Context:
    """What a strategy may know besides today's bars."""
    prior: list = field(default_factory=list)    # earlier sessions (lists of bars), oldest first
    market: list | None = None                   # today's SPY bars, if available


def typical(bar: Bar) -> float:
    return (bar.high + bar.low + bar.close) / 3


def vwap_series(bars: list[Bar]) -> list[float]:
    values, pv, volume = [], 0.0, 0.0
    for bar in bars:
        pv += typical(bar) * bar.volume
        volume += bar.volume
        values.append(pv / volume if volume else bar.close)
    return values


def average_range(bars: list[Bar], end: int, length: int = 12) -> float:
    window = bars[max(0, end - length + 1): end + 1]
    return sum(bar.high - bar.low for bar in window) / len(window) if window else 0.0


@dataclass
class Strategy:
    reward_r: float = DEFAULT_REWARD_R
    filters: tuple = ()
    last_entry_bar: int = 48       # no new trades after ~4 hours into the session
    name: str = "strategy"

    def __post_init__(self):
        if self.reward_r < MIN_REWARD_R:
            raise ValueError(f"reward_r {self.reward_r} is below the {MIN_REWARD_R}R minimum")

    @property
    def needs_market(self) -> bool:
        return any(isinstance(f, MarketTrendFilter) for f in self.filters)

    def candidates(self, session: list[Bar], context: Context):
        raise NotImplementedError

    def signal(self, session: list[Bar], context: Context | None = None) -> Signal | None:
        context = context or Context()
        for candidate in self.candidates(session, context):
            if all(check(candidate, session, context) for check in self.filters):
                return candidate
        return None


@dataclass
class OpeningRangeBreakout(Strategy):
    range_bars: int = 6            # 6 x 5-minute bars = first 30 minutes
    max_stop_fraction: float = 0.6  # stop no further than 60% of the range width
    volume_filter: bool = True
    vwap_filter: bool = True
    name: str = "orb"

    def candidates(self, session, context):
        if len(session) <= self.range_bars:
            return
        opening = session[: self.range_bars]
        range_high = max(bar.high for bar in opening)
        range_low = min(bar.low for bar in opening)
        width = range_high - range_low
        if width <= 0:
            return

        vwaps = vwap_series(session)
        cum_volume = sum(bar.volume for bar in opening)
        for index in range(self.range_bars, min(len(session), self.last_entry_bar)):
            bar = session[index]
            cum_volume += bar.volume
            if self.volume_filter and bar.volume < cum_volume / (index + 1):
                continue
            vwap = vwaps[index]
            if bar.close > range_high and (not self.vwap_filter or bar.close > vwap):
                yield Signal(index, "long", max(range_low, bar.close - width * self.max_stop_fraction),
                             self.reward_r)
            elif bar.close < range_low and (not self.vwap_filter or bar.close < vwap):
                yield Signal(index, "short", min(range_high, bar.close + width * self.max_stop_fraction),
                             self.reward_r)


@dataclass
class VwapPullback(Strategy):
    start_bar: int = 6             # let the first 30 minutes set the trend
    trend_bars: int = 6            # VWAP must have moved this many bars in the trade's direction
    hold_bars: int = 4             # and price must have closed on that side for this many bars
    touch: float = 0.15            # how close to VWAP counts as a touch, in average-range units
    stop_buffer: float = 0.25      # stop this far beyond the pullback bar, in average-range units
    min_risk: float = 0.75         # stop at least this far from entry, in average-range units
    name: str = "vwap-pullback"

    def candidates(self, session, context):
        vwaps = vwap_series(session)
        first = max(self.start_bar, self.trend_bars, self.hold_bars)
        for index in range(first, min(len(session), self.last_entry_bar)):
            bar, vwap = session[index], vwaps[index]
            atr = average_range(session, index)
            if atr <= 0:
                continue
            before = range(index - self.hold_bars, index)
            rising = vwap > vwaps[index - self.trend_bars]
            falling = vwap < vwaps[index - self.trend_bars]

            if (rising and all(session[i].close > vwaps[i] for i in before)
                    and bar.low <= vwap + self.touch * atr and bar.close > vwap and bar.close > bar.open):
                stop = min(bar.low - self.stop_buffer * atr, bar.close - self.min_risk * atr)
                yield Signal(index, "long", stop, self.reward_r)

            elif (falling and all(session[i].close < vwaps[i] for i in before)
                    and bar.high >= vwap - self.touch * atr and bar.close < vwap and bar.close < bar.open):
                stop = max(bar.high + self.stop_buffer * atr, bar.close + self.min_risk * atr)
                yield Signal(index, "short", stop, self.reward_r)


@dataclass(frozen=True)
class GapFilter:
    min_gap: float = 0.01          # opened at least 1% away from yesterday's close
    min_relative_volume: float = 1.5  # first 30 minutes traded 1.5x its usual volume
    opening_bars: int = 6
    lookback: int = 10

    def __call__(self, signal: Signal, session: list[Bar], context: Context) -> bool:
        if not context.prior:
            return False
        gap = session[0].open / context.prior[-1][-1].close - 1
        if abs(gap) < self.min_gap or (gap > 0) != (signal.side == "long"):
            return False
        recent = [s for s in context.prior[-self.lookback:] if len(s) >= self.opening_bars]
        if not recent:
            return False
        usual = sum(sum(b.volume for b in s[: self.opening_bars]) for s in recent) / len(recent)
        today = sum(bar.volume for bar in session[: self.opening_bars])
        return usual > 0 and today >= self.min_relative_volume * usual


@dataclass(frozen=True)
class MarketTrendFilter:
    def __call__(self, signal: Signal, session: list[Bar], context: Context) -> bool:
        if not context.market:
            return False
        cutoff = session[signal.index].time
        market = [bar for bar in context.market if bar.time <= cutoff]
        if not market:
            return False
        above = market[-1].close > vwap_series(market)[-1]
        return above if signal.side == "long" else not above


STRATEGIES = {
    "orb": lambda r: OpeningRangeBreakout(reward_r=r),
    "orb+spy": lambda r: OpeningRangeBreakout(reward_r=r, filters=(MarketTrendFilter(),), name="orb+spy"),
    "gap-orb": lambda r: OpeningRangeBreakout(reward_r=r, filters=(GapFilter(),), name="gap-orb"),
    "gap-orb+spy": lambda r: OpeningRangeBreakout(
        reward_r=r, filters=(GapFilter(), MarketTrendFilter()), name="gap-orb+spy"),
    "gap2-orb": lambda r: OpeningRangeBreakout(
        reward_r=r, filters=(GapFilter(min_gap=0.02),), name="gap2-orb"),
    "gap2-orb+spy": lambda r: OpeningRangeBreakout(
        reward_r=r, filters=(GapFilter(min_gap=0.02), MarketTrendFilter()), name="gap2-orb+spy"),
    "gap4-orb": lambda r: OpeningRangeBreakout(
        reward_r=r, filters=(GapFilter(min_gap=0.04, min_relative_volume=2.0),), name="gap4-orb"),
    "vwap-pullback": lambda r: VwapPullback(reward_r=r),
    "vwap-pullback+spy": lambda r: VwapPullback(
        reward_r=r, filters=(MarketTrendFilter(),), name="vwap-pullback+spy"),
}


def build(name: str, reward_r: float = DEFAULT_REWARD_R) -> Strategy:
    if name not in STRATEGIES:
        raise ValueError(f"Unknown strategy {name!r}. Choose from: {', '.join(STRATEGIES)}")
    return STRATEGIES[name](reward_r)

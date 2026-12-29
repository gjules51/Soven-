"""
Daily prices, from public endpoints that need no account:

    crypto   Coinbase Exchange, then Binance's public data site (USDT pairs)
    etf      Yahoo Finance (adjusted for dividends in research, raw for fills)

Every series carries its source and the time it was fetched. A series that
looks wrong raises DataError: the desk skips that market, it never guesses.
"""

import hashlib
import math
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; daily-bars/1.0)"}
NEW_YORK = ZoneInfo("America/New_York")
MAX_STALE_DAYS = 6
CRYPTO_START = date(2015, 7, 20)


class DataError(RuntimeError):
    pass


@dataclass
class Bars:
    market: str
    source: str
    fetched: str
    dates: list
    open: list
    high: list
    low: list
    close: list
    volume: list
    factor: list = field(default_factory=list)   # dividend adjustment; empty = none
    complete: int = 0                            # how many bars are finished days

    def __len__(self):
        return len(self.dates)

    def cut(self, n: int) -> "Bars":
        """The first n bars only, so later ones can't be seen by accident."""

        return Bars(self.market, self.source, self.fetched, self.dates[:n], self.open[:n],
                    self.high[:n], self.low[:n], self.close[:n], self.volume[:n],
                    self.factor[:n], min(self.complete, n))

    def research(self) -> "Bars":
        """Finished days only, adjusted for dividends."""

        b = self.cut(self.complete)
        if b.factor:
            for name in ("open", "high", "low", "close"):
                setattr(b, name, [p * f for p, f in zip(getattr(b, name), b.factor)])
            b.factor = []
        return b

    def fingerprint(self) -> str:
        text = "|".join(f"{d},{c:.6g}" for d, c in zip(self.dates, self.close))
        return hashlib.sha256(text.encode()).hexdigest()[:12]


def check(bars: Bars, now: datetime) -> Bars:
    if not len(bars):
        raise DataError(f"{bars.market}: no prices from {bars.source}")
    for i in range(len(bars)):
        o, h, l, c = bars.open[i], bars.high[i], bars.low[i], bars.close[i]
        if not all(isinstance(p, (int, float)) and math.isfinite(p) and p > 0 for p in (o, h, l, c)):
            raise DataError(f"{bars.market}: bad price on {bars.dates[i]}")
        if h < l * 0.999:
            raise DataError(f"{bars.market}: high below low on {bars.dates[i]}")
        # sources sometimes print an open or close a hair outside the range
        bars.high[i], bars.low[i] = max(o, h, l, c), min(o, h, l, c)
    if any(a >= b for a, b in zip(bars.dates, bars.dates[1:])):
        raise DataError(f"{bars.market}: dates out of order")
    age = (now.date() - date.fromisoformat(bars.dates[-1])).days
    if age > MAX_STALE_DAYS:
        raise DataError(f"{bars.market}: newest price is {age} days old")
    return bars


def _get(url, params, session):
    for attempt in range(3):
        try:
            r = session.get(url, params=params, headers=HEADERS, timeout=30)
            if r.status_code == 200:
                return r.json()
            problem = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        except (requests.RequestException, ValueError) as error:
            problem = type(error).__name__
        time.sleep(2 ** attempt)
    raise DataError(f"{url.split('/')[2]}: {problem}")


def _build(market, source, rows, now, complete_through: str) -> Bars:
    rows = sorted({r[0]: r for r in rows}.values())
    columns = [list(c) for c in zip(*rows)] or [[] for _ in range(6)]
    bars = Bars(market, source, now.strftime("%Y-%m-%dT%H:%MZ"), *columns[:6])
    if len(columns) > 6:
        bars.factor = columns[6]
    bars.complete = sum(d <= complete_through for d in bars.dates)
    return check(bars, now)


def _day(seconds) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()


def coinbase(market, now, since, session) -> Bars:
    rows, end = [], now.date() + timedelta(days=1)
    while end > since:
        start = max(since, end - timedelta(days=299))
        got = _get(f"https://api.exchange.coinbase.com/products/{market}/candles",
                   {"granularity": 86400, "start": f"{start}T00:00:00Z", "end": f"{end}T00:00:00Z"},
                   session)
        if not got:
            break
        rows += [(_day(t), o, h, l, c, v) for t, l, h, o, c, v in got]
        end = start
        time.sleep(0.15)
    return _build(market, "Coinbase Exchange daily candles", rows, now,
                  (now.date() - timedelta(days=1)).isoformat())


def binance(market, now, since, session) -> Bars:
    pair = market.replace("-USD", "USDT")
    start = int(datetime(since.year, since.month, since.day, tzinfo=timezone.utc).timestamp() * 1000)
    rows = []
    while True:
        got = _get("https://data-api.binance.vision/api/v3/klines",
                   {"symbol": pair, "interval": "1d", "startTime": start, "limit": 1000}, session)
        rows += [(_day(k[0] / 1000), *(float(x) for x in k[1:6])) for k in got]
        if len(got) < 1000:
            break
        start = got[-1][0] + 1
    return _build(market, f"Binance public data daily candles ({pair})", rows, now,
                  (now.date() - timedelta(days=1)).isoformat())


def yahoo(market, now, since, session) -> Bars:
    start = 0 if since == CRYPTO_START else int(datetime(
        since.year, since.month, since.day, tzinfo=timezone.utc).timestamp())
    reply = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{market}",
                 {"period1": start, "period2": int(now.timestamp()), "interval": "1d",
                  "events": "div,splits"}, session)
    try:
        result = reply["chart"]["result"][0]
        quote, adjusted = result["indicators"]["quote"][0], result["indicators"]["adjclose"][0]["adjclose"]
        stamps = result["timestamp"]
    except (KeyError, IndexError, TypeError) as error:
        raise DataError(f"{market}: Yahoo's reply has no prices") from error
    rows = []
    for i, t in enumerate(stamps):
        o, h, l, c, v = (quote[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, l, c, adjusted[i]):
            continue   # Yahoo leaves blanks on some holidays
        day = datetime.fromtimestamp(t, NEW_YORK).date().isoformat()
        rows.append((day, o, h, l, c, v or 0, adjusted[i] / c))
    local = now.astimezone(NEW_YORK)
    closed = (local.hour, local.minute) >= (16, 20)
    through = local.date() if closed else local.date() - timedelta(days=1)
    return _build(market, "Yahoo Finance daily chart", rows, now, through.isoformat())


class PriceData:
    """get(market, kind) with a per-run memory; fresh=True downloads again."""

    SOURCES = {"crypto": (coinbase, binance), "etf": (yahoo,)}

    def __init__(self, now=None, session=None):
        self.now = now or datetime.now(timezone.utc)
        self.session = session or requests.Session()
        self.memory = {}

    def get(self, market: str, kind: str, days=None, fresh=False) -> Bars:
        key = (market, days)
        if fresh or key not in self.memory:
            since = self.now.date() - timedelta(days=days) if days else CRYPTO_START
            problems = []
            for source in self.SOURCES[kind]:
                try:
                    self.memory[key] = source(market, self.now, since, self.session)
                    break
                except DataError as error:
                    problems.append(str(error))
            else:
                raise DataError("; ".join(problems))
        return self.memory[key]

"""
Alpaca client: historical bars and PAPER trading only.

Keys come from the environment:
    ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY   (from your Alpaca *paper* account)
    ALPACA_DATA_FEED   "iex" (free, default) or "sip" (paid, all exchanges)

Live trading is deliberately impossible here: the trading URL is fixed to
Alpaca's paper endpoint.
"""

import csv
import os
import time as time_module
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from soven.trading.bars import Bar

PAPER_URL = "https://paper-api.alpaca.markets"
DATA_URL = "https://data.alpaca.markets"
NEW_YORK = ZoneInfo("America/New_York")
MARKET_OPEN, MARKET_CLOSE = time(9, 30), time(16, 0)


class AlpacaError(RuntimeError):
    pass


class Alpaca:

    def __init__(self, key_id: str | None = None, secret: str | None = None,
                 feed: str | None = None, session=None):
        self.key_id = key_id or os.environ.get("ALPACA_API_KEY_ID", "")
        self.secret = secret or os.environ.get("ALPACA_API_SECRET_KEY", "")
        if not self.key_id or not self.secret:
            raise AlpacaError("Set ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY (paper account keys).")
        self.feed = feed or os.environ.get("ALPACA_DATA_FEED", "iex")
        self.http = session or requests.Session()
        self.http.headers.update({
            "APCA-API-KEY-ID": self.key_id,
            "APCA-API-SECRET-KEY": self.secret,
        })

    def _request(self, method: str, url: str, **kwargs):
        # A dropped connection is retried only when repeating is safe: reads, and
        # orders carrying a client_order_id (Alpaca refuses a second one).
        idempotent = method == "GET" or bool((kwargs.get("json") or {}).get("client_order_id"))
        for attempt in range(5):
            try:
                response = self.http.request(method, url, timeout=30, **kwargs)
            except requests.RequestException as error:
                if not idempotent or attempt == 4:
                    raise AlpacaError(f"{method} {url} -> {type(error).__name__}: {error}") from error
                time_module.sleep(2 ** attempt * 3)
                continue
            if response.status_code not in (429, 500, 502, 503, 504):
                break
            time_module.sleep(2 ** attempt * 3)   # rate limited or busy: back off and retry
        if response.status_code >= 400:
            raise AlpacaError(f"{method} {url} -> {response.status_code}: {response.text[:300]}")
        return response.json() if response.content else None

    # ---- market data -------------------------------------------------

    def bars(self, symbol: str, start: datetime, end: datetime,
             timeframe: str = "5Min", regular_hours_only: bool = True) -> list[Bar]:
        """Historical bars, times converted to New York time."""
        params = {
            "timeframe": timeframe, "start": start.isoformat(), "end": end.isoformat(),
            "limit": 10000, "feed": self.feed, "sort": "asc",
            # daily bars include dividends so multi-day returns are right
            "adjustment": "all" if timeframe == "1Day" else "split",
        }
        result, trimmed = [], False
        while True:
            try:
                page = self._request("GET", f"{DATA_URL}/v2/stocks/{symbol}/bars", params=params)
            except AlpacaError as error:
                if self.feed != "sip" or "403" not in str(error) and "subscription" not in str(error).lower():
                    raise
                # The free plan serves SIP data only up to 15 minutes ago: trim the
                # end first, so a run after the close still gets the full SIP day.
                recent = datetime.now(NEW_YORK) - timedelta(minutes=16)
                if (end if end.tzinfo else end.replace(tzinfo=timezone.utc)) > recent and not trimmed:
                    trimmed = True
                    params["end"] = recent.isoformat()
                    continue
                print("SIP data not available on this Alpaca plan; using the free IEX feed instead.")
                self.feed = params["feed"] = "iex"
                continue
            for raw in page.get("bars") or []:
                when = datetime.fromisoformat(raw["t"].replace("Z", "+00:00")).astimezone(NEW_YORK)
                if regular_hours_only and not (MARKET_OPEN <= when.time() < MARKET_CLOSE):
                    continue
                result.append(Bar(when, raw["o"], raw["h"], raw["l"], raw["c"], raw["v"]))
            token = page.get("next_page_token")
            if not token:
                return result
            params["page_token"] = token

    # ---- paper trading -----------------------------------------------

    def clock(self) -> dict:
        return self._request("GET", f"{PAPER_URL}/v2/clock")

    def account(self) -> dict:
        return self._request("GET", f"{PAPER_URL}/v2/account")

    def positions(self) -> list[dict]:
        return self._request("GET", f"{PAPER_URL}/v2/positions")

    def orders_today(self, after: datetime) -> list[dict]:
        return self._request("GET", f"{PAPER_URL}/v2/orders",
                             params={"status": "all", "after": after.isoformat(), "limit": 500})

    def bracket_order(self, symbol: str, side: str, qty: int, stop: float, target: float) -> dict:
        """Market entry with a stop-loss and take-profit attached; Alpaca manages the exits."""
        return self._request("POST", f"{PAPER_URL}/v2/orders", json={
            "symbol": symbol, "qty": str(qty), "side": "buy" if side == "long" else "sell",
            "type": "market", "time_in_force": "day", "order_class": "bracket",
            "take_profit": {"limit_price": f"{target:.2f}"},
            "stop_loss": {"stop_price": f"{stop:.2f}"},
        })

    def orders(self, status: str = "open", after: datetime | None = None, limit: int = 500) -> list[dict]:
        """Orders with bracket/OCO legs nested under their parent."""
        params = {"status": status, "limit": limit, "nested": "true", "direction": "asc"}
        if after:
            params["after"] = after.isoformat()
        return self._request("GET", f"{PAPER_URL}/v2/orders", params=params)

    def all_orders(self, status: str = "closed", after: datetime | None = None, page: int = 500) -> list[dict]:
        """Every order since `after`, oldest first, paging past Alpaca's 500-order limit."""
        result, seen, cursor = [], set(), after
        while True:
            batch = self.orders(status, after=cursor, limit=page) or []
            fresh = [o for o in batch if o["id"] not in seen]
            result += fresh
            seen.update(o["id"] for o in fresh)
            if len(batch) < page or not fresh:
                return result
            last = datetime.fromisoformat(batch[-1]["submitted_at"].replace("Z", "+00:00"))
            cursor = last - timedelta(microseconds=1)   # 'after' is exclusive; repeats are dropped by id

    def order(self, order_id: str) -> dict:
        return self._request("GET", f"{PAPER_URL}/v2/orders/{order_id}")

    def order_by_client_id(self, client_order_id: str) -> dict | None:
        try:
            return self._request("GET", f"{PAPER_URL}/v2/orders:by_client_order_id",
                                 params={"client_order_id": client_order_id})
        except AlpacaError as error:
            if "404" in str(error):
                return None
            raise

    def asset(self, symbol: str) -> dict:
        return self._request("GET", f"{PAPER_URL}/v2/assets/{symbol}")

    def calendar(self, start: str, end: str) -> list[dict]:
        return self._request("GET", f"{PAPER_URL}/v2/calendar", params={"start": start, "end": end})

    def cancel_order(self, order_id: str) -> None:
        self._request("DELETE", f"{PAPER_URL}/v2/orders/{order_id}")

    def submit_order(self, payload: dict) -> dict:
        """Any order type, always to the paper account."""
        return self._request("POST", f"{PAPER_URL}/v2/orders", json=payload)

    def portfolio_history(self, period: str = "1A", timeframe: str = "1D") -> dict:
        return self._request("GET", f"{PAPER_URL}/v2/account/portfolio/history",
                             params={"period": period, "timeframe": timeframe})

    def close_everything(self) -> None:
        self._request("DELETE", f"{PAPER_URL}/v2/orders")
        self._request("DELETE", f"{PAPER_URL}/v2/positions")


def save_csv(bars: list[Bar], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "open", "high", "low", "close", "volume"])
        for bar in bars:
            writer.writerow([bar.time.isoformat(), bar.open, bar.high, bar.low, bar.close, bar.volume])
    return path

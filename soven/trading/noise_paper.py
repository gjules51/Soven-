"""
Noise-breakout day trader for the Alpaca PAPER account (long only, small virtual budget).

The rules are the `noise` strategy of soven/trading/daytrade.py, checked every
half hour from 10:00 to 15:30 New York time:
- band = max(open, prior close) * (1 + sigma) where sigma is the average move
  from the open to that minute over the last 14 sessions
- flat and the last 1-minute close is above the band: buy
- long and the close is below max(band, VWAP): sell
- anything still open is sold at 15:55 (or 5 minutes before an early close)

Sizing: a virtual budget (default $40) split equally across the symbols (or across
--max-trades, the most entries a day, taken in symbol order), whole
slice per trade with fractional shares, at most one entry per symbol a day (a
real cash account would otherwise trade unsettled money). Only positions this
trader opened are touched (orders are tagged "noise-").

Risk rules (plain code, checked every minute):
- hard stop: sell if the price has touched 1% below the fill price since entry
- no new entries after a day's realised loss of 2% of the budget, or a total
  realised loss of 15% of the budget
- kill switch: an open GitHub issue titled "STOP TRADING", opened by the repo
  owner, sells everything this trader holds and blocks new entries

By default nothing is sent: decisions are printed as a dry run. --send-orders
places market orders, and only ever on the paper endpoint (soven/trading/alpaca.py
has no live URL).

    python -m soven.trading.noise_paper run --symbols QQQ SPY --budget 40 --until 12:50
    python -m soven.trading.noise_paper run --symbols QQQ SPY --budget 40 --send-orders
    python -m soven.trading.noise_paper ledger --budget 40
"""

from __future__ import annotations

import argparse
import os
import time as time_module
from datetime import date, datetime, time, timedelta
from pathlib import Path

import requests

from soven.trading import daytrade, reversal
from soven.trading.alpaca import NEW_YORK, Alpaca, AlpacaError

PREFIX = "noise"
DECISIONS = [time(h, m) for h in range(10, 16) for m in (0, 30)]      # 10:00, 10:30 ... 15:30
EXIT_BEFORE_CLOSE = timedelta(minutes=5)
STOP = 0.01                 # hard stop below the fill price
DAILY_LOSS = 0.02           # of the budget: no new entries for the day
TOTAL_LOSS = 0.15           # of the budget: no new entries until reviewed
STOP_TITLE = "STOP TRADING"
DEAD = ("canceled", "rejected", "expired")


def stop_requested() -> bool:
    """True when the repo owner has an open issue titled STOP TRADING (needs the workflow token)."""
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not (repo and token):
        return False
    r = requests.get(f"https://api.github.com/repos/{repo}/issues", params={"state": "open", "per_page": 100},
                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                     timeout=30)
    r.raise_for_status()
    return any(i["title"].strip().upper() == STOP_TITLE and i.get("author_association") == "OWNER"
               for i in r.json())


def round_trips(orders: list[dict]) -> tuple[list[dict], dict]:
    """Pair this trader's filled buys and sells by (symbol, day): (trips, still open)."""
    ours = [o for o in orders
            if (o.get("client_order_id") or "").startswith(PREFIX + "-") and float(o.get("filled_qty") or 0) > 0]
    open_buys: dict = {}
    trips = []
    for o in sorted(ours, key=lambda o: o.get("filled_at") or o["submitted_at"]):
        cid = o["client_order_id"]
        day = cid[len(PREFIX) + 1:][:10]
        key = (o["symbol"], day)
        parts = cid[len(PREFIX) + 12:].split("-")          # SYMBOL, side, minute[, planned price in cents]
        planned = int(parts[3]) / 100 if len(parts) > 3 else None
        qty, price = float(o["filled_qty"]), float(o["filled_avg_price"])
        if o["side"] == "buy":
            open_buys[key] = (qty, price, planned)
        elif key in open_buys:
            bq, bp, buy_planned = open_buys.pop(key)
            slip = None
            if planned and buy_planned:                    # cost of real fills against the signal prices
                slip = 100 * ((bp / buy_planned - 1) + (1 - price / planned))
            trips.append({"day": day, "symbol": o["symbol"], "qty": bq, "buy": bp, "sell": price,
                          "pnl": (price - bp) * min(bq, qty), "slip": slip})
    return trips, open_buys


def to_minutes(bars) -> list[reversal.Minute]:
    return [reversal.Minute(b.time, b.open, b.high, b.low, b.close, b.volume) for b in bars]


# ---------------------------------------------------------------- the decision (pure, tested)

def band_inputs(history_sessions: list[list[reversal.Minute]]) -> tuple[list[float] | None, float]:
    """sigma per minute from the last 14 full sessions, and the prior session's close."""
    prior_close = history_sessions[-1][-1].c
    full = [s for s in history_sessions if len(s) >= 300][-daytrade.NOISE_DAYS:]
    if len(full) < daytrade.NOISE_DAYS:
        return None, prior_close
    moves = []
    for session in full:
        a = daytrade.to_arrays(reversal.Day(session[0].t.date(), [], session))
        moves.append([abs(a.c[k] / a.o[0] - 1) for k in range(daytrade.MINUTES)])
    sigma = [sum(m[k] for m in moves) / len(moves) for k in range(daytrade.MINUTES)]
    return sigma, prior_close


def decide(today: list[reversal.Minute], k: int, sigma: list[float], prior_close: float,
           holding: bool, entered_today: bool) -> tuple[str, dict]:
    """'buy', 'sell' or 'hold' at decision minute k (minutes after 9:30), using bars up to k-1."""
    bars = [b for b in today if (b.t.hour * 60 + b.t.minute - 570) < k]
    if not bars:
        return "hold", {"why": "no bars yet"}
    a = daytrade.to_arrays(reversal.Day(bars[0].t.date(), [], bars))
    vwap = daytrade.vwap_path(a)
    j = k - 1
    price = a.c[j]
    band = max(a.o[0], prior_close) * (1 + sigma[j])
    info = {"price": round(price, 4), "band": round(band, 4), "vwap": round(vwap[j], 4)}
    if holding:
        return ("sell" if price < max(band, vwap[j]) else "hold"), info
    if price > band and not entered_today:
        return "buy", info
    return "hold", info


# ---------------------------------------------------------------- talking to Alpaca

class Trader:

    def __init__(self, symbols: list[str], budget: float, send: bool, client=None, live_data=None, now=None,
                 max_trades: int | None = None, kill=None):
        self.symbols, self.budget, self.send = symbols, budget, send
        self.max_trades = max_trades            # most entries a day across all symbols (first in symbol order)
        self.client = client or Alpaca(feed="sip")
        self.live = live_data or Alpaca(feed="iex")          # real-time on the free plan
        self.now = now or (lambda: datetime.now(NEW_YORK))
        self.slice = round(budget / min(len(symbols), max_trades or len(symbols)), 2)
        self.log: list[str] = []
        self.dry_bought: set[str] = set()       # dry run: what would have been bought / is held
        self.dry_held: set[str] = set()
        self.dry_entry: dict[str, tuple[float, int]] = {}      # symbol -> (price, entry minute)
        self.kill = kill or stop_requested
        self.errors = 0

    def say(self, text: str):
        line = f"{self.now():%H:%M:%S} {text}"
        print(line, flush=True)
        self.log.append(line)

    def history(self, symbol: str, today: date) -> list[list[reversal.Minute]]:
        start = datetime.combine(today - timedelta(days=35), time(0), NEW_YORK)
        end = datetime.combine(today, time(0), NEW_YORK)
        sessions: dict = {}
        for bar in to_minutes(self.client.bars(symbol, start, end, timeframe="1Min")):
            sessions.setdefault(bar.t.date(), []).append(bar)
        return [sessions[d] for d in sorted(sessions)]

    def today_bars(self, symbol: str, today: date) -> list[reversal.Minute]:
        start = datetime.combine(today, time(9, 30), NEW_YORK)
        return to_minutes(self.live.bars(symbol, start, self.now(), timeframe="1Min"))

    def ours_today(self, today: date) -> list[dict]:
        after = datetime.combine(today, time(0), NEW_YORK)
        return [o for o in self.client.orders("all", after=after) or []
                if (o.get("client_order_id") or "").startswith(f"{PREFIX}-{today.isoformat()}-")]

    def holdings(self) -> dict[str, float]:
        return {p["symbol"]: float(p["qty"]) for p in self.client.positions() or []}

    def order(self, symbol: str, side: str, today: date, k: int, qty: float | None = None,
              price: float | None = None):
        cid = f"{PREFIX}-{today.isoformat()}-{symbol}-{side}-{k}"
        if price:
            cid += f"-{round(price * 100)}"
        payload = {"symbol": symbol, "side": side, "type": "market", "time_in_force": "day",
                   "client_order_id": cid}
        if side == "buy":
            payload["notional"] = f"{self.slice:.2f}"
        else:
            payload["qty"] = str(qty)
        if not self.send:
            self.say(f"DRY RUN would {side} {symbol} " + (f"${self.slice:.2f}" if side == "buy" else "all shares"))
            if side == "buy":
                self.dry_bought.add(symbol)
                self.dry_held.add(symbol)
                self.dry_entry[symbol] = (price or 0.0, k)
            else:
                self.dry_held.discard(symbol)
            return
        try:
            placed = self.client.submit_order(payload)
            self.say(f"SENT {side} {symbol} ({cid}) status {placed.get('status')}")
        except AlpacaError as error:
            existing = self.client.order_by_client_id(cid)
            if existing:
                self.say(f"{side} {symbol} already sent earlier ({cid})")
            else:
                self.say(f"FAILED {side} {symbol}: {str(error)[:200]}")

    def state(self, today: date) -> tuple[dict, set, dict]:
        """(held quantities, symbols bought today, our open positions: symbol -> (fill price, entry minute))."""
        orders = self.ours_today(today)
        positions = {p["symbol"]: p for p in self.client.positions() or []}
        held = {sym: float(p["qty"]) for sym, p in positions.items()}
        live = [o for o in orders if o.get("status") not in DEAD]
        sold = {o["symbol"] for o in live if o["side"] == "sell"}
        ours = {}
        for o in live:
            symbol = o["symbol"]
            if o["side"] == "buy" and symbol not in sold and held.get(symbol, 0) > 0:
                entry = float(positions[symbol].get("avg_entry_price") or 0)
                ours[symbol] = (entry, int(o["client_order_id"].split("-")[6]))
        ours.update({sym: self.dry_entry[sym] for sym in self.dry_held})
        return held, {o["symbol"] for o in live if o["side"] == "buy"} | self.dry_bought, ours

    def killed(self) -> bool:
        try:
            return self.kill()
        except Exception as error:                      # the switch being unreadable must not stop the exits
            self.say(f"Kill switch check failed: {str(error)[:150]}")
            return False

    def halted(self, today: date) -> str | None:
        """Why no new entries are allowed, or None."""
        if self.killed():
            return "STOP TRADING issue is open"
        after = datetime.combine(date(2026, 1, 1), time(0), NEW_YORK)
        trips, _ = round_trips(self.client.all_orders("closed", after=after) if self.send else [])
        if sum(t["pnl"] for t in trips if t["day"] == today.isoformat()) <= -DAILY_LOSS * self.budget:
            return "daily loss limit reached"
        if sum(t["pnl"] for t in trips) <= -TOTAL_LOSS * self.budget:
            return "total loss limit reached"
        return None

    def guard(self, today: date):
        """Between decisions: the kill switch and the hard stop."""
        held, _, ours = self.state(today)
        if not ours:
            return
        stop_all = self.killed()
        now_k = self.now().hour * 60 + self.now().minute - 570
        for symbol, (entry, entry_k) in ours.items():
            if stop_all:
                self.say(f"{symbol} closing: STOP TRADING issue is open")
                self.order(symbol, "sell", today, now_k, held.get(symbol))
                continue
            since = [b for b in self.today_bars(symbol, today)
                     if b.t.hour * 60 + b.t.minute - 570 >= entry_k]
            if entry and since and min(b.l for b in since) <= entry * (1 - STOP):
                self.say(f"{symbol} stop hit: {STOP:.0%} below {entry:.2f}")
                self.order(symbol, "sell", today, now_k, held.get(symbol), price=entry * (1 - STOP))

    def step(self, k: int, today: date, inputs: dict, close_out: bool = False):
        held, bought, ours_open = self.state(today)
        halted = None if close_out else self.halted(today)
        if halted:
            self.say(f"No new entries: {halted}")
        for symbol in self.symbols:
            ours = symbol in ours_open
            if close_out:
                if ours:
                    self.say(f"{symbol} closing at end of day")
                    bars = self.today_bars(symbol, today)
                    self.order(symbol, "sell", today, k, held.get(symbol), price=bars[-1].c if bars else None)
                continue
            sigma, prior_close = inputs[symbol]
            if sigma is None:
                continue
            if symbol in held and not ours and symbol not in bought:
                self.say(f"{symbol} skipped: a position not opened by this trader is open")
                continue
            action, info = decide(self.today_bars(symbol, today), k, sigma, prior_close, ours,
                                  entered_today=symbol in bought)
            self.say(f"{symbol} {action} {info}")
            if action == "buy" and halted:
                continue
            if action == "buy" and self.max_trades is not None and len(bought) >= self.max_trades:
                self.say(f"{symbol} buy skipped: {self.max_trades} trades already today")
            elif action == "buy":
                self.order(symbol, "buy", today, k, price=info["price"])
                bought.add(symbol)
            elif action == "sell":
                self.order(symbol, "sell", today, k, held.get(symbol), price=info["price"])

    def safely(self, what: str, fn, *args, **kwargs) -> bool:
        """One failed request must not end the day with positions open."""
        try:
            fn(*args, **kwargs)
            return True
        except Exception as error:
            self.errors += 1
            self.say(f"ERROR in {what}: {type(error).__name__}: {str(error)[:200]}")
            return False

    def watch(self, when: datetime, today: date):
        """Wait until `when`, running the guard once a minute."""
        while self.now() < when:
            self.safely("guard", self.guard, today)
            self.wait_until(min(when, self.now() + timedelta(minutes=1)))
    def run(self, until: time | None = None):
        clock = self.client.clock()
        if not clock.get("is_open"):
            opens = datetime.fromisoformat(clock["next_open"]).astimezone(NEW_YORK)
            if opens - self.now() > timedelta(hours=1):
                self.say("Market is closed: nothing to do.")
                return
            self.say(f"Waiting for the open at {opens:%H:%M}")
            self.wait_until(opens + timedelta(seconds=30))
            clock = self.client.clock()
        now = self.now()
        today = now.date()
        close_at = datetime.fromisoformat(clock["next_close"]).astimezone(NEW_YORK)
        exit_at = close_at - EXIT_BEFORE_CLOSE
        stop_at = datetime.combine(today, until, NEW_YORK) if until else exit_at
        self.say(f"{'Sending paper orders' if self.send else 'Dry run'}: {' '.join(self.symbols)}, "
                 f"${self.budget:.0f} budget (${self.slice:.2f} each), until {min(stop_at, exit_at):%H:%M}")
        inputs = {}
        for symbol in self.symbols:
            inputs[symbol] = band_inputs(self.history(symbol, today))
            if inputs[symbol][0] is None:
                self.say(f"{symbol}: not enough history, skipped")
        times = [datetime.combine(today, t, NEW_YORK) for t in DECISIONS]
        times = [t for t in times if now - timedelta(minutes=10) <= t < exit_at and t <= stop_at]
        for when in times:
            self.watch(when + timedelta(seconds=20), today)    # let the last minute bar arrive
            k = when.hour * 60 + when.minute - 570
            self.safely("decision", self.step, k, today, inputs)
        self.watch(min(stop_at, exit_at), today)
        if stop_at >= exit_at:
            k = exit_at.hour * 60 + exit_at.minute - 570
            for _ in range(3):
                if self.safely("close-out", self.step, k, today, inputs, close_out=True):
                    break
                self.wait_until(self.now() + timedelta(seconds=30))

    def wait_until(self, when: datetime):
        while (left := (when - self.now()).total_seconds()) > 0:
            time_module.sleep(min(left, 60))


# ---------------------------------------------------------------- ledger

def ledger(client, budget: float, since: date | None = None) -> str:
    after = datetime.combine(since or date(2026, 1, 1), time(0), NEW_YORK)
    trips, open_buys = round_trips(client.all_orders("closed", after=after))
    lines = ["| day | symbol | shares | buy | sell | P&L | return | slippage |", "|---|---|---|---|---|---|---|---|"]
    for t in trips:
        slip = "" if t["slip"] is None else f"{t['slip']:+.2f}%"
        lines.append(f"| {t['day']} | {t['symbol']} | {t['qty']:.6f} | {t['buy']:.2f} | {t['sell']:.2f} | "
                     f"${t['pnl']:+.3f} | {100 * (t['sell'] / t['buy'] - 1):+.2f}% | {slip} |")
    total = sum(t["pnl"] for t in trips)
    wins = sum(t["pnl"] > 0 for t in trips)
    lines += ["", f"Round trips: {len(trips)}, winners: {wins}, total P&L ${total:+.2f} on a ${budget:.0f} budget "
                  f"({100 * total / budget:+.1f}%). Open: {', '.join(k[0] for k in open_buys) or 'none'}.",
              "Slippage is what the real fills cost against the signal prices, buy and sell together."]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Noise-breakout day trader, Alpaca PAPER account only.")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--symbols", nargs="+", default=["QQQ", "SPY"])
    r.add_argument("--budget", type=float, default=40.0)
    r.add_argument("--max-trades", type=int, help="At most this many entries a day (symbols earlier in the list first)")
    r.add_argument("--until", help="Stop after this New York time (HH:MM); default: through the close")
    r.add_argument("--send-orders", action="store_true", help="Place paper orders (default: dry run)")
    r.add_argument("--log", help="Also write the log here")
    g = sub.add_parser("ledger")
    g.add_argument("--budget", type=float, default=40.0)
    g.add_argument("--since")
    g.add_argument("--out")
    args = parser.parse_args(argv)

    if args.command == "ledger":
        text = ledger(Alpaca(), args.budget, date.fromisoformat(args.since) if args.since else None)
        print(text)
        if args.out:
            Path(args.out).write_text(text)
        return
    until = time.fromisoformat(args.until) if args.until else None
    trader = Trader([s.upper() for s in args.symbols], args.budget, args.send_orders, max_trades=args.max_trades)
    try:
        trader.run(until)
    finally:
        if args.log:
            Path(args.log).write_text("\n".join(trader.log) + "\n")
    if trader.errors:
        raise SystemExit(f"{trader.errors} error(s) during the run, see the log")


if __name__ == "__main__":
    main()

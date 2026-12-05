"""
Paper trader: runs a strategy on Alpaca's paper account.

    python -m soven.trading.paper_trader SPY QQQ --strategy orb --reward-r 2

Each 5 minutes during the session it rebuilds today's bars, asks the strategy
for a signal, sizes the trade with the risk rules, and sends a bracket order
(entry + stop + take-profit). At most one trade per symbol per day. Everything
is closed before the job ends. Every decision is appended to
logs/trading_paper.jsonl.
"""

import argparse
import json
import time as clock_time
from datetime import datetime, time, timedelta
from pathlib import Path

from soven.trading.alpaca import NEW_YORK, Alpaca
from soven.trading.bars import by_day
from soven.trading.risk import RiskRules, can_trade, position_size
from soven.trading.strategy import DEFAULT_REWARD_R, STRATEGIES, Context, Strategy, build

LOG = Path("logs/trading_paper.jsonl")
START_WINDOW = timedelta(minutes=20)   # only start if the open is <20 min away or just passed


def log(event: str, **details) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {"time": datetime.now(NEW_YORK).isoformat(timespec="seconds"), "event": event, **details}
    with open(LOG, "a") as handle:
        handle.write(json.dumps(entry) + "\n")
    print(json.dumps(entry))


def should_start(clock: dict) -> bool:
    """Decide whether this run is the one for today (scheduler fires twice for daylight saving)."""
    now = datetime.fromisoformat(clock["timestamp"])
    if clock["is_open"]:
        today_open = datetime.combine(now.astimezone(NEW_YORK).date(), time(9, 30), NEW_YORK)
        return now - today_open <= START_WINDOW
    next_open = datetime.fromisoformat(clock["next_open"])
    return next_open - now <= START_WINDOW


class PaperTrader:

    def __init__(self, client: Alpaca, symbols: list[str], strategy: Strategy,
                 rules: RiskRules, flatten_at: time = time(15, 0), market_symbol: str = "SPY"):
        self.client = client
        self.symbols = [symbol.upper() for symbol in symbols]
        self.strategy = strategy
        self.rules = rules
        self.flatten_at = flatten_at
        self.market_symbol = market_symbol
        self.traded: set[str] = set()
        self.start_equity = rules.account
        self.prior: dict[str, list] = {}

    def load_history(self, now: datetime) -> None:
        """Earlier sessions per symbol, for the gap and relative-volume filters."""
        today = datetime.combine(now.date(), time(0, 0), NEW_YORK)
        for symbol in self.symbols:
            bars = self.client.bars(symbol, today - timedelta(days=30), today)
            self.prior[symbol] = by_day(bars)[-20:]

    def tick(self, now: datetime) -> None:
        session_open = datetime.combine(now.date(), time(9, 30), NEW_YORK)
        trades_today = len(self.traded)
        pnl_today = float(self.client.account()["equity"]) - self.start_equity
        if not can_trade(self.rules, trades_today, pnl_today):
            return
        held = {position["symbol"] for position in self.client.positions()}
        finished = lambda bars: [b for b in bars if b.time + timedelta(minutes=5) <= now]  # noqa: E731
        market = (finished(self.client.bars(self.market_symbol, session_open, now))
                  if self.strategy.needs_market else None)

        for symbol in self.symbols:
            if symbol in self.traded or symbol in held:
                continue
            bars = finished(self.client.bars(symbol, session_open, now))
            context = Context(prior=self.prior.get(symbol, []), market=market)
            signal = self.strategy.signal(bars, context)
            if signal is None or signal.index != len(bars) - 1:
                continue   # no signal, or it fired on an older bar we already passed
            entry = bars[-1].close
            risk = abs(entry - signal.stop)
            direction = 1 if signal.side == "long" else -1
            target = entry + direction * risk * signal.reward_r
            qty = position_size(self.rules, entry, signal.stop)
            if qty < 1:
                log("skip", symbol=symbol, reason="position size below 1 share")
                continue
            order = self.client.bracket_order(symbol, signal.side, qty, signal.stop, target)
            self.traded.add(symbol)
            log("order", symbol=symbol, side=signal.side, qty=qty, entry_est=entry,
                stop=round(signal.stop, 2), target=round(target, 2),
                reward_r=signal.reward_r, order_id=order.get("id"))
            if not can_trade(self.rules, len(self.traded), pnl_today):
                return

    def run(self) -> None:
        self.start_equity = float(self.client.account()["equity"])
        self.rules.account = self.start_equity
        self.load_history(datetime.now(NEW_YORK))
        log("start", symbols=self.symbols, strategy=self.strategy.name,
            reward_r=self.strategy.reward_r, equity=self.start_equity)
        try:
            while True:
                now = datetime.now(NEW_YORK)
                if now.time() >= self.flatten_at:
                    break
                if now.time() >= time(9, 30):
                    try:
                        self.tick(now)
                    except Exception as error:   # keep running; log and try next bar
                        log("error", message=str(error)[:300])
                # wake 20 seconds after each 5-minute bar closes
                seconds = (5 - now.minute % 5) * 60 - now.second + 20
                clock_time.sleep(max(5, seconds))
        finally:
            self.client.close_everything()
            equity = float(self.client.account()["equity"])
            log("end", equity=equity, pnl=round(equity - self.start_equity, 2),
                traded=sorted(self.traded))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Paper-trade the opening-range breakout on Alpaca.")
    parser.add_argument("symbols", nargs="+")
    parser.add_argument("--strategy", default="orb", choices=list(STRATEGIES))
    parser.add_argument("--reward-r", type=float, default=DEFAULT_REWARD_R)
    parser.add_argument("--risk", type=float, default=0.01, help="Account fraction risked per trade")
    parser.add_argument("--force", action="store_true", help="Start even outside the opening window")
    args = parser.parse_args(argv)

    client = Alpaca()
    if not args.force and not should_start(client.clock()):
        print("Not this run's turn (market not opening now). Exiting.")
        return
    strategy = build(args.strategy, args.reward_r)
    rules = RiskRules(account=0.0, risk_per_trade=args.risk)
    PaperTrader(client, args.symbols, strategy, rules).run()


if __name__ == "__main__":
    main()

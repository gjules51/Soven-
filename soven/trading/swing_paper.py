"""
End-of-day swing paper trader (Alpaca PAPER account only).

    python -m soven.trading.swing_paper --exit connors-stop                 # show, send nothing
    python -m soven.trading.swing_paper --exit connors-stop --send-orders   # paper orders

Runs twice a day (see .github/workflows/trading-swing-paper.yml):

  evening (after 7pm New York): read today's closing daily bars, then
    - exits: sell at tomorrow's open (market-on-open) for positions whose exit
      rule fired; their protective orders are cancelled first
    - entries: unless blocked by the daily-loss or drawdown protection, rank
      today's signals and buy at tomorrow's open, sized by the same rules as
      the portfolio backtest
  morning (after the open): place a protective GTC stop (or stop + target
    OCO) for positions that filled at the open and don't have one yet

It keeps no state of its own. Alpaca is the record: each entry order's ID
carries the signal day, stop and planned risk ("sv-e-NVDA-20261204-13250-610"), so any run can
rebuild what it manages. Positions it didn't open are never touched.
"""

import argparse
import json
import os
import time as clock_time
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from soven.trading.alpaca import NEW_YORK, Alpaca, AlpacaError
from soven.trading.bars import Bar
from soven.trading.swing import Indicators, sma
from soven.trading.swing_engine import (EXITS, STRATEGY, Costs, ExitRule, PortfolioRules,
                                        close_exit, entry_block, entry_signal, market_ok,
                                        position_size)
from soven.trading.swing_portfolio import max_drawdown

LOG = Path("logs/swing_paper.jsonl")
EVENING_FROM = time(19, 0)      # Alpaca accepts market-on-open orders from 7pm
HISTORY_DAYS = 420              # enough daily bars for the 200-day average


# ---- order IDs (Alpaca is the source of truth) --------------------------------

def entry_id(symbol: str, day: date, stop: float, risk: float) -> str:
    """Entry order ID carrying the signal day, stop and planned risk per share (cents)."""
    return f"sv-e-{symbol}-{day:%Y%m%d}-{round(stop * 100)}-{round(risk * 100)}"


def parse_entry_id(client_order_id: str | None):
    """(symbol, signal day, stop, planned risk) from an entry order ID, or None."""
    parts = (client_order_id or "").split("-")
    if len(parts) != 6 or parts[:2] != ["sv", "e"]:
        return None
    try:
        return (parts[2], datetime.strptime(parts[3], "%Y%m%d").date(),
                int(parts[4]) / 100, int(parts[5]) / 100)
    except ValueError:
        return None


def exit_id(symbol: str, day: date) -> str:
    return f"sv-x-{symbol}-{day:%Y%m%d}"


def protect_id(symbol: str, now: datetime) -> str:
    return f"sv-p-{symbol}-{now:%Y%m%d%H%M}"


def flatten(orders: list[dict]) -> list[dict]:
    result = []
    for order in orders or []:
        result.append(order)
        result += flatten(order.get("legs") or [])
    return result


def _when(order: dict) -> str:
    return order.get("filled_at") or order.get("submitted_at") or ""


@dataclass
class Managed:
    symbol: str
    qty: int
    entry: float             # average fill
    entry_day: date          # day the entry filled
    stop: float
    risk: float              # planned risk per share (2 ATR at the signal)
    price: float
    unrealized: float


# ---- the trader -----------------------------------------------------------------

class SwingPaperTrader:

    def __init__(self, client, symbols: list[str], rule: ExitRule, strategy: str = STRATEGY,
                 rules: PortfolioRules = PortfolioRules(), costs: Costs = Costs(),
                 dry_run: bool = False, log_path: Path = LOG, cancel_wait: float = 10.0):
        self.client = client
        self.symbols = [s.upper() for s in symbols if s.upper() != "SPY"]
        self.rule, self.strategy, self.rules, self.costs = rule, strategy, rules, costs
        self.dry_run = dry_run
        self.log_path = log_path
        self.cancel_wait = cancel_wait
        self.actions: list[dict] = []

    # -- logging --

    def log(self, event: str, **details):
        entry = {"time": datetime.now(NEW_YORK).isoformat(timespec="seconds"), "event": event,
                 "dry_run": self.dry_run, **details}
        self.actions.append(entry)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")
        print(json.dumps(entry, default=str))

    def submit(self, payload: dict, why: str):
        if self.dry_run:
            self.log("would_submit", why=why, order=payload)
            return {"id": "dry-run", **payload}
        try:
            order = self.client.submit_order(payload)
            self.log("submitted", why=why, order=payload, order_id=order.get("id"))
            return order
        except AlpacaError as error:
            # A repeat run (or a retried request) hits a duplicate client_order_id:
            # the order already exists, so this run's work is done.
            try:
                existing = self.client.order_by_client_id(payload["client_order_id"])
            except AlpacaError:
                existing = None
            if existing and existing.get("status") not in ("rejected", "canceled", "expired"):
                self.log("already_submitted", why=why, order=payload, order_id=existing.get("id"),
                         status=existing.get("status"))
                return existing
            self.log("order_rejected", why=why, order=payload, error=str(error)[:300])
            return None

    # -- state from Alpaca --

    def managed_positions(self, positions: list[dict], history: list[dict]) -> tuple[list[Managed], list[str]]:
        entries = {}
        for order in sorted(flatten(history), key=_when):
            parsed = parse_entry_id(order.get("client_order_id"))
            if parsed and order.get("status") == "filled":
                entries[parsed[0]] = (parsed, order)
        managed, unmanaged = [], []
        for position in positions:
            symbol = position["symbol"]
            qty = int(float(position["qty"]))
            if symbol not in entries or qty <= 0:
                unmanaged.append(symbol)
                continue
            (_, _, stop, risk), order = entries[symbol]
            filled = datetime.fromisoformat(order["filled_at"].replace("Z", "+00:00")).astimezone(NEW_YORK)
            managed.append(Managed(symbol, qty, float(position["avg_entry_price"]), filled.date(), stop, risk,
                                   float(position["current_price"]), float(position["unrealized_pl"])))
        return managed, unmanaged

    # -- protective orders (every run) --

    def protect(self, managed: list[Managed], open_orders: list[dict], now: datetime):
        if not (self.rule.use_stop or self.rule.reward_r):
            return
        busy = {o["symbol"] for o in flatten(open_orders) if o.get("side") == "sell"}
        for position in managed:
            if position.symbol in busy:
                continue
            stop = round(position.stop, 2)
            if position.price <= stop:
                self.log("stop_breached_without_order", symbol=position.symbol, price=position.price, stop=stop)
                continue    # the evening run sells it at the next open
            payload = {"symbol": position.symbol, "qty": str(position.qty), "side": "sell",
                       "time_in_force": "gtc", "client_order_id": protect_id(position.symbol, now)}
            if self.rule.reward_r:
                target = round(position.entry + self.rule.reward_r * position.risk, 2)
                payload.update({"type": "limit", "order_class": "oco",
                                "take_profit": {"limit_price": f"{target:.2f}"},
                                "stop_loss": {"stop_price": f"{stop:.2f}"}})
            else:
                payload.update({"type": "stop", "stop_price": f"{stop:.2f}"})
            self.submit(payload, why="protect")

    # -- evening decisions --

    def cancel_sells(self, symbol: str, open_orders: list[dict]) -> bool:
        ids = [o["id"] for o in open_orders if o["symbol"] == symbol and o.get("side") == "sell"]
        if self.dry_run:
            return True
        for order_id in ids:
            self.client.cancel_order(order_id)
        deadline = clock_time.monotonic() + self.cancel_wait
        while True:   # always check at least once
            ids = [i for i in ids if self.client.order(i).get("status") not in ("canceled", "filled", "expired")]
            if not ids or clock_time.monotonic() >= deadline:
                break
            clock_time.sleep(0.5)
        if ids:
            self.log("cancel_timeout", symbol=symbol, orders=ids)
        return not ids

    def decide(self, today: date, account: dict, managed: list[Managed], positions: list[dict],
               open_orders: list[dict], peak: float, now: datetime | None = None):
        start = datetime.combine(today - timedelta(days=HISTORY_DAYS), time(0), NEW_YORK)
        end = datetime.combine(today + timedelta(days=1), time(0), NEW_YORK)
        load = lambda s: self.client.bars(s, start, end, timeframe="1Day", regular_hours_only=False)  # noqa: E731
        spy = load("SPY")
        if not spy or spy[-1].day != today:
            self.log("no_bar_for_today", last=str(spy[-1].day) if spy else None)
            return
        spy_ok = market_ok(spy, sma([b.close for b in spy], 200), len(spy) - 1)
        pending = {o["symbol"] for o in flatten(open_orders)
                   if (o.get("client_order_id") or "").startswith(("sv-e-", "sv-x-"))}

        # exits
        for position in managed:
            if position.symbol in pending:
                continue
            bars = load(position.symbol)
            if not bars or bars[-1].day != today:
                self.log("no_bar_for_today", symbol=position.symbol)
                continue
            ind = Indicators.of(bars)
            held = sum(1 for bar in bars if bar.day >= position.entry_day)
            why = close_exit(self.rule, bars, ind, len(bars) - 1, held)
            if not why and self.rule.use_stop and bars[-1].close <= position.stop:
                why = "stop"     # protective order missing or not yet triggered: don't hold below it
            if not why:
                continue
            if self.cancel_sells(position.symbol, open_orders):
                sold = self.submit({"symbol": position.symbol, "qty": str(position.qty), "side": "sell",
                                    "type": "market", "time_in_force": "opg",
                                    "client_order_id": exit_id(position.symbol, today)}, why=f"exit:{why}")
                if sold is None and not self.dry_run:
                    # the protective order is gone and the exit was refused: put protection back
                    self.log("exit_failed_reprotecting", symbol=position.symbol)
                    self.protect([position], [], now or datetime.now(NEW_YORK))

        # entries
        equity, last_equity = float(account["equity"]), float(account["last_equity"])
        block = entry_block(self.rules, equity, last_equity, peak)
        if block:
            self.log("entries_blocked", reason=block, equity=equity, last_equity=last_equity, peak=peak)
            return
        held = {p["symbol"] for p in positions} | pending
        candidates = []
        for symbol in self.symbols:
            if symbol in held:
                continue
            bars = load(symbol)
            if len(bars) < 201 or bars[-1].day != today:
                continue
            candidate = entry_signal(self.strategy, symbol, bars, Indicators.of(bars), len(bars) - 1, spy_ok)
            if candidate:
                candidates.append(candidate)
        candidates.sort(key=lambda c: (c.rank, c.symbol))
        self.log("signals", spy_above_200=spy_ok, count=len(candidates),
                 top=[(c.symbol, round(c.rank, 1)) for c in candidates[:10]])

        slots = self.rules.max_positions - len(held)
        gross = sum(abs(float(p["market_value"])) for p in positions)
        cash = float(account["cash"])
        for candidate in candidates:
            if slots <= 0:
                break
            qty = position_size(self.rules, equity, cash, gross, candidate.close,
                                candidate.close - candidate.stop)
            if qty < 1:
                continue
            order = self.submit({"symbol": candidate.symbol, "qty": str(qty), "side": "buy",
                                 "type": "market", "time_in_force": "opg",
                                 "client_order_id": entry_id(candidate.symbol, today, candidate.stop,
                                                             candidate.risk)},
                                why=f"entry: RSI(2) {candidate.rank:.1f}, stop {candidate.stop:.2f}")
            if order:
                slots -= 1
                gross += qty * candidate.close
                cash -= qty * self.costs.buy_price(candidate.close)

    # -- run --

    def run(self, mode: str = "auto"):
        clock = self.client.clock()
        now = datetime.fromisoformat(clock["timestamp"]).astimezone(NEW_YORK)
        account = self.client.account()
        positions = [p for p in self.client.positions() if p.get("side", "long") == "long"]
        open_orders = self.client.orders("open")
        history = self.client.all_orders("closed", after=now - timedelta(days=400))
        managed, unmanaged = self.managed_positions(positions, history)
        if unmanaged:
            self.log("unmanaged_positions_ignored", symbols=unmanaged)

        equity_curve = self.client.portfolio_history().get("equity") or []
        equity_curve = [e for e in equity_curve if e]
        peak = max(equity_curve + [float(account["equity"])])

        self.protect(managed, open_orders, now)
        evening = mode == "evening" or (mode == "auto" and not clock["is_open"] and now.time() >= EVENING_FROM)
        if evening:
            self.decide(now.date(), account, managed, positions, open_orders, peak, now)
        else:
            self.log("protect_only", reason="not the evening run", now=now.isoformat(timespec="minutes"))
        return report(account, managed, history, equity_curve, peak, self.rule, self.actions)


# ---- reporting -------------------------------------------------------------------

def round_trips(history: list[dict]) -> list[dict]:
    """Pair each filled SOVEN entry with the sells that closed it (FIFO per symbol)."""
    fills = sorted((o for o in flatten(history) if o.get("status") == "filled" and o.get("filled_qty")),
                   key=_when)
    open_lots, trades = {}, []
    for order in fills:
        symbol, qty, price = order["symbol"], int(float(order["filled_qty"])), float(order["filled_avg_price"])
        parsed = parse_entry_id(order.get("client_order_id"))
        if order["side"] == "buy" and parsed:
            open_lots.setdefault(symbol, []).append({"qty": qty, "price": price, "risk": parsed[3],
                                                     "entry_day": _when(order)[:10]})
        elif order["side"] == "sell" and open_lots.get(symbol):
            remaining = qty
            while remaining and open_lots[symbol]:
                lot = open_lots[symbol][0]
                take = min(lot["qty"], remaining)
                pnl = (price - lot["price"]) * take
                risk = lot["risk"] * take
                trades.append({"symbol": symbol, "entry_day": lot["entry_day"], "exit_day": _when(order)[:10],
                               "qty": take, "entry": lot["price"], "exit": price, "pnl": round(pnl, 2),
                               "r": round(pnl / risk, 3) if risk > 0 else 0.0})
                lot["qty"] -= take
                remaining -= take
                if not lot["qty"]:
                    open_lots[symbol].pop(0)
    return trades


def report(account, managed, history, equity_curve, peak, rule, actions) -> dict:
    trades = round_trips(history)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [-t["pnl"] for t in trades if t["pnl"] < 0]
    equity = float(account["equity"])
    max_dd, _ = max_drawdown([(str(i), e) for i, e in enumerate(equity_curve + [equity])])
    return {
        "exit_rule": rule.name,
        "equity": equity,
        "day_change": round(equity / float(account["last_equity"]) - 1, 4) if float(account["last_equity"]) else 0.0,
        "drawdown": round(1 - equity / peak, 4) if peak else 0.0,
        "max_drawdown": round(max_dd, 4),
        "unrealized_pnl": round(sum(p.unrealized for p in managed), 2),
        "realized_pnl": round(sum(t["pnl"] for t in trades), 2),
        "closed_trades": len(trades),
        "win_rate": round(len(wins) / len(trades), 3) if trades else 0.0,
        "expectancy_r": round(sum(t["r"] for t in trades) / len(trades), 3) if trades else 0.0,
        "profit_factor": round(sum(wins) / sum(losses), 3) if losses else (999.0 if wins else 0.0),
        "positions": [asdict(p) | {"entry_day": str(p.entry_day),
                                   "r_now": round((p.price - p.entry) / p.risk, 2) if p.risk > 0 else 0.0}
                      for p in managed],
        "actions": [a for a in actions if a["event"] in ("submitted", "would_submit", "order_rejected",
                                                          "entries_blocked", "no_bar_for_today")],
    }


def markdown(summary: dict) -> str:
    lines = [f"## SOVEN swing paper trader ({summary['exit_rule']})", "",
             f"Equity **${summary['equity']:,.2f}** ({summary['day_change']:+.2%} today), "
             f"drawdown {summary['drawdown']:.1%} (max {summary['max_drawdown']:.1%})", "",
             f"Realized P&L ${summary['realized_pnl']:,.2f} over {summary['closed_trades']} trades · "
             f"win rate {summary['win_rate']:.0%} · expectancy {summary['expectancy_r']:+.2f}R · "
             f"profit factor {summary['profit_factor']:.2f} · unrealized ${summary['unrealized_pnl']:,.2f}", ""]
    if summary["positions"]:
        lines += ["| stock | qty | entry | price | stop | unrealized | R now | since |", "|---|---|---|---|---|---|---|---|"]
        lines += [f"| {p['symbol']} | {p['qty']} | {p['entry']:.2f} | {p['price']:.2f} | {p['stop']:.2f} | "
                  f"{p['unrealized']:+,.2f} | {p['r_now']:+.2f} | {p['entry_day']} |" for p in summary["positions"]]
        lines.append("")
    if summary["actions"]:
        lines.append("Tonight / this run:")
        for action in summary["actions"]:
            order = action.get("order") or {}
            lines.append(f"- {action['event']}: {order.get('side', '')} {order.get('qty', '')} "
                         f"{order.get('symbol', '')} {action.get('why') or action.get('reason') or ''}".rstrip())
    return "\n".join(lines) + "\n"


def main(argv=None):
    from soven.trading.fetch import universe

    parser = argparse.ArgumentParser(description="End-of-day swing paper trader (paper account only).")
    parser.add_argument("--exit", default="connors-stop", choices=list(EXITS))
    parser.add_argument("--universe", default="active100")
    parser.add_argument("--mode", default="auto", choices=["auto", "evening", "morning"])
    parser.add_argument("--max-positions", type=int, default=PortfolioRules.max_positions)
    parser.add_argument("--risk", type=float, default=PortfolioRules.risk_per_trade)
    parser.add_argument("--max-drawdown", type=float, default=PortfolioRules.max_drawdown,
                        help="Stop opening trades this far below the equity peak (human reset)")
    parser.add_argument("--send-orders", action="store_true",
                        help="Send orders to the PAPER account. Without it the trader only decides and reports.")
    parser.add_argument("--dry-run", action="store_true", help="Send no orders (the default; overrides --send-orders)")
    args = parser.parse_args(argv)
    dry_run = args.dry_run or not args.send_orders

    rules = PortfolioRules(risk_per_trade=args.risk, max_positions=args.max_positions,
                           max_drawdown=args.max_drawdown)
    trader = SwingPaperTrader(Alpaca(), universe(args.universe), EXITS[args.exit], rules=rules,
                              dry_run=dry_run)
    summary = trader.run(args.mode)
    text = markdown(summary)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as handle:
            handle.write(text)


if __name__ == "__main__":
    main()

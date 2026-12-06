"""
Download intraday bars from Alpaca into CSV files for backtesting.

    python -m soven.trading.fetch SPY QQQ --days 365
    python -m soven.trading.fetch --universe active100 --days 730
    python -m soven.trading.fetch --universe active100 --timeframe 1Day --days 2500 --out data/daily
"""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from soven.trading.alpaca import Alpaca, AlpacaError, save_csv

UNIVERSES = Path(__file__).parent / "universes"


def universe(name: str) -> list[str]:
    path = UNIVERSES / f"{name}.txt"
    membership = UNIVERSES / f"{name}_membership.csv"
    if not path.exists() and membership.exists():
        # every symbol that was ever a member (point-in-time research)
        lines = [line for line in membership.read_text().splitlines() if line and not line.startswith("#")]
        return sorted({line.split(",")[0] for line in lines[1:]})   # lines[0] is the header
    if not path.exists():
        choices = ", ".join(p.stem for p in UNIVERSES.glob("*.txt"))
        raise SystemExit(f"Unknown universe {name!r}. Choose from: {choices}")
    symbols = []
    for line in path.read_text().splitlines():
        symbols += line.split("#", 1)[0].split()
    return symbols


def main(argv=None):
    parser = argparse.ArgumentParser(description="Download 5-minute bars from Alpaca.")
    parser.add_argument("symbols", nargs="*")
    parser.add_argument("--universe", help="Add a named list from soven/trading/universes/")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--timeframe", default="5Min", help="5Min, 15Min, 1Hour or 1Day")
    parser.add_argument("--out", default="data/bars")
    args = parser.parse_args(argv)

    symbols = [s.upper() for s in args.symbols] + (universe(args.universe) if args.universe else [])
    symbols = list(dict.fromkeys(symbols))   # drop repeats, keep order
    if not symbols:
        raise SystemExit("Give symbols or --universe.")

    client = Alpaca()
    end = datetime.now(timezone.utc) - timedelta(minutes=20)  # free feed needs a 15-min delay
    start = end - timedelta(days=args.days)
    failed = []
    for symbol in symbols:
        try:
            bars = client.bars(symbol, start, end, timeframe=args.timeframe,
                               regular_hours_only=args.timeframe != "1Day")
        except AlpacaError as error:
            failed.append(symbol)
            print(f"{symbol}: skipped ({str(error)[:120]})")
            continue
        if not bars:
            failed.append(symbol)
            print(f"{symbol}: no bars, skipped")
            continue
        path = save_csv(bars, f"{args.out}/{symbol}.csv")
        print(f"{symbol}: {len(bars)} bars -> {path}")
    print(f"Downloaded {len(symbols) - len(failed)}/{len(symbols)}."
          + (f" Skipped: {' '.join(failed)}" if failed else ""))


if __name__ == "__main__":
    main()

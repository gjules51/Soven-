"""
Download intraday bars from Alpaca into CSV files for backtesting.

    python -m soven.trading.fetch SPY QQQ --days 365
"""

import argparse
from datetime import datetime, timedelta, timezone

from soven.trading.alpaca import Alpaca, save_csv


def main(argv=None):
    parser = argparse.ArgumentParser(description="Download 5-minute bars from Alpaca.")
    parser.add_argument("symbols", nargs="+")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--out", default="data/bars")
    args = parser.parse_args(argv)

    client = Alpaca()
    end = datetime.now(timezone.utc) - timedelta(minutes=20)  # free feed needs a 15-min delay
    start = end - timedelta(days=args.days)
    for symbol in args.symbols:
        bars = client.bars(symbol.upper(), start, end)
        path = save_csv(bars, f"{args.out}/{symbol.upper()}.csv")
        print(f"{symbol.upper()}: {len(bars)} bars -> {path}")


if __name__ == "__main__":
    main()

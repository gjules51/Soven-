"""
Build soven/trading/universes/sp500_membership.csv from the historical S&P 500
components dataset by Farrell J. Aultman (https://github.com/fja05680/sp500,
MIT License), itself based on data from Andreas Clenow's "Trading Evolved".

Each output row is one continuous spell in the index: symbol, start, end
(end = first snapshot date the symbol is no longer listed; blank if it is
still a member in the latest snapshot). Tickers are as they were at the time.

    python tools/build_sp500_membership.py "S&P 500 Historical Components & Changes (Updated).csv"
"""

import csv
import sys
from pathlib import Path

SINCE = "2015-01-01"   # one year before the backtest data, for the 200-day warm-up
OUT = Path(__file__).resolve().parents[1] / "soven/trading/universes/sp500_membership.csv"


def build(source: str, since: str = SINCE) -> list[tuple[str, str, str]]:
    rows = sorted(csv.DictReader(open(source, newline="")), key=lambda r: r["date"])
    # keep the last snapshot before `since` so members on that date are included
    start = max([i for i, r in enumerate(rows) if r["date"] <= since] or [0])
    rows = rows[start:]
    spells, open_since = [], {}
    for row in rows:
        day = max(row["date"], since)
        members = {t.strip() for t in row["tickers"].split(",") if t.strip()}
        for symbol in members - open_since.keys():
            open_since[symbol] = day
        for symbol in list(open_since):
            if symbol not in members:
                spells.append((symbol, open_since.pop(symbol), day))
    spells += [(symbol, began, "") for symbol, began in open_since.items()]
    return sorted(spells), rows[-1]["date"]


def main():
    spells, last = build(sys.argv[1])
    with open(OUT, "w", newline="") as handle:
        handle.write(f"# S&P 500 membership spells since {SINCE}; latest snapshot {last}.\n")
        handle.write("# Source: github.com/fja05680/sp500 (MIT License, (c) Farrell J. Aultman), built by\n")
        handle.write("# tools/build_sp500_membership.py. end = first date no longer a member; blank = still a member.\n")
        writer = csv.writer(handle)
        writer.writerow(["symbol", "start", "end"])
        writer.writerows(spells)
    print(f"{len(spells)} spells, {len({s for s, _, _ in spells})} symbols -> {OUT}")


if __name__ == "__main__":
    main()

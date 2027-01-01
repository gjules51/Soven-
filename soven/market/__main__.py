"""Command line.

    python -m soven.market sources                    what is connected
    python -m soven.market template                   the CSV layout for imports
    python -m soven.market research "kitchen storage" [--approve-paid]
    python -m soven.market weekly                     rescore stored history
    python -m soven.market tracked                    known opportunities
"""

import argparse
import sys

from soven.market import monitor, report
from soven.market.sources import default_adapters
from soven.market.sources.exports import COLUMNS
from soven.market.store import MarketStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m soven.market")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sources")
    commands.add_parser("template")
    commands.add_parser("tracked")
    weekly = commands.add_parser("weekly")
    weekly.add_argument("--market", default="US")
    run = commands.add_parser("research")
    run.add_argument("question")
    run.add_argument("--market", default="US")
    run.add_argument("--category", default="")
    run.add_argument("--source", action="append", help="limit to these sources")
    run.add_argument("--approve-paid", action="store_true",
                     help="allow paid lookups, within the spending limits")
    args = parser.parse_args(argv)

    if args.command == "template":
        print(",".join(COLUMNS))
    elif args.command == "sources":
        for name, adapter in default_adapters().items():
            ready, why = adapter.status()
            print(f"{name:16} {'ready' if ready else 'not ready':10} {adapter.access:7} {why}")
    elif args.command == "tracked":
        for row in monitor.tracked(MarketStore()):
            print(f"{row['total']:5} {row['confidence']['level']:7} {row['status']:32} {row['name']}")
    elif args.command == "weekly":
        print(report.markdown(monitor.weekly_report(MarketStore(), args.market)))
    else:
        from soven.market.department import MarketIntelligence
        from soven.runtime import create_runtime

        # Without approval the runtime stays offline, so nothing can be billed.
        runtime = create_runtime(mock_only=not args.approve_paid)
        data = MarketIntelligence(runtime).research(
            args.question, args.market, args.category, args.source, args.approve_paid)
        print(report.markdown(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())

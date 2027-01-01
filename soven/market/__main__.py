"""Command line.

    python -m soven.market sources                    what is connected
    python -m soven.market template                   the CSV layout for imports
    python -m soven.market research "kitchen storage" [--approve-paid]
    python -m soven.market weekly                     rescore stored history
    python -m soven.market tracked                    known opportunities
"""

import argparse
import json
import sys
from pathlib import Path

from soven.market import imports, monitor, quarantine, report, shortlist, verify
from soven.market.sources import default_adapters
from soven.market.sources.exports import COLUMNS
from soven.market.store import MarketStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m soven.market")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sources")
    commands.add_parser("template")
    commands.add_parser("tracked")
    short = commands.add_parser("shortlist", help="free: filter stored records")
    short.add_argument("--market", default="US")
    short.add_argument("--review", help='review file: {"exclude": {name: reason}, "brands": {name: brand}}')
    short.add_argument("--run", help="a saved report .json: list only what that run found")
    load = commands.add_parser("import", help="free: read your CSV exports")
    load.add_argument("--market", default="US")
    load.add_argument("--folder", help="where the CSV files are")
    check = commands.add_parser("verify", help="free: evidence report for chosen products")
    check.add_argument("product", nargs="+", help="exact catalogued names")
    check.add_argument("--market", default="US")
    weekly = commands.add_parser("weekly")
    weekly.add_argument("--market", default="US")
    run = commands.add_parser("research")
    run.add_argument("question")
    run.add_argument("--market", default="US")
    run.add_argument("--category", default="")
    run.add_argument("--source", action="append", help="limit to these sources")
    run.add_argument("--approve-paid", action="store_true",
                     help="allow paid lookups, within the spending limits")
    run.add_argument("--categories", default="", help="comma-separated categories")
    run.add_argument("--limit-usd", type=float, default=2.0,
                     help="hard Claude spending limit for this run")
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
    elif args.command == "shortlist":
        store = MarketStore()
        review = json.loads(Path(args.review).read_text(encoding="utf-8")) if args.review else {}
        only = None
        if args.run:
            saved = json.loads(Path(args.run).read_text(encoding="utf-8"))
            only = {c["url"] for c in saved["consulted"] if c["outcome"] == "read"}
        print(shortlist.markdown(shortlist.build(
            store.load_catalog(), store.observations(), args.market.upper(),
            exclude=review.get("exclude", {}), brands=review.get("brands", {}),
            withheld=quarantine.load(store.folder), only_pages=only)))
    elif args.command == "import":
        print(json.dumps(imports.run(MarketStore(), args.folder, args.market.upper()), indent=2))
    elif args.command == "verify":
        store = MarketStore()
        data = verify.build(store, args.product, args.market)
        text = verify.markdown(data)
        store.observations()                  # marks the store if it holds licensed data
        print(f"saved: {store.save_report('verification', text, data)}\n")
        print(text)
    elif args.command == "weekly":
        print(report.markdown(monitor.weekly_report(MarketStore(), args.market)))
    else:
        from soven.market.claude import MeteredClaude
        from soven.market.department import MarketIntelligence
        from soven.market.limits import Budget
        from soven.runtime import create_runtime

        store = MarketStore()
        budget = Budget(store.folder / "spend.jsonl")
        claude = MeteredClaude(limit_usd=args.limit_usd, budget=budget) \
            if args.approve_paid else None
        # The runtime stays offline: every billable call goes through the meter.
        data = MarketIntelligence(create_runtime(mock_only=True), store, budget=budget,
                                  claude=claude).research(
            args.question, args.market, args.category, args.source, args.approve_paid,
            args.categories.split(","))
        print(report.markdown(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())

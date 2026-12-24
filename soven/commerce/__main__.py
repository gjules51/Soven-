"""python -m soven.commerce <command>  (see soven/commerce/__init__.py)"""

import argparse
import json
import sys

from soven.commerce.approvals import OWNER
from soven.commerce.errors import CommerceError
from soven.commerce.manager import CommerceManager
from soven.commerce.money import show


def show_status(manager) -> int:
    s = manager.status()
    print(f"SOVEN Commerce: {s['brand']}   mode: {s['mode']}{'   PAUSED' if s['paused'] else ''}")
    db = s["database"]
    print(f"database   {'ok' if db['healthy'] else 'PROBLEM'} (schema {db['schema']}) {db['path']}")
    print(f"audit      {'intact' if s['audit_intact'] else 'ALTERED'}")
    print("records    " + ", ".join(f"{n} {t.replace('_', ' ')}" for t, n in s["records"].items()))
    print("jobs       " + ", ".join(f"{n} {t}" for t, n in s["jobs"].items()))
    for name, info in s["integrations"].items():
        state = "connected" if info.get("connected") else "NOT CONNECTED"
        print(f"{name:<10} {state}: {info.get('detail', '')}")
    print("\nNeeds attention:" if s["attention"] else "\nNothing needs attention.")
    for item in s["attention"]:
        print(f"  - {item}")
    return 0


def describe(request) -> str:
    amount = ("" if request["amount_cents"] is None
              else f"\n  amount   {show(request['amount_cents'], request['currency'])}")
    return (f"{request['id']}  {request['action']}  {request['entity_type']}:{request['entity_id']}"
            f"\n  {request['summary']}{amount}\n  details  {json.dumps(request['payload'])}"
            f"\n  asked by {request['requested_by']}, expires {request['expires_at'][:16]}Z")


def decide(manager, args) -> int:
    request = manager.approvals.get(args.id)
    print(describe(request))
    if not sys.stdin.isatty():
        print("Decisions need you at a terminal; a script can't make them.", file=sys.stderr)
        return 2
    if input(f"Type {args.id} to {args.command}: ").strip() != args.id:
        print("Nothing changed.")
        return 1
    result = getattr(manager.approvals, args.command)(args.id, OWNER, args.note)
    print(f"{args.id} {result['status']}.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m soven.commerce",
                                     description="SOVEN Commerce")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="state of the operation")
    commands.add_parser("approvals", help="requests waiting for you")
    for name in ("approve", "reject"):
        sub = commands.add_parser(name, help=f"{name} a request")
        sub.add_argument("id")
        sub.add_argument("--note", default="")
    commands.add_parser("run-due", help="run scheduled and queued jobs once")
    commands.add_parser("backup", help="save a verified copy of the database")
    sub = commands.add_parser("audit", help="recent actions, newest first")
    sub.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)

    try:
        manager = CommerceManager()
        if args.command == "status":
            return show_status(manager)
        if args.command == "approvals":
            waiting = manager.approvals.list("pending")
            print("\n\n".join(describe(r) for r in waiting) or "Nothing is waiting for you.")
            return 0
        if args.command in ("approve", "reject"):
            return decide(manager, args)
        if args.command == "run-due":
            result = manager.run_due()
            print("Paused; nothing was run." if result["paused"]
                  else f"{result['succeeded']} job(s) succeeded, {result['failed']} failed.")
            return 1 if result["failed"] else 0
        if args.command == "backup":
            print(manager.backup())
            return 0
        problems = manager.audit.verify()
        for row in manager.audit.history(max(1, args.limit)):
            print(f"{row['seq']:>5} {row['at'][:19]}Z {row['actor']:<18} {row['action']:<20} "
                  f"{row['entity_type']}:{row['entity_id']} {row['outcome']} "
                  f"{json.dumps(row['details'])}")
        print(f"Audit trail: {'; '.join(problems) if problems else 'intact'}")
        return 1 if problems else 0
    except CommerceError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

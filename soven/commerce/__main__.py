"""python -m soven.commerce <command>  (see soven/commerce/__init__.py)"""

import argparse
import getpass
import json
import os
import sys
from dataclasses import replace

from soven.commerce import reports, simulation
from soven.commerce.backups import restore
from soven.commerce.config import load_config
from soven.commerce.errors import CommerceError
from soven.commerce.keys import (SHORTEST_PASSPHRASE, create_backup_key, create_owner_key,
                                 signed_by, unlock_backup_key, unlock_owner_key,
                                 write_private)
from soven.commerce.manager import CommerceManager
from soven.commerce.money import show, to_cents
from soven.commerce.profit import Assumptions, order_profit, price_for_margin
from soven.settings import ENV_FILE


def show_status(manager) -> int:
    s = manager.status()
    print(f"SOVEN Commerce: {s['brand']}   mode: {s['mode']}{'   PAUSED' if s['paused'] else ''}")
    db = s["database"]
    print(f"database   {'ok' if db['healthy'] else 'PROBLEM'} (schema {db['schema']}) {db['path']}")
    print(f"audit      {'intact' if s['audit_intact'] else 'ALTERED'}")
    print(f"owner key  {'set' if s['owner_key'] else 'NOT SET UP'}")
    print(f"encrypted backup  {s['encrypted_backup']}")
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
    """Facts first; the summary is only what the requester says about them."""

    amount = ("" if request["amount_cents"] is None
              else f"\n  amount   {show(request['amount_cents'], request['currency'])}")
    return (f"{request['id']}  {request['action']}  {request['entity_type']}:{request['entity_id']}"
            f"{amount}\n  details  {json.dumps(request['payload'])}"
            f"\n  expires  {request['expires_at'][:16]}Z"
            f"\n  {request['requested_by']} says: {request['summary']}")


def need_terminal() -> None:
    if not sys.stdin.isatty():
        raise CommerceError("This needs you at a terminal; a script can't do it.")


def new_passphrase(what: str) -> str:
    print(f"Choose a passphrase for {what} (at least {SHORTEST_PASSPHRASE} characters). Keep it in "
          "your password manager: it can't be recovered.")
    first = getpass.getpass("Passphrase: ")
    if getpass.getpass("Again: ") != first:
        raise CommerceError("The passphrases don't match.")
    return first


def owner(config):
    return unlock_owner_key(config.owner_key_path, getpass.getpass("Owner passphrase: "))


def setup_owner(config) -> int:
    need_terminal()
    public = create_owner_key(config.owner_key_path, new_passphrase("the owner key"))
    save_public_key(public)
    print(f"\nLocked key saved to {config.owner_key_path}\nIts public key was saved in {ENV_FILE}:\n"
          f"COMMERCE_OWNER_PUBLIC_KEY={public}")
    return 0


def save_public_key(public: str) -> None:
    """Put the owner's public key in .env, leaving every other line alone."""

    name, wanted = "COMMERCE_OWNER_PUBLIC_KEY", f"COMMERCE_OWNER_PUBLIC_KEY={public}"
    if not ENV_FILE.exists():
        write_private(ENV_FILE, f"{wanted}\n".encode())
        return
    lines, done = [], False
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip().removeprefix("export ").split("=")[0].strip() != name:
            lines.append(line)
        elif not done:
            lines.append(wanted)
            done = True
    ENV_FILE.write_text("\n".join(lines if done else [*lines, wanted]) + "\n", encoding="utf-8")


def check_owner(config, fix: bool = False) -> int:
    """Prove the passphrase, key file and .env line belong together. The
    passphrase is never stored or shown, and nothing is approved. With fix,
    the public key is worked out from the key file and saved in .env."""

    if not config.owner_public_key and not fix:
        raise CommerceError("COMMERCE_OWNER_PUBLIC_KEY isn't set in .env. "
                            "To fill it in for you, run: check-owner --fix")
    need_terminal()
    if not config.owner_key_path.exists():
        raise CommerceError(f"There is no owner key at {config.owner_key_path}. "
                            "Run: setup-owner")
    signer = owner(config)
    if fix:
        save_public_key(signer.public_key)
        print(f"Saved your public key in {ENV_FILE}.")
        config = replace(config, owner_public_key=signer.public_key)
    if signer.public_key != config.owner_public_key:
        raise CommerceError("The passphrase opened the key file, but .env has a different public "
                            "key. To correct it, run: check-owner --fix")
    message = b"soven-commerce-check-v1:" + os.urandom(32)
    if not signed_by(config.owner_public_key, message, signer.sign(message)):
        raise CommerceError("The key did not produce a valid signature.")
    print("Owner approval works: your passphrase opened the key and SOVEN accepted its signature.")
    return 0


def profit(args) -> int:
    costs = Assumptions(ad_cost_cents=to_cents(args.ads))
    if args.returns is not None:
        costs = replace(costs, return_rate_bp=to_cents(args.returns))    # percent -> basis points
    unit, shipping = to_cents(args.cost), to_cents(args.shipping)
    result = order_profit(to_cents(args.price), unit, shipping, costs)
    print(reports.profit(result, price_for_margin(unit, shipping, 1_500, costs), 1_500))
    return 0


def product_id(manager, sku: str) -> int:
    for product in manager.store.products():
        if product["sku"] == sku.upper():
            return product["id"]
    raise CommerceError(f"No product {sku}.")


def backup_key(args) -> int:
    need_terminal()
    public = create_backup_key(args.to, new_passphrase("the backup key"))
    print(f"\nLocked key saved to {args.to}\nKeep it, and a second copy, away from this computer "
          "and from the backups:\nwithout it and its passphrase the backups can't be opened.\n"
          "Add these lines to .env (the folder must exist, ideally on another drive):\n"
          f"COMMERCE_BACKUP_PUBLIC_KEY={public}\nCOMMERCE_BACKUP_DIR=")
    return 0


def restore_backup(config, args) -> int:
    identity = None
    if args.file.endswith(".age"):
        need_terminal()
        if not args.key:
            raise CommerceError("This backup is encrypted: add --key with your backup key file.")
        identity = unlock_backup_key(args.key, getpass.getpass("Backup passphrase: "))
    result = restore(args.file, args.to or config.database_path, config.mode, identity)
    print(f"Restored to {result['path']}. Its last record is from {result['last_record']}.\n"
          f"{result['approvals_expired']} open approval(s) were expired and commerce is paused.\n"
          "Compare orders with Shopify and the supplier since then, then run: resume")
    return 0


def decide(manager, args) -> int:
    print(describe(manager.approvals.get(args.id)))
    need_terminal()
    if input(f"Type {args.id} to {args.command}: ").strip() != args.id:
        print("Nothing changed.")
        return 1
    result = getattr(manager.approvals, args.command)(args.id, owner(manager.config), args.note)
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
    commands.add_parser("setup-owner", help="make the key that signs your decisions (once)")
    sub = commands.add_parser("check-owner", help="test your passphrase")
    sub.add_argument("--fix", action="store_true", help="save your public key in .env")
    commands.add_parser("simulate", help="run research, profit and drafts on made-up data")
    commands.add_parser("research", help="evaluated products, best first")
    sub = commands.add_parser("compare", help="compare suppliers for a product")
    sub.add_argument("sku")
    sub = commands.add_parser("profit", help="what one order keeps, from your own numbers")
    for name, about in (("price", "selling price"), ("cost", "product cost"),
                        ("shipping", "shipping cost")):
        sub.add_argument(f"--{name}", required=True, help=f"{about} in dollars, like 24.99")
    sub.add_argument("--ads", default="8.00", help="advertising per order (default 8.00, a guess)")
    sub.add_argument("--returns", help="percent of orders returned (default 5, a guess)")
    commands.add_parser("drafts", help="listing and storefront drafts")
    sub = commands.add_parser("draft", help="show one draft")
    sub.add_argument("id", type=int)
    sub = commands.add_parser("pause", help="stop all jobs and approved actions now")
    sub.add_argument("reason", nargs="?", default="paused by the owner")
    commands.add_parser("resume", help="start again (needs your passphrase)")
    sub = commands.add_parser("backup-key", help="make the key that opens encrypted backups (once)")
    sub.add_argument("--to", required=True, help="new key file, such as on a USB drive")
    sub = commands.add_parser("restore", help="check a backup and restore it to a new file")
    sub.add_argument("file")
    sub.add_argument("--key", help="backup key file, for an encrypted backup")
    sub.add_argument("--to", help="new database file (default: the configured one)")
    commands.add_parser("run-due", help="run scheduled and queued jobs once")
    commands.add_parser("backup", help="save a verified copy of the database")
    sub = commands.add_parser("audit", help="recent actions, newest first")
    sub.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)

    try:
        fix = args.command == "check-owner" and args.fix
        if fix:
            os.environ.pop("COMMERCE_OWNER_PUBLIC_KEY", None)     # it may be damaged
        config = load_config()
        if args.command == "setup-owner":
            return setup_owner(config)
        if args.command == "check-owner":
            return check_owner(config, fix)
        if args.command == "profit":
            return profit(args)
        if args.command == "backup-key":
            return backup_key(args)
        if args.command == "restore":
            return restore_backup(config, args)
        manager = CommerceManager(config)
        if args.command == "status":
            return show_status(manager)
        if args.command == "approvals":
            waiting = manager.approvals.list("pending")
            print("\n\n".join(describe(r) for r in waiting) or "Nothing is waiting for you.")
            return 0
        if args.command in ("approve", "reject"):
            return decide(manager, args)
        if args.command == "simulate":
            result = simulation.run(manager)
            print(reports.ranking(result["results"]))
            for name, problem in result["suppliers"]["failed"].items():
                print(f"{name}: {problem}")
            print(f"\n{len(result['drafts'])} drafts are ready to read: drafts")
            return 0
        if args.command == "research":
            print(reports.ranking(manager.research.ranking()))
            return 0
        if args.command == "compare":
            found = product_id(manager, args.sku)
            print(reports.comparison(manager.store.product(found), manager.research.compare(found)))
            return 0
        if args.command == "drafts":
            print(reports.drafts(manager.builder.drafts()))
            return 0
        if args.command == "draft":
            print(reports.draft(manager.builder.draft(args.id)))
            return 0
        if args.command == "pause":
            manager.control.pause("cli", args.reason)
            print("Paused.")
            return 0
        if args.command == "resume":
            need_terminal()
            manager.control.resume(owner(config))
            print("Running.")
            return 0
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
    except (CommerceError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

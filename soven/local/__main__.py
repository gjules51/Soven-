"""python -m soven.local <command>  (see soven/local/__init__.py)"""

from __future__ import annotations

import argparse
import sys

from soven.local import jobs


def build_job(args) -> jobs.Job:
    if args.job == "daily-content":
        return jobs.daily_content(date=args.date, count=args.count, long=args.long,
                                  build=args.build, tiktok_test=args.tiktok_test,
                                  buffer_test=args.buffer_test)
    if args.job == "averageklips":
        return jobs.averageklips(mode=args.mode, count=args.count, long=args.long)
    if args.job == "daily-review":
        return jobs.daily_review()
    if args.job == "buffer-status":
        return jobs.buffer_status(post_ids=args.post_ids, account=args.account)
    if args.job == "fetch-music":
        return jobs.fetch_music()
    return jobs.find_music(args.query, channel=args.channel, count=args.count or "3")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m soven.local",
                                description="SOVEN local-first publishing")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="credentials in Keychain, plaintext leftovers, schedule")

    s = sub.add_parser("set", help="store one credential in Keychain (hidden prompt)")
    s.add_argument("name")
    d = sub.add_parser("delete", help="remove one credential from Keychain")
    d.add_argument("name")

    c = sub.add_parser("connect", help="sign in and keep the refresh token in Keychain")
    c.add_argument("service", choices=["youtube", "tiktok"])
    c.add_argument("--channel", choices=["lost-sheep", "averageklips"])
    c.add_argument("--access", choices=["publishing", "stats"], default="publishing")

    sub.add_parser("preflight", help="every credential each channel needs is in Keychain")
    sub.add_parser("verify", help="preflight, then sign in to every destination; posts nothing")
    t = sub.add_parser("test-publish", help="private test post, then clean up")
    t.add_argument("service", choices=["youtube", "tiktok"])
    t.add_argument("--channel", choices=["lost-sheep", "averageklips"], default="lost-sheep")
    t.add_argument("--yes", action="store_true", help="don't ask for confirmation")

    r = sub.add_parser("run", help="run a job the way its GitHub workflow did")
    r.add_argument("job", choices=["daily-content", "averageklips", "daily-review",
                                   "buffer-status", "fetch-music", "find-music"])
    r.add_argument("--allow-publish", action="store_true",
                   help="publish even though SOVEN_LOCAL_PUBLISHING is off (verification day)")
    r.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    r.add_argument("--no-sync", action="store_true",
                   help="don't pull from GitHub first (build-only runs; publishing refuses it)")
    r.add_argument("--confirm-github-paused", action="store_true",
                   help="manual run: you checked the GitHub workflow is paused (if gh can't read it)")
    r.add_argument("--date", default="")
    r.add_argument("--count", default="")
    r.add_argument("--long", action="store_true")
    r.add_argument("--build", action="store_true", help="daily-content: make videos, don't post")
    r.add_argument("--tiktok-test", action="store_true")
    r.add_argument("--buffer-test", action="store_true")
    r.add_argument("--mode", default="post", choices=jobs.AVERAGEKLIPS_MODES)
    r.add_argument("--post-ids", default="")
    r.add_argument("--account", default="main", choices=["main", "clips"])
    r.add_argument("--query", default="")
    r.add_argument("--channel", default="averageklips")

    l = sub.add_parser("launchd", help="schedule the daily jobs on this Mac")
    l.add_argument("action", choices=["install", "uninstall", "status", "show"])
    return p


def status() -> int:
    from soven.local import config as config_mod
    from soven.local.credentials import CREDENTIALS, Store, fingerprint, plaintext_warnings

    store = Store()
    print(f"{'credential':36} {'stored':6} fingerprint   what")
    for name, what in CREDENTIALS.items():
        value = store.get(name)
        print(f"{name:36} {'yes' if value else 'NO':6} {fingerprint(value):22} {what}")
    for warning in plaintext_warnings(config_mod.PROJECT_ROOT):
        print("WARNING: " + warning)
    cfg = config_mod.load()
    print(f"\nSOVEN_LOCAL_PUBLISHING={cfg.get('SOVEN_LOCAL_PUBLISHING')}  "
          f"SOVEN_GIT_PUSH={cfg.get('SOVEN_GIT_PUSH')}")
    return 0


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    from soven.local.credentials import CredentialError

    try:
        if args.command == "status":
            return status()
        if args.command == "set":
            from soven.local.connect import set_credential
            set_credential(args.name)
            return 0
        if args.command == "delete":
            from soven.local.credentials import Store
            print("Removed." if Store().delete(args.name) else "Not stored.")
            return 0
        if args.command == "connect":
            from soven.local import connect
            if args.service == "tiktok":
                connect.connect_tiktok()
            else:
                if not args.channel:
                    print("--channel lost-sheep|averageklips is required for YouTube")
                    return 2
                connect.connect_youtube(args.channel, args.access)
            return 0
        if args.command == "preflight":
            from soven.local.credentials import Store
            from soven.local.verify import preflight
            ok, lines = preflight(Store())
            print("\n".join(lines))
            return 0 if ok else 1
        if args.command == "verify":
            from soven.local.verify import verify_all
            return 0 if verify_all() else 1
        if args.command == "test-publish":
            from soven.local.verify import test_publish
            target = "tiktok-lost-sheep" if args.service == "tiktok" else f"youtube-{args.channel}"
            what = ("a 3-second private YouTube video (deleted right after)" if args.service == "youtube"
                    else "a 3-second 'only me' TikTok video (you delete it in the app)")
            if not args.yes and input(f"Post {what} to {target}? Type yes: ").strip() != "yes":
                print("Cancelled.")
                return 1
            return 0 if test_publish(target) else 1
        if args.command == "run":
            from soven.local.runner import Runner
            if args.job == "find-music" and not args.query:
                print("--query is required for find-music")
                return 2
            return Runner().run(build_job(args), allow_publish=args.allow_publish,
                                sync=not args.no_sync, scheduled=args.scheduled,
                                confirm_github_paused=args.confirm_github_paused)
        if args.command == "launchd":
            from soven.local import launchd
            return {"install": launchd.install, "uninstall": launchd.uninstall,
                    "status": launchd.status,
                    "show": lambda: launchd.install(dry_run=True)}[args.action]()
    except (CredentialError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())

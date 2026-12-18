#!/usr/bin/env python3
"""Connect a YouTube channel from your own computer and store its refresh token.

Run it once per login you need:

    python get_youtube_token.py --channel averageklips --access publishing
    python get_youtube_token.py --channel averageklips --access stats
    python get_youtube_token.py --channel lost-sheep   --access publishing
    python get_youtube_token.py --channel lost-sheep   --access stats

- publishing: uploads, thumbnails, playlists  -> [CLIPS_]YOUTUBE_REFRESH_TOKEN
- stats:      read-only YouTube Analytics     -> [CLIPS_]YOUTUBE_STATS_REFRESH_TOKEN

By default the token goes straight into the GitHub repository secret through
`gh secret set` (sent on stdin, never shown, never written to disk). Use
--save env to write it to the local .env instead (mode 0600).

Client ID and secret are read from the local .env (or the environment):
YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET, and CLIPS_... for Averageklips
(falling back to the main ones). Copy them from Google Cloud Console.
The token is never printed or logged.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import sys
import webbrowser
from pathlib import Path

DEFAULT_ENV = Path(__file__).resolve().parent / ".env"
PREFIXES = {"averageklips": "CLIPS_", "lost-sheep": ""}


def _silence_logging() -> None:
    # Keep HTTP libraries from logging request or response bodies.
    for name in ("urllib3", "requests"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def main(argv=None, ask=getpass.getpass, open_link=webbrowser.open, exchange=None, store=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--channel", required=True, choices=sorted(PREFIXES))
    parser.add_argument("--access", default="publishing", choices=["publishing", "stats"])
    parser.add_argument("--save", default="github", choices=["github", "env"],
                        help="where to store the token (default: github secret)")
    parser.add_argument("--repo", default="",
                        help="owner/repo for the secret (default: this checkout's GitHub repo)")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    args = parser.parse_args(argv)

    import soven.settings  # noqa: F401  loads .env when present
    from soven.content import token_store
    from soven.content import youtube_uploader as yu

    _silence_logging()
    prefix = PREFIXES[args.channel]
    if not yu._setting("YOUTUBE_CLIENT_ID", prefix) or not yu._setting("YOUTUBE_CLIENT_SECRET", prefix):
        print(f"Missing {prefix}YOUTUBE_CLIENT_ID / {prefix}YOUTUBE_CLIENT_SECRET in "
              f"{args.env_file}. Copy them from Google Cloud Console > Credentials.",
              file=sys.stderr)
        return 1

    link = yu.sign_in_link(prefix, args.access)
    print(f"1. Sign in with the Google account that owns the {args.channel} channel:\n\n{link}\n")
    open_link(link)
    print("2. The browser ends on a localhost page that won't load. That's expected.\n"
          "   Copy the whole address from the address bar and paste it below.")
    address = ask("Address (hidden while you paste): ")
    if not address.strip():
        print("Nothing pasted.", file=sys.stderr)
        return 1

    try:
        token = (exchange or yu.exchange_code)(address, prefix)
    except Exception as exc:  # Google's message, never the token
        print(f"Sign-in failed: {exc}", file=sys.stderr)
        return 1

    name = prefix + yu.ACCESS[args.access][0]
    try:
        where = (store or token_store.save)(name, token, args.save, args.repo, args.env_file)
    except Exception as exc:
        print(f"Could not save the token: {exc}", file=sys.stderr)
        return 1
    finally:
        del token
    print(f"Saved to {where}. Token not displayed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

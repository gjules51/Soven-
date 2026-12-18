#!/usr/bin/env python3
"""Connect TikTok from your own computer and store the refresh token.

    python get_tiktok_token.py

Opens TikTok's sign-in page; after you approve, the callback page shows a
code. Paste it here (it expires in a few minutes). By default the refresh
token goes straight into the TIKTOK_REFRESH_TOKEN repository secret through
`gh secret set` (sent on stdin, never shown, never written to disk). Use
--save env to write it to the local .env instead (mode 0600).

TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET are read from the local .env (or
the environment); copy them from the TikTok developer portal.
The token is never printed or logged.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import webbrowser
from pathlib import Path

DEFAULT_ENV = Path(__file__).resolve().parent / ".env"
TOKEN_NAME = "TIKTOK_REFRESH_TOKEN"


def main(argv=None, ask=getpass.getpass, open_link=webbrowser.open, exchange=None, store=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", default="github", choices=["github", "env"],
                        help="where to store the token (default: github secret)")
    parser.add_argument("--repo", default="",
                        help="owner/repo for the secret (default: this checkout's GitHub repo)")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    args = parser.parse_args(argv)

    import soven.settings  # noqa: F401  loads .env when present
    from soven.content import token_store
    from soven.content import tiktok_uploader as tt

    missing = [n for n in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET") if not os.getenv(n)]
    if missing:
        print(f"Missing {', '.join(missing)} in {args.env_file}. "
              "Copy them from the TikTok developer portal.", file=sys.stderr)
        return 1

    link = tt.login_link(os.environ["TIKTOK_CLIENT_KEY"])
    print(f"1. Approve the app on TikTok:\n\n{link}\n")
    open_link(link)
    code = ask("2. Paste the code the callback page shows (hidden): ")
    if not code.strip():
        print("Nothing pasted.", file=sys.stderr)
        return 1

    try:
        tokens = (exchange or tt.exchange_code)(code)
    except Exception as exc:  # TikTok's message, never the token
        print(f"Sign-in failed: {exc}", file=sys.stderr)
        return 1
    token = tokens.get("refresh_token")
    if not token:
        print("TikTok did not return a refresh token.", file=sys.stderr)
        return 1

    try:
        where = (store or token_store.save)(TOKEN_NAME, token, args.save, args.repo, args.env_file)
    except Exception as exc:
        print(f"Could not save the token: {exc}", file=sys.stderr)
        return 1
    finally:
        del token
    print(f"Saved to {where}. Scopes: {tokens.get('scope')}. Token not displayed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""One-time helper: obtain a YouTube refresh token via Google's Desktop OAuth flow.

- Scope: https://www.googleapis.com/auth/youtube.upload
- Requests offline access and forces the consent screen so Google returns a
  refresh token (even if this app was authorized before).
- Writes the token to .env as YOUTUBE_REFRESH_TOKEN (file mode 0600).
- Never prints or logs the token. Does not upload anything.

Client credentials are read from YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET
in the local .env file (falling back to the process environment).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path

from dotenv import dotenv_values

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    sys.exit("Missing dependency. Run: .venv/bin/pip install google-auth-oauthlib")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]  # the read-only stats login is made with the Connect YouTube workflow  # same as soven/content/youtube_uploader.py
TOKEN_KEY = "YOUTUBE_REFRESH_TOKEN"
DEFAULT_ENV = Path(__file__).resolve().parent / ".env"


def _silence_logging() -> None:
    # Keep HTTP/OAuth libraries from logging request or response bodies.
    for name in ("google_auth_oauthlib", "google.auth", "requests_oauthlib",
                 "oauthlib", "urllib3", "requests"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def _build_flow(env_path: Path) -> InstalledAppFlow:
    file_vals = dotenv_values(env_path) if env_path.exists() else {}

    def get(key: str) -> str:
        return (file_vals.get(key) or os.environ.get(key) or "").strip()

    client_id = get("YOUTUBE_CLIENT_ID")
    client_secret = get("YOUTUBE_CLIENT_SECRET")
    missing = [k for k, v in (("YOUTUBE_CLIENT_ID", client_id),
                              ("YOUTUBE_CLIENT_SECRET", client_secret)) if not v]
    if missing:
        sys.exit(f"Missing {', '.join(missing)} in {env_path}. "
                 "Add them from your Desktop OAuth client in Google Cloud Console.")
    config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    return InstalledAppFlow.from_client_config(config, scopes=SCOPES)


def _write_env_value(env_path: Path, key: str, value: str) -> None:
    """Set key=value in env_path atomically, keeping other lines; file mode 0600."""
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    new_line = f'{key}="{value}"'
    out, replaced = [], False
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(f"{key}=") or stripped.startswith(f"export {key}="):
            if not replaced:
                out.append(new_line)
                replaced = True
            continue  # drop duplicates
        out.append(line)
    if not replaced:
        out.append(new_line)

    fd, tmp = tempfile.mkstemp(dir=env_path.parent, prefix=".env.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write("\n".join(out) + "\n")
        os.replace(tmp, env_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    os.chmod(env_path, 0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV,
                        help=f".env to read client credentials from and save the "
                             f"token to (default: {DEFAULT_ENV})")
    parser.add_argument("--port", type=int, default=0,
                        help="Local callback port (default: any free port)")
    args = parser.parse_args()

    _silence_logging()
    flow = _build_flow(args.env_file)

    print("Opening your browser for Google sign-in (YouTube upload, playlists and stats)...")
    try:
        creds = flow.run_local_server(
            port=args.port,
            access_type="offline",
            prompt="consent",
            open_browser=True,
            authorization_prompt_message="If the browser did not open, visit:\n{url}\n",
            success_message="Authorization complete. You can close this tab.",
        )
    except Exception as exc:  # report the type only, never the payload
        print(f"OAuth flow failed: {type(exc).__name__}", file=sys.stderr)
        return 1

    token = getattr(creds, "refresh_token", None)
    if not token:
        print("Google did not return a refresh token. Revoke the app at "
              "https://myaccount.google.com/permissions and run again.", file=sys.stderr)
        return 1

    _write_env_value(args.env_file, TOKEN_KEY, token)
    del token
    print(f"Saved {TOKEN_KEY} to {args.env_file} (permissions 600). Token not displayed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

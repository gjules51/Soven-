"""
Sign in to YouTube or TikTok on this Mac and keep the refresh token in the
Keychain. Nothing is uploaded to GitHub; the token is never displayed.
"""

from __future__ import annotations

import getpass
import webbrowser
from urllib.parse import urlencode

from soven.local.credentials import CredentialError, Store

CHANNEL_PREFIX = {"lost-sheep": "", "averageklips": "CLIPS_"}


def _session():
    import requests
    return requests.Session()


def youtube_client(store: Store, prefix: str) -> tuple:
    """Client ID/secret; Averageklips falls back to the main ones, as before."""

    cid = store.get(prefix + "YOUTUBE_CLIENT_ID") or (prefix and store.get("YOUTUBE_CLIENT_ID"))
    secret = store.get(prefix + "YOUTUBE_CLIENT_SECRET") or (prefix and store.get("YOUTUBE_CLIENT_SECRET"))
    if not cid or not secret:
        raise CredentialError(
            f"Store {prefix}YOUTUBE_CLIENT_ID and {prefix}YOUTUBE_CLIENT_SECRET first: "
            f"python -m soven.local set {prefix}YOUTUBE_CLIENT_ID")
    return cid, secret


def youtube_link(client_id: str, access: str) -> str:
    from soven.content import youtube_uploader as yu

    return yu.AUTH_URI + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": yu.REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(yu.ACCESS[access][1]),
        "access_type": "offline",
        "prompt": "consent select_account",
    })


def youtube_exchange(address: str, client_id: str, client_secret: str, session=None) -> str:
    from soven.content import youtube_uploader as yu

    response = (session or _session()).post(yu.TOKEN_URI, data={
        "code": yu.code_from(address),
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": yu.REDIRECT_URI,
        "grant_type": "authorization_code",
    })
    data = response.json() if response.content else {}
    if response.status_code >= 400 or not data.get("refresh_token"):
        problem = data.get("error_description") or data.get("error") or response.status_code
        raise RuntimeError(f"Google did not give a refresh token: {problem}")
    return data["refresh_token"]


def connect_youtube(channel: str, access: str = "publishing", store: Store = None,
                    ask=getpass.getpass, open_link=webbrowser.open, session=None, out=print) -> str:
    from soven.content import youtube_uploader as yu

    store = store or Store()
    prefix = CHANNEL_PREFIX[channel]
    name = prefix + yu.ACCESS[access][0]
    client_id, client_secret = youtube_client(store, prefix)
    link = youtube_link(client_id, access)
    out(f"1. Sign in with the Google account that owns the {channel} channel "
        f"({access}{', read-only' if access == 'stats' else ''}):\n\n{link}\n")
    open_link(link)
    out("2. The browser ends on a localhost page that won't load. That's expected.\n"
        "   Copy the whole address from the address bar and paste it below.")
    address = ask("Address (hidden while you paste): ")
    if not address.strip():
        raise RuntimeError("Nothing pasted.")
    token = youtube_exchange(address, client_id, client_secret, session)
    store.set(name, token)
    out(f"Saved {name} in the macOS Keychain (service SOVEN). Token not displayed.")
    return name


def connect_tiktok(store: Store = None, ask=getpass.getpass, open_link=webbrowser.open,
                   session=None, out=print) -> str:
    from soven.content import tiktok_uploader as tt

    store = store or Store()
    key, secret = store.get("TIKTOK_CLIENT_KEY"), store.get("TIKTOK_CLIENT_SECRET")
    if not key or not secret:
        raise CredentialError("Store TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET first: "
                              "python -m soven.local set TIKTOK_CLIENT_KEY")
    link = tt.login_link(key)
    out(f"1. Approve the app on TikTok (Lost Sheep's account):\n\n{link}\n")
    open_link(link)
    code = ask("2. Paste the code the callback page shows (hidden): ")
    if not code.strip():
        raise RuntimeError("Nothing pasted.")
    tokens = tt._check((session or _session()).post(f"{tt.API}/oauth/token/", data={
        "client_key": key,
        "client_secret": secret,
        "code": code.strip(),
        "grant_type": "authorization_code",
        "redirect_uri": tt.REDIRECT_URI,
    }))
    token = tokens.get("refresh_token")
    if not token:
        raise RuntimeError("TikTok did not return a refresh token.")
    store.set("TIKTOK_REFRESH_TOKEN", token)
    out(f"Saved TIKTOK_REFRESH_TOKEN in the macOS Keychain. Scopes: {tokens.get('scope')}. "
        "Token not displayed.")
    return "TIKTOK_REFRESH_TOKEN"


def set_credential(name: str, store: Store = None, ask=getpass.getpass, out=print) -> None:
    store = store or Store()
    store.get(name)  # validates the name (and the Keychain) before asking
    value = ask(f"Value for {name} (hidden): ")
    store.set(name, value)
    out(f"Saved {name} in the macOS Keychain.")

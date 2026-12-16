"""
SOVEN Openverse

Searches Openverse (openverse.org, run by WordPress) for openly licensed
images and music. No key needed. Only licenses that are safe on a
monetized YouTube channel are asked for:

    cc0, pdm (public domain)  -> no credit needed
    by (CC BY)                -> credit line returned, goes in the description

Non-commercial (NC), no-derivatives (ND) and share-alike (SA) works are
never requested, because a video edits them and the channel earns money.

Openverse does not check every license itself, so the source link is kept
in each credit line in case anyone asks.

Settings (environment variables):
    OPENVERSE_TOKEN   optional access token for a higher rate limit
                      (anonymous use works, but is limited per day)
"""

import json
import os
import urllib.parse
import urllib.request

API = "https://api.openverse.org/v1"
USER_AGENT = "SovenContentBot/0.1 (https://github.com/gjules51/Soven-)"

SAFE_LICENSES = "cc0,pdm,by"
NO_CREDIT = ("cc0", "pdm")
IMAGE_TYPES = ("jpg", "jpeg", "png")
AUDIO_TYPES = ("mp3", "ogg", "wav", "flac", "m4a")


def auth_headers() -> dict:
    token = os.getenv("OPENVERSE_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def get_json(url: str, timeout=30) -> dict:
    headers = {"User-Agent": USER_AGENT, **auth_headers()}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def search_url(kind: str, query: str, page_size=20, **extra) -> str:
    """kind is "images" or "audio"."""

    params = {
        "q": query,
        "license": SAFE_LICENSES,
        "page_size": str(page_size),
        "mature": "false",
        **{k: str(v) for k, v in extra.items()},
    }
    return f"{API}/{kind}/?{urllib.parse.urlencode(params)}"


def license_label(item: dict) -> str:
    code = (item.get("license") or "").lower()
    version = item.get("license_version") or ""
    if code == "pdm":
        return "Public domain"
    if code == "cc0":
        return "CC0"
    return f"CC {code.upper()} {version}".strip()


def credit_for(item: dict) -> str:
    """Empty for public domain / CC0, otherwise a full CC BY credit."""

    if (item.get("license") or "").lower() in NO_CREDIT:
        return ""
    title = item.get("title") or "Untitled"
    creator = item.get("creator") or "unknown creator"
    source = item.get("foreign_landing_url") or item.get("url") or ""
    credit = f'"{title}" by {creator}, {license_label(item)}'
    return f"{credit} ({source})" if source else credit


def _filetype(item: dict) -> str:
    kind = (item.get("filetype") or "").lower()
    if not kind:
        kind = (item.get("url") or "").rsplit("?", 1)[0].rsplit(".", 1)[-1].lower()
    return kind


def _allowed(item: dict) -> bool:
    # Double-check: never trust a result outside the licenses asked for.
    return (item.get("license") or "").lower() in SAFE_LICENSES.split(",")


def parse_images(data: dict, limit: int, min_width=800) -> list:
    """Return [(url, credit)] for large enough jpg/png images."""

    results = []
    for item in data.get("results") or []:
        if not _allowed(item) or not item.get("url"):
            continue
        if _filetype(item) not in IMAGE_TYPES:
            continue
        width = item.get("width") or 0
        if width and width < min_width:
            continue
        results.append((item["url"], credit_for(item)))
        if len(results) >= limit:
            break
    return results


def parse_audio(data: dict, limit: int, min_seconds=60) -> list:
    """Return [{name, url, license, credit}] for music long enough to
    sit under a whole video."""

    results = []
    for item in data.get("results") or []:
        if not _allowed(item) or not item.get("url"):
            continue
        filetype = _filetype(item)
        if filetype not in AUDIO_TYPES:
            continue
        duration_ms = item.get("duration") or 0
        if duration_ms and duration_ms < min_seconds * 1000:
            continue
        title = item.get("title") or "Untitled"
        creator = item.get("creator") or "Unknown"
        results.append({
            "name": safe_filename(f"{title} - {creator}") + f".{filetype}",
            "url": item["url"],
            "license": license_label(item),
            "credit": credit_for(item),
        })
        if len(results) >= limit:
            break
    return results


def safe_filename(text: str, max_length=80) -> str:
    keep = "".join(c if c.isalnum() or c in " -_." else " " for c in text)
    return " ".join(keep.split())[:max_length].strip(" .") or "track"


def search_images(query: str, limit=4, fetch_json=get_json) -> list:
    if not query:
        return []
    data = fetch_json(search_url("images", query, page_size=limit * 4,
                                 extension="jpg,png", size="large,medium"))
    return parse_images(data, limit)


def search_music(query: str, limit=5, fetch_json=get_json) -> list:
    data = fetch_json(search_url("audio", query, page_size=limit * 4,
                                 category="music"))
    return parse_audio(data, limit)

"""
SOVEN Visuals

Finds and downloads free visuals for a video:
- Orthodox icons from Wikimedia Commons (public domain / free licenses)
- Stock video clips from Pexels (needs PEXELS_API_KEY, free)
- Openly licensed photos from Openverse (no key): tops up the subject's
  pictures when Wikimedia Commons finds too few, and stands in for stock
  clips when there is no Pexels key

Credits for images that require attribution are returned so they can be
added to the video description.
"""

import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "SovenContentBot/0.1 (personal Orthodox YouTube channel tool)"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_VIDEO_API = "https://api.pexels.com/videos/search"

# Licenses safe to reuse on YouTube (attribution added where needed).
FREE_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by")


@dataclass
class Visual:
    path: Path
    kind: str  # "image" or "video"
    credit: str = ""
    scene: bool = False  # painted for a script scene: shown in order


def _get_json(url: str, headers=None, timeout=30) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _download(url: str, path: Path, timeout=120) -> Path:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        path.write_bytes(response.read())
    return path


def _strip_html(text: str) -> str:
    import re
    return re.sub(r"<[^>]+>", "", text or "").strip()


def parse_commons(data: dict, limit: int) -> list:
    """Return [(url, credit)] for freely licensed images."""

    results = []
    pages = (data.get("query") or {}).get("pages") or {}

    for page in sorted(pages.values(), key=lambda p: p.get("index", 0)):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        license_name = _strip_html(
            (meta.get("LicenseShortName") or {}).get("value", "")
        )

        if not license_name.lower().startswith(FREE_LICENSES):
            continue

        url = info.get("thumburl") or info.get("url")

        if not url or info.get("mime", "image/jpeg") not in (
            "image/jpeg", "image/png",
        ):
            continue

        artist = _strip_html((meta.get("Artist") or {}).get("value", ""))
        needs_credit = not license_name.lower().startswith(("public domain", "pd", "cc0"))
        credit = (
            f"{page.get('title', '').replace('File:', '')} — "
            f"{artist or 'Wikimedia Commons'}, {license_name}"
            if needs_credit else ""
        )
        results.append((url, credit))

        if len(results) >= limit:
            break

    return results


def parse_pexels(data: dict, portrait: bool, limit: int) -> list:
    """Return [(url, credit)] picking an HD file for each video."""

    target_height = 1920 if portrait else 1080
    results = []

    for video in data.get("videos") or []:
        files = [
            f for f in video.get("video_files") or []
            if f.get("file_type") == "video/mp4" and f.get("link")
        ]
        if not files:
            continue

        best = min(files, key=lambda f: abs((f.get("height") or 0) - target_height))
        user = (video.get("user") or {}).get("name", "")
        results.append((best["link"], f"Video by {user} on Pexels" if user else ""))

        if len(results) >= limit:
            break

    return results


class VisualFinder:

    def __init__(self, fetch_json=_get_json, download=_download, painter=None,
                 style="", icon_query="{subject} icon"):
        self.fetch_json = fetch_json
        self.download = download
        self._painter = painter
        self.style = style            # painted-scene look (pixel_art.STYLE by default)
        self.icon_query = icon_query  # Wikimedia Commons search for the subject's pictures

    def use_style(self, style: str) -> None:
        """Paint the next video's scenes in this look."""

        self.style = style
        if self._painter is not None:
            self._painter.style = style

    @property
    def painter(self):
        if self._painter is None:
            from soven.content.pixel_art import PixelArtMaker
            self._painter = PixelArtMaker(style=self.style)
        return self._painter

    def scenes(self, script: dict, folder: Path, portrait=True) -> list:
        """Pixel-art pictures of what the narration says, in order."""

        from soven.content.pixel_art import visual_style

        scenes = script.get("scenes") or []

        if visual_style() != "pixel" or not scenes:
            return []

        paths = self.painter.paint_all(scenes, folder / "scenes", portrait)

        # Too many pictures missing would leave gaps in the story.
        if len(paths) < max(1, len(scenes) // 2):
            from soven.logger import logger
            logger.warning(
                f"Only {len(paths)}/{len(scenes)} pixel-art scenes worked, "
                "using icons and stock footage instead."
            )
            return []

        return [Visual(path, "image", "", scene=True) for path in paths]

    def icons(self, subject: str, folder: Path, limit=4) -> list:
        if not subject:
            return []

        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": self.icon_query.format(subject=subject) + " filetype:bitmap",
            "gsrnamespace": "6",
            "gsrlimit": str(limit * 3),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime",
            "iiurlwidth": "1600",
        }

        data = self.fetch_json(f"{COMMONS_API}?{urllib.parse.urlencode(params)}")
        visuals = []

        for index, (url, credit) in enumerate(parse_commons(data, limit)):
            ext = ".png" if url.lower().endswith(".png") else ".jpg"
            path = self.download(url, Path(folder) / f"icon{index}{ext}")
            visuals.append(Visual(path, "image", credit))

        return visuals

    def open_images(self, query: str, folder: Path, limit=4, prefix="open") -> list:
        """Openverse photos (CC0 / public domain / CC BY only)."""

        from soven.content import openverse

        if not query or limit <= 0:
            return []

        fetch = lambda url: self.fetch_json(url, headers=openverse.auth_headers())
        visuals = []

        for url, credit in openverse.search_images(query, limit, fetch_json=fetch):
            ext = ".png" if url.lower().split("?")[0].endswith(".png") else ".jpg"
            try:
                path = self.download(url, Path(folder) / f"{prefix}{len(visuals)}{ext}")
            except Exception:  # some hosts refuse; skip that picture only
                continue
            visuals.append(Visual(path, "image", credit))

        return visuals

    def stock(self, keywords: list, folder: Path, portrait=True, per_keyword=1) -> list:
        api_key = os.getenv("PEXELS_API_KEY")

        if not api_key:
            return []

        visuals = []

        for k_index, keyword in enumerate(keywords):
            params = {
                "query": keyword,
                "orientation": "portrait" if portrait else "landscape",
                "per_page": "5",
                "size": "medium",
            }
            data = self.fetch_json(
                f"{PEXELS_VIDEO_API}?{urllib.parse.urlencode(params)}",
                headers={"Authorization": api_key},
            )

            for v_index, (url, credit) in enumerate(
                parse_pexels(data, portrait, per_keyword)
            ):
                path = self.download(url, Path(folder) / f"stock{k_index}_{v_index}.mp4")
                visuals.append(Visual(path, "video", credit))

        return visuals

    def gather(self, script: dict, folder, portrait=True, long_form=False) -> list:
        """Pixel-art scenes that follow the narration; if those can't be
        made, icons and stock clips interleaved so they alternate on screen."""

        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)

        painted = self._safe(self.scenes, script, folder, portrait=portrait)

        if painted:
            return painted

        subject = script.get("icon_subject", "")
        keywords = script.get("visual_keywords", [])
        want_icons = 8 if long_form else 3

        icons = self._safe(self.icons, subject, folder, limit=want_icons)
        icons += self._safe(self.open_images, subject, folder,
                            limit=want_icons - len(icons), prefix="open")
        stock = self._safe(self.stock, keywords, folder,
                           portrait=portrait, per_keyword=3 if long_form else 1)

        if not stock:  # no Pexels key or nothing found: Openverse photos instead
            for index, keyword in enumerate(keywords):
                stock += self._safe(self.open_images, keyword, folder,
                                    limit=2 if long_form else 1, prefix=f"openkw{index}_")

        mixed = []
        for i in range(max(len(icons), len(stock))):
            if i < len(icons):
                mixed.append(icons[i])
            if i < len(stock):
                mixed.append(stock[i])

        return mixed

    @staticmethod
    def _safe(func, *args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as error:  # one bad source shouldn't stop the video
            from soven.logger import logger
            logger.warning(f"Visual source failed ({func.__name__}): {error}")
            return []

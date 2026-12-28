"""
SOVEN Pixel Art

Paints one pixel-art picture for each scene in the script (the saint doing
what they are known for, the scripture event, ...) with OpenAI image
generation. The pictures are shown in order, so what is on screen matches
what the narrator is saying.

Settings (environment variables):
    SOVEN_VISUAL_STYLE    "pixel" (default) or "classic" (icons + stock only)
    SOVEN_IMAGE_MODEL     default: tries "gpt-image-2.5-flare", then the
                          older names below, so a retired model can't stop
                          the pictures (gpt-image-1 shut down 2026-10-23)
    SOVEN_IMAGE_QUALITY   "low", "medium" (default) or "high"
"""

import base64
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STYLE = (
    "Detailed pixel art, 16-bit retro game style, crisp visible pixels, "
    "warm candlelit colors with deep browns, golds and soft blues. "
    "Reverent Eastern Orthodox Christian mood; saints and Christ have "
    "golden halos and traditional robes, in the spirit of Orthodox icons. "
    "Respectful and peaceful, no gore. No text, letters, words or "
    "watermarks anywhere in the image."
)


_SHARED = (
    "Reverent Eastern Orthodox Christian mood; saints and Christ have "
    "halos and traditional robes. Respectful and peaceful, no gore. No "
    "text, letters, words, speech bubbles or watermarks anywhere in the image."
)

# Lost Sheep's two looks, chosen by the owner. Videos take turns.
ART_STYLES = {
    "painting": (
        "Dark classical oil painting in the manner of 19th-century sacred "
        "art, fine brushwork like an old master, muted sepia, umber and gold, "
        "one soft source of light with deep shadows around it. " + _SHARED),
    "stained glass": (
        "Antique stained glass church window: bold black lead lines, deep "
        "jewel colours with pale gold glass, finely hand-painted faces and "
        "folds, soft daylight shining through. " + _SHARED),
}


def art_for(date: str, slot: str) -> str:
    """The two looks alternate through a day, and each slot swaps from one
    day to the next."""

    names = list(ART_STYLES)
    number = slot.rsplit("-", 1)[-1]
    day = sum(int(part) for part in date.split("-") if part.isdigit())
    return names[(day + (int(number) if number.isdigit() else 0)) % len(names)]


DEFAULT_MODELS = ("gpt-image-2.5-flare", "gpt-image-2", "gpt-image-1.5")


def visual_style() -> str:
    # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
    return (os.getenv("SOVEN_VISUAL_STYLE") or "pixel").strip().lower()


def scene_prompt(scene: str, portrait: bool, style: str = "") -> str:
    framing = ("Tall vertical composition, main subject centered."
               if portrait else "Wide horizontal composition.")
    return f"{style or STYLE} {framing}\n\nScene: {scene}"


class PixelArtMaker:

    def __init__(self, client=None, model=None, quality=None, workers=4, style=""):
        self.style = style  # the channel's look; default STYLE (Lost Sheep)
        chosen = model or os.getenv("SOVEN_IMAGE_MODEL")
        self.models = [chosen] if chosen else list(DEFAULT_MODELS)
        self.quality = quality or os.getenv("SOVEN_IMAGE_QUALITY") or "medium"
        self.workers = workers
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            from soven.settings import settings

            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is needed for pixel art.")

            self._client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=300.0)
        return self._client

    def paint(self, scene: str, out_path, portrait=True) -> Path:
        out_path = Path(out_path)
        last_error = None

        for model in list(self.models):
            try:
                response = self.client.images.generate(
                    model=model,
                    prompt=scene_prompt(scene, portrait, self.style),
                    size="1024x1536" if portrait else "1536x1024",
                    quality=self.quality,
                    n=1,
                )
            except Exception as error:
                if "does not exist" in str(error) or "model_not_found" in str(error):
                    # Retired or unknown name: stop trying it, use the next.
                    if len(self.models) > 1:
                        try:  # another thread may have removed it already
                            self.models.remove(model)
                        except ValueError:
                            pass
                    last_error = error
                    continue
                raise

            out_path.write_bytes(base64.b64decode(response.data[0].b64_json))
            return out_path

        raise last_error or RuntimeError("No image model available.")

    def paint_all(self, scenes: list, folder, portrait=True) -> list:
        """Paint every scene. Returns paths in scene order; a scene that
        fails is skipped (logged) so one bad picture can't stop the video."""

        from soven.logger import logger

        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)

        def one(item):
            index, scene = item
            try:
                return self.paint(scene, folder / f"scene{index:02d}.png", portrait)
            except Exception as error:
                logger.warning(f"Pixel art scene {index} failed: {error}")
                return None

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            results = list(pool.map(one, enumerate(scenes)))

        return [path for path in results if path]

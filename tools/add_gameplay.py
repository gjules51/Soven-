"""
Add gameplay footage for split-screen clips from a share link.

    python tools/add_gameplay.py LINK NAME

LINK: a Google Drive or Dropbox share link ("anyone with the link"), or a
direct link to a video file. The video is cut to exactly the size of the
bottom half of a clip (1080x960, the centre of the picture, so nothing is
enlarged or wasted), 30 fps, no sound, with any dark bars around the picture cut off (phone screen
recordings of a landscape video have them), cut into 2-minute pieces and saved as gameplay/NAME-01.mp4, -02...
"""

import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAMEPLAY = ROOT / "gameplay"
PIECE_SECONDS = 120
MAX_SECONDS = 20 * 60  # plenty of variety; keeps the run short
# Bottom half of a 1080x1920 clip: crop the centre to this shape, then
# shrink to at most this size (never enlarge).
HALF_W, HALF_H = 1080, 960
MAX_BYTES = 95 * 1024 * 1024  # GitHub refuses files over 100 MB


def safe_name(name: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return name or "gameplay"


def direct_link(url: str) -> str:
    if "dropbox.com" in url:
        url = re.sub(r"([?&])dl=0", r"\1dl=1", url)
        if "dl=1" not in url and "raw=1" not in url:
            url += ("&" if "?" in url else "?") + "dl=1"
    return url


def download(url: str, out: Path) -> Path:
    if "drive.google.com" in url:
        import gdown
        found = re.search(r"/d/([\w-]{20,})|[?&]id=([\w-]{20,})", url)
        if not found:
            sys.exit("That Google Drive link has no file in it. In Drive: "
                     "Share > Copy link on the video itself.")
        file_id = found.group(1) or found.group(2)
        if not gdown.download(id=file_id, output=str(out), quiet=False):
            sys.exit("Google Drive download failed: is the link set to "
                     "'Anyone with the link'?")
        return out
    import requests
    with requests.get(direct_link(url), stream=True, timeout=60) as response:
        response.raise_for_status()
        if "text/html" in response.headers.get("Content-Type", ""):
            sys.exit("That link opens a web page, not a video. Use a share link "
                     "set to 'Anyone with the link'.")
        with open(out, "wb") as file:
            shutil.copyfileobj(response.raw, file)
    return out


def video_size(video: Path) -> tuple[int, int] | None:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True)
    try:
        width, height = (int(n) for n in probe.stdout.strip().split(",")[:2])
    except ValueError:
        return None
    return width, height


def bars_crop(video: Path, seconds: int = 120) -> str:
    """FFmpeg crop that cuts off dark bars around the picture, or "".

    Screen-recording bars fade from black to dark gray, so cropdetect runs
    with a high threshold; dark gameplay frames can then look smaller than
    they are, so the result is the union of every box seen in at least 5% of
    frames. Only used when it removes at least a quarter of the frame."""

    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video), "-t", str(seconds),
         "-vf", "cropdetect=64:2:0", "-an", "-f", "null", "-"],
        capture_output=True, text=True)
    boxes = Counter(tuple(int(n) for n in m) for m in
                    re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", result.stderr))
    total = sum(boxes.values())
    common = [b for b, seen in boxes.items() if seen >= 0.05 * total]
    size = video_size(video)
    if not common or not size:
        return ""
    left = min(x for w, h, x, y in common)
    top = min(y for w, h, x, y in common)
    width = max(x + w for w, h, x, y in common) - left
    height = max(y + h for w, h, x, y in common) - top
    if width < 64 or height < 64 or width * height > 0.75 * size[0] * size[1]:
        return ""
    return f"crop={width}:{height}:{left}:{top}"


def center_half() -> str:
    """Filter: centre of the picture in the bottom-half shape (9:8), shrunk
    to at most 1080x960. Even sizes, as H.264 needs."""

    ratio = HALF_W / HALF_H
    return (f"crop='trunc(min(iw,ih*{ratio})/2)*2':'trunc(min(ih,iw/{ratio})/2)*2',"
            f"scale='trunc(min({HALF_W},iw)/2)*2':-2,setsar=1,fps=30,format=yuv420p")


def convert(source: Path, name: str, folder: Path = GAMEPLAY) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    pattern = folder / f"{name}-%02d.mp4"
    # Footage already here is kept for good: new pieces are numbered after it.
    before = set(folder.glob(f"{name}-[0-9][0-9].mp4"))
    first = 1 + max((int(p.stem.rsplit("-", 1)[1]) for p in before), default=-1)
    crop = bars_crop(source)
    if crop:
        print(f"Cutting off the bars around the picture ({crop}).")
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-an",
         "-t", str(MAX_SECONDS),
         "-vf", (f"{crop}," if crop else "") + center_half(),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
         "-maxrate", "5M", "-bufsize", "10M",
         "-force_key_frames", f"expr:gte(t,n_forced*{PIECE_SECONDS})",
         "-f", "segment", "-segment_time", str(PIECE_SECONDS),
         "-segment_start_number", str(first),
         "-reset_timestamps", "1", str(pattern)],
        capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"Couldn't read that as a video:\n{result.stderr[-800:]}")
    pieces = sorted(set(folder.glob(f"{name}-[0-9][0-9].mp4")) - before)
    for piece in pieces:
        if piece.stat().st_size > MAX_BYTES:
            piece.unlink()
            print(f"Dropped {piece.name}: over 95 MB.")
    return [p for p in pieces if p.exists()]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 1:
        print(__doc__)
        return 1
    url, name = argv[0].strip(), safe_name(argv[1] if len(argv) > 1 else "gameplay")
    if not url.lower().startswith(("http://", "https://")):
        # Not echoed: a wrong paste can be a password or API key.
        print("The link box doesn't hold a link. Paste the share link, which "
              "starts with https:// (in Google Drive: Share > Copy link).")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        source = download(url, Path(tmp) / "source")
        pieces = convert(source, name)
    if not pieces:
        print("No video pieces were made.")
        return 1
    for piece in pieces:
        print(f"Added {piece.relative_to(ROOT)} "
              f"({piece.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

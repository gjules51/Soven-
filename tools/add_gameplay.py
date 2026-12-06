"""
Add gameplay footage for split-screen clips from a share link.

    python tools/add_gameplay.py LINK NAME

LINK: a Google Drive or Dropbox share link ("anyone with the link"), or a
direct link to a video file. The video is made small (720p, 30 fps, no
sound), cut into 3-minute pieces and saved as gameplay/NAME-01.mp4, -02...
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAMEPLAY = ROOT / "gameplay"
PIECE_SECONDS = 180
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


def convert(source: Path, name: str, folder: Path = GAMEPLAY) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    pattern = folder / f"{name}-%02d.mp4"
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-an",
         "-vf", "scale=-2:720,fps=30,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
         "-force_key_frames", f"expr:gte(t,n_forced*{PIECE_SECONDS})",
         "-f", "segment", "-segment_time", str(PIECE_SECONDS),
         "-reset_timestamps", "1", str(pattern)],
        capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"Couldn't read that as a video:\n{result.stderr[-800:]}")
    pieces = sorted(folder.glob(f"{name}-[0-9][0-9].mp4"))
    for piece in pieces:
        if piece.stat().st_size > MAX_BYTES:
            piece.unlink()
            print(f"Dropped {piece.name}: still over 95 MB.")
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

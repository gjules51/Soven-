"""
SOVEN Background Music

Plays one of your own tracks quietly under the narration. Put royalty-free
music files (.mp3, .m4a, .wav, .ogg) in the music/ folder of the repo.
If the folder is empty, videos have no music, exactly like before.

If a track needs attribution, put a text file with the same name next to it
(for example "Peaceful Hymn.mp3" + "Peaceful Hymn.txt"); its text is added
to the video description credits.

Settings (environment variables):
    SOVEN_MUSIC_VOLUME   music loudness under the voice, default "0.18"
                         (0 = no music, 0.2 = louder)
    SOVEN_MUSIC_EFFECT   "heavenly" (default): slowed down with a big
                         cathedral reverb, like "slowed + reverb" organ
                         edits. "none" plays tracks as they are. Tracks named
                         "Ambient - ..." always play as they are.
    SOVEN_MUSIC_LEVEL    a loudness in LUFS, for example "-23". Every track
                         is brought to it (quiet and loud ones alike) and
                         dips only gently under the voice. Used instead of
                         the volume above when set (volume 0 still means no
                         music).
"""

import hashlib
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MUSIC_DIR = PROJECT_ROOT / "music"
AUDIO_TYPES = (".mp3", ".m4a", ".wav", ".ogg", ".aac", ".flac")
DEFAULT_VOLUME = 0.18


def music_volume() -> float:
    # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
    try:
        return float(os.getenv("SOVEN_MUSIC_VOLUME") or DEFAULT_VOLUME)
    except ValueError:
        return DEFAULT_VOLUME


def music_level():
    try:
        return float(os.getenv("SOVEN_MUSIC_LEVEL") or "")
    except ValueError:
        return None


def music_effect() -> str:
    return (os.getenv("SOVEN_MUSIC_EFFECT") or "heavenly").strip().lower()


# Slowed to 85% (deeper and dreamier, like "slowed" edits), then layered
# echoes for a big stone-church reverb, gently low-passed to stay soft.
HEAVENLY = (
    "asetrate=44100*0.85,aresample=44100,"
    "aecho=0.8:0.85:60|120|240|480:0.5|0.4|0.3|0.2,"
    "lowpass=f=6000,"
)


def tracks(folder=MUSIC_DIR) -> list:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir()
                  if p.suffix.lower() in AUDIO_TYPES and p.is_file())


def pick_track(video_id: str, folder=MUSIC_DIR):
    """Same video always gets the same track; the day's videos get
    different tracks (when there are enough of them)."""

    available = tracks(folder)

    if not available or music_volume() <= 0:
        return None

    # Rotate by day, then step one track per slot so a day never repeats.
    day, _, slot_name = video_id.rpartition("-")
    slot = int(slot_name) if slot_name.isdigit() else 0
    digest = int(hashlib.sha256((day or video_id).encode()).hexdigest(), 16)
    day_offset = digest % len(available)
    return available[(day_offset + slot) % len(available)]


def track_credit(track) -> str:
    if not track:
        return ""
    note = Path(track).with_suffix(".txt")
    return note.read_text().strip() if note.exists() else ""


def made_as_is(track) -> bool:
    """"Ambient - ..." tracks were made slow and echoing already."""

    return Path(track).name.startswith("Ambient - ")


def mix_filter(duration: float, volume: float, track="") -> str:
    """ffmpeg graph: voice is input 1, music input 2. The music fades in
    and out and dips further whenever the narrator speaks."""

    fade_out = max(0.0, duration - 3)
    effect = music_effect() == "heavenly" and not made_as_is(track)
    level = music_level()
    if level is None:
        loudness, duck = f"volume={volume:.3f}", "threshold=0.03:ratio=4"
    else:  # one even level for every track, dipping only gently
        loudness = f"loudnorm=I={level:.1f}:TP=-3:LRA=11,aresample=44100"
        duck = "threshold=0.06:ratio=2"
    return (
        "[1:a]asplit=2[voice][key];"
        f"[2:a]aresample=44100,{HEAVENLY if effect else ''}"
        f"{loudness},afade=t=in:d=1,"
        f"afade=t=out:st={fade_out:.2f}:d=3[bed];"
        f"[bed][key]sidechaincompress={duck}"
        ":attack=20:release=500[ducked];"
        "[voice][ducked]amix=inputs=2:duration=first:normalize=0[a]"
    )

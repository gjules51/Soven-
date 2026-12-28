"""
SOVEN Video Builder

Assembles narration audio, visuals, and burned-in captions into an MP4
with FFmpeg.

    Shorts:    1080x1920 vertical, big captions
    Captions follow the narration's word timings, in Inter (bundled).
    Long-form: 1920x1080 horizontal, bottom subtitles
"""

import itertools
import subprocess
from dataclasses import dataclass
from pathlib import Path

FPS = 30
BACKGROUND_COLOR = "0x1a1410"  # warm dark brown, like candlelight


@dataclass
class Layout:
    width: int
    height: int
    segment_seconds: float
    words_per_caption: int
    font_size: int
    caption_margin: int
    caption_alignment: int  # ASS numpad alignment: 2 bottom, 5 middle


SHORT = Layout(1080, 1920, 5.0, 4, 82, 560, 2)
LONG = Layout(1920, 1080, 9.0, 9, 52, 70, 2)


def run(cmd, cwd=None):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(map(str, cmd[:6]))} ...\n"
                           f"{result.stderr[-1500:]}")
    return result


def media_duration(path) -> float:
    result = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "csv=p=0", str(path)])
    return float(result.stdout.strip())


# ---------- captions ----------

def caption_chunks(text: str, words_per_chunk: int) -> list:
    words = text.split()
    return [
        " ".join(words[i:i + words_per_chunk])
        for i in range(0, len(words), words_per_chunk)
    ]


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int(seconds % 3600 // 60)
    secs = seconds % 60
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


FONTS_DIR = Path(__file__).with_name("fonts")   # Inter, bundled (OFL)
CAPTION_FONT = "Inter SemiBold"
HOLD = 0.6        # seconds a caption may stay up after its last word
SENTENCE_END = (".", "!", "?", ";", ":", "\u201d")


def _ass_header(layout: Layout) -> str:
    outline = max(2, round(layout.font_size / 30))
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {layout.width}
PlayResY: {layout.height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{CAPTION_FONT},{layout.font_size},&H00FFFFFF,&H00FFFFFF,&H00141414,&H78000000,0,0,0,0,100,100,0.5,0,1,{outline},3,{layout.caption_alignment},90,90,{layout.caption_margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _dialogue(start: float, end: float, text: str) -> str:
    safe = text.replace("{", "(").replace("}", ")").replace("\\", "/")
    # A slight blur softens the outline's edge.
    return (f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,"
            f"{{\\blur1.2}}{safe}")


def timed_chunks(words: list, words_per_chunk: int) -> list:
    """Group timed words ([word, start, end]) into captions: at most
    words_per_chunk words, a new caption after a sentence ends or where the
    voice pauses, so a caption never runs across a breath."""

    chunks, current = [], []
    for index, word in enumerate(words):
        current.append(word)
        following = words[index + 1] if index + 1 < len(words) else None
        pause = following is not None and following[1] - word[2] > 0.45
        if (len(current) >= words_per_chunk or word[0].endswith(SENTENCE_END)
                or pause or following is None):
            chunks.append(current)
            current = []
    return chunks


def build_ass(text: str, duration: float, layout: Layout, words=None) -> str:
    """Captions. With word timings (words: [[word, start, end], ...]) each
    caption shows exactly while its words are said; without them, captions
    are timed in proportion to each chunk's length."""

    lines = []
    if words:
        chunks = timed_chunks(words, layout.words_per_caption)
        for index, chunk in enumerate(chunks):
            start, end = chunk[0][1], chunk[-1][2] + HOLD
            if index + 1 < len(chunks):
                following = chunks[index + 1][0][1]
                # Close small gaps (no flicker); never overlap the next one.
                end = following if following - chunk[-1][2] < HOLD else min(end, following)
            end = min(max(end, start + 0.3), duration)
            lines.append(_dialogue(start, end, " ".join(w[0] for w in chunk)))
        return _ass_header(layout) + "\n".join(lines) + "\n"

    chunks = caption_chunks(text, layout.words_per_caption)
    weights = [len(chunk) + 4 for chunk in chunks]
    total = sum(weights) or 1
    start = 0.0
    for chunk, weight in zip(chunks, weights):
        end = start + duration * weight / total
        lines.append(_dialogue(start, end, chunk))
        start = end
    return _ass_header(layout) + "\n".join(lines) + "\n"


# ---------- clips ----------

ZOOM_SUPERSAMPLE = 4


def image_clip(image, out, seconds, layout: Layout, zoom_step=0.0007):
    w, h = layout.width, layout.height
    frames = max(1, int(seconds * FPS))
    # Blurred fill behind the full icon, then a slow zoom (Ken Burns).
    # zoompan moves in whole pixels, which shakes; zooming on a 4x larger
    # picture makes each step a quarter pixel, so the zoom glides.
    up = ZOOM_SUPERSAMPLE
    graph = (
        f"[0:v]split[a][b];"
        f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"boxblur=30:5[bg];"
        f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        f"scale={w * up}:{h * up}:flags=lanczos,"
        f"zoompan=z='min(zoom+{zoom_step:.6f},1.15)':d={frames}"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={FPS},"
        f"format=yuv420p[v]"
    )
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(image),
         "-filter_complex", graph, "-map", "[v]", "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-r", str(FPS), str(out)])


def video_clip(video, out, seconds, layout: Layout):
    w, h = layout.width, layout.height
    run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1",
         "-i", str(video), "-t", f"{seconds:.3f}",
         "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},fps={FPS},format=yuv420p",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         str(out)])


def color_clip(out, seconds, layout: Layout):
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"color=c={BACKGROUND_COLOR}:s={layout.width}x{layout.height}"
               f":r={FPS}:d={seconds:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         str(out)])


def _motes(path, width=270, height=480):
    """A small see-through picture of soft points of light, twice as tall as
    the video's shape, repeating itself so it can drift up without a seam."""

    import random
    import struct
    import zlib

    pixels = bytearray(bytes((255, 236, 200, 0)) * (width * height))
    spots = random.Random(7)
    for _ in range(70):
        x, y = spots.randrange(width), spots.randrange(3, height - 3)
        radius, strength = spots.uniform(1.0, 2.2), spots.randrange(70, 180)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                fade = 1 - (dx * dx + dy * dy) ** 0.5 / (radius + 0.6)
                if fade > 0 and 0 <= x + dx < width:
                    alpha = ((y + dy) * width + x + dx) * 4 + 3
                    pixels[alpha] = max(pixels[alpha], int(strength * fade))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    row = width * 4
    rows = b"".join(b"\0" + bytes(pixels[y * row:(y + 1) * row]) for y in range(height))
    Path(path).write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height * 2, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows * 2)) + chunk(b"IEND", b""))


def living_clip(image, out, seconds, layout: Layout, workdir):
    """One picture for a whole Short, moving slowly and calmly: it breathes
    in and out, the candlelight swells a little and motes of light drift up."""

    w, h = layout.width, layout.height
    up = ZOOM_SUPERSAMPLE
    frames = max(1, int(seconds * FPS))
    motes = Path(workdir) / "motes.png"
    _motes(motes)
    breath = f"(1-cos(2*PI*on/{FPS * 12}))/2"      # one slow breath in 12 s
    graph = (
        f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"scale={w * up}:{h * up}:flags=lanczos,"
        f"zoompan=z='1.02+0.08*{breath}':d={frames}"
        f":x='(iw-iw/zoom)*(0.5+0.35*sin(2*PI*on/{FPS * 23}))'"
        f":y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={FPS},"
        f"eq=brightness='0.018*sin(2*PI*t/5)':eval=frame[base];"
        f"[1:v]scale={w}:{h * 2}[motes];"
        f"[base][motes]overlay=x=0:y='-mod(t*26,{h})':shortest=1,format=yuv420p[v]"
    )
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(Path(image).resolve()),
         "-loop", "1", "-framerate", str(FPS), "-i", str(motes.resolve()),
         "-filter_complex", graph, "-map", "[v]", "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-r", str(FPS), str(out)])


# ---------- assembly ----------

def plan_segments(duration: float, visual_count: int, layout: Layout) -> list:
    """Split the narration into roughly equal on-screen segments."""

    count = max(1, round(duration / layout.segment_seconds))
    if visual_count == 0:
        count = 1
    length = duration / count
    return [length] * count


def build_video(audio, visuals, narration, out_path, layout: Layout, workdir,
                music=None, words=None) -> Path:
    """visuals: list of objects with .path and .kind ('image' or 'video').
    words: the narration's word timings, so captions match the voice."""

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    out_path = Path(out_path)

    duration = media_duration(audio)
    clips = []

    # Painted scenes follow the story: each one shows once, in order, for
    # its share of the narration, with a slow zoom across the whole scene.
    in_order = bool(visuals) and all(getattr(v, "scene", False) for v in visuals)

    if in_order:
        segments = [duration / len(visuals)] * len(visuals)
        source = iter(visuals)
    else:
        segments = plan_segments(duration, len(visuals), layout)
        source = itertools.cycle(visuals) if visuals else None

    for index, seconds in enumerate(segments):
        clip = workdir / f"clip{index:03d}.mp4"
        # Pad each clip slightly so the joined video never ends early.
        padded = seconds + 0.1

        if source is None:
            color_clip(clip, padded, layout)
        else:
            visual = next(source)
            if visual.kind == "video":
                video_clip(visual.path, clip, padded, layout)
            elif in_order and len(visuals) == 1 and layout.height > layout.width:
                living_clip(visual.path, clip, padded, layout, workdir)
            elif in_order:
                # Spread the zoom over the whole scene so it keeps moving.
                frames = max(1, int(padded * FPS))
                image_clip(visual.path, clip, padded, layout,
                           zoom_step=0.15 / frames)
            else:
                image_clip(visual.path, clip, padded, layout)

        clips.append(clip)

    concat_list = workdir / "clips.txt"
    concat_list.write_text("".join(f"file '{c.name}'\n" for c in clips))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", "clips.txt", "-c", "copy", "silent.mp4"], cwd=workdir)

    (workdir / "captions.ass").write_text(build_ass(narration, duration, layout, words))
    subtitles = f"subtitles=captions.ass:fontsdir={FONTS_DIR.resolve()}"

    if music:
        from soven.content.music import mix_filter, music_volume

        inputs = ["-stream_loop", "-1", "-i", str(Path(music).resolve())]
        audio_map = ["-filter_complex",
                     mix_filter(duration, music_volume(), music) + f";[0:v]{subtitles}[v]",
                     "-map", "[v]", "-map", "[a]"]
    else:
        inputs = []
        audio_map = ["-vf", subtitles, "-map", "0:v", "-map", "1:a"]

    run(["ffmpeg", "-y", "-loglevel", "error",
         "-i", "silent.mp4", "-i", str(Path(audio).resolve()), *inputs,
         *audio_map,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-b:a", "192k",
         "-shortest", "-movflags", "+faststart",
         str(out_path.resolve())], cwd=workdir)

    return out_path

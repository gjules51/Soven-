"""
SOVEN Voice

Turns narration into speech.

Primary: OpenAI text-to-speech.
Backup:  Kokoro, a free open-source voice that runs on the machine itself
         (no key). Used automatically if OpenAI fails.

Settings (environment variables):
    SOVEN_TTS_MODEL   default "gpt-4o-mini-tts"
                      OpenAI has announced this model shuts down 2027-01-06.
                      Set this to its replacement before then.
    SOVEN_TTS_VOICE   default "cedar"
    SOVEN_VOICE_PITCH semitones to shift the voice, default "-2" (deeper).
                      More negative = deeper, "0" = the voice as OpenAI made it.
    SOVEN_VOICE_SMOOTH "1" (default) softens harsh sounds and adds warmth,
                      "0" turns that off.
    SOVEN_BACKUP_VOICE  Kokoro voice, default "am_michael"
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

MAX_CHARS_PER_REQUEST = 4000  # API limit is 4096

VOICE_INSTRUCTIONS = (
    "Voice: a gentle, warm, masculine narrator for an Orthodox Christian "
    "channel, like a kind priest speaking quietly to one person by "
    "candlelight. Tone: soft, smooth and reassuring, never loud, harsh or "
    "dramatic; keep the voice low and relaxed with a calm, steady flow. "
    "Pacing: unhurried, with gentle pauses between sentences and soft "
    "endings to each phrase. Pronounce names of saints and biblical places "
    "carefully."
)

# Gentle polish after the pitch change: a touch of low warmth, softer
# "s" and "t" sounds, and an even volume so nothing jumps out.
SMOOTH_FILTER = (
    "equalizer=f=160:t=q:w=1:g=2,"
    "equalizer=f=3500:t=q:w=1.2:g=-2,"
    "highshelf=f=7000:g=-4,"
    "acompressor=threshold=-20dB:ratio=2.5:attack=15:release=250:makeup=2"
)


def split_text(text: str, limit: int = MAX_CHARS_PER_REQUEST) -> list:
    """Split text into chunks under the limit, at sentence boundaries."""

    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks, current = [], ""

    for sentence in sentences:
        while len(sentence) > limit:  # very long sentence: hard split
            chunks.append(sentence[:limit])
            sentence = sentence[limit:]

        if current and len(current) + 1 + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()

    if current:
        chunks.append(current)

    return chunks


def concat_audio(parts: list, out_path: Path):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for part in parts:
            f.write(f"file '{Path(part).resolve()}'\n")
        list_file = f.name

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", list_file, "-c", "copy", str(out_path)],
        check=True,
    )
    os.unlink(list_file)


DEFAULT_PITCH = -2.0


def voice_pitch() -> float:
    # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
    try:
        return float(os.getenv("SOVEN_VOICE_PITCH") or DEFAULT_PITCH)
    except ValueError:
        return DEFAULT_PITCH


def voice_smooth() -> bool:
    return (os.getenv("SOVEN_VOICE_SMOOTH") or "1").strip() not in ("0", "false", "no")


def shift_pitch(path: Path, semitones: float, smooth: bool = False) -> Path:
    """Make the voice deeper (negative) or higher (positive) without
    changing its speed, and optionally smooth it."""

    if not semitones and not smooth:
        return path

    path = Path(path)
    rate = int(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip() or 24000)
    factor = 2 ** (semitones / 12)
    tmp = path.with_name(f"{path.stem}.pitch{path.suffix}")

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
         "-af", ",".join(
             ([f"asetrate={rate * factor:.0f},aresample={rate},atempo={1 / factor:.6f}"]
              if semitones else [])
             + ([SMOOTH_FILTER] if smooth else [])),
         str(tmp)],
        check=True,
    )
    tmp.replace(path)
    return path


class OpenAIVoice:

    def __init__(self, client=None, model=None, voice=None, instructions=None):
        # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
        self.model = model or os.getenv("SOVEN_TTS_MODEL") or "gpt-4o-mini-tts"
        self.voice = voice or os.getenv("SOVEN_TTS_VOICE") or "cedar"
        self.instructions = instructions or VOICE_INSTRUCTIONS  # the channel's narrator
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            from soven.settings import settings

            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is needed for the voice.")

            self._client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=180.0)
        return self._client

    def synthesize(self, text: str, out_path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        chunks = split_text(text)
        parts = []

        for index, chunk in enumerate(chunks):
            part = out_path.with_name(f"{out_path.stem}.part{index}.mp3")
            response = self.client.audio.speech.create(
                model=self.model,
                voice=self.voice,
                input=chunk,
                instructions=self.instructions,
                response_format="mp3",
            )
            part.write_bytes(response.content)
            parts.append(part)

        if len(parts) == 1:
            parts[0].replace(out_path)
        else:
            concat_audio(parts, out_path)
            for part in parts:
                part.unlink()

        return shift_pitch(out_path, voice_pitch(), smooth=voice_smooth())


class KokoroVoice:
    """Free local voice. Needs: pip install -r requirements-voice.txt
    and the espeak-ng system package."""

    SAMPLE_RATE = 24000

    def __init__(self, voice=None, pipeline=None):
        self.voice = voice or os.getenv("SOVEN_BACKUP_VOICE") or "am_michael"
        self._pipeline = pipeline

    @property
    def pipeline(self):
        if self._pipeline is None:
            from kokoro import KPipeline  # imported only when needed

            self._pipeline = KPipeline(lang_code="a")  # American English
        return self._pipeline

    def synthesize(self, text: str, out_path) -> Path:
        import numpy as np
        import soundfile as sf

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        pieces = []

        # One sentence-group at a time keeps memory low on long scripts.
        for chunk in split_text(text, limit=500):
            for result in self.pipeline(chunk, voice=self.voice, speed=0.95):
                audio = getattr(result, "audio", None)
                if audio is None:
                    audio = result[2]
                if audio is None:
                    continue
                if hasattr(audio, "detach"):
                    audio = audio.detach().cpu().numpy()
                pieces.append(np.asarray(audio, dtype="float32"))
                # Short pause between sentences.
                pieces.append(np.zeros(int(self.SAMPLE_RATE * 0.25), dtype="float32"))

        if not pieces:
            raise RuntimeError("Kokoro produced no audio.")

        wav_path = out_path.with_suffix(".wav")
        sf.write(str(wav_path), np.concatenate(pieces), self.SAMPLE_RATE)

        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path),
             "-b:a", "192k", str(out_path)],
            check=True,
        )
        wav_path.unlink()

        return out_path


class FallbackVoice:
    """Try each voice in order; use the first one that works."""

    def __init__(self, *voices):
        self.voices = voices

    def synthesize(self, text: str, out_path) -> Path:
        from soven.logger import logger

        errors = []

        for voice in self.voices:
            try:
                return voice.synthesize(text, out_path)
            except Exception as error:
                name = type(voice).__name__
                logger.warning(f"Voice {name} failed, trying backup: {error}")
                errors.append(f"{name}: {error}")

        raise RuntimeError("All voices failed: " + " | ".join(errors))

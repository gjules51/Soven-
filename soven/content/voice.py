"""
SOVEN Voice

Turns narration into speech with OpenAI text-to-speech.

Settings (environment variables):
    SOVEN_TTS_MODEL   default "gpt-4o-mini-tts"
                      OpenAI has announced this model shuts down 2027-01-06.
                      Set this to its replacement before then.
    SOVEN_TTS_VOICE   default "cedar"
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

MAX_CHARS_PER_REQUEST = 4000  # API limit is 4096

VOICE_INSTRUCTIONS = (
    "Speak as a calm, warm, reverent narrator for an Orthodox Christian "
    "channel. Unhurried pace, gentle pauses between sentences. Pronounce "
    "names of saints and biblical places carefully."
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


class OpenAIVoice:

    def __init__(self, client=None, model=None, voice=None):
        # "or" so an empty variable (e.g. an unset GitHub variable) uses the default.
        self.model = model or os.getenv("SOVEN_TTS_MODEL") or "gpt-4o-mini-tts"
        self.voice = voice or os.getenv("SOVEN_TTS_VOICE") or "cedar"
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
                instructions=VOICE_INSTRUCTIONS,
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

        return out_path

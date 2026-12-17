"""
SOVEN Voice

Turns narration into speech.

Voices are tried in order; the first that works is used:
    1. ElevenLabs (only when ELEVENLABS_API_KEY is set), for Shorts.
       Scripts longer than ELEVENLABS_MAX_CHARS (the long YouTube videos)
       skip it to save credits.
    2. OpenAI text-to-speech.
    3. Kokoro, a free open-source voice that runs on the machine itself
       (no key).

Settings (environment variables):
    ELEVENLABS_API_KEY        turns ElevenLabs on (GitHub secret)
    ELEVENLABS_VOICE_ID       Lost Sheep's voice id (blank = the "Eren" voice)
    AVERAGEKLIPS_ELEVENLABS_VOICE_ID  Averageklips' voice id (blank = "Eren")
    ELEVENLABS_VOICE_NAME     another voice, looked up by name (first match);
                              blank = Eren (id qKapDUHSW4Kg1S1OnxyU)
    ELEVENLABS_MODEL          default "eleven_multilingual_v2"
    ELEVENLABS_MAX_CHARS      longest script sent to ElevenLabs, default 3000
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


ELEVENLABS_API = "https://api.elevenlabs.io/v1/text-to-speech"

ELEVENLABS_API_ROOT = "https://api.elevenlabs.io/v1"

# Both channels narrate with the same voice, found by name in ElevenLabs
# ("Eren": the first match in the account, else in the voice library).
# A *_VOICE_ID variable set to any voice id overrides it for that channel.
DEFAULT_VOICE_NAME = "Eren"
DEFAULT_VOICE_ID = "qKapDUHSW4Kg1S1OnxyU"  # Eren, used unless a name or id is set
ELEVENLABS_DEFAULTS = {
    "lost-sheep": "ELEVENLABS_VOICE_ID",
    "averageklips": "AVERAGEKLIPS_ELEVENLABS_VOICE_ID",
}

_found_voices = {}  # voice name -> voice id, so the search runs once per run


def find_elevenlabs_voice(name, api_key, session) -> str:
    """The id of the first ElevenLabs voice called `name`: one already in
    the account, else the first in the shared voice library (added to the
    account so it can be used)."""
    key = name.strip().lower()
    if key in _found_voices:
        return _found_voices[key]
    headers = {"xi-api-key": api_key}

    def exact_first(voices):
        named = [v for v in voices if (v.get("name") or "").strip().lower().startswith(key)]
        return (named or voices or [None])[0]

    own = session.get(f"{ELEVENLABS_API_ROOT}/voices", headers=headers, timeout=60)
    if own.status_code < 400:
        voice = next((v for v in own.json().get("voices", [])
                      if (v.get("name") or "").strip().lower().startswith(key)), None)
        if voice:
            _found_voices[key] = voice["voice_id"]
            return voice["voice_id"]

    shared = session.get(f"{ELEVENLABS_API_ROOT}/shared-voices", headers=headers,
                         params={"search": name, "page_size": 30}, timeout=60)
    if shared.status_code >= 400:
        raise RuntimeError(f"ElevenLabs voice search HTTP {shared.status_code}")
    voice = exact_first(shared.json().get("voices", []))
    if not voice:
        raise RuntimeError(f'no ElevenLabs voice called "{name}"')
    voice_id = voice["voice_id"]
    owner = voice.get("public_owner_id")
    if owner:
        # Library voices are used through the account; if adding fails
        # (already added, or no free slot) the id is still tried.
        session.post(f"{ELEVENLABS_API_ROOT}/voices/add/{owner}/{voice_id}",
                     headers=headers, json={"new_name": voice.get("name") or name},
                     timeout=60)
    _found_voices[key] = voice_id
    return voice_id


def elevenlabs_enabled() -> bool:
    return bool((os.getenv("ELEVENLABS_API_KEY") or "").strip())


class ElevenLabsVoice:
    """ElevenLabs text-to-speech. The voice is used as designed in
    ElevenLabs: no pitch change or smoothing afterwards."""

    def __init__(self, channel="lost-sheep", voice_id=None, model=None,
                 api_key=None, session=None, max_chars=None):
        env = ELEVENLABS_DEFAULTS.get(channel, ELEVENLABS_DEFAULTS["lost-sheep"])
        self.voice_id = voice_id or (os.getenv(env) or "").strip() or None
        self.voice_name = (os.getenv("ELEVENLABS_VOICE_NAME") or "").strip() or DEFAULT_VOICE_NAME
        if not self.voice_id and self.voice_name.lower() == DEFAULT_VOICE_NAME.lower():
            self.voice_id = DEFAULT_VOICE_ID  # no search needed for Eren
        self.model = model or os.getenv("ELEVENLABS_MODEL") or "eleven_multilingual_v2"
        self.api_key = api_key or (os.getenv("ELEVENLABS_API_KEY") or "").strip()
        try:
            self.max_chars = int(max_chars or os.getenv("ELEVENLABS_MAX_CHARS") or 3000)
        except ValueError:
            self.max_chars = 3000
        self._session = session

    @property
    def session(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def synthesize(self, text: str, out_path) -> Path:
        if not self.api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not set.")
        if len(text) > self.max_chars:
            raise RuntimeError(f"script is {len(text)} characters, over the "
                               f"{self.max_chars} sent to ElevenLabs (saves credits)")

        if not self.voice_id:
            self.voice_id = find_elevenlabs_voice(self.voice_name, self.api_key, self.session)
            from soven.logger import logger
            logger.info(f'ElevenLabs voice "{self.voice_name}" is id {self.voice_id}')

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        response = self.session.post(
            f"{ELEVENLABS_API}/{self.voice_id}",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": self.api_key, "Content-Type": "application/json",
                     "Accept": "audio/mpeg"},
            json={"text": text, "model_id": self.model,
                  "voice_settings": {"stability": 0.5, "similarity_boost": 0.75,
                                     "style": 0.0, "use_speaker_boost": True}},
            timeout=180,
        )
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
                detail = detail.get("message") if isinstance(detail, dict) else detail
            except Exception:
                detail = response.text[:200]
            raise RuntimeError(f"ElevenLabs HTTP {response.status_code}: {detail}")
        if not response.content:
            raise RuntimeError("ElevenLabs returned no audio.")
        out_path.write_bytes(response.content)
        return out_path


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
                result = voice.synthesize(text, out_path)
                logger.info(f"Voice: {type(voice).__name__}")
                return result
            except Exception as error:
                name = type(voice).__name__
                logger.warning(f"Voice {name} failed, trying backup: {error}")
                errors.append(f"{name}: {error}")

        raise RuntimeError("All voices failed: " + " | ".join(errors))


def narrator(channel="lost-sheep", instructions=None):
    """The channel's voice: ElevenLabs first (if its key is set), then
    OpenAI, then the free Kokoro backup."""

    voices = []
    if elevenlabs_enabled():
        voices.append(ElevenLabsVoice(channel=channel))
    voices.append(OpenAIVoice(instructions=instructions))
    voices.append(KokoroVoice())
    return FallbackVoice(*voices)

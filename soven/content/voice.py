"""
SOVEN Voice

Every video on both channels, Shorts and long YouTube videos alike, is
narrated by one voice: Eren, on ElevenLabs. There is no backup voice. If
ElevenLabs can't narrate a video (no key, no credits, an outage), that video
is not made, so nothing ever goes out in a different voice.

How a script becomes narration:
    1. prepare_text: drops markup and stray symbols (they cost credits and
       can be read aloud), keeps paragraph breaks (natural pauses), and
       makes pronunciation consistent: "St." is always "Saint", "Henry VIII"
       is "Henry the Eighth", "John 3:16" is "John, chapter 3, verse 16",
       plus the words in pronunciations.json.
    2. Long scripts are split at paragraph ends into parts of up to
       ELEVENLABS_CHUNK_CHARS. Each part is sent with the ids of the parts
       before it (ElevenLabs "request stitching"), so tone and pacing carry
       across the whole video; a short pause joins the parts.
    3. A part already made in this run is reused, so a retry never pays twice.
    4. The finished narration is checked: audio that is far too short for
       its text (cut off) stops the video.

Settings (environment variables):
    ELEVENLABS_API_KEY        required (GitHub secret)
    ELEVENLABS_VOICE_NAME     another voice, looked up by name (first match);
                              blank = Eren (id qKapDUHSW4Kg1S1OnxyU)
    ELEVENLABS_VOICE_ID       Lost Sheep's voice id (local runs only)
    AVERAGEKLIPS_ELEVENLABS_VOICE_ID  Averageklips' voice id (local runs only)
    ELEVENLABS_MODEL          default "eleven_multilingual_v2" (1 credit a character)
    ELEVENLABS_CHUNK_CHARS    longest part sent at once, default 4500
                              (the model's own limit is 10,000)
"""

import hashlib
import json
import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path

ELEVENLABS_API_ROOT = "https://api.elevenlabs.io/v1"
ELEVENLABS_API = f"{ELEVENLABS_API_ROOT}/text-to-speech"

# Both channels narrate with the same voice. ELEVENLABS_VOICE_NAME picks
# another by name; a *_VOICE_ID variable overrides one channel (local runs).
DEFAULT_VOICE_NAME = "Eren"
DEFAULT_VOICE_ID = "qKapDUHSW4Kg1S1OnxyU"  # Eren, used unless a name or id is set
ELEVENLABS_DEFAULTS = {
    "lost-sheep": "ELEVENLABS_VOICE_ID",
    "averageklips": "AVERAGEKLIPS_ELEVENLABS_VOICE_ID",
}
DEFAULT_MODEL = "eleven_multilingual_v2"
MODEL_LIMIT = 10000        # characters per request for eleven_multilingual_v2
DEFAULT_CHUNK = 4500
PART_PAUSE = 0.45          # seconds of silence where two parts join
STITCH_DEPTH = 3           # ElevenLabs accepts up to 3 previous request ids

# The same delivery for every video, so Eren always sounds like Eren.
VOICE_SETTINGS = {"stability": 0.5, "similarity_boost": 0.75,
                  "style": 0.0, "use_speaker_boost": True}

PRONUNCIATIONS = Path(__file__).with_name("pronunciations.json")

OUT_OF_CREDITS = ("ElevenLabs credits are used up: no more videos this run "
                  "(upgrade the plan or wait for the monthly reset).")

_found_voices = {}  # voice name -> voice id, so the search runs once per run


# ---------- text ----------

ORDINALS = ["", "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh",
            "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth", "Thirteenth",
            "Fourteenth", "Fifteenth", "Sixteenth", "Seventeenth", "Eighteenth",
            "Nineteenth", "Twentieth"]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
         "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15,
         "XVI": 16, "XVII": 17, "XVIII": 18, "XIX": 19, "XX": 20}
# Names a Roman numeral follows that are not rulers ("World War II", "Vatican II").
NOT_RULERS = {"War", "Part", "Chapter", "Book", "Vatican", "Act", "Psalm", "Volume",
              "Phase", "Class", "Type", "Level", "Article", "Canon", "Council"}

# "I" and "X" alone are left as written: "When I said", "Malcolm X".
_ROMAN_RE = re.compile(r"\b([A-Z][a-z]+) (" + "|".join(
    sorted((r for r in ROMAN if r not in ("I", "X")), key=len, reverse=True))
    + r")\b(?![.']\w)")
_VERSE_RE = re.compile(
    r"\b((?:[1-3] )?[A-Z][a-z]+) (\d{1,3}):(\d{1,3})(?:\s?[-\u2013](\d{1,3}))?\b")


def _regnal(match):
    name, numeral = match.group(1), match.group(2)
    if name in NOT_RULERS:
        return match.group(0)
    return f"{name} the {ORDINALS[ROMAN[numeral]]}"


def _verse(match):
    book, chapter, first, last = match.groups()
    if last:
        return f"{book}, chapter {chapter}, verses {first} to {last}"
    return f"{book}, chapter {chapter}, verse {first}"


def load_pronunciations(channel: str, path=PRONUNCIATIONS) -> dict:
    """Word -> how Eren should say it: the "all" list plus the channel's."""

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    words = dict(data.get("all") or {})
    words.update(data.get(channel) or {})
    return {k: v for k, v in words.items() if k and v and k != v}


def prepare_text(text: str, channel: str = "lost-sheep", words=None) -> str:
    """The script as it should be spoken: no markup or symbols, paragraph
    breaks kept, pronunciation made consistent."""

    text = unicodedata.normalize("NFC", text or "")
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\[[^\]]*\]", "", text)            # [stage directions]
    text = re.sub(r"[*_#`~^|<>]", "", text)           # markdown
    # Emoji and other symbols: unspoken, but still billed.
    text = "".join(ch for ch in text
                   if not unicodedata.category(ch).startswith(("So", "Cs", "Co")))
    text = re.sub(r"\bSts?\.\s+(?=[A-Z])", lambda m: "Saints " if m.group(0).startswith("Sts")
                  else "Saint ", text)
    text = re.sub(r"\bSs\.\s+(?=[A-Z])", "Saints ", text)
    text = re.sub(r"\b(?:c|ca)\.\s?(?=\d)", "around ", text)
    text = _VERSE_RE.sub(_verse, text)
    text = _ROMAN_RE.sub(_regnal, text)
    for word, spoken in (words if words is not None else load_pronunciations(channel)).items():
        text = re.sub(rf"\b{re.escape(word)}\b", spoken, text)
    # Tidy spacing inside paragraphs; a blank line between paragraphs stays.
    paragraphs = [re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", p)).strip()
                  for p in re.split(r"\n\s*\n", text)]
    return "\n\n".join(p for p in paragraphs if p)


def _pack(pieces: list, limit: int, joiner: str) -> list:
    """Greedily join pieces into groups of at most `limit` characters."""

    groups, current = [], ""
    for piece in pieces:
        if current and len(current) + len(joiner) + len(piece) > limit:
            groups.append(current)
            current = piece
        else:
            current = f"{current}{joiner}{piece}" if current else piece
    if current:
        groups.append(current)
    return groups


def split_text(text: str, limit: int) -> list:
    """Parts of at most `limit` characters, cut at paragraph ends where
    possible, else at sentence ends (mid-sentence only for a sentence longer
    than the limit)."""

    units = []
    for paragraph in text.split("\n\n"):
        if len(paragraph) <= limit:
            units.append(paragraph)
            continue
        sentences = []
        for sentence in re.split(r"(?<=[.!?\u201d\"])\s+", paragraph):
            while len(sentence) > limit:
                sentences.append(sentence[:limit])
                sentence = sentence[limit:]
            sentences.append(sentence)
        units += _pack(sentences, limit, " ")
    return [c.strip() for c in _pack(units, limit, "\n\n") if c.strip()]


# ---------- audio ----------

def media_seconds(path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True)
    return float(result.stdout.strip() or 0)


def join_parts(parts: list, out_path: Path, pause: float = PART_PAUSE) -> Path:
    """Join narration parts with a short, natural pause between them."""

    out_path = Path(out_path)
    inputs, graph, order = [], [], ""
    for index, part in enumerate(parts):
        inputs += ["-i", str(part)]
        graph.append(f"[{index}:a]aresample=44100,"
                     f"aformat=sample_fmts=fltp:channel_layouts=mono[p{index}]")
        order += f"[p{index}]"
        if index < len(parts) - 1:
            graph.append(f"anullsrc=r=44100:cl=mono,atrim=duration={pause},"
                         f"aformat=sample_fmts=fltp:channel_layouts=mono[g{index}]")
            order += f"[g{index}]"
    graph.append(f"{order}concat=n={2 * len(parts) - 1}:v=0:a=1[out]")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(graph),
         "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k", str(out_path)],
        check=True)
    return out_path


def narration_problems(path, characters: int) -> list:
    """Hard problems with finished narration. Eren reads about 14-17
    characters a second; far less audio than that means it was cut off."""

    if characters < 100:  # too little text to judge
        return []
    seconds = media_seconds(path)
    if seconds < characters / 30:
        return [f"narration is {seconds:.0f}s for {characters} characters: "
                "the audio looks cut off"]
    if seconds > characters / 5:
        return [f"narration is {seconds:.0f}s for {characters} characters: "
                "too slow or padded with silence"]
    return []


# ---------- ElevenLabs ----------

def elevenlabs_enabled() -> bool:
    return bool((os.getenv("ELEVENLABS_API_KEY") or "").strip())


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


def credit_status(api_key=None, session=None) -> dict | None:
    """{"used", "limit", "left", "resets", "tier"} for the ElevenLabs
    account, or None if the key may not read it."""

    api_key = api_key or (os.getenv("ELEVENLABS_API_KEY") or "").strip()
    if not api_key:
        return None
    if session is None:
        import requests
        session = requests.Session()
    try:
        response = session.get(f"{ELEVENLABS_API_ROOT}/user/subscription",
                               headers={"xi-api-key": api_key}, timeout=30)
        if response.status_code >= 400:
            return None
        data = response.json()
    except Exception:
        return None
    used, limit = int(data.get("character_count") or 0), int(data.get("character_limit") or 0)
    resets = data.get("next_character_count_reset_unix")
    return {"used": used, "limit": limit, "left": max(0, limit - used),
            "tier": data.get("tier") or "", "resets": (
                time.strftime("%Y-%m-%d", time.gmtime(int(resets))) if resets else "")}


def log_credits(note: str = "") -> dict | None:
    from soven.logger import logger

    status = credit_status()
    if status:
        logger.info(f"ElevenLabs credits{note}: {status['used']:,} of {status['limit']:,} "
                    f"used ({status['left']:,} left, {status['tier']} plan, "
                    f"resets {status['resets'] or '?'})")
    else:
        logger.info("ElevenLabs credits: the key can't read the account's usage "
                    "(give it the User read permission to see it in the logs).")
    return status


class ElevenLabsVoice:
    """Eren on ElevenLabs, for every video. The voice is used as designed:
    no pitch change or filtering afterwards."""

    RETRIES = 3

    def __init__(self, channel="lost-sheep", voice_id=None, model=None,
                 api_key=None, session=None, chunk_chars=None, words=None):
        env = ELEVENLABS_DEFAULTS.get(channel, ELEVENLABS_DEFAULTS["lost-sheep"])
        self.channel = channel
        self.voice_id = voice_id or (os.getenv(env) or "").strip() or None
        self.voice_name = (os.getenv("ELEVENLABS_VOICE_NAME") or "").strip() or DEFAULT_VOICE_NAME
        if not self.voice_id and self.voice_name.lower() == DEFAULT_VOICE_NAME.lower():
            self.voice_id = DEFAULT_VOICE_ID  # no search needed for Eren
        self.model = model or os.getenv("ELEVENLABS_MODEL") or DEFAULT_MODEL
        self.api_key = api_key or (os.getenv("ELEVENLABS_API_KEY") or "").strip()
        try:
            size = int(chunk_chars or os.getenv("ELEVENLABS_CHUNK_CHARS") or DEFAULT_CHUNK)
        except ValueError:
            size = DEFAULT_CHUNK
        self.chunk_chars = max(500, min(size, MODEL_LIMIT))
        self.words = words
        self._session = session
        self.characters = 0          # billed this run, all videos
        self.last_characters = 0     # billed for the latest video
        self.out_of_credits = False  # set when ElevenLabs refuses for quota

    @property
    def session(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def _speak(self, text: str, previous_ids: list):
        body = {"text": text, "model_id": self.model, "voice_settings": VOICE_SETTINGS}
        if previous_ids:
            body["previous_request_ids"] = previous_ids[-STITCH_DEPTH:]
        for attempt in range(self.RETRIES):
            response = self.session.post(
                f"{ELEVENLABS_API}/{self.voice_id}",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": self.api_key, "Content-Type": "application/json",
                         "Accept": "audio/mpeg"},
                json=body, timeout=300)
            if response.status_code in (429, 500, 502, 503, 504) and attempt < self.RETRIES - 1:
                time.sleep(5 * (attempt + 1))
                continue
            break
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
                detail = detail.get("message") if isinstance(detail, dict) else detail
            except Exception:
                detail = response.text[:200]
            if "quota" in str(detail).lower() or "credit" in str(detail).lower():
                self.out_of_credits = True
            raise RuntimeError(f"ElevenLabs HTTP {response.status_code}: {detail}")
        if not response.content:
            raise RuntimeError("ElevenLabs returned no audio.")
        headers = getattr(response, "headers", None) or {}
        try:
            cost = int(headers.get("character-cost") or len(text))
        except ValueError:
            cost = len(text)
        return response.content, headers.get("request-id"), cost

    def synthesize(self, text: str, out_path) -> Path:
        from soven.logger import logger

        if not self.api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not set: every video needs Eren's voice.")
        if self.out_of_credits:
            raise RuntimeError(OUT_OF_CREDITS)
        if not self.voice_id:
            self.voice_id = find_elevenlabs_voice(self.voice_name, self.api_key, self.session)
            logger.info(f'ElevenLabs voice "{self.voice_name}" is id {self.voice_id}')

        spoken = prepare_text(text, self.channel, self.words)
        if not spoken:
            raise RuntimeError("Nothing to narrate.")
        chunks = split_text(spoken, self.chunk_chars)

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        parts, request_ids, billed = [], [], 0
        for index, chunk in enumerate(chunks):
            key = hashlib.sha256(f"{self.voice_id}|{self.model}|{VOICE_SETTINGS}|"
                                 f"{index}|{chunk}".encode()).hexdigest()[:16]
            part = out_path.with_name(f"{out_path.stem}.{key}.mp3")
            ids_file = part.with_suffix(".id")
            if part.exists() and part.stat().st_size:  # made earlier in this run
                parts.append(part)
                saved = ids_file.read_text().strip() if ids_file.exists() else ""
                if saved:
                    request_ids.append(saved)
                continue
            audio, request_id, cost = self._speak(chunk, request_ids)
            part.write_bytes(audio)
            if request_id:
                request_ids.append(request_id)
                ids_file.write_text(request_id)
            billed += cost
            parts.append(part)

        if len(parts) == 1:
            out_path.write_bytes(parts[0].read_bytes())
        else:
            join_parts(parts, out_path)

        problems = narration_problems(out_path, len(spoken))
        if problems:
            raise RuntimeError("; ".join(problems))

        self.last_characters = billed
        self.characters += billed
        logger.info(f"Eren narration: {len(spoken):,} characters in {len(chunks)} "
                    f"part(s), {billed:,} credits used now ({self.characters:,} this run), "
                    f"{media_seconds(out_path):.0f}s of audio")
        return out_path


def narrator(channel="lost-sheep"):
    """The channel's voice: Eren on ElevenLabs, for every video."""

    return ElevenLabsVoice(channel=channel)

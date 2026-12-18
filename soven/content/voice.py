"""
SOVEN Voice

Every video on both channels, Shorts and long YouTube videos alike, is
narrated by Eren, on ElevenLabs. Only when ElevenLabs can't narrate a video
(no key, no credits, an outage) does the backup voice (OpenAI text to
speech, the channel's own narrator style) read it instead, so the channel
keeps publishing. Each video records which voice read it ("voice": "eren"
or "backup"), and the run's journal flags every backup video.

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
    4. Word timings come back with the audio (ElevenLabs "with-timestamps";
       for the backup voice, OpenAI transcription matched to the script),
       so the captions appear exactly when each word is said.
    5. The finished narration is checked: audio that is far too short for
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
    SOVEN_BACKUP_VOICE        "openai" (default) or "off" (no backup: a video
                              Eren can't read is not made)
    SOVEN_TTS_MODEL           backup model, default "gpt-4o-mini-tts"
    SOVEN_TTS_VOICE           backup voice, default "cedar"
"""

import base64
import difflib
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
BACKUP_NOTE = ("narrated by the BACKUP voice, not Eren: ElevenLabs failed ({reason}). "
               "Top up ElevenLabs to bring Eren back.")

# The backup narrator's direction, per channel (OpenAI text to speech).
BACKUP_INSTRUCTIONS = {
    "lost-sheep": (
        "Voice: a gentle, warm, masculine narrator for an Orthodox Christian channel, "
        "like a kind priest speaking quietly to one person by candlelight. Tone: soft, "
        "smooth and reassuring, never loud, harsh or dramatic. Pacing: unhurried, with "
        "gentle pauses between sentences and at paragraph breaks. Pronounce names of "
        "saints and biblical places carefully."),
    "averageklips": (
        "Voice: a deep, calm, masculine narrator for a philosophy channel, like a wise "
        "mentor speaking to one person late at night. Tone: grounded, steady and "
        "serious, quietly intense, never shouting, hyped or preachy. Pacing: measured, "
        "with short pauses after key lines and at paragraph breaks. Pronounce the names "
        "of thinkers and places carefully (Epictetus, Seneca, Nietzsche, Musashi)."),
}
BACKUP_LIMIT = 4000  # characters per request (the API allows 4,096)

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


# ---------- word timings (for captions) ----------

def words_from_alignment(alignment: dict | None, offset: float = 0.0) -> list:
    """[[word, start, end], ...] from ElevenLabs' character timings."""

    if not alignment:
        return []
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    words, current, start, end = [], "", 0.0, 0.0
    for char, char_start, char_end in zip(chars, starts, ends):
        if char.isspace():
            if current:
                words.append([current, round(start + offset, 3), round(end + offset, 3)])
            current = ""
            continue
        if not current:
            start = char_start
        current += char
        end = char_end
    if current:
        words.append([current, round(start + offset, 3), round(end + offset, 3)])
    return words


def _plain(word: str) -> str:
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKD", word).lower())


def align_words(script: str, heard: list) -> list:
    """The script's own words, timed by the words a transcription heard
    ([word, start, end]). Words the transcription missed or misspelled get
    times in between their neighbours, so every script word is shown."""

    words = script.split()
    if not words or not heard:
        return []
    timed = [None] * len(words)
    matcher = difflib.SequenceMatcher(a=[_plain(w) for w in words],
                                      b=[_plain(h[0]) for h in heard], autojunk=False)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            _, start, end = heard[block.b + k]
            timed[block.a + k] = [words[block.a + k], start, end]
    if not any(timed):
        return []
    index = 0
    while index < len(words):
        if timed[index]:
            index += 1
            continue
        gap_end = index
        while gap_end < len(words) and not timed[gap_end]:
            gap_end += 1
        left = timed[index - 1][2] if index else heard[0][1]
        right = timed[gap_end][1] if gap_end < len(words) else heard[-1][2]
        right = max(right, left)
        sizes = [len(w) + 1 for w in words[index:gap_end]]
        total, at = sum(sizes), left
        for k, size in enumerate(sizes):
            step = (right - left) * size / total
            timed[index + k] = [words[index + k], round(at, 3), round(at + step, 3)]
            at += step
        index = gap_end
    return timed


def save_words(words: list, out_path) -> Path:
    path = Path(out_path).with_suffix(".words.json")
    path.write_text(json.dumps(words))
    return path


def _alignment_timer(alignment):
    if not alignment:
        return None
    return lambda offset: words_from_alignment(alignment, offset)


def timed_parts(parts: list, timers: list) -> list:
    """Word timings across joined parts: each part's words, moved later by
    the parts (and pauses) before it. A part without timings gives none."""

    words, offset = [], 0.0
    for part, timer in zip(parts, timers):
        if timer is None:
            return []
        words += timer(offset)
        offset += media_seconds(part) + (PART_PAUSE if len(parts) > 1 else 0)
    return words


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
        self.last_spoken = ""        # the text as read aloud, latest video
        self.last_words = []         # [[word, start, end], ...], latest video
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
                f"{ELEVENLABS_API}/{self.voice_id}/with-timestamps",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": self.api_key, "Content-Type": "application/json",
                         "Accept": "application/json"},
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
        # The audio comes with each character's timing, for the captions.
        try:
            body = response.json()
        except Exception:
            body = None
        if isinstance(body, dict) and body.get("audio_base64"):
            audio = base64.b64decode(body["audio_base64"])
            alignment = body.get("alignment") or body.get("normalized_alignment")
        else:
            audio, alignment = response.content, None
        if not audio:
            raise RuntimeError("ElevenLabs returned no audio.")
        headers = getattr(response, "headers", None) or {}
        try:
            cost = int(headers.get("character-cost") or len(text))
        except ValueError:
            cost = len(text)
        return audio, headers.get("request-id"), cost, alignment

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
        parts, request_ids, billed, alignments = [], [], 0, []
        for index, chunk in enumerate(chunks):
            key = hashlib.sha256(f"{self.voice_id}|{self.model}|{VOICE_SETTINGS}|"
                                 f"{index}|{chunk}".encode()).hexdigest()[:16]
            part = out_path.with_name(f"{out_path.stem}.{key}.mp3")
            ids_file = part.with_suffix(".id")
            timing_file = part.with_suffix(".timing.json")
            if part.exists() and part.stat().st_size:  # made earlier in this run
                parts.append(part)
                alignments.append(json.loads(timing_file.read_text())
                                  if timing_file.exists() else None)
                saved = ids_file.read_text().strip() if ids_file.exists() else ""
                if saved:
                    request_ids.append(saved)
                continue
            audio, request_id, cost, alignment = self._speak(chunk, request_ids)
            part.write_bytes(audio)
            if alignment:
                timing_file.write_text(json.dumps(alignment))
            alignments.append(alignment)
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

        self.last_spoken = spoken
        self.last_words = timed_parts(parts, [_alignment_timer(a) for a in alignments])
        if self.last_words:
            save_words(self.last_words, out_path)
        self.last_characters = billed
        self.characters += billed
        logger.info(f"Eren narration: {len(spoken):,} characters in {len(chunks)} "
                    f"part(s), {billed:,} credits used now ({self.characters:,} this run), "
                    f"{media_seconds(out_path):.0f}s of audio")
        return out_path


class OpenAIVoice:
    """The backup narrator: OpenAI text to speech, directed to match the
    channel's style. The same text preparation as Eren (pronunciation,
    paragraph pauses), so names are read the same way."""

    def __init__(self, channel="lost-sheep", client=None, model=None, voice=None):
        self.channel = channel
        self.model = model or os.getenv("SOVEN_TTS_MODEL") or "gpt-4o-mini-tts"
        self.voice = voice or os.getenv("SOVEN_TTS_VOICE") or "cedar"
        self.instructions = BACKUP_INSTRUCTIONS.get(channel, BACKUP_INSTRUCTIONS["lost-sheep"])
        self._client = client
        self.last_spoken = ""
        self.last_words = []

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            from soven.settings import settings

            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is needed for the backup voice.")
            self._client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=180.0)
        return self._client

    def synthesize(self, text: str, out_path) -> Path:
        spoken = prepare_text(text, self.channel)
        if not spoken:
            raise RuntimeError("Nothing to narrate.")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        parts, chunks = [], split_text(spoken, BACKUP_LIMIT)
        for index, chunk in enumerate(chunks):
            part = out_path.with_name(f"{out_path.stem}.backup{index}.mp3")
            response = self.client.audio.speech.create(
                model=self.model, voice=self.voice, input=chunk,
                instructions=self.instructions, response_format="mp3")
            part.write_bytes(response.content)
            parts.append(part)
        if len(parts) == 1:
            out_path.write_bytes(parts[0].read_bytes())
        else:
            join_parts(parts, out_path)
        problems = narration_problems(out_path, len(spoken))
        if problems:
            raise RuntimeError("; ".join(problems))
        self.last_spoken = spoken
        self.last_words = timed_parts(parts, [self._timer(p, c) for p, c in zip(parts, chunks)])
        if self.last_words:
            save_words(self.last_words, out_path)
        return out_path

    def _timer(self, part, chunk):
        """This part's script words, timed by an OpenAI transcription. None
        if the transcription fails (the captions are then spread evenly)."""

        from soven.logger import logger

        try:
            with open(part, "rb") as audio:
                result = self.client.audio.transcriptions.create(
                    model="whisper-1", file=audio, response_format="verbose_json",
                    timestamp_granularities=["word"])
            heard = [[getattr(w, "word", ""), float(w.start), float(w.end)]
                     for w in (getattr(result, "words", None) or [])]
            timed = align_words(chunk, heard)
        except Exception as error:
            logger.warning(f"Backup voice word timings failed ({error}); "
                           "captions will be spread evenly.")
            return None
        if not timed:
            return None
        return lambda offset: [[w, round(a + offset, 3), round(b + offset, 3)]
                               for w, a, b in timed]


class Narrator:
    """Eren first, always. The backup reads a video only when Eren fails,
    and once ElevenLabs says the credits are gone, Eren isn't asked again
    this run (no wasted calls)."""

    def __init__(self, eren, backup=None):
        self.eren, self.backup = eren, backup
        self.last_voice = ""          # "eren" or "backup", for the latest video
        self.last_backup_reason = ""
        self.backup_videos = 0

    @property
    def characters(self):
        return self.eren.characters

    @property
    def _last(self):
        return self.backup if self.last_voice == "backup" else self.eren

    @property
    def last_spoken(self) -> str:
        return getattr(self._last, "last_spoken", "")

    @property
    def last_words(self) -> list:
        return getattr(self._last, "last_words", []) or []

    @property
    def last_characters(self):
        return self.eren.last_characters if self.last_voice == "eren" else 0

    @property
    def out_of_credits(self) -> bool:
        """True only when nothing can narrate: Eren is out and no backup."""

        return self.eren.out_of_credits and self.backup is None

    def synthesize(self, text: str, out_path) -> Path:
        from soven.logger import logger

        reason = ""
        if self.eren.out_of_credits:
            reason = OUT_OF_CREDITS
        else:
            try:
                result = self.eren.synthesize(text, out_path)
                self.last_voice, self.last_backup_reason = "eren", ""
                return result
            except Exception as error:
                reason = str(error)
        if self.backup is None:
            raise RuntimeError(reason)
        logger.warning(f"Eren could not narrate ({reason[:200]}); using the backup voice.")
        try:
            result = self.backup.synthesize(text, out_path)
        except Exception as error:
            raise RuntimeError(f"Eren failed ({reason[:200]}) and so did the backup "
                               f"voice ({error})") from error
        self.last_voice, self.last_backup_reason = "backup", reason[:200]
        self.backup_videos += 1
        return result


def backup_enabled() -> bool:
    return (os.getenv("SOVEN_BACKUP_VOICE") or "openai").strip().lower() not in (
        "off", "none", "0", "false", "no")


def narrator(channel="lost-sheep"):
    """The channel's voice: Eren on ElevenLabs, with the backup voice for
    when ElevenLabs can't narrate (unless SOVEN_BACKUP_VOICE is "off")."""

    return Narrator(ElevenLabsVoice(channel=channel),
                    OpenAIVoice(channel=channel) if backup_enabled() else None)

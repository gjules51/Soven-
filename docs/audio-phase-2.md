# Audio phase 2 (branch `claude/audio-phase-2`, not merged)

## Added (all run by hand)
- `python -m soven.learning.audio_report`: avg view duration, % viewed, likes,
  shares and subscribers gained by mood, style, track, art, length and category.
  Mood is the chosen track's mood.
- `python tools/measure_music.py`: loudness measurements (`music-check.md`).
- `python -m soven.content.handoff`: voice-only video and sheet for one sound.
  It needs the video's picture, narration audio and script file.

Nothing in the production or publishing code changed.

## Limit of the handoff
The daily run does not keep the narration or picture of a video, so a voice-only
copy of a scheduled video can't be made afterwards. Keeping those files needs a
small change to the daily run (not made).

## Trend research trial, 2026-12-28
One run, Sonnet, 3 searches: US$0.119 (cap US$0.50). Results in
`stats/research/audio-trends.jsonl`. The pages were not independently checked.
None is shown to be Christian; "Paint It Black" is old, not rising.

## Licensing
- Tier: not confirmed, the key lacks `user_read`. The ~125k credit limit and the
  limit of 2 music requests point to Creator (121k credits on the price page).
- Music Terms (9 Oct 2026): Creator allows online commercial use without credit,
  is "For Individual Use Only", and tracks keep the plan they were made under.
- Section 4.2 bans contributing Output to a "Music Library": a collection made
  available to third parties to use or download. The repository is public and
  holds the five files. It is not offered as a library and grants no licence, but
  anyone can download them. Ask ElevenLabs, or move the files somewhere private.
  Deleting them now would not remove them from Git history.

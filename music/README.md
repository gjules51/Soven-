# Background music

Put royalty-free music files here (.mp3, .m4a, .wav, .ogg). SOVEN plays
one quietly under the narration of each video, and dips it while the
narrator speaks. With no files here, videos have no music.

- Each video always gets the same track; the day's videos get different
  tracks when there are enough files.
- If a track needs attribution, add a .txt file with the same name
  (e.g. `Peaceful Hymn.mp3` + `Peaceful Hymn.txt`) containing the credit
  line. It is added to the video description.
- Effect: `SOVEN_MUSIC_EFFECT` = `heavenly` (default, slowed + cathedral
  reverb, like "slowed + reverb" organ edits) or `none`.
- Loudness: GitHub variable `SOVEN_MUSIC_VOLUME` (default 0.12;
  0 = off, 0.2 = louder).

Only use music you are allowed to use on YouTube, e.g. the YouTube Audio
Library (studio.youtube.com > Audio library).

## Ambient tracks

The "Ambient - ..." files were made with ElevenLabs Music for Lost Sheep
(looped once, so they outlast a Short). They play without the effect above.

## Choosing by mood

`catalog.json` lists each track's mood, source and licence per platform. A
video gets a track matching its script's mood; anything not listed still
plays in the old rotation. Add an entry when you add a track.

## Free tracks already picked

`tracks.txt` lists free Orthodox choir recordings (plus one Bach organ
piece) from Wikimedia Commons, all CC0 or public domain. To download them
into this folder, open the repo's **Actions** tab, choose **Fetch music**,
and press **Run workflow**. To remove a track, delete its file and its line.

## Finding more free music (Openverse)

Open **Actions**, choose **Find music (Openverse)**, type what you want
(e.g. `calm piano`, `ambient strings`, `choir chant`), pick the channel,
and press **Run workflow**. It searches Openverse for CC0, public domain
and CC BY music only (no NC / ND / SA, so it's safe on a monetized
channel), adds the tracks to that channel's `tracks.txt`, downloads them
and commits them. CC BY tracks get their credit `.txt` automatically.

From a computer: `python tools/find_music.py "calm piano" --channel averageklips --dry-run`

# Audio upgrade: report (2026-12-28)

Status: phase 1 is built on `claude/lost-sheep-growth`. It is not on `main`.

## 1. What handled audio before
`soven/content/music.py` rotated through the files in `music/` by date and slot,
ignoring the script. One video file, with one track, goes to every platform.
The rotation is still there as the fallback.

## 2. What changes
| Requirement | State |
|---|---|
| Database with licence per platform (`music/catalog.json`) | Built, tested |
| Matching music to the script's mood | Built, tested with stand-ins |
| Fallback to the old rotation | Built, tested |
| Trend log with date and source page, searchable | Built, tested with a stand-in search |
| Trend research against the live web | Built, never run for real |
| Daily scheduled research | Not built (costs money; needs a yes) |
| Trending songs attached automatically | Not built (see 4) |
| Separate audio for each platform | Not built: needs one video file per platform |

Moods were assigned from track titles and generation prompts, not by listening.

## 3. How trend research works
`python -m soven.content.audio research` asks Claude to search the web and keeps
only entries naming a page the search returned, in
`stats/research/audio-trends.jsonl`. It does not check that the page really says
what is quoted, so read the link before acting. "Rising" is that page's claim.
No popularity numbers are collected.

## 4. Licensing
- A trending song mixed into the file is not licensed by it being popular. It
  risks claims, muting or removal. SOVEN never does this.
- Sounds added inside an app are licensed for that app only.
- TikTok: Buffer says trending sounds can't be auto-published; you finish the
  post in the app (https://buffer.com/tiktok). TikTok's own reference lists a
  field for Commercial Music Library tracks
  (https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post);
  SOVEN has no access to it today.
- Instagram: Meta documents an Audio API that attaches library audio
  (https://developers.facebook.com/documentation/instagram-platform/content-publishing/audio-api).
  It needs a direct Meta connection; whether Buffer can do it for this account
  is unchecked.
- YouTube: no way found to add a Shorts library sound to an API upload.
- These come from search summaries of those pages; confirm before relying on them.

Current tracks: the chants and Bach are recorded in `music/tracks.txt` as CC0 or
public domain (not re-checked today; automated claims can still happen). The five
ambient tracks rest on the ElevenLabs plan's commercial terms: please confirm.

## 5. Expected costs (estimates, not quotes)
- Mood matching: nothing extra.
- Daily research: about US$5-15 a month of Anthropic credit (search fee plus
  tokens). Check the first real run in the usage log.
- Adding sounds by hand in the apps: free, a few minutes a day.

## 6. Test results
Full test suite on 2026-12-28: 500 passed, 2 skipped; live research and a live mood choice are untested.

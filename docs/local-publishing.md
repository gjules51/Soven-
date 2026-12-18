# Local-first publishing (MacBook)

SOVEN publishes from your Mac. GitHub only keeps the code and a backup of
`stats/`: no publishing jobs and no credentials.

```
MacBook                                                   GitHub (private)
launchd ── python -m soven.local run <job>                code + stats backup
              ├ settings: config/soven.env (+ soven.local.env)
              ├ credentials: macOS Keychain, per step, this run only
              ├ logs: ~/Library/Logs/SOVEN (credentials hidden)
              └ after the run: commit stats/ ──────────────► git push
```

## Where SOVEN publishes (unchanged by this move)

| Channel | YouTube | TikTok | Instagram |
|---|---|---|---|
| **Lost Sheep Vision** (`lost-sheep`, job `daily-content`) | direct API, `YOUTUBE_REFRESH_TOKEN`, scheduled with publishAt | **Buffer** (`BUFFER_API_KEY`) | **Buffer** (`BUFFER_API_KEY`), Reel shared to feed |
| **YourDailyMindEater** (`averageklips`, job `averageklips`) | direct API, `CLIPS_YOUTUBE_REFRESH_TOKEN` | **Buffer** (`BUFFER_CLIPS_API_KEY`) | **Buffer** (`BUFFER_CLIPS_API_KEY`) |

Buffer stays the route for TikTok and Instagram. Each Short is uploaded to
Buffer once and posted to every connected channel with the same caption
(title + up to 8 hashtags), marked AI-generated, as a Reel shared to the
feed on Instagram, and scheduled for the same go-live time as its YouTube
upload. Buffer holds the queue, so the Mac only has to be awake for the
daily run. One destination failing never stops the others. The mapping is
in `soven/local/channels.py`; `tests/test_local_buffer.py` checks it
against the publishing code. Direct TikTok (`TIKTOK_*`) is only a fallback
for when Buffer has no TikTok channel. Direct Instagram publishing is a
possible future enhancement and is not part of this setup.

## Jobs

| Job | Was | When (UTC) | Credentials it gets |
|---|---|---|---|
| `daily-review` | daily-review.yml | 04:37 | Buffer, YouTube API key, Anthropic; **read-only** stats logins |
| `daily-content` (Lost Sheep) | daily-content.yml | 09:17 | production keys, Lost Sheep YouTube + TikTok publishing, Buffer |
| `averageklips` | averageklips.yml | 10:41 | production keys, Averageklips YouTube publishing, its Buffer |
| `buffer-status`, `fetch-music`, `find-music` | same names | manual | as their workflows |

Each step gets exactly what its workflow step got (checked by
`tests/test_local_jobs.py`); every other credential is blank for it.

## 1. Prepare the Mac (once)

- FileVault on, a screen-lock password, Time Machine on.
- System Settings › Battery › Power Adapter: *Prevent automatic sleeping when
  the display is off*. Keep it plugged in. If it's asleep at a job's time,
  launchd runs the job when it wakes; a publishing run more than 2 hours
  late posts nothing and notifies you. If it's off, that day's run is skipped.
- Install the tools:

```bash
brew install python@3.12 ffmpeg git gh
```

```bash
brew install --cask font-dejavu
```

- Get the code and a virtual environment:

```bash
git clone https://github.com/gjules51/Soven-.git ~/SOVEN && cd ~/SOVEN
```

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Run every command below from `~/SOVEN` with `.venv/bin/python`.

## 2. Settings

Copy each value from GitHub › Settings › Secrets and variables › Actions ›
**Variables** into `config/soven.env` (blank = not set, as before).
Machine-only switches go in `config/soven.local.env` (not committed):

```
SOVEN_LOCAL_PUBLISHING=0
SOVEN_GIT_PUSH=1
```

## 3. Credentials → Keychain

GitHub never shows stored secrets, so take each key from its provider (issue
a fresh one where you can). Each command asks for the value hidden:

```bash
.venv/bin/python -m soven.local set ANTHROPIC_API_KEY
```

Repeat for: `OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`,
`OPENVERSE_TOKEN`, `YOUTUBE_API_KEY`, `BUFFER_API_KEY`, `BUFFER_CLIPS_API_KEY`,
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `CLIPS_YOUTUBE_CLIENT_ID`,
`CLIPS_YOUTUBE_CLIENT_SECRET`, `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`.

Then sign each login in (browser; the token goes straight to the Keychain):

```bash
.venv/bin/python -m soven.local connect youtube --channel lost-sheep --access publishing
```

```bash
.venv/bin/python -m soven.local connect youtube --channel lost-sheep --access stats
```

```bash
.venv/bin/python -m soven.local connect youtube --channel averageklips --access publishing
```

```bash
.venv/bin/python -m soven.local connect youtube --channel averageklips --access stats
```

```bash
.venv/bin/python -m soven.local connect tiktok
```

The first time a job reads the Keychain, macOS asks to allow it: choose
**Always Allow** for the `.venv` Python. Check what's stored (values never shown):

```bash
.venv/bin/python -m soven.local status
```

It also warns about plaintext leftovers (`.env` credentials,
`youtube_token*.json`, `client_secret*.json`): delete those once Keychain works.

## 4. Verify before retiring GitHub publishing

```bash
.venv/bin/python -m soven.local preflight
```

`preflight` reads only the Keychain: it fails if either channel's Buffer key
or YouTube login is missing, or if a credential is still in plaintext.

```bash
.venv/bin/python -m soven.local verify
```

`verify` runs preflight, then signs in everywhere without posting. For each
Buffer account it requires an Instagram **and** a TikTok channel that is
connected, unlocked, listed in that account's services setting, and whose
queue isn't paused. Each check gets only its own account's key.

```bash
.venv/bin/python -m soven.local test-publish youtube --channel lost-sheep
```

```bash
.venv/bin/python -m soven.local test-publish youtube --channel averageklips
```

```bash
.venv/bin/python -m soven.local test-publish tiktok
```

YouTube test videos are private and deleted automatically. `test-publish
tiktok` is optional: it tests only the direct fallback (an "only me" post you
delete in the app); everyday TikTok posting goes through Buffer. Buffer is
never test-posted, because its posts are public: the first real run on
cutover day is its publishing test. Then build without posting:

```bash
.venv/bin/python -m soven.local run daily-content --build
```

```bash
.venv/bin/python -m soven.local run averageklips --mode build
```

```bash
.venv/bin/python -m soven.local run daily-review
```

## Safeguards against duplicate or off-schedule posts

A publishing run refuses (posts nothing, shows a notification) when:

- `SOVEN_LOCAL_PUBLISHING` is off and `--allow-publish` wasn't given;
- it can't fast-forward from GitHub (or `--no-sync` was used): today's stats
  history is what tells a channel how many posts it already made today;
- the channel's GitHub workflow still exists and its pause variable
  (`SOVEN_CONTENT_PAUSED` / `AVERAGEKLIPS_PAUSED`) isn't `1` on GitHub, read
  with your own `gh` login. A manual run may pass `--confirm-github-paused`;
  a scheduled run may not;
- a scheduled run starts more than 2 hours late (Mac asleep or off): its
  go-live times would have passed, and past slots post immediately, so it
  would publish the whole day at once. Run it by hand if you want them.

Nothing in SOVEN can delete, edit or pause Buffer posts or disconnect a
Buffer channel (only `createPost` exists; a test enforces it), so queued
Buffer posts and scheduled YouTube videos keep going out during the move.

## 5. Cutover (one day, in this order)

1. After GitHub's runs for the day (09:17 and 10:41 UTC) have finished, set
   the GitHub variables `SOVEN_CONTENT_PAUSED=1` and `AVERAGEKLIPS_PAUSED=1`.
   That stops new runs only: posts already queued in Buffer and videos
   scheduled on YouTube still go out.
2. The next day, run it by hand:

```bash
.venv/bin/python -m soven.local run daily-content --allow-publish
```

```bash
.venv/bin/python -m soven.local run averageklips --allow-publish
```

3. Check both YouTube channels, both TikTok and both Instagram accounts, and
   that Buffer shows the posts as sent:

```bash
.venv/bin/python -m soven.local run buffer-status --post-ids stats
```

```bash
.venv/bin/python -m soven.local run buffer-status --post-ids stats --account clips
```

4. Set `SOVEN_LOCAL_PUBLISHING=1` in `config/soven.local.env`, then schedule:

```bash
.venv/bin/python -m soven.local launchd install
```

5. Retire the GitHub workflows and delete every GitHub Actions secret and
   variable (separate pull request), then make the repository private.

`launchd status` shows the schedule; after a daylight-saving change it tells
you to run `launchd install` again.

## Rollback

Stop the Mac first, then hand back to GitHub (until the workflows are
retired, they still work with the secrets stored there):

```bash
.venv/bin/python -m soven.local launchd uninstall
```

| Destination | After rollback |
|---|---|
| Both YouTube channels | Unpause the GitHub variables; GitHub uploads again. Videos already scheduled stay scheduled. |
| TikTok and Instagram, both channels | Nothing to undo: it's the same Buffer accounts and queues either way. Posts queued by the Mac go out as planned. |
| Stats and learning | Both sides commit to the same `stats/` history; GitHub picks up where the Mac stopped. |
| Credentials | Keychain entries can stay; they're unused while the Mac isn't scheduled. |

Don't run both: unpause GitHub only after `launchd uninstall`.

## Logs and alerts

- Logs: `~/Library/Logs/SOVEN/<job>_<time>.log` (mode 600, credentials shown as `[NAME]`).
- A failed job or a learning-review alert shows a macOS notification
  (it used to open a GitHub issue).

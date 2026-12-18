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
  launchd runs the job when it wakes; if it's off, that day's run is skipped.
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
.venv/bin/python -m soven.local verify
```

```bash
.venv/bin/python -m soven.local test-publish youtube --channel lost-sheep
```

```bash
.venv/bin/python -m soven.local test-publish youtube --channel averageklips
```

```bash
.venv/bin/python -m soven.local test-publish tiktok
```

YouTube test videos are private and deleted automatically. The TikTok one is
"only me": delete it in the app. Then build without posting:

```bash
.venv/bin/python -m soven.local run daily-content --build
```

```bash
.venv/bin/python -m soven.local run averageklips --mode build
```

```bash
.venv/bin/python -m soven.local run daily-review
```

`run` refuses to publish while `SOVEN_LOCAL_PUBLISHING=0`, so the Mac and
GitHub never post the same day by accident.

## 5. Cutover (one day, in this order)

1. On GitHub set the variables `SOVEN_CONTENT_PAUSED=1` and `AVERAGEKLIPS_PAUSED=1`
   (or disable the workflows) so GitHub posts nothing.
2. Run one real day by hand:

```bash
.venv/bin/python -m soven.local run daily-content --allow-publish
```

```bash
.venv/bin/python -m soven.local run averageklips --allow-publish
```

3. Check both YouTube channels, TikTok and Buffer, and `stats/ops/*.md`.
4. Set `SOVEN_LOCAL_PUBLISHING=1` in `config/soven.local.env`, then schedule:

```bash
.venv/bin/python -m soven.local launchd install
```

5. Retire the GitHub workflows and delete every GitHub Actions secret and
   variable (separate pull request), then make the repository private.

`launchd status` shows the schedule; after a daylight-saving change it tells
you to run `launchd install` again.

## Rollback

```bash
.venv/bin/python -m soven.local launchd uninstall
```

Then unpause the GitHub workflows (until they're retired, they still work
with the secrets stored there).

## Logs and alerts

- Logs: `~/Library/Logs/SOVEN/<job>_<time>.log` (mode 600, credentials shown as `[NAME]`).
- A failed job or a learning-review alert shows a macOS notification
  (it used to open a GitHub issue).

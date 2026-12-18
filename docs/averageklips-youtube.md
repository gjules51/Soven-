# More Averageklips Shorts: direct YouTube uploads

Buffer posts only 3 YouTube Shorts a day. With these three credentials (in the
Mac's Keychain, see docs/local-publishing.md),
every Averageklips video is uploaded straight to its YouTube channel
(scheduled to go live through the day) and Buffer posts only to TikTok and
Instagram:

    CLIPS_YOUTUBE_CLIENT_ID
    CLIPS_YOUTUBE_CLIENT_SECRET
    CLIPS_YOUTUBE_REFRESH_TOKEN

## 1. Client ID and secret (Google Cloud)

1. In https://console.cloud.google.com, create or choose the project and
   enable **YouTube Data API v3**.
2. On the **OAuth consent screen**, click **Publish app**. In Testing mode,
   the login stops working after 7 days.
3. Go to **Credentials → Create OAuth client ID**.
   - **Desktop app** is simplest.
   - For **Web application**, add `http://localhost` under **Authorized
     redirect URIs**.
4. Store the Client ID and Client secret on the Mac:
   `python -m soven.local set CLIPS_YOUTUBE_CLIENT_ID`, then the same for
   `CLIPS_YOUTUBE_CLIENT_SECRET`.

YouTube's default API quota covers at least 6 uploads a day per project, more
than the channel's 5 (change with the AVERAGEKLIPS_DAILY_CAPS variable,
e.g. youtube=8, after raising the quota).

## 2. Refresh token (on the Mac)

    python -m soven.local connect youtube --channel averageklips --access publishing

Open the link it shows, sign in with the Google account that has the
**Averageklips** channel and pick that channel (if Google says the app isn't
verified: **Advanced → Go to … (unsafe) → Continue**). The browser ends on a
`localhost` page that won't load; copy the whole address and paste it (the
input is hidden). The token goes to the Keychain as
`CLIPS_YOUTUBE_REFRESH_TOKEN` and is never shown. For the read-only stats
login, run it again with `--access stats`.

## After that

- The next Averageklips run checks the login.
- Uploads show up as "youtube" results in `stats/ops/averageklips.md`
  and in the run log (~/Library/Logs/SOVEN).
- When the day's quota runs out, direct uploads stop until the next day.
  TikTok and Instagram keep posting.

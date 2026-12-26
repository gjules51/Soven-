# More Averageklips Shorts: direct YouTube uploads

Buffer posts only 3 YouTube Shorts a day. With these three GitHub secrets,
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
4. Put the Client ID and Client secret in the GitHub secrets
   `CLIPS_YOUTUBE_CLIENT_ID` and `CLIPS_YOUTUBE_CLIENT_SECRET`.

YouTube's default API quota covers at least 6 uploads a day per project, more
than the channel's 5 (change with the AVERAGEKLIPS_DAILY_CAPS variable,
e.g. youtube=8, after raising the quota).

## 2. Refresh token (on your own computer)

1. Put `CLIPS_YOUTUBE_CLIENT_ID` and `CLIPS_YOUTUBE_CLIENT_SECRET` in the
   `.env` file in the SOVEN folder.
2. Run `python get_youtube_token.py --clips`. The browser opens.
3. Sign in with the Google account that has the **Averageklips** channel,
   and pick that channel.
   - If you see "Google hasn't verified this app", click **Advanced → Go to
     … (unsafe) → Continue**.
4. The token is saved in `.env` as `CLIPS_YOUTUBE_REFRESH_TOKEN` and never
   shown. Copy it from there into the GitHub secret of the same name.

For the read-only stats login, add `--stats`; it is saved as
`CLIPS_YOUTUBE_STATS_REFRESH_TOKEN`. Tokens are never made on GitHub:
downloads of a public repository are open to everyone who is signed in.

## After that

- The next Averageklips run checks the login.
- Uploads show up as "youtube" results in `stats/ops/averageklips.md`
  and in the Actions log.
- When the day's quota runs out, direct uploads stop until the next day.
  TikTok and Instagram keep posting.

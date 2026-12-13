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

## 2. Refresh token (GitHub, no terminal)

1. **Actions → Connect YouTube → Run workflow.** Channel: `averageklips`.
   Leave the code empty and run it.
2. When it finishes, open the run and download **youtube-sign-in-link**.
   Open the link inside.
3. Sign in with the Google account that has the **Averageklips** channel,
   and pick that channel.
   - If you see "Google hasn't verified this app", click **Advanced → Go to
     … (unsafe) → Continue**.
4. The browser ends on a `localhost` page that won't load. That's expected.
   Copy the **whole address** from the address bar.
5. Within a few minutes, run **Connect YouTube** again. Channel:
   `averageklips`. Paste the address in the code box and run it.
6. Download **youtube-refresh-token**. Put what's inside in the secret
   `CLIPS_YOUTUBE_REFRESH_TOKEN`.

Both downloads are deleted after 1 day, and nothing secret is printed in
the logs.

## After that

- The next Averageklips run checks the login.
- Uploads show up as "youtube" results in `stats/ops/averageklips.md`
  and in the Actions log.
- When the day's quota runs out, direct uploads stop until the next day.
  TikTok and Instagram keep posting.

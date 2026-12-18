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

## 2. Refresh token (on your computer)

Tokens are made on your own computer, not in GitHub Actions: this repository
is public, and anyone signed in to GitHub can download a workflow run's
files.

1. In your local checkout's `.env`, set `CLIPS_YOUTUBE_CLIENT_ID` and
   `CLIPS_YOUTUBE_CLIENT_SECRET` (the same values as the GitHub secrets).
2. Install the GitHub CLI and sign in once: `gh auth login`.
3. Run:

       python get_youtube_token.py --channel averageklips --access publishing

4. Open the link it shows, sign in with the Google account that has the
   **Averageklips** channel, and pick that channel.
   - If you see "Google hasn't verified this app", click **Advanced → Go to
     … (unsafe) → Continue**.
5. The browser ends on a `localhost` page that won't load. That's expected.
   Copy the **whole address** and paste it into the script (the input is
   hidden).
6. The script stores the token as the `CLIPS_YOUTUBE_REFRESH_TOKEN` secret
   and never displays it. For the read-only stats login, run it again with
   `--access stats` (secret `CLIPS_YOUTUBE_STATS_REFRESH_TOKEN`).

Use `--save env` to write the token to `.env` (mode 600) in place of GitHub.

## After that

- The next Averageklips run checks the login.
- Uploads show up as "youtube" results in `stats/ops/averageklips.md`
  and in the Actions log.
- When the day's quota runs out, direct uploads stop until the next day.
  TikTok and Instagram keep posting.

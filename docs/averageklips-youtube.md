# More Averageklips Shorts: direct YouTube uploads

Buffer posts only 3 YouTube Shorts a day. With these three GitHub secrets,
every clip after those 3 is uploaded straight to the Averageklips YouTube
channel, at the same go-live time as on TikTok and Instagram:

    CLIPS_YOUTUBE_CLIENT_ID
    CLIPS_YOUTUBE_CLIENT_SECRET
    CLIPS_YOUTUBE_REFRESH_TOKEN

You can get all three in the browser, with no terminal, using the Google
Cloud project you already use for Lost Sheep. It takes about 5 minutes.

## 1. Make a sign-in key (Google Cloud)

1. Open https://console.cloud.google.com and pick the project Lost Sheep uses
   (top bar).
2. Go to **APIs & Services → Credentials → + Create credentials → OAuth
   client ID**.
3. Application type: **Web application**. Name: `Averageklips`.
4. Under **Authorized redirect URIs**, add:
   `https://developers.google.com/oauthplayground`
5. Click **Create**. Copy the **Client ID** and **Client secret**. These are
   `CLIPS_YOUTUBE_CLIENT_ID` and `CLIPS_YOUTUBE_CLIENT_SECRET`.
6. Open **APIs & Services → OAuth consent screen** (also called "Audience").
   - If it says **Testing**, either click **Publish app**, or add the
     Averageklips Google account under **Test users**.
   - In Testing mode, Google stops the login after 7 days, so publishing is
     better.

## 2. Sign in as Averageklips (OAuth Playground)

1. Open https://developers.google.com/oauthplayground
2. Click the **gear icon** (top right), tick **Use your own OAuth
   credentials**, and paste the Client ID and Client secret from step 1.
3. In the box on the left (**Input your own scopes**), paste:
   `https://www.googleapis.com/auth/youtube.upload`
   then click **Authorize APIs**.
4. Sign in with the Google account that owns the **Averageklips** channel.
   - If it asks which channel, pick **Averageklips**, not Lost Sheep.
   - If you see "Google hasn't verified this app", click **Advanced → Go to
     ... (unsafe)**. It's your own app.
5. Click **Exchange authorization code for tokens**. Copy the **Refresh
   token**. That is `CLIPS_YOUTUBE_REFRESH_TOKEN`.

## 3. Put the keys in GitHub

On the repository, go to **Settings → Secrets and variables → Actions → New
repository secret**. Add all three:

| Name | Value |
|---|---|
| `CLIPS_YOUTUBE_CLIENT_ID` | Client ID from step 1 |
| `CLIPS_YOUTUBE_CLIENT_SECRET` | Client secret from step 1 |
| `CLIPS_YOUTUBE_REFRESH_TOKEN` | Refresh token from step 2 |

That's it. The next Streamer clips run checks the login. A run's log
(`stats/ops/averageklips.md`, and the "direct" lines in the Actions log)
shows each direct upload.

## How many

- YouTube gives each Google Cloud project about 6 uploads a day.
- That quota resets at midnight Pacific (08:00 UTC).
- **Same project as Lost Sheep:** Lost Sheep uploads first each day (09:17
  UTC), and Averageklips gets what's left. That's about 1 to 3 more Shorts
  on top of Buffer's 3, and Lost Sheep is never starved.
- **More:** create a separate Google Cloud project for step 1 instead, and
  turn on **YouTube Data API v3** in it. Averageklips then gets its own 6 a
  day, so about 9 Shorts in total.
- When the quota runs out, Averageklips stops uploading directly for the day
  and tries again the next day. TikTok and Instagram keep posting.

# Gameplay for split-screen clips

Every streamer clip is shown on the top half of the screen with moving
footage on the bottom half, muted, to keep viewers watching. Gaming clips
are shown whole (HUD and facecam visible); talking clips fill the top half.

**With this folder empty**, SOVEN uses free Pexels videos instead
(kinetic sand, slime, paint mixing, first-person driving, drone flights...).
They are free to use and edit, no credit needed. Nothing to do.

**To use real game footage** (Minecraft parkour, racing, Subway-runner
style games), put video files here (.mp4, .mov, .mkv, .webm). They are used
instead of Pexels; each clip gets a different file and a different start
point.

- Each file under 100 MB (GitHub's limit). The Add gameplay workflow
  takes care of this: it keeps the centre of the picture at exactly the
  size of the bottom half (1080x960, full sharpness) in 2-minute pieces,
  up to 20 minutes. Send it 1080p or 4K for the sharpest result.
  Footage added is kept for good: adding more under the same name adds
  new pieces after the old ones. To remove a piece, delete its file here.
- No game music or voice needed; the footage is muted anyway.
- Only footage you're allowed to use: footage you or a friend recorded, or
  footage you paid someone to record for you (e.g. a Fiverr gig: "record 30
  minutes of Minecraft parkour / GTA driving gameplay, no HUD, no music,
  I own the footage"). Minecraft, GTA and most games allow posting your
  own gameplay.
- Avoid downloading other people's "parkour gameplay" videos from YouTube
  or TikTok: that's their content and can get the account a strike.

Turn the split screen off or on for every clip with the GitHub variable
`CLIPS_SPLIT` (`always` (default), `auto` = talking clips only, `never`).

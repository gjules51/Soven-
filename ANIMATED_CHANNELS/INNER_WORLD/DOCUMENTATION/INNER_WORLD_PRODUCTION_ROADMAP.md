# INNER WORLD — Production Roadmap

From documents to a running channel, at $0 extra to start.
Phase 1 (this phase) ends with documentation and three pilot blueprints.
Nothing after Phase 1 starts without approval.

---

## Phase 1 — Creative foundation ✅ (complete, awaiting approval)

- Character profile and reference package specifications
- Visual style, environments, animation guide
- Storytelling framework, prompt library, episode template
- Quality control checklist
- Three pilot blueprints (EP01–EP03)

## Phase 2 — Reference assets (after approval)

| Step | Output | Est. time |
|---|---|---|
| 2.1 Choose voices in ElevenLabs (narrator, Aren) | 2 locked voices (done: narrator `qKapDUHSW4Kg1S1OnxyU`, Aren `ZUz290HzBSY7MdseNJrC`) | 30 min |
| 2.2 Generate Sheet A turnaround; regenerate until it passes the 8-point check | 1 approved sheet | 1–2 days (free image limits) |
| 2.3 Generate Sheets B–E | Expression sheets, poses, details | 2–4 days |
| 2.4 Generate the environments for EP01 (ENV-02, ENV-08) | 2 approved backgrounds | 1 day |
| 2.5 Build the overlay library (rain, fog, grain) in CapCut | Saved overlays | 1 hour |

## Phase 3 — Pilot production

| Step | Output |
|---|---|
| 3.1 Produce EP01 (see iPhone guide below) | First finished episode |
| 3.2 Review: what took longest, what looked weakest | Notes in DOCUMENTATION |
| 3.3 Adjust guides | Updated files |
| 3.4 Produce EP02 and EP03 | Three finished pilots |

## Phase 4 — Test release

- Post the three pilots 2–3 days apart (YouTube Shorts, TikTok,
  Instagram Reels).
- Track after 7 days: views, average watch %, rewatches, comments.
- Decide what to keep: which hook, which length, which visual moments.

## Phase 5 — Steady rhythm (only if pilots work)

- Target 2 episodes a week at first; batch scripts on one day, images on
  two, edit on two.
- Consider paid tiers only when the free limits are the bottleneck and
  the channel shows traction.

---

## Estimated costs

Prices below are approximate and change often. Check each service's
pricing page before paying for anything.

| Item | Free start | If you upgrade later (approx.) |
|---|---|---|
| Claude Code Mobile | Already have | — |
| ChatGPT images | Free daily limit: slow (a pilot takes ~2–4 days of images) | ChatGPT Plus about $20/month: much faster |
| ElevenLabs voice | Free monthly allowance (~10 min of audio), credit required, **not for monetized use** | Starter plan about $5–6/month: commercial use allowed |
| Higgsfield image-to-video | Few free credits: 1–2 hero shots per episode at most | Paid plans from roughly $10–30/month |
| CapCut | Free covers what this guide uses | Pro about $8–10/month (more effects, no limits) |
| **Total** | **$0** | **~$25–65/month** for a smooth 2-episodes-a-week pace |

Per-episode effort at $0: about 4–6 hours spread over a few days (mainly
waiting for free image limits). With paid image + voice tiers: 2–3 hours.

---

## Producing EP01 on an iPhone (step by step)

### Before you start (one time)
1. Install **ChatGPT**, **CapCut**, **ElevenLabs** (app or Safari), and
   **Higgsfield** (Safari, if available).
2. In the Files app, make a folder `INNER_WORLD_EP01` with subfolders
   `images`, `audio`, `export`.
3. Open `PROMPTS/INNER_WORLD_PROMPT_LIBRARY.md` and copy the CHARACTER
   ANCHOR and STYLE ANCHOR into an Apple Note so they're one tap away.

### Day 1 — Aren's reference
4. In ChatGPT, new chat called "INNER WORLD – Aren sheet". Paste the
   Sheet A prompt from the character profile (anchor + turnaround +
   style anchor).
5. Check it against the 8-point check. Regenerate until it passes. Save
   the best to Photos and to `images/` as `aren_sheet_A.png`.

### Days 1–3 — EP01 images
6. New ChatGPT chat called "EP01". **Attach `aren_sheet_A.png`** and
   write: "This is the character Aren Voss. Keep him exactly like this in
   every image in this chat." Then paste the anchors.
7. Generate scenes 1–8 using the prompts in section 7 of
   `INNER_WORLD_EP01_THE_PRISON_YOU_BUILT.md`, one per message. Then the
   extras (3b, 6b, scene 5 layers).
8. Run Gate 2 of the quality control on each. Save keepers as
   `01.png`… `08.png` in `images/`.

### Day 3 — Voice
9. In ElevenLabs, Text to Speech. Pick the narrator voice. Paste the
   NARRATOR lines one at a time (each line = one file, easier to time).
   Download as `n01.mp3`, `n02.mp3`…
10. Switch to Aren's voice. Generate his lines: `a01.mp3`…
11. Listen to all. Regenerate any line that sounds dramatic or fast.

### Day 3 — Hero shot (optional)
12. In Higgsfield, upload `01.png` and use the scene 1 animation prompt
    from section 8. Download the cleanest 3–4 seconds. If no credits,
    skip: the keyframe fallback works.

### Day 4 — Edit in CapCut
13. New project → add `01` (or the Higgsfield clip) to `08` in order.
    Set ratio **9:16**.
14. Set each clip's length to the storyboard times (section 6).
15. For each clip: tap **Keyframe** at the start, move the playhead to
    the end, change scale/position as in section 8, set an ease curve.
16. Scene 5 parallax: put the background on the main track, add Aren's
    grey image as **Overlay** → **Remove background**, add the bars layer
    the same way, keyframe each layer at its own speed. Add a fog overlay
    between layers.
17. Add audio: **Audio → Extracted/Files** → place voice files under the
    right scenes. Add rain ambience and the sound effects from section 9.
    Set music volume low (around 10–15 in CapCut).
18. **Effects**: film grain + slight vignette on the whole video.
19. **Text → Auto captions** (or type them). Style: white, bold sans
    serif, bottom third, shadow. Colour the key word crimson.
20. Add the title card at the end: black background, thin white text
    `T H E   P R I S O N   Y O U   B U I L T`, 2 seconds, then the
    "THE INNER WORLD" mark.
21. Run Gate 3 of the quality control. Watch it once with sound, once
    without.
22. **Export**: 1080p, 30 fps. Save to `export/EP01_final.mp4`.

### Post
23. Use the title, description and hashtags in section 11 of the episode
    file. Credit the Epictetus translation in the description. If using
    free ElevenLabs, include their required credit.

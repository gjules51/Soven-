# INNER WORLD — Animation Guide

How to make still images feel like an animated film, on an iPhone, for $0
to start. The approach is **limited animation**: most motion comes from the
camera, the environment and layers, not from redrawing the character.

---

## 1. The tool stack (phone only)

| Tool | Job | Free tier (check before relying on it; plans change often) |
|---|---|---|
| **Claude Code Mobile** | Write and revise scripts, storyboards, prompts; keep project files organised; run the quality-control checklist | Included with your current Claude plan |
| **ChatGPT** | Generate character and background images from the prompt library | Free accounts get a small number of images per day; enough for ~1 pilot over 2–4 days |
| **ElevenLabs** | Narration voice and Aren's dialogue voice | Free plan has a small monthly character allowance (about 10 minutes of speech) and requires crediting ElevenLabs; **free-plan audio is not licensed for commercial use**, so upgrade before monetizing |
| **Higgsfield** (when available) | Image-to-video for 1–3 key shots per episode | Small number of free credits; use them only on hero shots |
| **CapCut** (iPhone) | Edit: keyframe pans/zooms, layering, parallax, effects, captions, sound | Free version covers keyframes, overlays, basic effects; some effects/captions features may be Pro-only in your region |

Fallback if a tool's free limit runs out: wait for the daily/monthly reset.
Don't switch image tools mid-episode (the character will change).

## 2. Motion types, from cheapest to most expensive

Use the cheapest one that sells the moment.

| Level | Technique | Cost | Use for |
|---|---|---|---|
| 1 | **Slow camera move** (keyframed pan, push-in, pull-out) | Free | 50–60% of shots |
| 2 | **Environmental overlay** (rain, fog, dust, film grain, light flicker) | Free | Every shot |
| 3 | **2.5D parallax** (foreground / character / background on separate layers moving at different speeds) | Free, 10 min per shot | 2–3 shots per episode |
| 4 | **Limited character animation** (swap between 2–3 images: eyes open/closed, head turn, hand to ring) | Free, extra images | 1–2 shots per episode |
| 5 | **AI image-to-video** (Higgsfield or similar) | Credits | 1–2 hero shots per episode |

## 3. Camera move recipes (CapCut keyframes)

Frame rate 30 fps, project 9:16, 1080×1920. Import images at higher
resolution if possible so push-ins stay sharp.

| Move | Start keyframe | End keyframe | Duration | Feeling |
|---|---|---|---|---|
| Slow push-in | Scale 100% | Scale 112% | 4–6 s | Tension, focus, realization |
| Slow pull-out | Scale 115% | Scale 100% | 4–6 s | Loneliness, size of the world |
| Drift right | Position X 0 | X −60 px, Scale 108% | 4–5 s | Observing, time passing |
| Tilt up | Image taller than frame, Y bottom | Y top | 5–7 s | Staircases, mountains, buildings |
| Hold + shake (rare) | Tiny ±4 px positions every 3 frames | | 0.5 s | Impact, shock |

Rules:
- Always ease in and ease out (CapCut: tap the keyframe curve, choose an
  ease curve). Linear moves look cheap.
- Never move the camera in two directions at once in the same shot.
- One move per shot. Cut on the end of a move, not mid-move.

## 4. 2.5D parallax (the signature technique)

Makes a still image feel like a camera is moving through a real space.

1. In ChatGPT, generate the **background alone** (no character):
   `[ENVIRONMENT PROMPT], empty, no people, [STYLE ANCHOR]`.
2. Generate **Aren alone** on a plain flat grey background, in the same
   lighting direction as the background.
3. (Optional) Generate a **foreground element** alone on plain grey:
   rain-streaked glass, a railing, leaves, a pole.
4. In CapCut: background on the main track; Aren as an **overlay** →
   *Remove background* (Cutout); foreground as a second overlay, cut out.
5. Keyframe so that over 5 seconds:
   - Background: scale 100% → 104%, X 0 → −20 px
   - Aren: scale 100% → 107%, X 0 → −45 px
   - Foreground: scale 100% → 115%, X 0 → −110 px
6. Add a fog overlay **between** Aren and the background (screen blend,
   30–40% opacity). This hides cut-out edges and adds depth.

If the cut-out edge looks sharp: add a very slight blur to the background
layer and a thin dark shadow under Aren's feet.

## 5. Limited character animation

Generate small variations of the **same** image in the same ChatGPT thread
("same image, same framing, but his eyes are closed", "same image, but his
hand is now touching the ring"). Then:

| Effect | How |
|---|---|
| Blink | Eyes-closed frame for 3 frames (0.1 s) inside a 4 s shot |
| Head turn | Cross-dissolve 0.3 s between two images |
| Hand to ring | Hard cut on a sound cue (chain clink) |
| Breathing | Keyframe Aren's layer scale 100% → 100.8% → 100% every 3 s |
| Coat in wind | Image-to-video on that one shot, or a subtle "wave" effect at low strength on the coat only (mask) |

## 6. Image-to-video (Higgsfield or similar)

Spend credits only on:
- The **opening hook shot** (first 2 seconds decide whether people stay).
- The **realization shot** (the emotional peak).

Prompt pattern (motion only, the image already carries the look):
`Subtle cinematic motion. [ONE camera move]. [ONE subject motion]. [ONE environment motion]. Keep the character's face and clothing exactly the same. No new objects. Slow, calm, dark atmosphere.`

Example: `Subtle cinematic motion. Slow push-in. Aren slowly raises his eyes to the camera. Rain falls and the neon reflection ripples on the wet ground. Keep the character's face and clothing exactly the same. No new objects.`

Reject any result where the face morphs, hands deform, or the streak
disappears. Use only the cleanest 2–3 seconds.

## 7. Environment motion overlays (free)

Build a small personal library once, reuse forever:
- Rain (light, heavy), rain on glass
- Fog / mist drifting
- Dust particles in light
- Film grain
- Light flicker (for single bulbs / neon)

CapCut's built-in effects and overlays cover most of these. Keep each at
low opacity; the image should still read clearly.

## 8. Timing for a 30–60 second episode

| Part | Time | Shots |
|---|---|---|
| Hook | 0–3 s | 1 (moving, ideally image-to-video) |
| Problem + situation | 3–15 s | 2–3 |
| Struggle + decision | 15–35 s | 2–3 |
| Consequence + realization | 35–50 s | 1–2 |
| Ending line + title | 50–60 s | 1 |

Average shot length: 4–7 seconds. Slower than typical Shorts on purpose:
the channel's identity is calm weight. The **hook** is the only fast part.

## 9. Export settings

- 1080×1920, 30 fps, highest bitrate CapCut offers.
- Check on the phone with the brightness at 50%: dark videos can look
  black on low brightness. Lift shadows slightly if the face disappears.
- Keep captions inside the centre safe area (not in the bottom 250 px,
  where platform buttons sit).

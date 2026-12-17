# INNER WORLD — Prompt Library

Copy-paste blocks for image and animation tools. Build every prompt from
the blocks below, in this order:

`[SHOT] + [CHARACTER ANCHOR, if Aren is in it] + [ACTION/POSE] + [ENVIRONMENT] + [LIGHT] + [CRIMSON ELEMENT] + [STYLE ANCHOR] + [FORMAT]`

---

## 1. Fixed anchors (never edit)

**CHARACTER ANCHOR**
> Aren Voss, a 24-year-old man, lean athletic build, messy medium-length
> black hair with the fringe falling over his right eye, one thin
> silver-white streak of hair at his left temple, muted silver-grey narrow
> heavy-lidded eyes, sharp jaw, slightly hollow cheeks, straight nose with a
> small bump, low straight dark eyebrows, faint tired shadows under his
> eyes, a thin short scar on his right cheek below the eye, warm tan-brown skin. He wears a long open charcoal coat to mid-calf with a deep crimson
> lining and a high turned-up collar, a plain fitted black crew-neck shirt, slim dark
> charcoal trousers, worn scuffed black leather ankle boots, and a broken
> silver ring on a thin silver chain resting on his chest. All fabric is plain, with no pattern or print.

**STYLE ANCHOR**
> dark seinen anime style, mature and cinematic, clean confident line art,
> muted desaturated palette of black, charcoal and steel grey with deep
> crimson accents, soft cel shading with heavy shadows, atmospheric fog,
> film-like composition, no text, no watermark, no logos.

**FORMAT (vertical)**
> vertical 9:16 composition, important subject in the centre of the frame,
> simple top and bottom areas.

**NEGATIVE / AVOID** (add to the end when the tool allows it)
> avoid: bright colours, sunshine, cute or chibi style, extra fingers,
> glowing eyes, hats, glasses, tattoos, text, logos, watermark, other
> famous anime characters.

## 2. Shot blocks

| Name | Block |
|---|---|
| Extreme wide | `extreme wide shot, the figure very small in a vast space,` |
| Wide | `wide shot, full body visible with lots of environment,` |
| Medium | `medium shot from the waist up,` |
| Close-up | `close-up of his face, shallow depth of field,` |
| Insert | `extreme close-up insert shot of` |
| OTS | `over-the-shoulder shot from behind him, looking at` |
| Low angle | `low angle looking up, making the space feel huge,` |
| Top-down | `top-down overhead shot,` |
| Silhouette | `backlit silhouette against a bright light source,` |

## 3. Light blocks

| Name | Block |
|---|---|
| Moonlight | `cold moonlight from behind, silver rim light on hair and coat,` |
| Rain night | `heavy rain at night, wet ground with mirror-like reflections,` |
| Neon | `cyan and faint crimson neon signs reflecting on wet pavement, signs unreadable,` |
| Single bulb | `lit only by a single bare hanging bulb, deep shadows,` |
| Dawn grey | `cold grey pre-dawn light, overcast, mist,` |
| Backlight | `dramatic backlight, light spilling around his silhouette,` |
| Screen glow | `lit only by the cold glow of a phone screen,` |

## 4. Environment library (backgrounds alone)

Generate each **without people** first so it can be reused for parallax:
`[ENVIRONMENT], empty, no people, [LIGHT], [STYLE ANCHOR], [FORMAT]`

| ID | Environment |
|---|---|
| ENV-01 City street | `a narrow modern city street at night between tall dark apartment buildings, overhead wires, vending machine light, puddles` |
| ENV-02 Apartment | `a small bare apartment room, a mattress on the floor, one window with rain on the glass, clothes on a chair, a phone glowing on the floor` |
| ENV-03 Empty station | `an empty underground train station platform, long, symmetrical, tiled walls, a departure board with blank lines, a clock` |
| ENV-04 Abandoned building | `the inside of an abandoned concrete building, broken windows, moonlight beams through dust, a stairwell` |
| ENV-05 Dark forest | `a dark pine forest at night, tall straight trunks, fog between the trees, a narrow path` |
| ENV-06 Ocean | `a vast black still ocean under a full moon, a single pier reaching out, mist on the water` |
| ENV-07 Endless stairs | `an endless concrete staircase rising into fog, impossible architecture, no walls` |
| ENV-08 Cell without lock | `a small grey prison cell with iron bars, the cell door standing slightly open, no lock on it, moonlight through a high window` |
| ENV-09 Mountain | `a steep snowy mountain ridge before dawn, wind blowing snow, the summit hidden in clouds` |
| ENV-10 Salt flat | `an endless flat white salt plain at night, perfectly flat horizon, black sky, a thin layer of water reflecting the sky` |
| ENV-11 Endless room | `an infinite repeating room, the same chair and window repeating into the distance, dim light` |
| ENV-12 Rooftop | `a city rooftop at night in the rain, water tanks, a low railing, the city lights blurred below` |
| ENV-13 Train interior | `the inside of an empty late-night train carriage, flickering fluorescent lights, rain streaks on the windows` |
| ENV-14 Mirror corridor | `a long dark corridor with tall mirrors on both walls, each reflection slightly wrong` |

## 5. Manifestation library

| ID | Prompt body |
|---|---|
| MAN-Fear | `a tall faceless figure in a long dark coat, its face smooth and blank, standing very still at the edge of the light, two tiny crimson points where eyes would be` |
| MAN-Ego | `his own reflection in black glass, but the reflection is smirking while he is not, slightly distorted and taller` |
| MAN-Regret | `a figure sitting with its back turned in the same chair, in a room that repeats forever` |
| MAN-Time | `buildings crumbling and ageing into ruins as he passes, clocks melting into rust` |
| MAN-Noise | `dozens of blurred grey people around him all speaking, mouths moving, no faces in focus` |

## 6. Aren action blocks (after CHARACTER ANCHOR)

| ID | Block |
|---|---|
| ACT-Stand | `standing still in the rain, hands in his coat pockets, looking ahead` |
| ACT-Walk | `walking slowly away from the camera, coat moving slightly` |
| ACT-Ring | `touching the broken ring on his chest with his right hand, looking down` |
| ACT-Sit-floor | `sitting on the floor against a wall, knees up, forearms on knees, head tilted back` |
| ACT-Bed | `lying awake in bed in the dark, staring at the ceiling, phone light on his face` |
| ACT-Reach | `reaching one hand toward a door handle, hesitating, fingers almost touching it` |
| ACT-Run | `running through the rain, coat flaring behind him, ring chain swinging` |
| ACT-Climb | `climbing a snowy slope, bent forward against the wind, one hand on the rock` |
| ACT-Look-back | `looking back over his shoulder toward the camera, expression unreadable` |
| ACT-Face-up | `lifting his face to the sky with eyes closed, rain on his face` |

## 7. Variation prompts (same thread, keep consistency)

Use after an approved image, in the same ChatGPT conversation:
- `Same image, same framing and lighting, but his eyes are now closed.`
- `Same image, same framing, but he is now looking directly at the camera.`
- `Same image, same character and lighting, but the camera is closer: medium close-up.`
- `Same scene, same character, but now seen from behind him.`
- `Same image without the character (just the background), for a parallax layer.`
- `The same character alone on a plain flat grey background, same pose and lighting, for cutting out.`

## 8. Image-to-video prompts

Template:
`Subtle cinematic motion. [CAMERA]. [SUBJECT MOTION]. [ENVIRONMENT MOTION]. Keep the character's face, hair and clothing exactly the same. No new objects, no text. Slow, calm, dark atmosphere.`

| Camera | Subject motion | Environment motion |
|---|---|---|
| Slow push-in | He slowly raises his eyes | Rain falls steadily |
| Slow pull-out | He breathes out, shoulders drop | Fog drifts across the ground |
| Slow orbit left | He turns his head toward us | Neon reflections ripple |
| Static camera | His coat moves in the wind | Snow blows past |
| Tilt up | He steps forward one step | Dust floats in a light beam |

## 9. Voice prompts (ElevenLabs)

| Role | Voice direction |
|---|---|
| Narrator | Male or female, 35–50, low, warm, unhurried, slight gravel, no theatrical drama. Stability ~60%, similarity ~75%, style low. |
| Aren | Male, early-20s sounding, soft-spoken, tired, slightly husky, understated. Stability ~45% for more emotion. |
| Fear / Reflection | Aren's voice re-used, pitched down 2–3 semitones in CapCut + light reverb. |

**Locked voices (chosen for EP01, keep for every episode):**

| Role | ElevenLabs voice ID | Settings used |
|---|---|---|
| Narrator | `qKapDUHSW4Kg1S1OnxyU` (Voice Design: calm, smooth, deep) | Multilingual v2, English, stability 0.5, similarity 0.75, style 0.1 |
| Aren | `ZUz290HzBSY7MdseNJrC` | Multilingual v2, English, stability 0.4, similarity 0.75, style 0.2 |

Keep both voices in "My voices" in ElevenLabs so they can't disappear.
Write numbers and pauses for the voice: use "..." or a line break for a
breath, and spell out numbers ("three years").

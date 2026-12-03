# YouTube API Audit Form: answers (do it on the Mac, in Chrome)

Form: search "YouTube API Services Audit and Quota Extension Form" (support.google.com).
Plug in, use Wi-Fi, and don't refresh the page.

## Section 1: Request type
- Choose the **audit** option, not a quota increase.

## API client details
- **API Client Name:** `Soven Uploader`
- **Contains "YouTube"?** No
- **Primary Access URL:** `https://www.youtube.com/@lostsheepvision`
- **Privacy Policy URL:** `https://docs.google.com/document/d/14fYcTEWKMPllKbnTn7WzpaPCtlS1YQgtAceRTgRPpvY/view`
- **Terms of Service URL:** `https://docs.google.com/document/d/1GR0LK5YqkxYTylUolcZJvKa34czWM0h1/view`
- **Publicly accessible?** No
- **Use case:** the video uploading option. If there isn't one, pick "Others" and paste:
  `Automated uploads of original videos to the owner's own YouTube channel`
- **Requires Google sign-in (OAuth)?** Yes
- **Usage:** 4 uploads per day, 6400 units per day, 1 user

## Demo account (leave the first three EMPTY, and watch out for autofill)
- Username or email: *(empty)*
- Password: *(empty)*
- Login URL: *(empty)*
- **Special instructions:**
  `This is an internal-only tool with no public login. It runs on a schedule and is used only by the channel owner to upload videos to their own channel, @lostsheepvision, using the youtube.upload scope. There is no demo account, so the complete working upload script is provided in Section 6 (Other Supporting Materials).`

## Section 5: Quota
- **How many project numbers:** 1
- **Project number:** the long all-digits number from the Cloud console dashboard (NOT `soven-youtube`)
- **Endpoints:** check only `youtube.videos.insert`
- **Total quota:** No change / Default (10k)
- **Total per day quota:** `10000`
- **Detailed justification:**
  `This is an internal, single-user tool. It uploads about 4 original videos per day (3 Shorts daily and 1 longer video on Sundays) to the owner's own YouTube channel, @lostsheepvision, using only youtube.videos.insert. At about 1,600 units per upload that is roughly 6,400 units per day, which fits within the default 10,000. No quota increase is requested. The audit is only to allow uploaded videos to be public instead of locked private. No other API methods are used, and no other users' data is accessed.`

## Section 6: Files (ONE file per slot, each under 10 MB)
| Slot | File |
|---|---|
| Privacy policy screenshot | screenshot of the privacy doc (the data deletion / YouTube part) |
| Homepage screenshot | channel page showing the Privacy Policy link |
| Terms of Service | screenshot of the terms doc |
| Conditional evidence (OAuth) | `audit/oauth-flow.png` |
| Architecture diagram | `audit/architecture-diagram.png` |
| User flow diagram | `audit/user-flow-diagram.png` |
| Other supporting materials | `audit/upload-script.pdf` |

## Section 7
Check every box, do the reCAPTCHA, then click **Submit** once.

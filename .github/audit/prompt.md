You are the independent auditor of this repository, round 5. Rounds 1-4 covered the version now live on
origin/main. The owner then asked Claude (another AI) to fix what was still broken. Verify it yourself from
the code (`git diff origin/main...HEAD`), do not trust the descriptions below, and look hard for defects the
changes introduced. You are read-only: change nothing. No network. Never print environment variables or
secrets. `test-results.txt` holds the full test run of this commit.

What Claude says was done, for Lost Sheep only:
- R1 soven/studio/lost_sheep_ai.py: when Claude and OpenAI both failed, the shared router's simulated AI
  answered, which hid the reasons and skipped the 65 s wait. Lost Sheep now has a list with real AIs only,
  OpenAI gets 240 s and one retry, cut-off and empty answers are failures, all reasons are reported.
- R2 soven/studio/review.py + daily-review.yml: the nightly research judge gets OpenAI as backup through its
  own variable LOST_SHEEP_OPENAI_API_KEY so the other channel's part of the job never sees it.
- R3 soven/studio/lost_sheep_repair.py check(): before the day's videos, the history is compared with what
  Buffer and YouTube have from the last 7 days; what a crashed run posted is added. A video is matched by title.
- R4 retry(): Shorts that YouTube, TikTok or Instagram didn't take (stats/lost-sheep/missed.jsonl) are sent there
  later using the file Buffer keeps; at most 3 a day, inside the YouTube cap after today's own videos, never
  when the platform can't be asked or has it already. Late IDs go to stats/lost-sheep/repairs.jsonl and are
  merged in performance.with_repairs(). The 15 YouTube-less Shorts of Dec 16, 24, 25 are seeded. A failed Buffer
  post is tried once more in the same run after asking Buffer what it did take.
- R5 the Connect YouTube / Connect TikTok workflows, which left refresh tokens as artifacts of a public
  repository, are deleted; get_youtube_token.py (--stats, --clips) and tiktok_uploader.py connect replace them.
- Your round 4 residuals: N10 (settle() leaves the history out of the last commit), N11, N16/H05, N17/M01,
  N18 (a final verdict is frozen in content-experiment-final.json), N19 (the main row is always shown), N20 (direct
  TikTok posts are said to be unconfirmed and unmeasurable).
- .github/audit and .github/workflows/codex-audit.yml are temporary and removed before any merge (accepted).

Think especially about: any way to post twice (timeouts, crashes between steps, title edge cases, reruns the same
day, Buffer's or YouTube's listing being late or partial), wrong videos being added to the history, exceeding the
YouTube limit, the wrong text or file going public, the daily run failing because of the new steps, and history or
experiment numbers being distorted.

For each item answer FIXED, PARTLY FIXED or NOT FIXED with file:line evidence. Then list any new finding (ID from
P1, severity, file:line, trigger, evidence, correction); report only what you can support. For each say plainly
whether it should block a merge, weighing likelihood and cost against the version live on origin/main. State whether
averageklips / YourDailyMindEater changes behaviour. End with a verdict: ready to merge, ready with stated risks, or
not ready.

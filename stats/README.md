# Stats history

`videos.jsonl` lists each Short SOVEN posted (title, opening line, topic,
kind of opening, length, and its Buffer post ids). The Daily content
workflow adds to it after each run. Before writing new scripts, SOVEN
matches it with TikTok and Instagram results from Buffer and tells the
writer which openings and topics kept people watching
(see `soven/content/performance.py`).

`clips.jsonl` does the same for the streamer clips account (streamer, game,
talking or gameplay, length, hook, kind of hook, hour, Buffer post ids), and
`clips-report.md` is the readable summary: best posts, what works, and
whether views are going up (see `soven/content/clip_learning.py`).

`lost-sheep/topics.jsonl` is the Lost Sheep research agent's ledger of
subjects covered (and ones whose sources couldn't be found), so nothing is
repeated within a year; `lost-sheep/backlog.jsonl` holds subjects it found
and hasn't used yet; `lost-sheep/report.md` is what works on that channel.

`ops/<channel>.md` is each channel's operations journal: every run's plan
(how many and why), what was made, rejected by quality control, failed or
held back by a platform's daily limit, and anything that needs a person.
`ops/<channel>-limits.json` remembers platform limits learned from refusals
(re-tested after 14 days).


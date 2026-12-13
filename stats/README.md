# Stats history

`videos.jsonl` lists each Short SOVEN posted (title, opening line, topic,
kind of opening, length, and its Buffer post ids). The Daily content
workflow adds to it after each run. Before writing new scripts, SOVEN
matches it with TikTok and Instagram results from Buffer and tells the
writer which openings and topics kept people watching
(see `soven/content/performance.py`).

`averageklips/` holds the same for the philosophy and mindset channel:
`videos.jsonl` (what was posted), `topics.jsonl` (subjects covered, never
repeated within a year), `backlog.jsonl` (subjects found, not used yet) and
`report.md` (what works).

`knowledge/<channel>.jsonl` is what each channel's agents have learned and
keep between runs (GitHub wipes its machines after every job, so this file
is their memory): lessons from the best vs worst posts, useful research
findings, and problems with the workaround that worked
(see `soven/knowledge.py`; `python -m soven.knowledge` prints it).

`lost-sheep/topics.jsonl` is the Lost Sheep research agent's ledger of
subjects covered (and ones whose sources couldn't be found), so nothing is
repeated within a year; `lost-sheep/backlog.jsonl` holds subjects it found
and hasn't used yet; `lost-sheep/report.md` is what works on that channel.

`ops/<channel>.md` is each channel's operations journal: every run's plan
(how many and why), what was made, rejected by quality control, failed or
held back by a platform's daily limit, and anything that needs a person.
`ops/<channel>-limits.json` remembers platform limits learned from refusals
(re-tested after 14 days).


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

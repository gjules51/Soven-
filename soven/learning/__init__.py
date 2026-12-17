"""
SOVEN Learning: every published video teaches the next one.

Once a day (the End-of-day review workflow), for each channel separately:

    collect.py      measure every video on every platform, with its age and
                    the time of measurement (YouTube Data + Analytics APIs,
                    TikTok and Instagram through Buffer)
    analyze.py      judge videos only at fixed ages, against the channel's
                    own history on the SAME platform, and find which traits
                    (topic, opening, title shape, length, thumbnail...) lift
                    results with enough evidence
    memory.py       learning.json (current) + learning-history.jsonl (every
                    version, never erased) + versioned briefs for the writer
    experiments.py  balanced, one-variable experiments, judged per platform
    decisions.py    proposed changes to allowed settings, each with its
                    evidence, reversible (python -m soven.learning rollback)
    runs.py         a log of every run, missed nights, alerts
    report.py       a daily report per channel and a dashboard of both

Data states: every number is "ready", "pending" (not arrived yet),
"unavailable" (the platform doesn't give it) or "insufficient_data" (too
little evidence). Missing data is never turned into zero.

Mode (LEARNING_MODE): "shadow" (default) writes reports and PROPOSED
decisions but changes nothing in production; "active" lets approved kinds
of decision apply themselves. Volume, schedule, voice, branding, spending,
monetization and deleting videos are never touched in any mode.

The two channels never share data: everything lives in
stats/learning/<channel>/.

    python -m soven.learning run                  # both channels
    python -m soven.learning status
    python -m soven.learning rollback <channel> <decision id>
    python -m soven.learning approve <channel> <decision id>
"""

import os

SHADOW, ACTIVE = "shadow", "active"


def mode() -> str:
    value = (os.getenv("LEARNING_MODE") or SHADOW).strip().lower()
    return ACTIVE if value == ACTIVE else SHADOW

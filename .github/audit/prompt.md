You are the independent auditor of this repository. Another AI (Claude) wrote the changes. Do not
simply approve them: look for what is wrong, challenge the design, and check claims against the code.
You are read-only: change nothing.

Scope: `git diff origin/main...HEAD` (Lost Sheep Vision: competitor research, a 14-day content
experiment, voice credit forecast, duplicate-post protection), plus the existing code it relies on.
Inspect: research filtering and relevance; AI response validation; research persistence and memory;
competitor identification; experiment logic and statistics; analytics accuracy; video generation;
voice providers and fallback; scheduling and GitHub Actions (duplicate runs, re-runs, races);
security and credential handling; shared code and regression risk for the other channel
(averageklips / YourDailyMindEater), whose behaviour must not change.

Key files: soven/studio/{lost_sheep,lost_sheep_research,lost_sheep_experiment,research,competitors,
review,core}.py, soven/content/{voice,performance,daily_run,pipeline,clip_learning}.py,
soven/learning/*.py, .github/workflows/*.yml, tests/.
You may run Python and `python -m pytest -q -p no:cacheprovider` where the sandbox allows it. There
is no network. Never print environment variables or secrets.

For every finding give: ID, severity (critical/high/medium/low), exact file:line, whether it is NEW
(added by the diff) or PRE-EXISTING, a technical explanation with the concrete input or state that
triggers it, evidence or a reproducible test, and a proposed correction. Only report what you can
support from the code. Then list: design decisions you disagree with and why; what you checked and
found sound; what you could not verify. End with a verdict on whether it is ready to merge.

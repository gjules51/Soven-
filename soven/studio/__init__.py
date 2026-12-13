"""
SOVEN Studio: autonomous channel operations.

Two channels, each run by its own five agents (research, production,
quality control, publishing, analytics) and its own learning:

    averageklips   philosophy and mindset, 5 a day  soven/studio/averageklips.py
    lost-sheep     Orthodox Christian, 3-5 a day    soven/studio/lost_sheep.py

    python -m soven.studio averageklips|lost-sheep [--list|--build|--now] [--count N]
    python -m soven.studio agents                   # list every agent

See soven/studio/core.py for how a run works.
"""

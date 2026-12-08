"""
Proven recipes: what short-form videos that get high views have in common.

A channel follows its OWN results first. Where those don't show a clear
winner yet (too few posts, or nothing beating the average), picks and hooks
fall back on these recipes instead of guessing:

    hooks       payoff or curiosity in the first 1-2 seconds, 5-10 words;
                viewers who swipe away early tell the app to stop showing it
    length      shorter clips that are watched to the end beat longer ones
                that are left halfway (average percentage viewed is what
                the apps reward)
    substance   one clear moment or idea per video, no dead seconds, never
                promise something the video doesn't deliver

Sources (2026 short-form guidance): vidIQ "Viral hooks for YouTube Shorts",
OpusClip "YouTube Shorts hook formulas", and religious-video engagement
research (Digital Landscape of God, ICWSM). Each recipe is a modest nudge
(at most RECIPE_MAX); a channel's own clear results always replace it.
"""

RECIPE_MAX = 1.3

RECIPES = {
    "averageklips": {
        # multipliers for a clip's traits when the account's own data has
        # no clear winner for that trait
        "prefer": {
            "kind": {"talking": 1.2, "gameplay": 0.95},        # reactions and moments, not raw play
            "length": {"under 20s": 1.2, "20-35s": 1.15, "35s+": 0.8},
            "game": {"Just Chatting": 1.15, "IRL": 1.15},
        },
        "hook_styles": ["tease", "reaction", "stakes"],        # curiosity gap, payoff up front
        "hook_rules": (
            "Proven for high views: the hook is 5-10 words and makes people need "
            "the payoff (a curiosity gap or the reaction that's coming); name the "
            "streamer when they're known; never promise something the clip doesn't show."),
    },
    "lost-sheep": {
        "prefer": {
            "angle": {"saint": 1.15, "saints": 1.15, "church fathers": 1.1},  # stories hold people
            "length": {"under 45s": 1.15, "45-60s": 1.0, "60s+": 0.85},
        },
        "hook_styles": ["story moment", "surprising fact", "question"],
        "hook_rules": (
            "Proven for high views: open in the middle of the story or with a "
            "striking true line, under 12 words, before any context; one idea per "
            "video; every line moves the story; nothing the sources don't support."),
    },
}


def recipe(channel: str) -> dict:
    return RECIPES.get(channel, {})


def describe(channel: str) -> list[str]:
    """The recipe as report lines."""

    found = recipe(channel)
    if not found:
        return []
    lines = []
    for trait, values in found.get("prefer", {}).items():
        liked = [name for name, value in values.items() if value > 1]
        if liked:
            lines.append(f"{trait}: {', '.join(liked)}")
    if found.get("hook_styles"):
        lines.append("hooks: " + ", ".join(found["hook_styles"]))
    return lines

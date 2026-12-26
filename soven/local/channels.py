"""
Which credentials belong to which channel.

One table, used by verification and checked by tests against the code that
actually posts (soven/studio, soven/content/buffer_poster.py), so a
channel can never be handed the other channel's Buffer account or login.

Publishing routes (unchanged by local-first; Buffer stays the default):
    YouTube             direct YouTube API, scheduled with publishAt
    TikTok, Instagram   Buffer, scheduled with dueAt = the YouTube go-live time
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Channel:
    id: str                  # soven/studio channel id
    name: str                # public name
    job: str                 # soven.local job that publishes it
    youtube_prefix: str      # "" or "CLIPS_"
    buffer_key: str          # its Buffer account's API key
    buffer_services: str     # setting that lists its Buffer services
    buffer_default: str      # services when that setting is blank
    pause_variable: str      # the GitHub variable that pauses its workflow
    required_on_buffer: tuple = ("instagram", "tiktok")

    @property
    def youtube_publishing(self) -> str:
        return self.youtube_prefix + "YOUTUBE_REFRESH_TOKEN"

    @property
    def youtube_stats(self) -> str:
        return self.youtube_prefix + "YOUTUBE_STATS_REFRESH_TOKEN"

    @property
    def youtube_client(self) -> tuple:
        return (self.youtube_prefix + "YOUTUBE_CLIENT_ID",
                self.youtube_prefix + "YOUTUBE_CLIENT_SECRET")


LOST_SHEEP = Channel(
    id="lost-sheep", name="Lost Sheep Vision", job="daily-content", youtube_prefix="",
    buffer_key="BUFFER_API_KEY", buffer_services="BUFFER_SERVICES",
    buffer_default="tiktok,instagram",            # buffer_poster.DEFAULT_SERVICES
    pause_variable="SOVEN_CONTENT_PAUSED")

YOURDAILYMINDEATER = Channel(
    id="averageklips", name="YourDailyMindEater", job="averageklips", youtube_prefix="CLIPS_",
    buffer_key="BUFFER_CLIPS_API_KEY", buffer_services="BUFFER_CLIPS_SERVICES",
    buffer_default="tiktok,instagram,youtube",    # averageklips.buffer_account
    pause_variable="AVERAGEKLIPS_PAUSED")

CHANNELS = {c.id: c for c in (LOST_SHEEP, YOURDAILYMINDEATER)}

# Needed for the daily runs to make and post videos at all.
PRODUCTION = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY",
              "PEXELS_API_KEY", "YOUTUBE_API_KEY")


def required(channel: Channel) -> tuple:
    """Credentials a channel can't publish to every destination without."""

    client = channel.youtube_client if not channel.youtube_prefix else ("YOUTUBE_CLIENT_ID",
                                                                        "YOUTUBE_CLIENT_SECRET")
    return (channel.buffer_key, channel.youtube_publishing) + client


def optional(channel: Channel) -> dict:
    """Credentials that only turn on an extra; the reason shown when missing."""

    extras = {channel.youtube_stats: "watch-time stats in the learning review"}
    if channel.youtube_prefix:
        extras.update({n: "its own Google Cloud quota (falls back to Lost Sheep's client)"
                       for n in channel.youtube_client})
    if channel is LOST_SHEEP:
        extras.update({n: "direct TikTok fallback (only used if Buffer has no TikTok)"
                       for n in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                                 "TIKTOK_REFRESH_TOKEN")})
    return extras

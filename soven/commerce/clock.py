"""UTC timestamps in one fixed-width format, so they sort as text in SQLite."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("Timestamps need a time zone.")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse(text: str) -> datetime:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"Timestamp has no time zone: {text}")
    return moment

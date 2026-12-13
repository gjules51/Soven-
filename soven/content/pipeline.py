"""
SOVEN Content Pipeline

Writes the day's scripts and saves a content package for each one:

    Orthodox calendar -> Claude script -> safety review -> data/content/*.json

Every day: 3 Shorts (saint, scripture, practice).
Sundays:   plus 1 long-form video (8-12 minutes) on the Gospel.

Usage:
    python -m soven.content.pipeline              # today
    python -m soven.content.pipeline 2026-12-06   # a specific date

Set SOVEN_CONTENT_PAUSED=1 to stop all automatic content (kill switch).
"""

import json
import os
import sys
from datetime import date as date_type
from pathlib import Path

from soven.content.orthodox_calendar import OrthodoxCalendar
from soven.content.safety import ContentSafety
from soven.content.script_writer import (
    SHORT_ANGLES,
    ScriptParseError,
    ScriptWriter,
)
from soven.logger import logger

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = PROJECT_ROOT / "data" / "content"

SUNDAY = 6


# How many times a blocked script is rewritten before giving up.
REWRITES = 2


def is_paused() -> bool:
    return os.getenv("SOVEN_CONTENT_PAUSED", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def is_long_day(day: date_type) -> bool:
    return day.weekday() == SUNDAY


class ContentPipeline:

    def __init__(
        self,
        router,
        calendar=None,
        safety=None,
        output_dir=OUTPUT_DIR,
        insights="",
        hook_styles=None,
        writer=None,
    ):
        # From soven.content.performance: what worked before, and which
        # kind of opening line each of today's Shorts should try.
        self.insights = insights
        self.hook_styles = list(hook_styles or [])
        self.calendar = calendar or OrthodoxCalendar()
        self.writer = writer or ScriptWriter(router)
        self.safety = safety or ContentSafety()
        self.output_dir = Path(output_dir)

    def run_day(self, day: date_type, include_long=None) -> list:
        """Write all of a day's videos. Returns one package per video."""

        if is_paused():
            logger.info("Content pipeline paused by SOVEN_CONTENT_PAUSED.")
            return []

        if include_long is None:
            include_long = is_long_day(day)

        calendar_day = self.calendar.get_day(day)
        packages = []

        for slot, angle in enumerate(SHORT_ANGLES, start=1):
            # Tell each Short what the earlier ones already covered, so the
            # three videos never repeat the same story or opening line.
            earlier = [p["script"] for p in packages if p.get("script")]
            style = (self.hook_styles[slot - 1]
                     if slot <= len(self.hook_styles) else "")
            packages.append(
                self._make(calendar_day, day, "short", angle, f"short-{slot}",
                           earlier=earlier, hook_style=style)
            )

        if include_long:
            packages.append(
                self._make(calendar_day, day, "long", "gospel", "long")
            )

        return packages

    def _make(self, calendar_day, day, fmt, angle, slot, earlier=None,
              hook_style="", brief="", subject=None) -> dict:
        package = {
            "id": f"{day.isoformat()}-{slot}",
            "date": day.isoformat(),
            "format": fmt,
            "angle": angle,
            "calendar": {
                "title": calendar_day.title,
                "saints": calendar_day.saints,
                "feasts": calendar_day.feasts,
                "fast_rule": calendar_day.fast_rule,
                "readings": [r.reference for r in calendar_day.readings],
            },
            "ai_generated": True,
        }
        if subject:
            package["subject"] = subject  # from the Lost Sheep research agent

        rejected = None

        # A draft the fact-checker blocks is rewritten (told exactly what was
        # wrong) up to REWRITES times, so a fixable mistake doesn't cost a
        # video. The check itself never loosens.
        for attempt in range(1 + REWRITES):
            try:
                script = self.writer.write(calendar_day, fmt=fmt, angle=angle,
                                           earlier=earlier, rejected=rejected,
                                           insights=self.insights,
                                           hook_style=hook_style, brief=brief)
            except ScriptParseError as error:
                logger.error(f"Script failed for {package['id']}: {error}")
                package.update(status="failed", problems=[str(error)])
                return self.save(package)

            review = self.safety.review(script, calendar_day)
            if review.approved:
                break

            rejected = review.problems
            logger.info(f"Content {package['id']}: draft {attempt + 1} "
                        f"blocked {rejected}; rewriting")

        package["drafts"] = attempt + 1

        package.update(
            status="approved" if review.approved else "blocked",
            problems=review.problems,
            script=script.to_dict(),
        )

        logger.info(f"Content {package['id']}: {package['status']}")

        return self.save(package)

    def save(self, package: dict) -> dict:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"{package['id']}.json"
        package["path"] = str(path)
        path.write_text(json.dumps(package, indent=2, ensure_ascii=False))
        return package


def main(argv=None):
    from soven.runtime import create_runtime

    argv = sys.argv[1:] if argv is None else argv
    day = date_type.fromisoformat(argv[0]) if argv else date_type.today()

    runtime = create_runtime()
    packages = ContentPipeline(runtime.router).run_day(day)

    for package in packages:
        script = package.get("script", {})
        print(f"[{package['status']}] {package['id']}: {script.get('title', '')}")
        for problem in package.get("problems", []):
            print(f"    - {problem}")

    return 0 if all(p["status"] == "approved" for p in packages) else 1


if __name__ == "__main__":
    sys.exit(main())

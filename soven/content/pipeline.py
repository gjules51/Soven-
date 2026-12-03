"""
SOVEN Content Pipeline

Runs the daily flow and saves a content package for the video builder:

    Orthodox calendar -> Claude script -> safety review -> data/content/<date>.json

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
from soven.content.script_writer import ScriptWriter, ScriptParseError
from soven.logger import logger

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = PROJECT_ROOT / "data" / "content"


def is_paused() -> bool:
    return os.getenv("SOVEN_CONTENT_PAUSED", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


class ContentPipeline:

    def __init__(
        self,
        router,
        calendar=None,
        safety=None,
        output_dir=OUTPUT_DIR,
    ):
        self.calendar = calendar or OrthodoxCalendar()
        self.writer = ScriptWriter(router)
        self.safety = safety or ContentSafety()
        self.output_dir = Path(output_dir)

    def run(self, day: date_type) -> dict:
        if is_paused():
            logger.info("Content pipeline paused by SOVEN_CONTENT_PAUSED.")
            return {"date": day.isoformat(), "status": "paused"}

        calendar_day = self.calendar.get_day(day)

        package = {
            "date": day.isoformat(),
            "calendar": {
                "title": calendar_day.title,
                "saints": calendar_day.saints,
                "feasts": calendar_day.feasts,
                "fast_rule": calendar_day.fast_rule,
                "readings": [r.reference for r in calendar_day.readings],
            },
            "ai_generated": True,
        }

        try:
            script = self.writer.write(calendar_day)
        except ScriptParseError as error:
            logger.error(f"Script generation failed for {day}: {error}")
            package.update(status="failed", problems=[str(error)])
            return self._save(package)

        review = self.safety.review(script, calendar_day)

        package.update(
            status="approved" if review.approved else "blocked",
            problems=review.problems,
            script=script.to_dict(),
        )

        logger.info(f"Content for {day}: {package['status']}")

        return self._save(package)

    def _save(self, package: dict) -> dict:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"{package['date']}.json"
        path.write_text(json.dumps(package, indent=2, ensure_ascii=False))
        package["path"] = str(path)
        return package


def main(argv=None):
    from soven.runtime import create_runtime

    argv = sys.argv[1:] if argv is None else argv
    day = date_type.fromisoformat(argv[0]) if argv else date_type.today()

    runtime = create_runtime()
    result = ContentPipeline(runtime.router).run(day)

    print(json.dumps(result, indent=2, ensure_ascii=False))

    return 0 if result["status"] in ("approved", "paused") else 1


if __name__ == "__main__":
    sys.exit(main())

"""End-of-day review: tomorrow's volume from how the posts did."""

import json
from datetime import date

from soven.studio import review as rv

TODAY = date(2026, 12, 8)          # the day that just ended; 12-07 is judged


def entry(day, n, service="tiktok"):
    return {"id": f"{day}-{n}", "day": day, "posts": {service: f"{day}-{n}-{service}"},
            "streamer": f"s{n}", "hook": f"hook {n}"}


def setup(days_views):
    history, metrics = [], {}
    for day, views in days_views.items():
        for n, v in enumerate(views):
            e = entry(day, n)
            history.append(e)
            metrics[e["posts"]["tiktok"]] = {"views": v}
    return history, metrics


def test_better_day_moves_target_up_and_runs_read_it(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPS_DAILY_MIN", raising=False)
    monkeypatch.delenv("CLIPS_DAILY_MAX", raising=False)
    history, metrics = setup({"2026-12-05": [100, 100], "2026-12-06": [100],
                              "2026-12-07": [300, 300], "2026-12-08": [5]})
    result = rv.review("averageklips", history, metrics, TODAY, folder=tmp_path)
    assert result["target"] == 16                       # 15 -> 16
    saved = json.loads((tmp_path / "averageklips-volume.json").read_text())
    assert saved["for"] == "2026-12-09" and saved["target"] == 16
    target, reason = rv.target_for("averageklips", date(2026, 12, 9), 15, 20, tmp_path)
    assert target == 16 and "end-of-day review" in reason
    text = (tmp_path / "averageklips-review.md").read_text()
    assert "Tomorrow (2026-12-09): 16 posts" in text and "| 2026-12-07 | 2 |" in text


def test_worse_day_moves_down_but_not_below_min(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPS_DAILY_MIN", raising=False)
    history, metrics = setup({"2026-12-06": [500], "2026-12-07": [100]})
    assert rv.review("averageklips", history, metrics, TODAY, folder=tmp_path)["target"] == 15


def test_no_stats_keeps_target_and_first_day_uses_min(tmp_path):
    assert rv.target_for("averageklips", TODAY, 15, 20, tmp_path)[0] == 15
    result = rv.review("averageklips", [], {}, TODAY, folder=tmp_path)
    assert result["target"] == 15 and "no stats" in result["reason"]


def test_review_file_keeps_one_section_per_day(tmp_path):
    rv.review("lost-sheep", [], {}, TODAY, folder=tmp_path)
    rv.review("lost-sheep", [], {}, TODAY, folder=tmp_path)
    rv.review("lost-sheep", [], {}, date(2026, 12, 9), folder=tmp_path)
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert text.count("## 2026-12-08") == 1 and text.index("## 2026-12-09") < text.index("## 2026-12-08")

"""Learning-from-stats tests (Buffer faked)."""

import json
from datetime import date, datetime, timezone

from soven.content import performance as perf
from soven.content.script_writer import build_prompt


def video(n, angle="saint", style="question", seconds=50):
    return {"id": f"v{n}", "date": "2026-12-01", "angle": angle,
            "hook_style": style, "title": f"Title {n}", "hook": f"Hook {n}?",
            "seconds": seconds, "posts": {"tiktok": f"t{n}", "instagram": f"i{n}"}}


def stats(views, watch, likes=0):
    return {"views": views, "averageTimeWatched": watch, "reactions": likes}


class FakePoster:
    organization_id = "org"

    def __init__(self, metrics):
        self.metrics, self.calls = metrics, 0

    def graphql(self, query, variables):
        self.calls += 1
        return {"posts": {
            "edges": [{"node": {"id": pid, "channelService": "tiktok",
                                "metrics": [{"type": k, "value": v} for k, v in m.items()]}}
                      for pid, m in self.metrics.items()] +
                     [{"node": {"id": "unsent", "channelService": "tiktok", "metrics": None}}],
            "pageInfo": {"hasNextPage": False}}}


def test_better_watched_video_scores_higher():
    videos = [video(1), video(2)]
    metrics = {"t1": stats(1000, 40), "i1": stats(500, 35),
               "t2": stats(1000, 5), "i2": stats(500, 4)}
    scored = perf.score(videos, metrics)
    assert [v["id"] for v in scored] == ["v1", "v2"]
    assert scored[0]["retention"] > 0.7 and scored[1]["retention"] < 0.15


def test_fetch_metrics_skips_posts_without_stats():
    poster = FakePoster({"t1": stats(10, 3)})
    assert perf.fetch_metrics(poster) == {"t1": {"views": 10, "averageTimeWatched": 3, "reactions": 0}}
    assert poster.calls == 1


def test_fetch_metrics_skips_old_posts_and_stops_paging():
    class Pages:
        organization_id = "org"
        calls = 0

        def graphql(self, query, variables):
            assert "startDate" not in query     # Buffer ignores it and returns nothing
            self.calls += 1
            node = lambda pid, sent: {"node": {"id": pid, "channelService": "tiktok", "sentAt": sent,  # noqa: E731
                                               "metrics": [{"type": "views", "value": 5}]}}
            if self.calls == 1:
                return {"posts": {"edges": [node("new", "2026-12-07T10:00:00Z"),
                                            node("old", "2026-10-01T10:00:00Z")],
                                  "pageInfo": {"hasNextPage": True, "endCursor": "c"}}}
            return {"posts": {"edges": [node("older", "2026-09-01T10:00:00Z")],
                              "pageInfo": {"hasNextPage": True, "endCursor": "d"}}}

    poster = Pages()
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    assert perf.fetch_metrics(poster, now=now) == {"new": {"views": 5}}
    assert poster.calls == 2


def test_no_note_until_enough_data():
    scored = perf.score([video(1)], {"t1": stats(10, 3)})
    assert perf.insights_note(scored) == ""


def test_note_names_best_and_worst_openings():
    videos = [video(n, angle="saint" if n < 4 else "practice",
                    style="story moment" if n < 4 else "question") for n in range(8)]
    metrics = {f"t{n}": stats(5000 - n * 600, 45 - n * 5) for n in range(8)}
    note = perf.insights_note(perf.score(videos, metrics))
    assert "Openings that kept people watching" in note
    assert note.index('"Hook 0?"') < note.index('"Hook 7?"')
    assert "Topics, best first: saint, practice" in note
    assert "Kinds of opening, best first: story moment, question" in note
    assert "never copy an old opening line" in note


def test_styles_rotate_before_data_then_favour_winners_and_explore():
    day = date(2026, 12, 7)
    first = perf.suggest_styles([], day)
    assert len(set(first)) == 3 and set(first) <= set(perf.HOOK_STYLES)
    assert perf.suggest_styles([], date(2026, 12, 8)) != first

    videos = [video(n, style="story moment" if n % 2 else "question") for n in range(8)]
    metrics = {f"t{n}": stats(3000 if n % 2 else 100, 40 if n % 2 else 5) for n in range(8)}
    picks = perf.suggest_styles(perf.score(videos, metrics), day)
    assert picks[0] == "story moment"
    assert len(set(picks)) == 3
    assert any(p not in ("story moment", "question") for p in picks)  # still trying new ones


def test_record_saves_posted_shorts_only(tmp_path):
    path = tmp_path / "videos.jsonl"
    packages = [
        {"id": "a", "date": "2026-12-06", "format": "short", "angle": "saint",
         "script": {"title": "T", "hook": "H", "hook_style": "question"},
         "buffer": {"tiktok": "t1", "instagram": "error: queue full"}},
        {"id": "b", "date": "2026-12-06", "format": "short", "status": "blocked"},
        {"id": "c", "date": "2026-12-06", "format": "long", "youtube_id": "y"},
    ]
    assert perf.record(packages, path) == 1
    saved = perf.load_history(path)
    assert saved[0]["posts"] == {"tiktok": "t1"}
    assert saved[0]["hook_style"] == "question"


def test_prompt_carries_style_and_lessons():
    from tests.test_content_pipeline import fake_calendar
    day = fake_calendar().get_day(date(2026, 12, 6))
    prompt = build_prompt(day, "short", "saint", insights="WHAT HAS WORKED SO FAR x",
                          hook_style="story moment")
    assert "Opening style for this video: story moment" in prompt
    assert "WHAT HAS WORKED SO FAR x" in prompt
    long_prompt = build_prompt(day, "long", "gospel", insights="WHAT HAS WORKED SO FAR x",
                               hook_style="story moment")
    assert "WHAT HAS WORKED" not in long_prompt and "Opening style" not in long_prompt

"""End-of-day review: full volume, and follow what is getting views."""

import json
from datetime import date

from soven.content import clip_learning
from soven.studio import review as rv

TODAY = date(2026, 12, 8)          # the day that just ended; 12-05..12-07 are judged


def entry(day, n, angle, views_key):
    return {"id": f"{day}-{n}", "day": day, "posts": {"tiktok": views_key},
            "angle": angle, "hook_style": "bold truth", "hook": f"hook {n}"}


def setup(rows):
    history, metrics = [], {}
    for n, (day, angle, views) in enumerate(rows):
        key = f"p{n}"
        history.append(entry(day, n, angle, key))
        metrics[key] = {"views": views}
    return history, metrics


def test_review_follows_formats_that_beat_the_average(tmp_path, monkeypatch):
    monkeypatch.delenv("AVERAGEKLIPS_DAILY_MAX", raising=False)
    history, metrics = setup([("2026-12-06", "story", 900), ("2026-12-07", "story", 700),
                              ("2026-12-07", "idea", 30), ("2026-12-06", "thinker", 0),
                              ("2026-12-08", "stoic", 5000)])        # too fresh: not judged
    result = rv.review("averageklips", history, metrics, TODAY, folder=tmp_path)
    assert result["target"] == 5                                     # always full volume
    focus = json.loads((tmp_path / "averageklips-focus.json").read_text())
    assert focus["for"] == "2026-12-09" and focus["angle"] == ["story"]
    text = (tmp_path / "averageklips-review.md").read_text()
    assert "Tomorrow (2026-12-09): 5 posts (full volume)" in text and "story (800" in text


def test_no_stats_still_full_volume(tmp_path, monkeypatch):
    from soven.studio import lost_sheep_experiment
    monkeypatch.setattr(lost_sheep_experiment, "ENABLED", False)      # normal volume
    monkeypatch.setattr(lost_sheep_experiment, "CREDITS_RESET", TODAY)
    result = rv.review("lost-sheep", [], {}, TODAY, folder=tmp_path)
    assert result["target"] == 5 and result["focus"]["streamers"] == []
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert "following the proven recipe" in text and "saint" in text


def test_review_file_keeps_one_section_per_day(tmp_path):
    rv.review("lost-sheep", [], {}, TODAY, folder=tmp_path)
    rv.review("lost-sheep", [], {}, TODAY, folder=tmp_path)
    rv.review("lost-sheep", [], {}, date(2026, 12, 9), folder=tmp_path)
    text = (tmp_path / "lost-sheep-review.md").read_text()
    assert text.count("## 2026-12-08") == 1 and text.index("## 2026-12-09") < text.index("## 2026-12-08")


def test_recent_results_count_more():
    today = date(2026, 12, 8)
    assert clip_learning.recency({"day": "2026-12-08"}, today) == 1.0
    assert clip_learning.recency({"day": "2026-12-05"}, today) == 0.5
    assert clip_learning.recency({}, today) == 1.0


def test_foreign_titles_are_skipped():
    from soven.studio.competitors import foreign_title
    assert foreign_title("この家族、空気が読めなさすぎる")
    assert not foreign_title("Marcus Aurelius on anger")
    assert not foreign_title("Seneca was right 😂")


def test_lost_sheep_formats_follow_the_story_recipe_without_data():
    from soven.studio import lost_sheep as ls, research
    learned = ls.LostSheepAnalyst("lost-sheep", None, None, None).empty()
    picks = research.choose_pillars(learned, 5, TODAY, calendar_ok=True)
    assert picks[0] == "saint"                              # calendar slot: the saint's story
    assert picks.index("saints") < 3 and "church fathers" in picks[:4]


class FakeYouTube:
    def __init__(self):
        self.paths = []

    def get(self, path, params):
        self.paths.append(path)
        if path == "search":
            return [{"id": {"videoId": "a"}}, {"id": {"videoId": "b"}}, {"id": {"videoId": "long"}}]
        return [
            {"id": "a", "snippet": {"title": "Marcus Aurelius on fear #stoicism #philosophy",
                                    "channelTitle": "StoicHub", "description": "#mindset"},
             "statistics": {"viewCount": "900000"}, "contentDetails": {"duration": "PT48S"}},
            {"id": "b", "snippet": {"title": "Seneca: time #stoicism", "channelTitle": "Stoa",
                                    "description": "#philosophy"},
             "statistics": {"viewCount": "400000"}, "contentDetails": {"duration": "PT52S"}},
            {"id": "long", "snippet": {"title": "full lecture"}, "statistics": {"viewCount": "5000000"},
             "contentDetails": {"duration": "PT1H2M"}},
            {"id": "es", "snippet": {"title": "La filosofía estoica", "defaultAudioLanguage": "es"},
             "statistics": {"viewCount": "800000"}, "contentDetails": {"duration": "PT40S"}},
        ]


class FakeRouter:
    def route(self, task, prompt):
        assert "Marcus Aurelius" in prompt and "my hook" in prompt
        return ('Here: {"patterns": ["Open on the hardest line"], "example_hooks": ["You are '
                'not tired, you are scared"], "subjects": ["Marcus Aurelius", "Seneca"], '
                '"notes": ["under 50s"]}')


def test_competitor_research_feeds_hooks_hashtags_and_length(isolated_ops):
    from soven.studio import competitors as comp

    search = comp.YouTubeSearch(key="k")
    search.get = FakeYouTube().get
    found = comp.research("averageklips", search, [{"hook": "my hook", "views": 50}], FakeRouter(),
                          folder=isolated_ops)
    assert [v["id"] for v in found["top"]] == ["a", "b"]      # not the 1-hour video or the Spanish one
    assert found["median_seconds"] == 52 and "stoicism" in found["hashtags"]
    assert comp.names("averageklips") == ["marcusaurelius", "seneca"]
    assert comp.length_bucket_of("averageklips") == "45-60s"
    learned = clip_learning.Learned([], channel="averageklips")
    assert "Open on the hardest line" in learned.hook_note()
    # the top videos' length (45-60s) is preferred over the recipe's default
    assert learned.recipe["prefer"]["length"]["45-60s"] > learned.recipe["prefer"]["length"]["60s+"]
    assert "What bigger channels" in "\n".join(comp.report_lines("averageklips"))


def test_seconds_of_iso_durations():
    from soven.studio.competitors import seconds_of
    assert seconds_of("PT58S") == 58 and seconds_of("PT1M5S") == 65 and seconds_of("") == 0


def test_lost_sheep_discovery_leans_on_subjects_getting_views(isolated_ops, monkeypatch):
    from soven.studio import lost_sheep_research, research
    monkeypatch.setattr(lost_sheep_research, "IDEAS_APPROVED", True)
    (isolated_ops / "lost-sheep-competitors.json").write_text(json.dumps(
        {"analysis": "ok", "subjects": ["Ascetics living in caves (stylites)"], "patterns": ["Name a famous saint"]}))
    prompt = research.discovery_prompt([], ["saints"], 5)
    assert "GETTING MANY VIEWS" in prompt and "stylites" in prompt and "Name a famous saint" in prompt
    assert "GETTING MANY VIEWS" not in research.discovery_prompt([], ["saints"], 5, trending="")

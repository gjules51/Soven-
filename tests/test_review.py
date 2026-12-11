"""End-of-day review: full volume, and follow what is getting views."""

import json
from datetime import date

from soven.content import clip_learning, clips
from soven.studio import review as rv

TODAY = date(2026, 12, 8)          # the day that just ended; 12-05..12-07 are judged


def entry(day, n, streamer, views_key):
    return {"id": f"{day}-{n}", "day": day, "posts": {"tiktok": views_key},
            "streamer": streamer, "platform": "twitch", "game": "IRL",
            "hook_style": "tease", "hook": f"hook {n}"}


def setup(rows):
    history, metrics = [], {}
    for n, (day, streamer, views) in enumerate(rows):
        key = f"p{n}"
        history.append(entry(day, n, streamer, key))
        metrics[key] = {"views": views}
    return history, metrics


def test_review_follows_streamers_that_beat_the_average(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPS_DAILY_MAX", raising=False)
    history, metrics = setup([("2026-12-06", "StableRonaldo", 900), ("2026-12-07", "stableronaldo", 700),
                              ("2026-12-07", "odablock", 30), ("2026-12-06", "rprx", 0),
                              ("2026-12-08", "fresh", 5000)])        # too fresh: not judged
    result = rv.review("averageklips", history, metrics, TODAY, folder=tmp_path)
    assert result["target"] == 20                                    # always full volume
    focus = json.loads((tmp_path / "averageklips-focus.json").read_text())
    assert focus["for"] == "2026-12-09"
    assert [s["login"] for s in focus["streamers"]] == ["stableronaldo"]
    text = (tmp_path / "averageklips-review.md").read_text()
    assert "Tomorrow (2026-12-09): 20 posts (full volume)" in text and "stableronaldo (800" in text
    assert clips.trend_streamers("twitch", tmp_path / "averageklips-focus.json") == ["stableronaldo"]
    assert clips.trend_streamers("kick", tmp_path / "averageklips-focus.json") == []


def test_no_stats_still_full_volume(tmp_path):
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


def test_trending_streamer_clip_ranks_higher():
    def c(cid, views, trend=False):
        clip = clips.Clip(cid, "u", "t", "B", "b" + cid, "IRL", views, 30, "2026-12-08T00:00:00Z")
        clip.trend = trend
        return clip
    picked = clip_learning.rank([c("big", 3000), c("hot", 800, trend=True)], 1,
                                clip_learning.Learned([]), lambda clip: "talking")
    assert picked[0].id == "hot"


def test_foreign_titles_are_skipped(monkeypatch):
    monkeypatch.delenv("CLIPS_LANGUAGE", raising=False)
    assert clips.foreign_title("この家族、空気が読めなさすぎる")
    assert not clips.foreign_title("Stable Ronaldo completely lost it")
    assert not clips.foreign_title("xQc reacts 😂")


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
            {"id": "a", "snippet": {"title": "Kai Cenat can't believe this #kaicenat #streamer",
                                    "channelTitle": "ClipsHub", "description": "#twitchclips"},
             "statistics": {"viewCount": "900000"}, "contentDetails": {"duration": "PT18S"}},
            {"id": "b", "snippet": {"title": "xQc loses it #xqc #streamer", "channelTitle": "Clipz",
                                    "description": "#twitchclips"},
             "statistics": {"viewCount": "400000"}, "contentDetails": {"duration": "PT24S"}},
            {"id": "long", "snippet": {"title": "full stream"}, "statistics": {"viewCount": "5000000"},
             "contentDetails": {"duration": "PT1H2M"}},
            {"id": "es", "snippet": {"title": "La pregunta tiene truco", "defaultAudioLanguage": "es"},
             "statistics": {"viewCount": "800000"}, "contentDetails": {"duration": "PT20S"}},
        ]


class FakeRouter:
    def route(self, task, prompt):
        assert "Kai Cenat" in prompt and "my hook" in prompt
        return ('Here: {"patterns": ["Name the streamer first"], "example_hooks": ["Kai Cenat '
                'was NOT ready"], "streamers": ["Kai Cenat", "xQc"], "notes": ["under 25s"]}')


def test_competitor_research_feeds_hooks_hashtags_streamers_and_length(isolated_ops):
    from soven.content import clip_learning, clips
    from soven.studio import competitors as comp

    search = comp.YouTubeSearch(key="k")
    search.get = FakeYouTube().get
    found = comp.research("averageklips", search, [{"hook": "my hook", "views": 50}], FakeRouter(),
                          folder=isolated_ops)
    assert [v["id"] for v in found["top"]] == ["a", "b"]      # not the 1-hour video or the Spanish one
    assert found["median_seconds"] == 24 and "streamer" in found["hashtags"]
    assert comp.names("averageklips") == ["kaicenat", "xqc"]
    assert "kaicenat" in clips.trend_streamers("twitch")
    assert "#streamer" in clips.caption(clips.Clip("c", "u", "t", "B", "b", "IRL", 1, 20, ""))
    learned = clip_learning.Learned([])
    assert "Name the streamer first" in learned.hook_note()
    assert learned.recipe["prefer"]["length"]["20-35s"] > learned.recipe["prefer"]["length"]["35s+"]
    assert "What bigger channels" in "\n".join(comp.report_lines("averageklips"))


def test_seconds_of_iso_durations():
    from soven.studio.competitors import seconds_of
    assert seconds_of("PT58S") == 58 and seconds_of("PT1M5S") == 65 and seconds_of("") == 0


def test_lost_sheep_discovery_leans_on_subjects_getting_views(isolated_ops):
    from soven.studio import research
    (isolated_ops / "lost-sheep-competitors.json").write_text(json.dumps(
        {"subjects": ["Ascetics living in caves (stylites)"], "patterns": ["Name a famous saint"]}))
    prompt = research.discovery_prompt([], ["saints"], 5)
    assert "GETTING MANY VIEWS" in prompt and "stylites" in prompt and "Name a famous saint" in prompt
    assert "GETTING MANY VIEWS" not in research.discovery_prompt([], ["saints"], 5, trending="")


# ---------- speed, titles, niche ----------

from datetime import datetime, timezone  # noqa: E402

NOW = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)


def aged(cid, views, hours, login="s"):
    made = (NOW.timestamp() - hours * 3600)
    return clips.Clip(cid, "u", "t", login.title(), login, "IRL", views, 25,
                      datetime.fromtimestamp(made, timezone.utc).isoformat().replace("+00:00", "Z"))


def test_fresh_spreading_clip_beats_older_bigger_one(monkeypatch):
    fresh, old = aged("fresh", 900, 2), aged("old", 6000, 40)
    assert fresh.heat(NOW) > old.heat(NOW)
    assert clips.acceptable(fresh, 1000, NOW)          # floor drops for clips under 12h
    assert not clips.acceptable(aged("slow", 900, 30), 1000, NOW)


def test_niche_first_then_widen_when_short(monkeypatch):
    monkeypatch.setenv("CLIPS_TRENDING_GAMES", "0")
    monkeypatch.setenv("CLIPS_NICHE", "lacy,jynxzi")
    looked = []

    class Source:
        platform = "twitch"

        def users(self, names):
            looked.append(list(names))
            return [{"login": n, "name": n} for n in names]

        def trending_streamers(self, language, limit):
            return [{"login": "random1", "name": "random1"}]

        def top_clips(self, streamer, since, until, count=10):
            return [aged(f"c-{streamer['login']}", 5000, 5, streamer["login"])]

    picks = clips.pick_clips([Source()], 1, {}, now=NOW)        # 2 niche clips >= 1 x 2: no widening
    assert {c.broadcaster_login for c in picks} <= {"lacy", "jynxzi"} and all(c.niche for c in picks)
    picks = clips.pick_clips([Source()], 3, {}, now=NOW)        # needs 6: widens to trending
    assert "random1" in {c.broadcaster_login for c in picks}


class TitleRouter:
    def __init__(self, reply):
        self.reply = reply

    def route(self, task, prompt):
        assert "Lacy" in prompt and "emoji" in prompt
        return self.reply


def test_chat_style_title_used_in_caption_and_youtube(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    clip = aged("c", 5000, 3, "lacy")
    clip.broadcaster = "Lacy"
    title = clips.write_title(clip, "What just happened to Lacy?", TitleRouter("lacy did NOT see that coming 💀"))
    assert title == "lacy did NOT see that coming 💀"
    caption = clips.caption(clip, "What just happened to Lacy?", title)
    assert caption.startswith(title) and "#Lacy #streamerclips" in caption
    assert clips.shorts_title(clip, "hook", title).startswith(title)
    # bad replies fall back to the hook
    assert clips.write_title(clip, "hook", TitleRouter("#lacy #fyp")) == "hook"
    assert clips.write_title(clip, "hook", None) == "hook"


def test_averageklips_sends_tiktok_to_the_phone_by_default(monkeypatch):
    from soven.studio import averageklips as ak
    monkeypatch.delenv("CLIPS_TIKTOK_MODE", raising=False)
    assert ak.tiktok_by_hand() == {"tiktok"} and ak.DEFAULT_CAPS["tiktok"] == 3
    monkeypatch.setenv("CLIPS_TIKTOK_MODE", "automatic")
    assert ak.tiktok_by_hand() == set()

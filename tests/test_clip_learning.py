"""Learning from each post's results (Buffer is faked). The generic
learner (cl.Learned) is used by both channels; these tests drive it with
clip-shaped candidates."""

from dataclasses import dataclass
from datetime import date

from soven.content import clip_learning as cl


@dataclass
class Clip:
    id: str
    url: str
    title: str
    broadcaster: str
    broadcaster_login: str
    game: str
    views: int
    seconds: float
    created_at: str
    platform: str = "twitch"


def clip(cid, views, game="Fortnite", login="a", seconds=30):
    return Clip(cid, "u", "title", login.title(), login, game, views, seconds, "")


def kind(c):
    return "talking" if c.game == "Just Chatting" else "gameplay"


def scored_post(n, game, score, views=1000, style="tease", hour="15", login=None):
    return {"id": f"p{n}", "game": game, "streamer": login or f"s{n}",
            "kind": "gameplay", "length": "20-35s", "hook_style": style,
            "hour": hour, "hook": f"hook {n}", "views": views, "retention": 0.5,
            "score": score, "name": f"S{n}", "date": f"2026-12-0{n % 9 + 1}"}


def test_no_data_changes_nothing():
    learned = cl.Learned([])
    picks = cl.rank([clip("a", 100), clip("b", 900), clip("c", 500)], 2, learned, kind)
    assert [c.id for c in picks] == ["b", "c"]
    assert learned.hook_note().startswith("Proven for high views")   # the recipe, until own data


def test_recipe_is_followed_until_own_results_are_clear():
    from soven.studio import averageklips as ak
    learned = cl.Learned([], features=ak.FEATURES, pick_keys=("angle",),
                         hook_styles=ak.HOOK_STYLES, channel="averageklips")
    # no own results yet: the channel's proven recipe (stories first)
    assert learned.multiplier({"angle": "story"}) > learned.multiplier({"angle": "discipline"})
    assert learned.hook_style(0, 5, date(2026, 12, 8)) in ("bold truth", "story moment", "question")
    assert "angle" in learned.recipe_keys()


def test_games_that_did_well_are_preferred_and_one_slot_explores():
    posts = ([scored_post(i, "Minecraft", 3.0) for i in range(4)]
             + [scored_post(i + 4, "Chess", 1.0) for i in range(4)])
    # Learning weighs recent posts most, so pin "today" to the posts' week:
    # the test must not depend on the real date.
    learned = cl.Learned(sorted(posts, key=lambda p: -p["score"]), today=date(2026, 12, 9))
    assert learned.ready
    candidates = [clip("chess", 5000, "Chess", "x"), clip("mc", 3000, "Minecraft", "y"),
                  clip("chess2", 4000, "Chess", "z"), clip("new", 2000, "Valorant", "w")]
    picks = cl.rank(candidates, 2, learned, kind)
    assert picks[0].id == "mc"          # fewer views, but Minecraft does better here
    assert picks[1].id == "new"         # experiment: a game not tried yet


def test_effects_are_shrunk_with_little_data():
    posts = [scored_post(i, "Chess", 1.0) for i in range(6)] + [scored_post(9, "Rare", 10.0)]
    learned = cl.Learned(posts, today=date(2026, 12, 9))
    assert 1.0 < learned.effects["game"]["Rare"] <= cl.MAX_EFFECT


def test_hook_styles_use_the_best_and_try_one():
    posts = ([scored_post(i, "G", 3.0, style="question") for i in range(4)]
             + [scored_post(i + 4, "G", 1.0, style="tease") for i in range(4)])
    learned = cl.Learned(posts, today=date(2026, 12, 9))
    day = date(2026, 12, 7)
    assert learned.hook_style(0, 4, day) == "question"
    assert learned.hook_style(3, 4, day) in {"reaction", "bold claim", "stakes"}
    assert "Hooks that kept people watching" in learned.hook_note()


def test_record_and_report(tmp_path):
    history = tmp_path / "clips.jsonl"
    entry = cl.entry_for(clip("c1", 5000), "gameplay", "Wait for it", "tease", 30.2,
                         "2026-12-07T15:00:00Z", {"tiktok": "t1", "youtube": "error: x"},
                         "split")
    cl.record(entry, history)
    saved = cl.performance.load_history(history)[0]
    assert saved["posts"] == {"tiktok": "t1"} and saved["hour"] == "15"

    class FakePoster:
        organization_id = "org"

        def graphql(self, query, variables):
            return {"posts": {"edges": [{"node": {"id": "t1", "channelService": "tiktok",
                    "metrics": [{"type": "views", "value": 1200},
                                {"type": "averageTimeWatched", "value": 15}]}}]}}

    learned = cl.learn(FakePoster(), history)
    assert learned.scored[0]["views"] == 1200
    assert abs(learned.scored[0]["retention"] - 15 / 30.2) < 0.01
    text = cl.report(learned, tmp_path / "report.md")
    assert "Wait for it" in text and "1,200" in text

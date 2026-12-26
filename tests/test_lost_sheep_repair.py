"""What was really posted, late posts, and Lost Sheep's own AI list."""

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from soven.content import performance
from soven.learning import store
from soven.studio import core, lost_sheep as ls, lost_sheep_ai as ai, lost_sheep_repair as rp

DAY = date(2026, 12, 28)          # a Monday: no long video
NOW = datetime(2026, 12, 28, 10, 40, tzinfo=timezone.utc)
CAPTION = "{} #orthodox #orthodoxchristian #faith"


def post(pid, title, service="tiktok", at="2026-12-28T12:00:00.000Z", status="scheduled", **more):
    return {"id": pid, "channelService": service, "status": status, "createdAt": at, "dueAt": at,
            "sentAt": None, "error": None, "channelId": f"c-{service}", "text": CAPTION.format(title), **more}


class Buffer:
    """Buffer with these posts, two to a page; words: what a post says."""

    def __init__(self, posts=(), source="https://b.s3.amazonaws.com/v.mp4", words=None):
        self.posts, self.source, self.words = list(posts), source, words
        self.organization_id = "org"

    def channels(self):
        return [{"id": "c-instagram"}, {"id": "c-tiktok"}]

    def graphql(self, query, variables=None):
        if query is rp.FILE:
            assets = [{"mimeType": "video/mp4", "source": self.source}] if self.source else []
            return {"post": {"text": self.words or CAPTION.format(variables["id"][2:]),
                             "assets": assets}}
        assert query is rp.POSTS
        start = int(variables["after"] or 0)
        return {"posts": {"edges": [{"node": p} for p in self.posts[start:start + 2]],
                          "pageInfo": {"hasNextPage": start + 2 < len(self.posts),
                                       "endCursor": str(start + 2)}}}


class Service:
    """The parts of YouTube's API that are used: three uploads to a page."""

    def __init__(self, items, hidden=()):
        self.items, self.hidden, self.empty = items, hidden, {}

    def channels(self):
        return self._list(lambda **k: {"items": [
            {"contentDetails": {"relatedPlaylists": {"uploads": "u"}}}]})

    def playlistItems(self):
        def page(pageToken=None, **k):
            n = int(pageToken or 0)
            if n in self.empty:
                return self.empty[n]
            out = {"items": [{"contentDetails": {"videoId": i["id"]},
                              "snippet": {"publishedAt": i["snippet"]["publishedAt"]}}
                             for i in self.items[n:n + 3]],
                   "pageInfo": {"totalResults": len(self.items)}}
            return {**out, "nextPageToken": str(n + 3)} if n + 3 < len(self.items) else out
        return self._list(page)

    def videos(self):
        return self._list(lambda id, **k: {"items": [
            i for i in self.items if i["id"] in id.split(",") and i["id"] not in self.hidden]})

    @staticmethod
    def _list(answer):
        return SimpleNamespace(list=lambda **k: SimpleNamespace(execute=lambda: answer(**k)))


def clip(vid, title, at="2026-12-28T12:00:00Z", public=True, seconds=55, text=None):
    status = {"privacyStatus": "public"} if public else {"privacyStatus": "private", "publishAt": at}
    return {"id": vid, "status": status, "contentDetails": {"duration": f"PT{seconds}S"},
            "snippet": {"title": title, "publishedAt": at, "description": text or (
                "About.\n\nThis video was made with the help of AI. Scripture and the lives "
                "of the saints are taken from the Orthodox Church calendar.")}}


class YouTube:
    def __init__(self, items=(), error=None, hidden=()):
        self._service = Service(list(items), hidden)
        self.uploads, self.error = [], error

    @property
    def service(self):
        if isinstance(self.error, str):
            raise RuntimeError(self.error)
        return self._service

    def upload(self, path, package, privacy="private", publish_at=None):
        if self.error:
            raise self.error
        assert package["status"] == "approved"
        self.uploads.append((package["script"]["title"], privacy, publish_at,
                             Path(path).read_bytes()))
        return f"late{len(self.uploads)}"


def short(n, title, day="2026-12-28", youtube="", **posts):
    return {"id": f"{day}-short-{n}", "date": day, "title": title, "youtube_id": youtube,
            "posts": posts}


@pytest.fixture
def home(tmp_path):
    (tmp_path / "lost-sheep").mkdir()
    return SimpleNamespace(shorts=tmp_path / "videos.jsonl",
                           longs=tmp_path / "lost-sheep" / "long-videos.jsonl")


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def publisher(uploader=None, buffer=None, cap=6, privacy="public"):
    p = ls.LostSheepPublisher("lost-sheep", uploader, buffer, privacy=privacy,
                              limits=SimpleNamespace(cap=lambda *a: cap))
    p.extras = lambda *a: None
    return p


def plan(tmp_path, target=5, **extra):
    made = core.Plan("lost-sheep", DAY, target, 0, 0, "", "post", False, [], {}, extra=extra)
    made.journal = core.Journal("lost-sheep", tmp_path / "ops", echo=lambda _: None)
    return made


# ---------- what was really posted ----------

def test_a_short_lost_in_a_crash_is_found_and_added_once(home):
    write(home.shorts, [short(1, "Known", youtube="y1", tiktok="t1", instagram="i1")])
    pub = publisher(YouTube([clip("y1", "Known #Shorts"), clip("y2", "Lost: One #Shorts", public=False)]),
                    Buffer([post("t1", "Known"), post("i1", "Known", "instagram"),
                            post("t2", "Lost: One"), post("i2", "Lost: One", "instagram")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert [r["id"] for r in found["shorts"]] == ["2026-12-28-short-2"]
    _, lost = performance.load_history(home.shorts)
    assert (lost["youtube_id"], lost["posts"], lost["date"], lost["hour"], lost["title"]) == (
        "y2", {"tiktok": "t2", "instagram": "i2"}, "2026-12-28", "12", "Lost: One")
    before = home.shorts.read_bytes()
    again = rp.check(pub, DAY, home.shorts, home.longs)
    assert again["notes"] == [] and home.shorts.read_bytes() == before


def test_a_lost_video_counts_toward_the_day(home, tmp_path):
    write(home.shorts, [])
    rp.check(publisher(None, Buffer([post("t2", "Lost")])), DAY, home.shorts, home.longs)
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY, history=home.shorts)
    made = analyst.plan(None, "post", None, False)
    assert (made.done, made.batch) == (1, made.target - 1)


def test_an_unknown_id_is_added_without_touching_the_line(home):
    write(home.shorts, [short(1, "Known", tiktok="t1")])
    before = home.shorts.read_bytes()
    pub = publisher(YouTube([clip("y1", "Known #Shorts")]), Buffer([post("i1", "Known", "instagram")]))
    rp.check(pub, DAY, home.shorts, home.longs)
    assert home.shorts.read_bytes() == before
    row, = performance.load_history(home.shorts)
    assert row["youtube_id"] == "y1" and row["posts"] == {"tiktok": "t1", "instagram": "i1"}


def test_a_lost_long_video_goes_to_its_own_history(home):
    pub = publisher(YouTube([clip("L", "The Gospel", seconds=0) | {
        "contentDetails": {"duration": "PT8M3S"}}]))
    rp.check(pub, DAY, home.shorts, home.longs)
    row, = performance.load_history(home.longs)
    assert (row["id"], row["youtube_id"]) == ("2026-12-28-long", "L")
    assert performance.load_history(home.shorts) == []


def test_what_soven_did_not_make_is_left_alone(home):
    private = clip("t", "Private test", public=True)
    private["status"] = {"privacyStatus": "private"}
    mine = post("x", "Holiday greetings")
    mine["text"] = "Holiday greetings #family"
    elsewhere = {**post("e", "Other account"), "channelId": "c-other"}
    pub = publisher(YouTube([private, clip("h", "By hand", text="Hello")]),
                    Buffer([mine, elsewhere, post("d", "Draft", status="draft")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert not (found["shorts"] or found["longs"] or found["repairs"] or found["notes"])


def test_failed_and_double_posts_are_reported(home):
    write(home.shorts, [short(1, "Known", youtube="y1", tiktok="t1")])
    pub = publisher(YouTube([clip("y9", "Known #Shorts")]), Buffer([
        post("t1", "Known", status="error", error={"message": "Token expired"}),
        post("t9", "Known"), post("t5", "Never out", status="error"),
        post("t0", "Long ago", status="error", at="2026-12-23T12:00:00Z")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    notes = " ".join(found["notes"])
    assert "Token expired" not in notes and notes.count("posted twice?") == 2
    assert "Never out" in notes and "Long ago" not in notes
    assert not found["shorts"] and not found["repairs"]


def test_one_platform_down_does_not_hide_the_other(home):
    pub = publisher(YouTube(error="login"), Buffer([post("t2", "Lost")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert len(found["shorts"]) == 1
    assert any("against YouTube" in n for n in found["notes"])


def test_titles_are_compared_whole(home):
    long_title = "The Same Beginning Of A Very Long Title That Goes On And On Until It Differs At The End "
    write(home.shorts, [short(1, long_title + "One", tiktok="t1"), short(2, "Psalm #23: Rest", tiktok="t2")])
    pub = publisher(YouTube([clip("y9", long_title + "Two"), clip("y2", "Psalm #23: Rest #Shorts")]),
                    Buffer([post("i2", "Psalm #23: Rest", "instagram")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert [r["youtube_id"] for r in found["shorts"]] == ["y9"]
    rows = {v["id"]: v for v in performance.load_history(home.shorts)}
    assert rows["2026-12-28-short-2"]["youtube_id"] == "y2"
    assert rows["2026-12-28-short-2"]["posts"]["instagram"] == "i2"


def test_an_uncertain_match_changes_nothing(home):
    """The same title long ago, twice in the history, or on a long video."""

    write(home.shorts, [short(1, "Old", "2026-12-10", tiktok="t"), short(1, "Twice", tiktok="a"),
                        short(2, "Twice", tiktok="b")])
    write(home.longs, [{"id": "L", "date": "2026-12-28", "title": "Gospel", "youtube_id": "x"}])
    pub = publisher(YouTube([clip("y1", "Old"), clip("y2", "Twice"), clip("y3", "Gospel", seconds=0) | {
        "contentDetails": {"duration": "PT9M"}}]), Buffer([post("b1", "Old", "instagram")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert not (found["repairs"] or found["shorts"] or found["longs"]) and len(found["notes"]) == 4


def test_two_candidates_are_never_chosen_between(home):
    write(home.shorts, [short(1, "A", tiktok="t")])
    pub = publisher(YouTube([clip("y1", "A"), clip("y2", "A")]),
                    Buffer([post("i1", "A", "instagram"), post("i2", "A", "instagram")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert not found["repairs"] and len(found["notes"]) == 4
    write(home.shorts, [])                                 # and none of it is in the history
    row, = rp.check(pub, DAY, home.shorts, home.longs)["shorts"]
    assert (row["youtube_id"], row["posts"]) == ("", {})   # the day counts it, no ID is guessed
    write(home.shorts, [])
    for other in (not_public(clip("y2", "A", text="By hand"), "private"),
                  clip("y2", "A", seconds=600)):           # one is enough to be unsure
        found = rp.check(publisher(YouTube([clip("y1", "A"), other]), None), DAY, home.shorts, home.longs)
        assert not any(r["youtube_id"] for r in found["shorts"])
        write(home.shorts, [])


def test_a_video_of_unknown_length_waits(home):
    unknown = clip("y", "A") | {"contentDetails": {}}
    found = rp.check(publisher(YouTube([unknown]), None), DAY, home.shorts, home.longs)
    assert not found["shorts"] and "how long" in found["notes"][0]
    missed(home, old(1))
    tube = YouTube([clip("y", "Old 1", at="2026-12-24T12:00:00Z") | {"contentDetails": {}}])
    assert late(home, home.shorts.parent, tube)[0] == 0 and tube.uploads == []
    assert not performance.load_history(home.shorts)[0]["youtube_id"]


def test_a_lost_video_keeps_its_own_youtube_day(home):
    found = rp.check(publisher(YouTube([clip("y", "A", at="2026-12-27T12:00:00Z")]), Buffer(
        [post("t", "A", at="2026-12-26T12:00:00Z"), post("i", "A", "instagram", at="2026-12-23T12:00:00Z")])),
        DAY, home.shorts, home.longs)
    row, = found["shorts"]                                 # three days from first to last
    assert row["posts"] == {"tiktok": "t"} and row["youtube_at"] == "2026-12-27T12:00:00Z"


def test_a_lost_video_is_put_together_from_the_same_days_only(home):
    posts = [post("t1", "A"), post("i1", "A", "instagram", at="2026-12-23T12:00:00Z")]
    found = rp.check(publisher(YouTube([clip("y", "A")]), Buffer(posts)), DAY, home.shorts, home.longs)
    row, = found["shorts"]
    assert row["posts"] == {"tiktok": "t1"} and row["youtube_id"] == "y"
    assert row["youtube_uploaded"] == "2026-12-28" and any("twice?" in n for n in found["notes"])


def test_a_late_try_only_widens_the_days_for_youtube(home):
    write(home.shorts, [short(1, "A", "2026-12-16", tiktok="t")])
    write(performance.repairs_file(home.shorts), [{"id": "2026-12-16-short-1", "tried": "2026-12-27"}])
    found = rp.check(publisher(YouTube([clip("y", "A")]), Buffer([post("i", "A", "instagram")])),
                     DAY, home.shorts, home.longs)
    assert [r.get("youtube_id") for r in found["repairs"]] == ["y"] and "twice?" in found["notes"][0]


def test_the_public_journal_gets_no_foreign_words():
    class HttpError(Exception):
        resp = SimpleNamespace(status=403)
    assert rp.why(HttpError("https://x?key=SECRET")) == "HttpError 403"
    assert rp.why(RuntimeError("SECRET")) == "RuntimeError" and rp.why(rp.Told("mine")) == "mine"
    assert ai.plain("Error code: 401 - {'message': 'Incorrect API key provided: sk-SECRET'}") == (
        "the key was refused (401)")
    assert ai.plain("Error code: 400 - credit balance SECRET") == "out of credit (400)"
    assert ai.plain(KeyError("SECRET")) == "KeyError"
    assert ai.plain(RuntimeError("timed out at https://x?key=SECRET")) == "timed out"
    assert ai.plain(RuntimeError("declined SECRET")) == "RuntimeError"
    assert ai.plain(RuntimeError("the answer was empty SECRET")) == "RuntimeError"
    assert ai.plain(RuntimeError("the answer was empty")) == "the answer was empty"


# ---------- YouTube, later ----------

def fetch(url, path):
    path.write_bytes(b"film")
    return path


def missed(home, *rows):
    write(home.shorts, rows)
    for r in rows:
        rp.note_missed({**r, "format": "short", "script": {"title": r["title"]},
                        "buffer": r["posts"]}, home.shorts)
    kept = performance.load_history(rp.missed_file(home.shorts))
    assert not kept or kept[-1].get("failed")
    for line in kept:
        line.pop("failed", None)                           # the real day; these tests have their own
    write(rp.missed_file(home.shorts), kept)


def old(n, day="2026-12-24", **more):
    """Without a YouTube ID; its post IDs end in its title (see Buffer)."""

    return short(n, f"Old {n}", day, instagram=f"i:Old {n}", tiktok=f"t:Old {n}", **more)


def late(home, tmp_path, tube, buffer=None, cap=20, now=NOW, made=None, **options):
    made = made or plan(tmp_path, target=0)
    sent = rp.retry(publisher(tube, buffer or Buffer(), cap, options.pop("privacy", "public")),
                    made, history=home.shorts, long_history=home.longs, now=now, **{"fetch": fetch, "save": lambda: "", **options})
    return sent, made.journal.entry["attention"]


def test_youtube_gets_what_it_missed_within_the_limit(home, tmp_path):
    today = [short(n, f"Today {n}", youtube=f"y{n}") for n in range(1, 6)]
    missed(home, old(1), old(2), *today)
    tube, saves = YouTube(), []
    sent = late(home, tmp_path, tube, cap=6, made=plan(tmp_path), save=lambda: saves.append(
        len(tube.uploads)) or "")
    assert sent == (1, [])                                 # 6 a day, 5 are today's
    assert tube.uploads == [("Old 2", "public", "2026-12-28T13:30:00Z", b"film")]
    assert saves == [0, 1]                                 # the try is saved before the upload
    row = next(v for v in performance.load_history(home.shorts) if v["title"] == "Old 2")
    assert (row["youtube_id"], row["youtube_uploaded"], row["youtube_at"]) == (
        "late1", "2026-12-28", "2026-12-28T13:30:00Z")
    assert late(home, tmp_path, tube, cap=6, made=plan(tmp_path))[0] == 0


@pytest.mark.parametrize("done, long_day, room", [(5, False, 1), (5, True, 0), (3, False, 1)])
def test_todays_own_videos_come_first(home, tmp_path, done, long_day, room):
    today = [short(n, f"T{n}", youtube=f"y{n}") for n in range(done)]
    assert rp.youtube_room(plan(tmp_path, long_day=long_day), today, [], 6) == room


def test_every_upload_made_today_counts(home, tmp_path):
    day, made = "2026-12-28", plan(tmp_path, target=0)
    history = [{**old(1), "youtube_id": "a", "youtube_uploaded": day},     # an old Short, today
               {**old(2), "youtube_tried": day},                          # nobody knows
               short(1, "Today, no answer")]
    there = [{"id": "a", "uploaded": day}, {"id": "b", "uploaded": day},   # b: not in the history
             {"id": "c", "uploaded": "2026-12-27"}]
    assert rp.youtube_room(made, history, [], 6, there) == 2
    assert rp.youtube_room(made, history, [{"date": day, "youtube_id": "L"}], 6, there) == 1


def test_the_days_own_plan_counts_late_uploads_too(home, tmp_path):
    write(home.shorts, [old(1)])
    write(performance.repairs_file(home.shorts), [
        {"id": "2026-12-24-short-1", "youtube_id": "a", "uploaded": "2026-12-28"}])
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY, history=home.shorts)
    assert analyst.plan(None, "post", None, False).allowance["youtube"] == 5


def test_an_uncertain_upload_and_a_hand_made_one_take_their_place(home, tmp_path):
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY, history=home.shorts)
    analyst.uploads = [{"id": "by-hand", "uploaded": "2026-12-28"}, {"id": "o", "uploaded": "2026-12-27"}]
    made = analyst.plan(None, "post", None, False)
    assert made.allowance["youtube"] == 5
    made.journal, made.slots = core.Journal("lost-sheep", tmp_path / "ops", echo=lambda _: None), []

    def publish(tube, kind):
        package = {"id": "p", "date": "2026-12-28", "format": kind, "path": str(tmp_path / "p.json"),
                   "status": "approved", "script": {"title": "T"}}
        return publisher(tube).publish(core.Item("i", {}, {}, {"video": __file__, "package": package}), 0, made)
    publish(YouTube(error=TimeoutError()), "short")
    assert made.allowance["youtube"] == 4                  # it may have arrived
    made.allowance["youtube"], tube = 1, YouTube()
    assert "youtube" in publish(tube, "long") and made.allowance["youtube"] == 0
    assert "youtube" not in publish(tube, "long") and "youtube" not in publish(tube, "short")
    made.extra["long_kept"] = 1                            # Sunday: its place was kept free
    assert "youtube" in publish(tube, "long") and "youtube" not in publish(tube, "long")
    assert len(tube.uploads) == 2


def test_a_long_video_without_room_is_not_even_made(tmp_path, monkeypatch):
    made = plan(tmp_path)
    made.allowance = {"youtube": 0}
    calendar = SimpleNamespace(get_day=lambda d: SimpleNamespace(stories=["s"], title="t"))
    op = SimpleNamespace(research=SimpleNamespace(calendar=calendar), journal=made.journal,
                         publishing=publisher(YouTube()), production=None)   # would fail if used
    assert ls.make_long(op, made, "post") is False
    assert "limit" in made.journal.entry["attention"][0]


def test_a_few_a_day_however_often_it_runs(home, tmp_path):
    missed(home, *[old(n) for n in range(1, 8)])
    tube = YouTube()
    for expected in (3, 0):
        assert late(home, tmp_path, tube)[0] == expected
    assert [u[2][11:16] for u in tube.uploads] == ["13:30", "16:30", "19:30"]


def test_a_moment_is_used_once(home, tmp_path):
    missed(home, old(1))
    tube = YouTube([clip("s", "Other", at="2026-12-28T13:30:00Z", public=False)])
    late(home, tmp_path, tube)
    assert tube.uploads[0][2] == "2026-12-28T16:30:00Z"
    assert rp.times(NOW.replace(hour=23))[0] == "2026-12-29T13:30:00Z"


def test_never_on_the_day_it_failed(home, tmp_path):
    """The upload may have arrived although the answer didn't."""

    missed(home, old(1, "2026-12-28"))
    tube = YouTube()
    assert late(home, tmp_path, tube) == (0, []) and tube.uploads == []


def test_what_is_there_already_is_noted_not_sent(home, tmp_path):
    missed(home, old(1))
    write(performance.repairs_file(home.shorts), [])
    newer = [clip(f"n{n}", f"New {n}") for n in range(4)]              # it is on the second page
    tube = YouTube([*newer, clip("there", "Old 1 #Shorts", at="2026-12-24T12:00:00Z")])
    assert late(home, tmp_path, tube) == (0, []) and tube.uploads == []
    assert performance.load_history(home.shorts)[0]["youtube_id"] == "there"


def not_public(clip, state):
    return {**clip, "status": {"privacyStatus": state}}


@pytest.mark.parametrize("there", [
    [not_public(clip("p", "Old 1", at="2026-12-24T12:00:00Z"), "private")],
    [not_public(clip("p", "Old 1", at="2026-12-24T12:00:00Z"), "unlisted")],
    [clip("p", "Old 1", at="2026-12-24T12:00:00Z", text="By hand")],
    [clip("p", "Old 1", at="2026-11-24T12:00:00Z")],
    [clip("p", "Old 1", at="2026-12-24T12:00:00Z"), clip("q", "Old 1", at="2026-12-24T12:00:00Z")],
    [clip("p", "Old 1", at="2026-12-24T12:00:00Z") | {"contentDetails": {"duration": "PT9M"}}]])
def test_anything_with_its_title_keeps_it_from_going_up_again(home, tmp_path, there):
    missed(home, old(1))
    tube = YouTube(there)
    sent, notes = late(home, tmp_path, tube)
    assert sent == 0 and tube.uploads == [] and len(notes) == 1
    assert not performance.load_history(home.shorts)[0]["youtube_id"]


@pytest.mark.parametrize("tube", [YouTube(error="login"),
                                  YouTube([clip("a", "A"), clip("b", "B")], hidden=("b",))])
def test_nothing_is_sent_when_youtubes_list_is_not_complete(home, tmp_path, tube):
    missed(home, old(1))
    sent, notes = late(home, tmp_path, tube)
    assert sent == 0 and tube.uploads == [] and len(notes) == 1


def test_an_empty_or_backward_list_is_not_believed(home, tmp_path):
    missed(home, old(1))
    clips = [clip(f"n{n}", f"New {n}") for n in range(4)]
    for empty in ({0: {"items": [], "pageInfo": {"totalResults": 4}}}, {3: {"items": []}},
                  {0: {"pageInfo": {}}}):
        tube = YouTube(clips)
        tube._service.empty = empty
        assert late(home, tmp_path, tube)[0] == 0 and tube.uploads == []
    missed(home, old(1), *[short(n, f"N{n}", "2026-12-26", youtube=f"known{n}") for n in range(1, 5)])
    tube = YouTube(clips)                                  # none of the known ones is listed
    sent, notes = late(home, tmp_path, tube)
    assert sent == 0 and "lacks videos" in notes[0]
    assert late(home, tmp_path, YouTube([clip(f"known{n}", f"N{n}") for n in range(1, 5)]))[0] == 1
    assert rp.youtube_videos(Service([]), "2026-12-01") == []


def test_a_list_that_ends_too_soon_is_not_believed(home, tmp_path):
    missed(home, old(1))
    clips = [clip(f"n{n}", f"New {n}") for n in range(4)]
    for page in ({"items": []}, {**Service(clips).playlistItems().list().execute(),
                                 "nextPageToken": None}):  # says nothing, or ends too soon
        tube = YouTube(clips)
        tube._service.empty = {0: page}
        assert late(home, tmp_path, tube)[0] == 0 and tube.uploads == []


@pytest.mark.parametrize("pages", [
    {0: ("n0 n1 n2", 5), 3: ("n3", 5)},                    # one short of its own count
    {0: ("n0 n1 n2", 5), 3: ("n3", None)},                 # the last page says no count
    {0: ("n0 n1 n2", 5), 3: ("n3", 4)},                    # two counts
    {0: ("n0 n1 n2", 5), 3: ("n2 n3", 5)}])                # one video on two pages
def test_a_list_must_match_youtubes_own_count(home, tmp_path, pages):
    missed(home, old(1))
    clips = [clip(f"n{n}", f"New {n}") for n in range(4)]
    tube = YouTube(clips)
    for start, (ids, total) in pages.items():
        tube._service.empty[start] = {
            "items": [{"contentDetails": {"videoId": i}, "snippet": {
                "publishedAt": "2026-12-28T12:00:00Z"}} for i in ids.split()],
            "pageInfo": {"totalResults": total}, **({} if start else {"nextPageToken": "3"})}
    sent, notes = late(home, tmp_path, tube)
    assert sent == 0 and tube.uploads == [] and "it counts" in notes[0]


def test_an_older_twin_makes_a_title_unsure(home):
    write(home.shorts, [short(1, "A", tiktok="t")])
    tube = YouTube([clip("new", "A"), clip("old", "A", at="2026-10-01T12:00:00Z")])
    found = rp.check(publisher(tube, None), DAY, home.shorts, home.longs)
    assert not found["repairs"] and "twice?" in found["notes"][0]


def test_late_uploads_stay_inside_what_the_run_has_left(home, tmp_path):
    missed(home, old(1), old(2), old(3))
    made = plan(tmp_path, target=0)
    made.allowance = {"youtube": 1}                        # one more than the history shows is used
    assert late(home, tmp_path, YouTube(), made=made)[0] == 1


@pytest.mark.parametrize("error, long_too", [("quotaExceeded", False),
                                             ("Max retries exceeded with url", True)])
def test_a_full_quota_ends_the_long_video_too(tmp_path, error, long_too):
    made, pub = plan(tmp_path), publisher(YouTube(error=RuntimeError(error)))
    made.allowance, made.extra["long_kept"] = {"youtube": 3}, 1
    pub.limits.hit = lambda *a: None
    package = {"id": "p", "date": "2026-12-28", "format": "short", "path": str(tmp_path / "p.json"),
               "script": {"title": "T"}}
    pub.publish(core.Item("i", {}, {}, {"video": __file__, "package": package}), 0, made)
    assert pub.youtube_open(made, False) is long_too and not pub.youtube_open(made, True)


def test_midnight_during_the_save_and_bad_words(home, tmp_path, monkeypatch):
    missed(home, old(1), old(2))
    kept = performance.load_history(rp.missed_file(home.shorts))
    kept[1]["script"]["description"] = 5                   # "Old 2", the first in line
    write(rp.missed_file(home.shorts), kept)
    tube = YouTube()
    sent, notes = late(home, tmp_path, tube)
    assert sent == 1 and tube.uploads[0][0] == "Old 1" and "words can't be used" in notes[0]
    missed(home, old(3))
    moment = [NOW]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment[0]
    monkeypatch.setattr(rp, "datetime", Clock)
    tube = YouTube([clip("late1", "Old 1")])
    late(home, tmp_path, tube, now=None,
         save=lambda: moment.__setitem__(0, NOW.replace(day=29, hour=0)) or "")
    assert tube.uploads == []


def test_an_old_video_with_the_title_is_seen_however_far_back(home, tmp_path):
    missed(home, old(1))
    tube = YouTube([clip(f"n{n}", f"New {n}", at=f"2026-12-{20 - n}T12:00:00Z") for n in range(8)]
                   + [clip("first", "Old 1", at="2026-06-01T12:00:00Z")])
    assert late(home, tmp_path, tube)[0] == 0 and tube.uploads == []


def test_yesterdays_videos_must_be_on_the_list(home, tmp_path):
    before = [short(n, f"N{n}", "2026-12-20", youtube=f"k{n}") for n in range(1, 10)]
    missed(home, *before, old(1, "2026-12-27"), short(2, "Y", "2026-12-27", youtube="y"))
    tube = YouTube([clip(v["youtube_id"], v["title"], at="2026-12-20T12:00:00Z") for v in before])
    sent, notes = late(home, tmp_path, tube)               # nine of ten, but not yesterday's
    assert sent == 0 and "lacks videos" in notes[0]


def test_a_late_id_not_listed_yet_does_not_stop_the_same_day(home, tmp_path):
    missed(home, old(1), old(2), old(3))
    tube = YouTube()
    assert late(home, tmp_path, tube, cap=1)[0] == 1
    assert late(home, tmp_path, tube)[0] == 2              # its own upload is from today


def test_an_id_of_another_video_is_never_given_out(home, tmp_path):
    missed(home, old(1), short(5, "Renamed", "2026-12-24", youtube="p"))
    tube = YouTube([clip("p", "Old 1", at="2026-12-24T12:00:00Z")])
    assert late(home, tmp_path, tube)[0] == 0 and tube.uploads == []
    assert not performance.load_history(home.shorts)[0]["youtube_id"]


def test_the_plan_gets_youtubes_own_list_and_a_finished_day_stays_green(monkeypatch, home):
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    monkeypatch.setattr(ls, "is_long_day", lambda day: False)
    monkeypatch.setattr(performance, "HISTORY", home.shorts)
    monkeypatch.setattr(ls, "LONG_HISTORY", home.longs)
    whole, seen = rp.check, []
    monkeypatch.setattr(rp, "check", lambda pub, day: whole(pub, day, home.shorts, home.longs))
    analytics = SimpleNamespace(unsaved="", long_day=False)
    args = SimpleNamespace(date=None, list=False, build=False, long=False, now=False,
                           privacy="public", count=None)
    today = datetime.now(timezone.utc).date().isoformat()
    for tube in (YouTube([clip("hand", "Mine", at=f"{today}T01:00:00Z", text="By hand")]), None):
        monkeypatch.setattr(ls, "build", lambda *a, **k: SimpleNamespace(
            analytics=analytics, publishing=publisher(tube), journal=plan(home.shorts.parent).journal,
            run=lambda *a, after=None: seen.append((after is not None, len(analytics.uploads))) or 0))
        assert ls.main(args) == 0
    assert seen == [(True, 1), (False, 0)]


def test_sunday_keeps_a_place_for_the_long_video(home, tmp_path):
    limits = core.PlatformLimits(tmp_path / "l.json", ls.DEFAULT_CAPS, "NONE")
    analyst = ls.LostSheepAnalyst("lost-sheep", None, limits, None, day=DAY, history=home.shorts,
                                  long_day=True)
    for used, shorts, kept in ((0, 5, 1), (5, 0, 1), (6, 0, 0)):
        analyst.uploads = [{"id": f"u{n}", "uploaded": "2026-12-28"} for n in range(used)]
        made = analyst.plan(None, "post", None, False)
        assert (made.allowance["youtube"], made.extra["long_kept"]) == (shorts, kept)


def test_one_title_twice_in_the_history_is_never_matched(home, tmp_path):
    twin = {**old(2), "title": "Old 1", "posts": {"tiktok": "u:Old 1"}}
    missed(home, old(1), twin)
    for there in ([], [clip("p", "Old 1", at="2026-12-24T12:00:00Z")]):
        tube = YouTube(there)
        assert late(home, tmp_path, tube)[0] == 0 and tube.uploads == []
        assert not any(v["youtube_id"] for v in performance.load_history(home.shorts))


def test_a_line_that_cannot_be_read_does_not_hold_up_the_others():
    good = {"id": "2026-12-24-short-1", "posts": {"tiktok": "t:Old 1"}, "script": {"title": "Old 1"}}
    bad = [{"id": "x"}, {**good, "script": None}, {**good, "posts": None}]
    broken = {**old(2), "date": "no day"}
    assert len(rp.waiting([broken, {"id": "y"}, old(1)], bad + [good, {**good, "id": broken["id"]}],
                          "2026-12-28")) == 1
    assert not rp.waiting([old(1)], [{**good, "failed": "2026-12-28"}], "2026-12-28")


def test_a_silent_buffer_is_asked_twice_only_and_midnight_ends_it(home, tmp_path, monkeypatch):
    missed(home, *[old(n) for n in range(1, 6)])
    asked = []

    class Silent(Buffer):
        def graphql(self, query, variables=None):
            asked.append(1)
            raise TimeoutError
    assert late(home, tmp_path, YouTube(), Silent())[0] == 0 and len(asked) == 2
    moments = [NOW, NOW, NOW, NOW.replace(hour=23, minute=59), NOW.replace(day=29, hour=0)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moments.pop(0) if len(moments) > 1 else moments[0]
    monkeypatch.setattr(rp, "datetime", Clock)
    tube = YouTube()
    assert late(home, tmp_path, tube, now=None)[0] == 1 and len(tube.uploads) == 1


def test_one_bad_entry_does_not_hold_up_the_others(home, tmp_path):
    missed(home, old(1), old(2))
    tube, buffer = YouTube(), Buffer()
    whole = buffer.graphql

    def graphql(query, variables=None):
        reply = whole(query, variables)
        if variables.get("id", "").endswith("Old 2"):
            reply["post"]["assets"] *= 2                    # which file is it?
        return reply
    buffer.graphql = graphql
    sent, notes = late(home, tmp_path, tube, buffer)
    assert sent == 1 and tube.uploads[0][0] == "Old 1" and "2 video files" in notes[0]


def test_a_lost_answer_keeps_its_moment(home, tmp_path):
    missed(home, old(1), old(2))
    late(home, tmp_path, YouTube(error=ValueError()))
    tube = YouTube()
    late(home, tmp_path, tube)
    assert tube.uploads[0][2] == "2026-12-28T16:30:00Z"


def test_what_was_missed_long_ago_stays_missed(home, tmp_path):
    words = {"id": "2026-10-01-short-1", "posts": {"tiktok": "t:Old 1"}, "script": {"title": "Old 1"}}
    assert rp.waiting([old(1, "2026-10-01")], [words], "2026-11-20")
    assert not rp.waiting([old(1, "2026-10-01")], [words], "2026-12-28")


def test_a_failed_upload_ends_the_round_and_is_tried_another_day(home, tmp_path):
    missed(home, old(1), old(2))
    broken = YouTube(error=ValueError("https://secret"))
    sent, notes = late(home, tmp_path, broken)
    assert sent == 0 and len(notes) == 1 and "secret" not in notes[0]
    tube = YouTube()
    assert late(home, tmp_path, tube)[0] == 1 and tube.uploads[0][0] == "Old 1"
    tomorrow = plan(tmp_path, target=0)
    tomorrow.day = date(2026, 12, 29)
    assert late(home, tmp_path, tube, made=tomorrow, now=NOW.replace(day=29))[0] == 0   # not listed yet
    tube._service.items.append(clip("late1", "Old 1"))
    assert late(home, tmp_path, tube, made=tomorrow, now=NOW.replace(day=29))[0] == 1
    assert tube.uploads[1][0] == "Old 2"


def test_an_upload_whose_answer_got_lost_is_found_the_next_day(home, tmp_path):
    missed(home, old(1))
    write(performance.repairs_file(home.shorts), [{"id": "2026-12-24-short-1", "tried": "2026-12-27"}])
    tube = YouTube([clip("arrived", "Old 1 #Shorts", at="2026-12-27T13:30:00Z")])
    found = rp.check(publisher(tube, Buffer()), DAY, home.shorts, home.longs)
    assert [r["youtube_id"] for r in found["repairs"]] == ["arrived"]
    assert late(home, tmp_path, tube) == (0, []) and tube.uploads == []


def test_the_words_must_be_this_videos(home, tmp_path):
    missed(home, old(1))
    tube = YouTube()
    sent, notes = late(home, tmp_path, tube, Buffer(words=CAPTION.format("Another")))
    assert sent == 0 and len(notes) == 1 and tube.uploads == []
    words = performance.load_history(rp.missed_file(home.shorts))[0]
    video = old(1)
    assert len(rp.waiting([video], [words], "2026-12-28")) == 1
    for other in ({**words, "posts": {"tiktok": "t:else"}}, {**words, "id": "x"},
                  {**words, "script": {"title": "Else"}}):
        assert rp.waiting([video], [other], "2026-12-28") == []


def test_a_file_buffer_threw_away_is_said_once_and_a_hiccup_is_not_final(home, tmp_path):
    missed(home, old(1))

    def broken(error):
        def get(url, path):
            raise error
        return get
    for error, notes in ((RuntimeError("Buffer's storage answered 403"), 1), (rp.Gone("gone"), 1),
                         (rp.Gone("gone"), 0)):
        assert len(late(home, tmp_path, YouTube(), fetch=broken(error))[1]) == notes


def test_nothing_is_uploaded_unless_the_try_is_saved(home, tmp_path):
    missed(home, old(1), old(2))
    tube = YouTube()
    assert late(home, tmp_path, tube, save=None) == (0, [])
    assert late(home, tmp_path, tube, save=lambda: "git push failed")[0] == 0
    assert late(home, tmp_path, tube, now=NOW.replace(day=29))[0] == 0       # past midnight
    assert late(home, tmp_path, tube, made=plan(tmp_path, target=0, unsaved="x"))[0] == 0
    assert tube.uploads == []


def test_only_public_shorts_that_were_posted_are_kept_for_later(home, tmp_path):
    tube = YouTube()
    missed(home, old(1))
    assert late(home, tmp_path, tube, privacy="unlisted")[0] == 0 and tube.uploads == []
    ready = {"id": "p", "format": "short", "script": {"title": "T"}, "buffer": {"tiktok": "t"}}
    for change in ({"format": "long"}, {"youtube_id": "y"}, {"buffer": {"tiktok": "error: no"}}):
        assert not rp.note_missed({**ready, **change}, home.shorts)
    write(rp.missed_file(home.shorts), [])
    analyst = ls.LostSheepAnalyst("lost-sheep", None, None, SimpleNamespace(
        remember=lambda *a: None), history=home.shorts)
    for extra, kept in (({}, 0), ({"public": False}, 0), ({"public": True}, 1)):
        item = core.Item("i", {}, {}, {"package": {**ready, "date": "2026-12-28"}})
        analyst.record(item, plan(tmp_path, **extra))
        assert len(performance.load_history(rp.missed_file(home.shorts))) == kept


class Reply:
    def __init__(self, status=200, body=b"film", length=None):
        self.status_code, self.body = status, body
        self.headers = {"content-length": str(len(body) if length is None else length)}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, size):
        yield self.body


def test_only_a_whole_file_from_buffer_is_used(tmp_path):
    def get(url, reply):
        return rp.download(url, tmp_path / "v", SimpleNamespace(get=lambda *a, **k: reply))
    good = "https://x.s3.amazonaws.com/a"
    assert get(good, Reply()).read_bytes() == b"film"
    for url, reply in ((good, Reply(length=9)), (good, Reply(body=b"", length=0)),
                       ("https://evil-amazonaws.com/a", Reply()), ("http://buffer.com/a", Reply()),
                       (good, Reply(500)), (good, Reply(403))):
        with pytest.raises(RuntimeError):
            get(url, reply)
    with pytest.raises(rp.Gone):
        get(good, Reply(404))


def test_the_fifteen_december_shorts_are_ready_to_send():
    rows = [json.loads(line) for line in Path("stats/lost-sheep/missed.jsonl").read_text().splitlines()]
    late = [r for r in rows if r["date"] in ("2026-12-16", "2026-12-24", "2026-12-25")]
    assert len({r["id"] for r in late}) == 15
    history = {v["id"]: v for v in performance.load_history(Path("stats/videos.jsonl"))}
    assert all(r["posts"] == history[r["id"]]["posts"] for r in late)
    assert all(r["script"]["title"] and r["script"]["description"] for r in late)


# ---------- during the run ----------

@pytest.mark.parametrize("privacy, now, public", [("public", False, True), ("unlisted", False, False),
                                                  ("public", True, False)])
def test_what_was_not_public_is_never_public_later(tmp_path, privacy, now, public):
    made = plan(tmp_path)
    made.now = now
    package = {"id": "p", "format": "short", "path": str(tmp_path / "p.json")}
    publisher(YouTube(), privacy=privacy).publish(
        core.Item("i", {}, {}, {"video": __file__, "package": {
            **package, "status": "approved", "script": {"title": "T"}}}), 0, made)
    assert made.extra["public"] is public


def test_an_id_found_the_same_day_is_not_late(home):
    write(home.shorts, [short(1, "A", tiktok="t")])
    write(performance.repairs_file(home.shorts), [{"id": "2026-12-28-short-1", "youtube_id": "y",
                                                   "publish_at": "2026-12-28T12:00:00Z"}])
    assert "youtube_at" not in performance.load_history(home.shorts)[0]


def test_a_day_ends_with_the_long_video_then_the_late_ones(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "retry", lambda pub, plan, save: calls.append(plan.extra["long_day"]))
    op, made = SimpleNamespace(publishing=None), plan(tmp_path)
    assert ls.finish_day(op, made, lambda p: calls.append("long") or False) is False
    assert ls.finish_day(op, made) is True
    assert calls == ["long", True, False]
    monkeypatch.setattr(rp, "retry", lambda *a, **k: 1 / 0)
    assert ls.finish_day(op, made) is True and made.journal.entry["attention"]


@pytest.mark.parametrize("change, late_ones", [({}, True), ({"count": 1}, False), ({"count": 0}, False), ({"long": True}, False), ({"now": True}, False),
                                               ({"date": "2026-12-28"}, False),
                                               ({"privacy": "private"}, False)])
def test_late_uploads_only_in_the_normal_daily_run(monkeypatch, change, late_ones):
    monkeypatch.delenv("SOVEN_CONTENT_PAUSED", raising=False)
    monkeypatch.setattr(ls, "is_long_day", lambda day: False)
    args = SimpleNamespace(**{**dict(date=None, list=False, build=False, long=False, now=False,
                                     privacy="public", count=None), **change})
    seen = []
    monkeypatch.setattr(ls, "build", lambda *a, **k: SimpleNamespace(
        analytics=SimpleNamespace(unsaved=""), publishing=publisher(),
        journal=SimpleNamespace(attention=seen.append),
        run=lambda *a, after=None: seen.append(after is not None) or 0))
    finished = []
    monkeypatch.setattr(ls, "finish_day", lambda *a: finished.append(1))
    monkeypatch.setattr(ls, "make_long", lambda *a: True)
    monkeypatch.setattr(ls.LostSheepPublisher, "ready", lambda self: True)
    monkeypatch.setattr(ls, "build", lambda *a, **k: SimpleNamespace(
        analytics=SimpleNamespace(unsaved="", long_day=False), publishing=publisher(),
        journal=SimpleNamespace(attention=seen.append),
        run=lambda *a, after=None: (after(None) if after else None) and 0 or 0))
    ls.main(args)
    assert bool(finished) is late_ones and not seen


def test_the_other_channel_gets_no_repairs(tmp_path):
    folder = tmp_path / "averageklips"
    (folder / "lost-sheep").mkdir(parents=True)
    rows = [short(1, "A")]
    write(folder / "videos.jsonl", rows)
    write(folder / "lost-sheep" / "repairs.jsonl", [{"id": rows[0]["id"], "youtube_id": "no"}])
    assert performance.load_history(folder / "videos.jsonl") == rows


def test_measuring_sees_the_late_id_too(tmp_path):
    (tmp_path / "stats" / "lost-sheep").mkdir(parents=True)
    write(tmp_path / "stats" / "videos.jsonl", [short(1, "A", tiktok="t")])
    write(tmp_path / "stats" / "lost-sheep" / "repairs.jsonl",
          [{"id": "2026-12-28-short-1", "youtube_id": "late", "publish_at": "2026-12-30T13:30:00Z"}])
    video, = store.videos("lost-sheep", tmp_path)
    assert video["youtube_id"] == "late" and video["youtube_at"] == "2026-12-30T13:30:00Z"


def test_a_late_short_is_measured_from_its_own_day_and_left_out_of_the_experiment():
    from soven.learning import collect
    from soven.studio import lost_sheep_experiment as ex
    video = {**old(1), "format": "short", "experiments": {ex.TAG: "yes"}, "youtube_id": "y"}
    assert ex.unmeasured([video], [], "youtube", "youtube_data", 2, date(2026, 12, 25)) == (1, 0)
    video["youtube_at"] = "2027-01-06T13:30:00Z"
    assert ex.unmeasured([video], [], "youtube", "youtube_data", 2, date(2026, 12, 25)) == (0, 0)
    assert ex.unmeasured([video], [], "tiktok", "buffer", 2, date(2026, 12, 25)) == (1, 0)


def test_the_collector_asks_for_the_late_days(tmp_path, monkeypatch):
    from soven.learning import collect
    (tmp_path / "stats" / "lost-sheep").mkdir(parents=True)
    write(tmp_path / "stats" / "videos.jsonl", [short(1, "A", "2026-12-16", tiktok="t")])
    write(tmp_path / "stats" / "lost-sheep" / "repairs.jsonl", [
        {"id": "2026-12-16-short-1", "youtube_id": "y", "publish_at": "2027-01-06T13:30:00Z"}])
    asked = []
    monkeypatch.setattr(collect, "_analytics_rows", lambda a, ids, start, end, *m: asked.append(
        start.isoformat()) or {})
    collect.collect("lost-sheep", now=datetime(2027, 1, 14, tzinfo=timezone.utc), analytics=object(),
                    root=tmp_path / "learn", project_root=tmp_path)
    assert set(asked) == {"2027-01-06"}

# ---------- the AI list ----------

@pytest.fixture
def keys(monkeypatch):
    from soven.settings import settings
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "x")
    for name in ("GEMINI_API_KEY", "XAI_API_KEY"):
        monkeypatch.setattr(settings, name, None)
    return settings


def fail(error):
    def answer(prompt):
        raise error
    return ai.careful(answer)


def test_no_simulated_answer_and_every_reason_is_kept(keys, monkeypatch):
    router = ai.router()
    providers = router.provider_manager.providers
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("Claude declined this request."))
    providers["openai"].generate_response = fail(RuntimeError("Request timed out."))
    for _ in range(2):                    # the second time OpenAI is still resting
        assert router.route("content", "x").startswith("No available provider")
        assert "Claude declined" in router.last_error
        assert "not registered" not in router.last_error
    providers["anthropic"].generate_response = fail(RuntimeError("overloaded"))
    router.route("content", "x")
    router.route("content", "x")          # nobody is asked: the last reason stands
    assert "overloaded" in router.last_error


def test_a_reason_is_kept_while_that_ai_rests(keys):
    router = ai.router()
    providers = router.provider_manager.providers
    providers["openai"].generate_response = fail(RuntimeError("Request timed out."))
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("Claude declined this request."))
    router.route("content", "x")
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("key sk-SECRET"))
    router.route("content", "x")
    assert "SECRET" not in str(router.routing_history)      # the journal quotes it too
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("the answer was empty"))
    router.route("content", "x")
    assert "timed out" in router.last_error and "anthropic: the answer was empty" in router.last_error
    providers["anthropic"].generate_response = lambda prompt: "{}"
    router.route("content", "x")
    assert "anthropic" not in router.last_error


def test_a_blank_claude_answer_goes_to_openai(keys, monkeypatch):
    monkeypatch.setattr(ai.AnthropicProvider, "generate_response", lambda self, prompt: " \n")
    router = ai.router()
    router.provider_manager.providers["openai"].generate_response = lambda prompt: "{}"
    assert router.route("content", "x") == "{}"


def test_buffer_cannot_hold_the_day(monkeypatch):
    import requests
    seen = []
    monkeypatch.setattr(requests.Session, "request", lambda self, *a, timeout=None, **k: seen.append(timeout))
    ls.patient_session().post("https://x")
    assert seen == [(15, 300)]


@pytest.mark.parametrize("fails, kept", [(True, False), (False, True)])
def test_a_day_is_made_even_when_buffer_is_down(monkeypatch, tmp_path, fails, kept):
    from soven.content import buffer_poster, tiktok_uploader, youtube_uploader
    monkeypatch.setattr(youtube_uploader, "check", lambda: False)
    monkeypatch.setattr(tiktok_uploader, "enabled", lambda: False)
    monkeypatch.setattr(buffer_poster, "enabled", lambda: True)
    monkeypatch.setattr(ls, "OPS_DIR", tmp_path)

    def services(self):
        assert isinstance(self.session, type(self.session)) and self.session
        if fails:
            raise TimeoutError("SECRET")
        return {"tiktok"}
    monkeypatch.setattr(buffer_poster.BufferPoster, "services", services)
    op = ls.build(DAY, router=object())
    assert (op.publishing.buffer is not None) is kept
    notes = " ".join(op.journal.entry["attention"])
    assert ("TimeoutError" in notes) is fails and "SECRET" not in notes


def test_openai_takes_over_with_time_to_finish(keys):
    router = ai.router()
    providers = router.provider_manager.providers
    assert providers["openai"].client.timeout == ai.SECONDS >= 120
    assert providers["openai"].client.max_retries == 1
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("declined"))
    providers["openai"].generate_response = lambda prompt: "{}"
    assert router.route("content", "x") == "{}"


@pytest.mark.parametrize("reply, why", [
    (dict(status="incomplete", output_text='{"a', incomplete_details=SimpleNamespace(
        reason="max_output_tokens")), "max_output_tokens"),
    (dict(status="completed", output_text=" "), "empty")])
def test_a_cut_off_or_empty_answer_is_a_failure(keys, reply, why):
    openai = ai.PatientOpenAI()
    openai.client = SimpleNamespace(responses=SimpleNamespace(
        create=lambda **k: SimpleNamespace(**reply)))
    with pytest.raises(ai.RequestSpecificError, match=why):
        openai.generate_response("x")


def test_the_logs_on_disk_get_no_foreign_words(keys, monkeypatch):
    def broken(self, prompt):
        raise RuntimeError("Error code: 401 - Incorrect API key provided: sk-SECRET")
    monkeypatch.setattr(ai.AnthropicProvider, "generate_response", broken)
    monkeypatch.setattr(ai.PatientOpenAI, "generate_response", broken)
    router, written = ai.router(), []
    monkeypatch.setattr(router._router, "_record", lambda entry: (
        written.append(entry), router.routing_history.append(entry)))
    monkeypatch.setattr(router._router, "_record_metric", lambda **k: written.append(k))
    router.route("content", "x")
    assert "the key was refused (401)" in router.last_error
    assert len(written) >= 4 and "SECRET" not in str(written)


def test_the_nightly_backup_is_for_lost_sheep_only(keys, monkeypatch):
    from soven import runtime
    keys.OPENAI_API_KEY = None
    providers = ai.router("lent").provider_manager.providers
    assert providers["openai"].client.api_key == "lent" and keys.OPENAI_API_KEY is None
    assert "openai" not in runtime.create_runtime().manager.providers
    assert "mock" in runtime.create_runtime().manager.providers      # the shared list is as it was


def test_no_workflow_leaves_a_login_where_others_can_take_it():
    for path in Path(".github/workflows").glob("*.yml"):
        assert "refresh-token" not in path.read_text().replace("_", "-"), path

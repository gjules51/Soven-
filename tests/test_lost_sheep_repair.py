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
            "sentAt": None, "error": None, "text": CAPTION.format(title), **more}


class Buffer:
    """Buffer with these posts, two to a page."""

    def __init__(self, posts=(), source="https://b.s3.amazonaws.com/v.mp4", services=("instagram", "tiktok"),
                 refuse=0):
        self.posts, self.source, self.sent, self.refuse = list(posts), source, [], refuse
        self.organization_id, self._services = "org", set(services)

    def services(self):
        return self._services

    def graphql(self, query, variables=None):
        if query is rp.FILE:
            assets = [{"mimeType": "video/mp4", "source": self.source}] if self.source else []
            return {"post": {"assets": assets}}
        assert query is rp.POSTS
        start = int(variables["after"] or 0)
        return {"posts": {"edges": [{"node": p} for p in self.posts[start:start + 2]],
                          "pageInfo": {"hasNextPage": start + 2 < len(self.posts),
                                       "endCursor": str(start + 2)}}}

    def post(self, video, package, due_at=None, only=None):
        if self.refuse:
            self.refuse -= 1
            raise RuntimeError("Read timed out.")
        self.sent.append((only, due_at))
        return {s: f"new-{s}" for s in only or self._services}


class Service:
    """The parts of YouTube's API that are used."""

    def __init__(self, items):
        self.items, self.call = items, ""

    def __getattr__(self, name):
        return lambda **k: Service.__new_call(self, name)

    @staticmethod
    def __new_call(service, name):
        if name == "list":
            return service
        service.call = name
        return service

    def execute(self):
        if self.call == "channels":
            return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "u"}}}]}
        if self.call == "playlistItems":
            return {"items": [{"contentDetails": {"videoId": i["id"]}} for i in self.items]}
        return {"items": self.items}


def clip(vid, title, at="2026-12-28T12:00:00Z", public=True, seconds=55, text=None):
    status = {"privacyStatus": "public"} if public else {"privacyStatus": "private", "publishAt": at}
    return {"id": vid, "status": status, "contentDetails": {"duration": f"PT{seconds}S"},
            "snippet": {"title": title, "publishedAt": at, "description": text or (
                "About.\n\nThis video was made with the help of AI. Scripture and the lives "
                "of the saints are taken from the Orthodox Church calendar.")}}


class YouTube:
    def __init__(self, items=(), error=None):
        self._service, self.uploads, self.error = Service(list(items)), [], error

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


def publisher(uploader=None, buffer=None, cap=6):
    p = ls.LostSheepPublisher("lost-sheep", uploader, buffer,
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
    pub = publisher(YouTube([private, clip("h", "By hand", text="Hello")]),
                    Buffer([mine, post("d", "Draft", status="draft")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert not (found["shorts"] or found["longs"] or found["repairs"] or found["notes"])


def test_failed_and_double_posts_are_reported(home):
    write(home.shorts, [short(1, "Known", youtube="y1", tiktok="t1")])
    pub = publisher(YouTube([clip("y9", "Known #Shorts")]), Buffer([
        post("t1", "Known", status="error", error={"message": "Token expired"}),
        post("t9", "Known"), post("t5", "Never out", status="error")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    notes = " ".join(found["notes"])
    assert "Token expired" in notes and "tiktok twice" in notes and "YouTube twice" in notes
    assert not found["shorts"] and not found["repairs"]


def test_one_platform_down_does_not_hide_the_other(home):
    pub = publisher(YouTube(error="login"), Buffer([post("t2", "Lost")]))
    found = rp.check(pub, DAY, home.shorts, home.longs)
    assert len(found["shorts"]) == 1
    assert any("against YouTube" in n for n in found["notes"])


# ---------- sending again ----------

def fetch(url, path):
    path.write_bytes(b"film")
    return path


def missed(home, *rows):
    write(home.shorts, rows)
    for r in rows:
        assert rp.note_missed({**r, "format": "short", "script": {"title": r["title"]},
                               "buffer": r["posts"]}, {"instagram", "tiktok"}, home.shorts) == (
            not r["youtube_id"] or len(r["posts"]) < 2)


FULL = {"instagram": "i", "tiktok": "t"}


def test_youtube_gets_what_it_missed_within_the_limit(home, tmp_path):
    today = [short(n, f"Today {n}", youtube=f"y{n}", **FULL) for n in range(1, 6)]
    missed(home, *[short(n, f"Old {n}", "2026-12-24", **FULL) for n in (1, 2)], *today)
    tube, saves = YouTube(), []
    sent = rp.retry(publisher(tube, Buffer()), plan(tmp_path), home.shorts, home.longs, now=NOW,
                    fetch=fetch, save=lambda: saves.append(1) or "")
    assert sent == 1 and saves == [1]                      # 6 a day, 5 are today's
    assert tube.uploads == [("Old 2", "public", "2026-12-28T13:30:00Z", b"film")]
    row = next(v for v in performance.load_history(home.shorts) if v["title"] == "Old 2")
    assert row["youtube_id"] == "late1" and row["youtube_late"] == "2026-12-28"
    again = rp.retry(publisher(tube, Buffer()), plan(tmp_path), home.shorts, home.longs, now=NOW,
                     fetch=fetch)
    assert again == 0 and len(tube.uploads) == 1           # the late one counts too


@pytest.mark.parametrize("done, long_day, room", [(5, False, 1), (5, True, 0), (3, False, 1)])
def test_todays_own_videos_come_first(home, tmp_path, done, long_day, room):
    today = [short(n, f"T{n}", youtube=f"y{n}") for n in range(done)]
    assert rp.youtube_room(plan(tmp_path, long_day=long_day), today, [], 6) == room


def test_never_more_than_a_few_a_day_even_with_a_higher_limit(home, tmp_path):
    missed(home, *[short(n, f"Old {n}", "2026-12-24", **FULL) for n in range(1, 6)])
    tube = YouTube()
    rp.retry(publisher(tube, Buffer(), cap=20), plan(tmp_path), home.shorts, home.longs, now=NOW,
             fetch=fetch)
    assert [u[2][11:16] for u in tube.uploads] == ["13:30", "16:30", "19:30"]


def test_what_is_there_already_is_noted_not_sent(home, tmp_path):
    missed(home, short(1, "Old: One", "2026-12-24", **FULL))
    tube = YouTube([clip("there", "Old: One #Shorts")])
    assert rp.retry(publisher(tube, Buffer(), 20), plan(tmp_path), home.shorts, home.longs,
                    now=NOW, fetch=fetch) == 0
    assert tube.uploads == []
    assert performance.load_history(home.shorts)[0]["youtube_id"] == "there"


def test_nothing_is_sent_when_the_platform_cannot_be_asked(home, tmp_path):
    missed(home, short(1, "Old", "2026-12-24", **FULL), short(2, "Old 2", "2026-12-24", tiktok="t",
                                                            youtube="y"))
    tube, buffer = YouTube(error="login"), Buffer()
    buffer.posts = None
    made = plan(tmp_path)
    assert rp.retry(publisher(tube, buffer, 20), made, home.shorts, home.longs, now=NOW,
                    fetch=fetch) == 0
    assert tube.uploads == [] and buffer.sent == []
    assert len(made.journal.entry["attention"]) == 2


def test_a_failed_upload_stops_the_round_and_is_tried_another_day(home, tmp_path):
    missed(home, *[short(n, f"Old {n}", "2026-12-24", **FULL) for n in (1, 2)])
    made = plan(tmp_path)
    assert rp.retry(publisher(YouTube(error=ValueError("quota")), Buffer(), 20), made,
                    home.shorts, home.longs, now=NOW, fetch=fetch) == 0
    assert len(made.journal.entry["attention"]) == 1
    assert rp.retry(publisher(YouTube(), Buffer(), 20), plan(tmp_path), home.shorts, home.longs,
                    now=NOW, fetch=fetch) == 2


def test_a_missing_tiktok_goes_to_tiktok_only(home, tmp_path):
    missed(home, short(1, "Old", "2026-12-24", youtube="y", instagram="i"))
    buffer = Buffer()
    assert rp.retry(publisher(None, buffer), plan(tmp_path), home.shorts, home.longs, now=NOW,
                    fetch=fetch) == 1
    assert buffer.sent == [({"tiktok"}, "2026-12-28T13:30:00Z")]
    assert performance.load_history(home.shorts)[0]["posts"] == {"instagram": "i",
                                                                "tiktok": "new-tiktok"}


def test_a_file_buffer_threw_away_is_said_once(home, tmp_path):
    missed(home, short(1, "Old", "2026-12-24", **FULL))
    for expected in (1, 0):
        made = plan(tmp_path)
        rp.retry(publisher(YouTube(), Buffer(source=""), 20), made, home.shorts, home.longs,
                 now=NOW, fetch=fetch)
        assert len(made.journal.entry["attention"]) == expected


def test_nothing_is_sent_after_a_failed_save(home, tmp_path):
    missed(home, *[short(n, f"Old {n}", "2026-12-24", **FULL) for n in (1, 2)])
    tube = YouTube()
    rp.retry(publisher(tube, Buffer(), 20), plan(tmp_path, unsaved="x"), home.shorts, home.longs,
             now=NOW, fetch=fetch)
    assert tube.uploads == []
    rp.retry(publisher(tube, Buffer(), 20), plan(tmp_path), home.shorts, home.longs, now=NOW,
             fetch=fetch, save=lambda: "git push failed")
    assert len(tube.uploads) == 1


def test_only_shorts_with_their_own_texts_are_sent(home, tmp_path):
    write(home.shorts, [short(1, "Old", "2026-12-24", **FULL)])
    tube = YouTube()
    rp.retry(publisher(tube, Buffer(), 20), plan(tmp_path), home.shorts, home.longs, now=NOW,
             fetch=fetch)
    assert tube.uploads == []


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
                       (good, Reply(500))):
        with pytest.raises(RuntimeError):
            get(url, reply)
    with pytest.raises(FileNotFoundError):
        get(good, Reply(404))


def test_the_fifteen_december_shorts_are_ready_to_send():
    rows = [json.loads(line) for line in Path("stats/lost-sheep/missed.jsonl").read_text().splitlines()]
    late = [r for r in rows if r["date"] in ("2026-12-16", "2026-12-24", "2026-12-25")]
    assert len({r["id"] for r in late}) == 15
    assert all(r["script"]["title"] and r["script"]["description"] for r in late)


# ---------- during the run ----------

def test_buffer_is_asked_before_a_second_try(tmp_path):
    package = {"id": "p", "format": "short", "path": str(tmp_path / "p.json"),
               "script": {"title": "One"}}
    item = core.Item("i", {}, {}, {"video": "v", "package": package})
    for posts, sent, result in (([], [(None, None)], {"instagram": "new-instagram", "tiktok": "new-tiktok"}),
                                ([post("t1", "One")], [({"instagram"}, None)],
                                 {"instagram": "new-instagram", "tiktok": "t1"})):
        buffer = Buffer(posts, refuse=1)
        made = plan(tmp_path)
        made.now = True
        assert publisher(None, buffer).publish(item, 0, made) == result
        assert [s if s[0] != {"instagram", "tiktok"} else (None, None) for s in buffer.sent] == sent
    other = ls.LostSheepPublisher("averageklips", None, Buffer(refuse=1))
    made = plan(tmp_path)
    made.now = True
    assert "error" in other.publish(item, 0, made)["buffer"] and other.buffer.sent == []


def test_a_day_ends_with_the_long_video_then_the_late_ones(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "retry", lambda pub, plan, **k: calls.append(plan.extra["long_day"]))
    op, made = SimpleNamespace(publishing=None), plan(tmp_path)
    assert ls.finish_day(op, made, lambda p: calls.append("long") or False) is False
    assert ls.finish_day(op, made) is True
    assert calls == ["long", True, False]
    monkeypatch.setattr(rp, "retry", lambda *a, **k: 1 / 0)
    assert ls.finish_day(op, made) is True and made.journal.entry["attention"]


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
          [{"id": "2026-12-28-short-1", "youtube_id": "late", "youtube_late": "2026-12-30"}])
    video, = store.videos("lost-sheep", tmp_path)
    assert video["youtube_id"] == "late"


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
    return answer


def test_no_simulated_answer_and_every_reason_is_kept(keys, monkeypatch):
    router = ai.router()
    providers = router.provider_manager.providers
    providers["anthropic"].generate_response = fail(ai.RequestSpecificError("Claude declined"))
    providers["openai"].generate_response = fail(RuntimeError("Request timed out."))
    for _ in range(2):                    # the second time OpenAI is still resting
        assert router.route("content", "x").startswith("No available provider")
        assert "Claude declined" in router.last_error
        assert "not registered" not in router.last_error
    providers["anthropic"].generate_response = fail(RuntimeError("overloaded"))
    router.route("content", "x")
    router.route("content", "x")          # nobody is asked: the last reason stands
    assert "overloaded" in router.last_error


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

"""Buffer poster tests (no network: Buffer is faked)."""

import base64

import pytest

from soven.content import buffer_poster as bp


class Resp:
    def __init__(self, body=None, status=200):
        self.body, self.status_code, self.text = body or {}, status, ""

    def json(self):
        return self.body


CHANNELS = [
    {"id": "c-tt", "name": "lostsheep.vision", "service": "tiktok",
     "isDisconnected": False, "isLocked": False, "isQueuePaused": False},
    {"id": "c-ig", "name": "lostsheep.vision", "service": "instagram",
     "isDisconnected": False, "isLocked": False, "isQueuePaused": False},
    {"id": "c-fb", "name": "Wandering Shepherd", "service": "facebook",
     "isDisconnected": False, "isLocked": False, "isQueuePaused": False},
    {"id": "c-yt", "name": "yt", "service": "youtube",
     "isDisconnected": False, "isLocked": False, "isQueuePaused": False},
    {"id": "c-x", "name": "old", "service": "instagram",
     "isDisconnected": True, "isLocked": False, "isQueuePaused": False},
]


class FakeBuffer:
    def __init__(self, upload_status=201, asset_status="ready",
                 poll=("ready",), fail_services=()):
        self.calls = []
        self.upload_status = upload_status
        self.asset_status = asset_status
        self.poll = list(poll)
        self.fail_services = fail_services

    def post(self, url, json=None, data=None, headers=None):
        if url == bp.UPLOADS:
            self.calls.append(("upload", headers))
            return Resp({"id": "a1", "status": self.asset_status},
                        status=self.upload_status)
        query, variables = json["query"], json["variables"]
        self.calls.append(("graphql", variables))
        if "organizations" in query:
            return Resp({"data": {"account": {"organizations": [{"id": "org1"}]}}})
        if "channels(" in query:
            return Resp({"data": {"channels": CHANNELS}})
        if "assets(" in query:
            return Resp({"data": {"assets": {"edges": [
                {"node": {"id": "a1", "status": self.poll.pop(0)}}]}}})
        if "createPost" in query:
            channel = variables["input"]["channelId"]
            service = next(c["service"] for c in CHANNELS if c["id"] == channel)
            if service in self.fail_services:
                return Resp({"data": {"createPost": {"message": "Queue limit"}}})
            return Resp({"data": {"createPost": {"post": {"id": "p-" + channel}}}})
        raise AssertionError(query)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("BUFFER_API_KEY", "k")
    monkeypatch.setenv("BUFFER_SERVICES", "tiktok,instagram,facebook")


PACKAGE = {"format": "short", "script": {"title": "Saint Nicholas",
                                          "tags": ["saint nicholas"]}}


def video(tmp_path):
    path = tmp_path / "short.mp4"
    path.write_bytes(b"0" * 500)
    return path


def posts(fake):
    return [v["input"] for kind, v in fake.calls
            if kind == "graphql" and "input" in v]


def test_posts_reel_to_each_channel_but_not_youtube(tmp_path, key):
    fake = FakeBuffer()
    results = bp.BufferPoster(session=fake, sleep=lambda s: None).post(
        video(tmp_path), PACKAGE)

    assert results == {"tiktok": "p-c-tt", "instagram": "p-c-ig", "facebook": "p-c-fb"}
    sent = {p["channelId"]: p for p in posts(fake)}
    assert set(sent) == {"c-tt", "c-ig", "c-fb"}  # no YouTube, no disconnected
    assert sent["c-ig"]["metadata"]["instagram"]["type"] == "reel"
    assert sent["c-fb"]["metadata"]["facebook"]["type"] == "reel"
    assert sent["c-tt"]["metadata"]["tiktok"]["isAiGenerated"] is True
    assert all(p["assets"] == [{"video": {"id": "a1"}}] for p in sent.values())
    assert all(p["mode"] == "shareNow" for p in sent.values())
    assert sent["c-ig"]["text"].startswith("Saint Nicholas #orthodox")

    upload_headers = next(h for kind, h in fake.calls if kind == "upload")
    assert upload_headers["Upload-Length"] == "500"
    assert base64.b64encode(b"org1").decode() in upload_headers["Upload-Metadata"]
    assert upload_headers["Authorization"] == "Bearer k"


def test_scheduled_with_youtube_go_live_time(tmp_path, key):
    fake = FakeBuffer()
    bp.BufferPoster(session=fake, sleep=lambda s: None).post(
        video(tmp_path), PACKAGE, due_at="2026-12-06T18:00:00Z")
    for p in posts(fake):
        assert p["mode"] == "customScheduled"
        assert p["dueAt"] == "2026-12-06T18:00:00Z"


def test_waits_until_video_is_processed(tmp_path, key):
    fake = FakeBuffer(asset_status="processing", poll=("processing", "ready"))
    bp.BufferPoster(session=fake, sleep=lambda s: None).post(video(tmp_path), PACKAGE)
    assert len(posts(fake)) == 3


def test_one_channel_failing_does_not_stop_the_others(tmp_path, key):
    fake = FakeBuffer(fail_services=("instagram",))
    results = bp.BufferPoster(session=fake, sleep=lambda s: None).post(
        video(tmp_path), PACKAGE)
    assert results["instagram"].startswith("error:")
    assert results["facebook"] == "p-c-fb"


def test_all_channels_failing_raises(tmp_path, key):
    fake = FakeBuffer(fail_services=("tiktok", "instagram", "facebook"))
    with pytest.raises(bp.BufferError):
        bp.BufferPoster(session=fake, sleep=lambda s: None).post(
            video(tmp_path), PACKAGE)


def test_missing_scope_gives_clear_message(tmp_path, key):
    fake = FakeBuffer(upload_status=403)
    with pytest.raises(bp.BufferError, match="assets"):
        bp.BufferPoster(session=fake, sleep=lambda s: None).post(
            video(tmp_path), PACKAGE)


def test_services_can_be_limited(tmp_path, key, monkeypatch):
    monkeypatch.setenv("BUFFER_SERVICES", "instagram, youtube")
    fake = FakeBuffer()
    poster = bp.BufferPoster(session=fake, sleep=lambda s: None)
    assert poster.services() == {"instagram"}


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("BUFFER_API_KEY", raising=False)
    assert bp.enabled() is False


def test_status_reports_publishing_error(key, monkeypatch, capsys):
    class FakeStatus:
        def post(self, url, json=None, headers=None):
            return Resp({"data": {"post": {
                "id": "p1", "status": "error", "channelService": "facebook",
                "dueAt": None, "sentAt": None, "externalLink": None,
                "channel": {"descriptor": "Facebook Page", "name": "x"},
                "error": {"message": "Reels need a Page", "supportUrl": None}}}})

    monkeypatch.setattr(bp, "_session", lambda: FakeStatus())
    assert bp.main(["status", "p1"]) == 1
    assert "facebook (Facebook Page): error - Reels need a Page" in capsys.readouterr().out


def test_facebook_on_by_default(monkeypatch):
    monkeypatch.delenv("BUFFER_SERVICES", raising=False)
    assert bp.wanted_services() == ["tiktok", "instagram", "facebook"]
    monkeypatch.setenv("BUFFER_SERVICES", "")  # how GitHub passes an unset variable
    assert bp.wanted_services() == ["tiktok", "instagram", "facebook"]


def test_facebook_views_are_not_learned_from(monkeypatch):
    from soven.content import performance

    def node(post_id, service):
        return {"node": {"id": post_id, "channelService": service, "sentAt": "",
                         "metrics": [{"type": "views", "value": 100}]}}

    poster = type("Poster", (), {"organization_id": "o", "graphql": lambda self, q, v: {
        "posts": {"edges": [node("t", "tiktok"), node("f", "facebook")], "pageInfo": {}}}})()
    metrics = performance.fetch_metrics(poster)
    video = {"posts": {"tiktok": "t", "facebook": "f"}}
    assert performance.score([video], metrics)[0]["views"] == 100


def test_channels_lists_skipped_accounts(key, monkeypatch, capsys):
    class FakeChannels:
        def post(self, url, json=None, headers=None):
            if "organizations" in json["query"]:
                return Resp({"data": {"account": {"organizations": [{"id": "o1", "name": "x"}]}}})
            return Resp({"data": {"channels": [
                {"id": "c1", "name": "averageklips", "service": "instagram",
                 "descriptor": "Instagram", "isDisconnected": False,
                 "isLocked": False, "isQueuePaused": False},
                {"id": "c2", "name": "averageklips3", "service": "tiktok",
                 "descriptor": "TikTok", "isDisconnected": True,
                 "isLocked": False, "isQueuePaused": False}]}})

    monkeypatch.setattr(bp, "_session", lambda: FakeChannels())
    assert bp.main(["channels"]) == 0
    out = capsys.readouterr().out
    assert "instagram (averageklips, Instagram): ok" in out
    assert "tiktok (averageklips3, TikTok): DISCONNECTED" in out

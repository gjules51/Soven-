from datetime import datetime, timezone

from soven.content import comment_replies as replies

NOW = datetime(2027, 1, 2, tzinfo=timezone.utc)


def comment(cid, **extra):
    return {"node": {"id": cid, "channelId": "ig", "isOwnEngagement": False,
                     "parentId": None, "isDeleted": False, "isHidden": False,
                     "publishedAt": "2027-01-01T10:00:00Z", "reactions": [], **extra}}


class Poster:
    organization_id = "org"

    def __init__(self, nodes, result="Success"):
        self.nodes, self.result, self.sent = nodes, result, []

    def channels(self):
        return [{"id": "ig", "service": "instagram"}]

    def graphql(self, query, variables=None):
        if query == replies.CONFIGURATION:
            return {"configuration": {"channels": [
                {"channelId": "ig", "service": "instagram", "engagement": [
                    {"engagementType": "comment", "isEnabled": True,
                     "replying": {"supportsReplying": True},
                     "reactions": {"supportedReactions": [{"reactionType": "like"}]}}]},
                {"channelId": "other", "service": "facebook", "engagement": []}]}}
        if query == replies.INBOX:
            assert variables["ids"] == ["ig"]
            return {"engagementInboxByChannelIds": {"edges": self.nodes}}
        if query == replies.ACTIONS:
            return {"__type": {"enumValues": [{"name": "add"}, {"name": "remove"}]}}
        self.sent.append(variables["input"])
        field = "replyToEngagement" if "text" in variables["input"] else "reactToEngagement"
        return {field: {"__typename": self.result}}


SKIPPED = [comment("own", isOwnEngagement=True), comment("reply", parentId="x"),
           comment("old", publishedAt="2026-11-01T00:00:00Z"),
           comment("hidden", isHidden=True)]


def test_one_fixed_reply_and_one_like_per_new_comment():
    poster = Poster([comment("a"), *SKIPPED])
    counts = replies.buffer_replies(poster, send=True, now=NOW)["instagram"]
    assert (counts["found"], counts["replied"], counts["liked"]) == (1, 1, 1)
    assert [p["engagementId"] for p in poster.sent] == ["a", "a"]
    assert poster.sent[1]["text"] == "God bless🙏🏾☦️"


def test_looking_only_sends_nothing():
    poster = Poster([comment("a")])
    assert replies.buffer_replies(poster, now=NOW)["instagram"]["found"] == 1
    assert poster.sent == []


def test_daily_limit_stops_that_channel():
    poster = Poster([comment("a"), comment("b")], result="LimitReachedError")
    replies.buffer_replies(poster, send=True, now=NOW)
    assert {p["engagementId"] for p in poster.sent} == {"a"}


class Call:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class YouTube:
    def __init__(self):
        self.posted = []

    def channels(self):
        return self

    def commentThreads(self):
        threads = self

        class Threads:
            def list(self, **_):
                return Call({"items": [
                    threads.thread("new", "viewer", 0), threads.thread("done", "viewer", 1),
                    threads.thread("mine", "me", 0)]})

        return Threads()

    @staticmethod
    def thread(cid, author, count):
        return {"snippet": {"totalReplyCount": count, "canReply": True, "topLevelComment": {
            "id": cid, "snippet": {"authorChannelId": {"value": author},
                                   "publishedAt": "2027-01-01T00:00:00Z"}}}}

    def list(self, **_):
        return Call({"items": [{"id": "me"}]})

    def comments(self):
        return self

    def insert(self, part, body):
        self.posted.append(body["snippet"]["parentId"])
        return Call({})


def test_youtube_answers_only_unanswered_viewer_comments():
    service = YouTube()
    counts = replies.youtube_replies(service, send=True, now=NOW)
    assert counts["replied"] == 1 and service.posted == ["new"]

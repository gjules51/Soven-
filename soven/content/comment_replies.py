"""
SOVEN comment replies (Lost Sheep Vision)

Answers each new top-level comment with one fixed reply, and likes it where
the platform allows. Facebook, Instagram and TikTok go through Buffer (which
only sees comments on posts it published); YouTube goes through its own API.

Nothing is sent without --send. The log prints counts only, never comment
text or names: this repository is public.

    python -m soven.content.comment_replies          # look only
    python -m soven.content.comment_replies --send   # reply and like

Needs BUFFER_API_KEY, and for YouTube YOUTUBE_COMMENTS_REFRESH_TOKEN
(python get_youtube_token.py --comments).
"""

import os
import sys
from datetime import datetime, timedelta, timezone

REPLY = "God bless\U0001F64F\U0001F3FE\u2626\uFE0F"  # God bless🙏🏾☦️
MAX_REPLIES = 20      # per platform group and run, so it never looks like spam
MAX_AGE_DAYS = 7      # old comments are left alone

CONFIGURATION = """
query Configuration($org: OrganizationId!) {
  configuration(input: { organizationId: $org }) {
    channels {
      channelId service
      engagement {
        engagementType isEnabled
        replying { supportsReplying }
        reactions { supportedReactions { reactionType } }
      }
    }
  }
}"""

INBOX = """
query Inbox($org: OrganizationId!, $ids: [ChannelId!]) {
  engagementInboxByChannelIds(first: 100, input: {
      organizationId: $org, channelIds: $ids, engagementType: comment,
      filters: { status: unreplied } }) {
    edges { node {
      id channelId isOwnEngagement parentId
      ... on Comment { isDeleted isHidden publishedAt reactions { __typename } }
    } }
  }
}"""

ACTIONS = 'query { __type(name: "ReactionAction") { enumValues { name } } }'

REPLY_MUTATION = """
mutation Reply($input: ReplyToEngagementInput!) {
  replyToEngagement(input: $input) {
    __typename
    ... on VoidMutationError { message }
  }
}"""

LIKE_MUTATION = """
mutation Like($input: ReactToEngagementInput!) {
  reactToEngagement(input: $input) {
    __typename
    ... on VoidMutationError { message }
  }
}"""


def recent(stamp, now) -> bool:
    if not stamp:
        return False
    when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return now - when <= timedelta(days=MAX_AGE_DAYS)


def _add_action(poster) -> str | None:
    """Buffer's name for "add a reaction", read from Buffer itself."""

    found = (poster.graphql(ACTIONS).get("__type") or {}).get("enumValues") or []
    return next((v["name"] for v in found if v["name"].lower() in ("add", "react")), None)


def buffer_replies(poster, send=False, now=None, limit=MAX_REPLIES) -> dict:
    """{service: counts} for the channels Buffer can answer on."""

    now = now or datetime.now(timezone.utc)
    org = poster.organization_id
    ours = {c["id"] for c in poster.channels()}
    able = {}
    for channel in poster.graphql(CONFIGURATION, {"org": org})["configuration"]["channels"]:
        if channel["channelId"] not in ours:
            continue
        for kind in channel.get("engagement") or []:
            if kind["engagementType"] != "comment" or not kind.get("isEnabled"):
                continue
            reactions = (kind.get("reactions") or {}).get("supportedReactions") or []
            able[channel["channelId"]] = {
                "service": channel["service"],
                "reply": bool((kind.get("replying") or {}).get("supportsReplying")),
                "like": next((r["reactionType"] for r in reactions
                              if str(r["reactionType"]).lower() == "like"), None),
            }

    report = {c["service"]: {"found": 0, "replied": 0, "liked": 0, "failed": 0,
                             "can_reply": False, "can_like": False}
              for c in poster.channels()}
    for info in able.values():
        report[info["service"]].update(can_reply=info["reply"], can_like=bool(info["like"]))
    if not able:
        return report

    add = _add_action(poster) if send else None
    inbox = poster.graphql(INBOX, {"org": org, "ids": sorted(able)})
    sent, full = 0, set()
    for edge in inbox["engagementInboxByChannelIds"]["edges"]:
        node = edge["node"]
        info = able.get(node["channelId"])
        if (not info or node.get("isOwnEngagement") or node.get("parentId")
                or node.get("isDeleted") or node.get("isHidden")
                or not recent(node.get("publishedAt"), now)):
            continue
        counts = report[info["service"]]
        counts["found"] += 1
        if not send or sent >= limit or node["channelId"] in full:
            continue
        target = {"engagementId": node["id"], "engagementType": "comment"}
        actions = []
        if info["like"] and add and not node.get("reactions"):
            actions.append(("liked", LIKE_MUTATION, "reactToEngagement",
                            {**target, "action": add, "reactionType": info["like"]}))
        if info["reply"]:
            actions.append(("replied", REPLY_MUTATION, "replyToEngagement",
                            {**target, "text": REPLY}))
        for done, mutation, field, payload in actions:
            try:
                kind = poster.graphql(mutation, {"input": payload})[field]["__typename"]
            except Exception as error:
                print(f"{info['service']}: {field} failed: {error}")
                counts["failed"] += 1
                continue
            if kind.endswith("Success"):
                counts[done] += 1
                sent += done == "replied"
            else:
                counts["failed"] += 1
                if kind == "LimitReachedError" and done == "replied":
                    full.add(node["channelId"])
    return report


def youtube_replies(service, send=False, now=None, limit=MAX_REPLIES) -> dict:
    """Reply on our own YouTube channel. Only comments nobody has answered,
    so a second run never replies twice. YouTube has no way to like one."""

    now = now or datetime.now(timezone.utc)
    mine = service.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    threads = service.commentThreads().list(
        part="snippet", allThreadsRelatedToChannelId=mine, order="time",
        maxResults=100, textFormat="plainText").execute().get("items", [])
    counts = {"found": 0, "replied": 0, "liked": 0, "failed": 0,
              "can_reply": True, "can_like": False}
    for thread in threads:
        snippet = thread["snippet"]
        top = snippet["topLevelComment"]
        author = (top["snippet"].get("authorChannelId") or {}).get("value")
        if (author == mine or snippet.get("totalReplyCount") or not snippet.get("canReply")
                or not recent(top["snippet"].get("publishedAt"), now)):
            continue
        counts["found"] += 1
        if not send or counts["replied"] >= limit:
            continue
        try:
            service.comments().insert(part="snippet", body={"snippet": {
                "parentId": top["id"], "textOriginal": REPLY}}).execute()
            counts["replied"] += 1
        except Exception as error:
            # The error text can carry the request; print its type only.
            print(f"youtube: reply failed ({type(error).__name__})")
            counts["failed"] += 1
    return counts


def _youtube_service():
    from googleapiclient.discovery import build

    from soven.content.youtube_uploader import load_credentials

    return build("youtube", "v3", cache_discovery=False,
                 credentials=load_credentials(token="YOUTUBE_COMMENTS_REFRESH_TOKEN"))


def main(argv=None) -> int:
    import soven.settings  # noqa: F401  loads .env when present

    argv = sys.argv[1:] if argv is None else argv
    send = "--send" in argv
    report, broken = {}, 0

    if os.getenv("BUFFER_API_KEY"):
        from soven.content.buffer_poster import BufferPoster
        try:
            report.update(buffer_replies(BufferPoster(), send))
        except Exception as error:
            print(f"Buffer comments failed: {error}")
            broken += 1
    else:
        print("Facebook, Instagram, TikTok: skipped (no BUFFER_API_KEY).")

    if os.getenv("YOUTUBE_COMMENTS_REFRESH_TOKEN"):
        try:
            report["youtube"] = youtube_replies(_youtube_service(), send)
        except Exception as error:
            print(f"YouTube comments failed ({type(error).__name__}).")
            broken += 1
    else:
        print("YouTube: skipped (the comment-reply login isn't connected).")

    print("Replying and liking." if send else "Look only: nothing was sent.")
    for name, c in sorted(report.items()):
        print(f"{name}: {c['found']} new comments, {c['replied']} replied, "
              f"{c['liked']} liked, {c['failed']} failed "
              f"(can reply: {'yes' if c['can_reply'] else 'no'}, "
              f"can like: {'yes' if c['can_like'] else 'no'})")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())

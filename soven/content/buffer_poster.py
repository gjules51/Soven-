"""
SOVEN Buffer Poster

Posts each finished Short to the social channels connected in Buffer
(TikTok and Instagram Reels; Facebook Reels if added to BUFFER_SERVICES). The
Orthodox Shorts are not posted to YouTube through Buffer: SOVEN uploads them
itself. The streamer-clips account can post YouTube Shorts (allow_youtube).

Credential (macOS Keychain: python -m soven.local set BUFFER_API_KEY):
    BUFFER_API_KEY     from Buffer: Settings > API. It needs the scopes for
                       posts and for assets (read and write), so it can
                       upload the video.

Optional GitHub variable:
    BUFFER_SERVICES    which connected channels to post to,
                       default "tiktok,instagram" (add ",facebook" to
                       post Facebook Reels too)

Test the connection (prints the channels, nothing secret):
    python -m soven.content.buffer_poster check

See whether posts went out, and why not if they failed:
    python -m soven.content.buffer_poster status POST_ID [POST_ID ...]
"""

import base64
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from soven.content.tiktok_uploader import build_caption

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
DEFAULT_SERVICES = "tiktok,instagram"
MAX_SINGLE_UPLOAD = 100 * 1024 * 1024  # one request carries at most 100 MB


def enabled() -> bool:
    return bool(os.getenv("BUFFER_API_KEY"))


def wanted_services(raw: str | None = None, allow_youtube: bool = False) -> list[str]:
    raw = raw or os.getenv("BUFFER_SERVICES") or DEFAULT_SERVICES
    # The Orthodox Shorts are uploaded to YouTube directly, never twice through
    # Buffer. Only an account that asks for it (the clips one) posts there.
    return [s.strip().lower() for s in raw.split(",")
            if s.strip() and (allow_youtube or s.strip().lower() != "youtube")]


def youtube_title(text: str) -> str:
    """YouTube titles: at most 100 characters, no angle brackets."""

    text = " ".join(text.replace("<", "").replace(">", "").split())
    return text if len(text) <= 100 else text[:99].rstrip() + "…"


def post_metadata(service: str, ai_generated: bool = True, title: str = "",
                  youtube_category: str = "24") -> dict | None:
    """The per-network settings Buffer needs for a vertical video.
    YouTube needs a title and a category (24 Entertainment, 20 Gaming)."""

    if service == "youtube":
        return {"youtube": {"title": youtube_title(title) or "Clip",
                            "categoryId": youtube_category, "type": "short",
                            "privacy": "public", "madeForKids": False,
                            "notifySubscribers": True,
                            "isAiGenerated": ai_generated}}
    if service == "instagram":
        return {"instagram": {"type": "reel", "shouldShareToFeed": True,
                              "isAiGenerated": ai_generated}}
    if service == "facebook":
        return {"facebook": {"type": "reel"}}
    if service == "tiktok":
        return {"tiktok": {"isAiGenerated": ai_generated}}
    return None


class BufferError(RuntimeError):
    pass


def _session():
    import requests
    return requests.Session()


ORGANIZATIONS = "query { account { organizations { id name } } }"

CHANNELS = """
query Channels($org: OrganizationId!) {
  channels(input: { organizationId: $org }) {
    id name service type descriptor isDisconnected isLocked isQueuePaused
  }
}"""

ASSETS = """
query Assets($org: OrganizationId!, $ids: [AssetId!]!) {
  assets(input: { organizationId: $org, ids: $ids }) {
    edges { node { id status } }
  }
}"""

POST_STATUS = """
query Post($id: PostId!) {
  post(input: { id: $id }) {
    id status channelService dueAt sentAt externalLink
    channel { descriptor name }
    error { message supportUrl }
  }
}"""

CREATE_POST = """
mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id } }
    ... on MutationError { message }
  }
}"""


class BufferPoster:
    """One Buffer account. By default the main one (BUFFER_API_KEY); pass
    api_key/services to post to another account, e.g. the clips account."""

    def __init__(self, session=None, sleep=time.sleep, api_key=None,
                 services=None, ai_generated=True, allow_youtube=False):
        self.session = session or _session()
        self.sleep = sleep
        self.api_key = api_key
        self.services_setting = services
        self.ai_generated = ai_generated
        self.allow_youtube = allow_youtube
        self._org = None
        self._channels = None

    @property
    def headers(self) -> dict:
        key = self.api_key or os.environ["BUFFER_API_KEY"]
        return {"Authorization": f"Bearer {key}"}

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        response = self.session.post(API, json={"query": query,
                                                "variables": variables or {}},
                                     headers=self.headers)
        try:
            body = response.json()
        except ValueError:
            raise BufferError(f"Buffer HTTP {response.status_code}: "
                              f"{response.text[:200]}")
        if body.get("errors"):
            raise BufferError("Buffer: " + "; ".join(
                e.get("message", "?") for e in body["errors"]))
        if response.status_code >= 400:
            raise BufferError(f"Buffer HTTP {response.status_code}")
        return body.get("data") or {}

    @property
    def organization_id(self) -> str:
        if self._org is None:
            orgs = self.graphql(ORGANIZATIONS)["account"]["organizations"]
            if not orgs:
                raise BufferError("This Buffer account has no organization.")
            self._org = orgs[0]["id"]
        return self._org

    def channels(self) -> list[dict]:
        """Connected channels SOVEN will post to."""

        if self._channels is None:
            wanted = wanted_services(self.services_setting, self.allow_youtube)
            found = self.graphql(CHANNELS, {"org": self.organization_id})["channels"]
            self._channels = [
                c for c in found
                if c["service"] in wanted and not c["isDisconnected"]
                and not c["isLocked"]
            ]
        return self._channels

    def services(self) -> set[str]:
        return {c["service"] for c in self.channels()}

    def post_status(self, post_id: str) -> dict:
        """Whether a post went out: status, channelService, error {message}."""

        return self.graphql(POST_STATUS, {"id": post_id})["post"]

    def upload_video(self, video_path) -> str:
        """Send the MP4 to Buffer. Returns the asset id."""

        video_path = Path(video_path)
        size = video_path.stat().st_size
        if size > MAX_SINGLE_UPLOAD:
            raise BufferError("Video is larger than 100 MB; not supported yet.")

        def b64(value: str) -> str:
            return base64.b64encode(value.encode()).decode()

        with open(video_path, "rb") as video:
            response = self.session.post(UPLOADS, data=video, headers={
                **self.headers,
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(size),
                "Upload-Metadata": f"filename {b64(video_path.name)},"
                                   f"organizationId {b64(self.organization_id)}",
            })

        if response.status_code == 403:
            raise BufferError("Buffer refused the upload (403): the API key needs "
                              "the assets read and write scopes. Make a new key "
                              "with them and update the BUFFER_API_KEY secret.")
        if response.status_code >= 300:
            raise BufferError(f"Buffer upload failed: HTTP {response.status_code} "
                              f"{response.text[:200]}")

        asset = response.json()
        if asset.get("status") != "ready":
            self.wait_ready(asset["id"])
        return asset["id"]

    def wait_ready(self, asset_id: str, tries: int = 12) -> None:
        delay = 5
        for _ in range(tries):
            self.sleep(delay)
            edges = self.graphql(ASSETS, {"org": self.organization_id,
                                          "ids": [asset_id]})["assets"]["edges"]
            status = edges[0]["node"]["status"] if edges else "missing"
            if status == "ready":
                return
            if status in ("failed", "missing"):
                raise BufferError(f"Buffer could not process the video ({status}).")
            delay = min(delay * 2, 60)
        raise BufferError("Buffer took too long to process the video.")

    def post(self, video_path, package: dict, due_at: str | None = None,
             caption: str | None = None, title: str = "",
             youtube_category: str = "24", only=None) -> dict:
        """Post one Short to every channel. Returns {service: post id or error}.

        due_at (RFC 3339, UTC) schedules it, matching the YouTube go-live time;
        None posts right away. caption replaces the usual SOVEN caption;
        title and youtube_category are used for YouTube Shorts. only (a set
        of services) limits which channels get it, e.g. to stay under a
        platform's daily limit.
        """

        channels = [c for c in self.channels()
                    if only is None or c["service"] in only]
        if not channels:
            raise BufferError("No Buffer channels to post to.")

        asset_id = self.upload_video(video_path)
        caption = caption or build_caption(package)
        results = {}

        for channel in channels:
            service = channel["service"]
            post_input = {
                "text": caption,
                "channelId": channel["id"],
                "schedulingType": "automatic",
                "mode": "customScheduled" if due_at else "shareNow",
                "aiAssisted": self.ai_generated,
                "assets": [{"video": {"id": asset_id}}],
            }
            if due_at:
                post_input["dueAt"] = due_at
            metadata = post_metadata(service, self.ai_generated,
                                     title or package.get("title", "")
                                     or caption.split("\n")[0], youtube_category)
            if metadata:
                post_input["metadata"] = metadata
            try:
                result = self.graphql(CREATE_POST, {"input": post_input})["createPost"]
                if "post" not in result:
                    raise BufferError(result.get("message") or "unknown error")
                results[service] = result["post"]["id"]
            except Exception as error:
                results[service] = f"error: {error}"

        if all(str(v).startswith("error:") for v in results.values()):
            raise BufferError("Buffer posting failed: " + "; ".join(
                f"{s} {v}" for s, v in results.items()))
        return results


def status(post_ids, api_key=None) -> int:
    """Print whether each post went out; returns how many failed."""

    poster, failed = BufferPoster(api_key=api_key), 0
    for post_id in post_ids:
        post = poster.post_status(post_id)
        where = f"{post['channelService']} ({post['channel']['descriptor']})"
        line = f"{where}: {post['status']}"
        if post.get("externalLink"):
            line += f" {post['externalLink']}"
        if post.get("error"):
            failed += 1
            line += f" - {post['error']['message']}"
            if post["error"].get("supportUrl"):
                line += f" (help: {post['error']['supportUrl']})"
        print(line)
    return failed


STATS_SCHEMA = """
query Schema {
  postsField: __type(name: "Query") { fields { name args { name type { name kind ofType { name } } } } }
  postsInput: __type(name: "PostsInput") { inputFields { name type { name kind ofType { name kind ofType { name } } } } }
  filters: __type(name: "PostsFiltersInput") { inputFields { name type { name kind ofType { name kind ofType { name } } } } }
  post: __type(name: "Post") { fields { name type { name kind ofType { name kind ofType { name } } } } }
}"""

ONE_POST_METRICS = """
query Post($id: PostId!) {
  post(input: { id: $id }) { id channelService status sentAt metricsUpdatedAt metrics { type value } }
}"""

POSTS_VARIANT = """
query Posts($org: OrganizationId!) {
  posts(first: 20, input: { organizationId: $org, filter: %s }) {
    edges { node { id channelService status sentAt dueAt metricsUpdatedAt metrics { type value } } }
  }
}"""


def _type_name(t):
    names = []
    while t:
        names.append(t.get("name") or t.get("kind"))
        t = t.get("ofType")
    return "/".join(n for n in names if n)


def stats_report(api_key=None, post_ids=()) -> int:
    """Why view stats aren't coming back: Buffer's post filters, what a few
    filter variants return, and the stats on known posts. Prints counts,
    field names and numbers only."""

    poster = BufferPoster(api_key=api_key)
    org = poster.organization_id
    try:
        schema = poster.graphql(STATS_SCHEMA)
        for field in (schema.get("postsField") or {}).get("fields") or []:
            if field["name"] == "posts":
                print("posts args: " + ", ".join(f"{a['name']}:{_type_name(a['type'])}" for a in field["args"]))
        for key in ("postsInput", "filters"):
            fields = (schema.get(key) or {}).get("inputFields") or []
            print(f"{key}: " + ", ".join(f"{x['name']}:{_type_name(x['type'])}" for x in fields))
        for x in (schema.get("post") or {}).get("fields") or []:
            if x["name"] in ("metrics", "status", "sentAt"):
                print(f"Post.{x['name']}: {_type_name(x['type'])}")
    except Exception as error:
        print(f"Schema lookup failed: {error}")
    from soven.content import performance
    found = performance.fetch_metrics(poster)
    print(f"Stats the runs will read (last {performance.LOOKBACK_DAYS} days): "
          f"{len(found)} posts, {sum(1 for m in found.values() if m.get('views'))} with views")
    variants = {
        "no filter": "{}",
        "status sent": "{ status: [sent] }",
    }
    for label, filt in variants.items():
        try:
            edges = poster.graphql(POSTS_VARIANT % filt, {"org": org})["posts"]["edges"]
            nodes = [e["node"] for e in edges]
            print(f"[{label}] {len(nodes)} posts; statuses "
                  f"{sorted(set(n.get('status') for n in nodes))}; with stats "
                  f"{sum(1 for n in nodes if n.get('metrics'))}")
            for n in nodes[:3]:
                print(f"   {n.get('channelService')} {n.get('status')} sent={n.get('sentAt')} "
                      f"due={n.get('dueAt')} updated={n.get('metricsUpdatedAt')} metrics={n.get('metrics')}")
        except Exception as error:
            print(f"[{label}] failed: {error}")
    for post_id in post_ids:
        try:
            one = poster.graphql(ONE_POST_METRICS, {"id": post_id})["post"]
            print(f"post {post_id}: {one.get('channelService')} {one.get('status')} "
                  f"sent={one.get('sentAt')} updated={one.get('metricsUpdatedAt')} "
                  f"metrics={one.get('metrics')}")
        except Exception as error:
            print(f"post {post_id}: lookup failed: {error}")
    return 0


def list_channels(api_key=None) -> int:
    """Print every channel in the Buffer account, also the ones SOVEN
    skips (disconnected = log in again in Buffer, locked = over the plan's
    channel limit, paused = queue paused)."""

    poster = BufferPoster(api_key=api_key)
    found = poster.graphql(CHANNELS, {"org": poster.organization_id})["channels"]
    if not found:
        print("No channels in this Buffer account.")
    for c in found:
        problems = [word for word, flag in (("DISCONNECTED", c.get("isDisconnected")),
                                            ("LOCKED", c.get("isLocked")),
                                            ("QUEUE PAUSED", c.get("isQueuePaused"))) if flag]
        print(f"{c['service']} ({c['name']}, {c.get('descriptor', '?')}): "
              + (", ".join(problems) if problems else "ok"))
    return 0


def check() -> bool:
    if not enabled():
        print("Buffer is not set up (BUFFER_API_KEY missing); skipping.")
        return False
    try:
        channels = BufferPoster().channels()
    except Exception as error:
        print(f"Buffer login failed: {error}")
        return False
    if not channels:
        print(f"Buffer connected, but no {', '.join(wanted_services())} "
              f"channel is connected there.")
        return False
    print("Buffer connected; posting to: " + ", ".join(
        f"{c['service']} ({c['name']}, {c.get('descriptor', '?')})"
        for c in channels))
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv else "check"
    if command == "check":
        return 0 if check() else 1
    if command == "status" and len(argv) > 1:
        key = os.getenv("BUFFER_CLIPS_API_KEY") if "--clips" in argv else None
        ids = [i for arg in argv[1:] if arg != "--clips"
               for i in arg.replace(",", " ").split()]
        return 1 if status(ids, api_key=key) else 0
    if command == "channels":
        key = os.getenv("BUFFER_CLIPS_API_KEY") if "--clips" in argv else None
        return list_channels(api_key=key)
    if command == "stats":
        key = os.getenv("BUFFER_CLIPS_API_KEY") if "--clips" in argv else None
        ids = [i for arg in argv[1:] if arg != "--clips" for i in arg.replace(",", " ").split()]
        return stats_report(api_key=key, post_ids=ids)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())

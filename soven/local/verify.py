"""
Prove the local setup works before the GitHub workflows are retired.

preflight     every credential each channel needs is in the macOS Keychain,
              and none is lying around in plaintext.
verify        preflight, then signs in to every destination; posts nothing:
              - YouTube, both channels (publishing and read-only stats logins)
              - each channel's Buffer account: its Instagram and TikTok
                channels must be connected, unlocked and with the queue running
              - the direct TikTok fallback, when its credentials are stored
test-publish  YouTube: uploads a 3-second PRIVATE test video, then deletes it.
              TikTok (direct fallback): posts a 3-second "only me" video.
              Buffer is never test-posted: posts there are public.

Each check runs in its own process with only the credentials it needs,
and its output has every credential value hidden.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from soven.local.channels import CHANNELS, PRODUCTION, optional, required
from soven.local.credentials import CREDENTIALS, Store, plaintext_warnings
from soven.local.jobs import Step
from soven.local.runner import PROJECT_ROOT, Redactor, step_env

YT_MAIN = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
YT_CLIPS = ("CLIPS_YOUTUBE_CLIENT_ID", "CLIPS_YOUTUBE_CLIENT_SECRET") + YT_MAIN
TIKTOK = ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN")


def _youtube_secrets(channel, token):
    return (YT_CLIPS if channel.youtube_prefix else YT_MAIN) + (token,)


CHECKS = {}
for _c in CHANNELS.values():
    CHECKS[f"youtube-{_c.id}-publishing"] = _youtube_secrets(_c, _c.youtube_publishing)
    CHECKS[f"youtube-{_c.id}-stats"] = _youtube_secrets(_c, _c.youtube_stats)
    CHECKS[f"buffer-{_c.id}"] = (_c.buffer_key,)
CHECKS["tiktok-lost-sheep"] = TIKTOK

PUBLISH_TESTS = {
    "youtube-lost-sheep": YT_MAIN + ("YOUTUBE_REFRESH_TOKEN",),
    "youtube-averageklips": YT_CLIPS + ("CLIPS_YOUTUBE_REFRESH_TOKEN",),
    "tiktok-lost-sheep": TIKTOK,
}


def preflight(store: Store, root: Path = PROJECT_ROOT, environ=None) -> tuple:
    """(ok, lines): what's in the Keychain, per channel. Reads only the Keychain."""

    environ = os.environ if environ is None else environ
    lines, ok = [], True
    stored = {name: bool(store.get(name)) for name in CREDENTIALS}

    missing = [n for n in PRODUCTION if not stored[n]]
    ok &= not missing
    lines.append(("FAIL" if missing else "PASS") + "  production keys in Keychain"
                 + (f": missing {', '.join(missing)}" if missing else ""))
    for channel in CHANNELS.values():
        missing = [n for n in required(channel) if not stored[n]]
        ok &= not missing
        lines.append(("FAIL" if missing else "PASS") + f"  {channel.name}: Buffer "
                     f"({channel.buffer_key}) and YouTube credentials in Keychain"
                     + (f": missing {', '.join(missing)}" if missing else ""))
        for name, why in optional(channel).items():
            if not stored[name]:
                lines.append(f"note  {channel.name}: {name} not stored ({why})")
    for warning in plaintext_warnings(root):
        ok = False
        lines.append("FAIL  plaintext credential: " + warning)
    exported = sorted(n for n in CREDENTIALS if environ.get(n))
    if exported:
        lines.append("note  set in this shell (ignored: runs use the Keychain only): "
                     + ", ".join(exported))
    return ok, lines


def _child(kind: str, name: str, secrets: tuple, store: Store, config: dict,
           run=subprocess.run, extra=None):
    values = store.load(secrets)
    fixed = dict(extra or {})
    if name.startswith("tiktok"):
        fixed["TIKTOK_PRIVACY"] = "SELF_ONLY"
    step = Step(name, [sys.executable, "-m", "soven.local.verify", kind, name],
                secrets=secrets, settings=("BUFFER_SERVICES", "BUFFER_CLIPS_SERVICES"), fixed=fixed)
    result = run(step.command, cwd=PROJECT_ROOT, env=step_env(step, values, config),
                 capture_output=True, text=True, timeout=600)
    redact = Redactor(values)
    lines = [redact(line) for line in (result.stdout + result.stderr).strip().splitlines()]
    return result.returncode == 0, lines


def verify_all(store=None, config=None, out=print, run=subprocess.run) -> bool:
    from soven.local import config as config_mod

    store = store or Store()
    config = config_mod.load() if config is None else config
    ok_all, lines = preflight(store)
    for line in lines:
        out(line)
    direct_tiktok = all(store.get(n) for n in TIKTOK)
    for name, secrets in CHECKS.items():
        if name.startswith("tiktok") and not direct_tiktok:
            out(f"skip  {name}: direct fallback not set up (Buffer posts TikTok)")
            continue
        extra = {}
        if name == "buffer-averageklips":
            # Buffer leaves YouTube out when the channel has its own YouTube login.
            has_direct = bool(store.get("CLIPS_YOUTUBE_REFRESH_TOKEN"))
            extra["SOVEN_EXPECT_DIRECT_YOUTUBE"] = "1" if has_direct else "0"
        ok, result = _child("check", name, secrets, store, config, run, extra)
        ok_all &= ok
        out(f"{'PASS' if ok else 'FAIL'}  {name}: {result[-1] if result else ''}")
        for line in result[:-1]:
            out(f"      {line}")
    return ok_all


def test_publish(target: str, store=None, config=None, out=print, run=subprocess.run) -> bool:
    from soven.local import config as config_mod

    store = store or Store()
    config = config_mod.load() if config is None else config
    ok, lines = _child("publish", target, PUBLISH_TESTS[target], store, config, run)
    for line in lines:
        out(line)
    out(f"{'PASS' if ok else 'FAIL'}  test-publish {target}")
    return ok


# ---- run inside the child process ------------------------------------------

def buffer_report(channel_id: str, poster=None, environ=None) -> tuple:
    """(ok, lines) for one channel's Buffer account. Uses the same account
    selection as the publisher (lost_sheep.build / averageklips.buffer_account)."""

    from soven.content import buffer_poster as bp

    environ = os.environ if environ is None else environ
    channel = CHANNELS[channel_id]
    services = environ.get(channel.buffer_services) or channel.buffer_default
    direct_youtube = environ.get("SOVEN_EXPECT_DIRECT_YOUTUBE") == "1"
    allow_youtube = bool(channel.youtube_prefix) and not direct_youtube
    if channel.youtube_prefix and direct_youtube:
        services = ",".join(s for s in services.split(",") if s.strip().lower() != "youtube")
    poster = poster or bp.BufferPoster(api_key=environ[channel.buffer_key],
                                       services=services, allow_youtube=allow_youtube)
    wanted = bp.wanted_services(services, allow_youtube)
    found = poster.graphql(bp.CHANNELS, {"org": poster.organization_id})["channels"]

    lines, ok = [], True
    for service in sorted(set(wanted) | set(channel.required_on_buffer)):
        mine = [c for c in found if c["service"] == service]
        usable = [c for c in mine if not c.get("isDisconnected") and not c.get("isLocked")]
        paused = [c for c in usable if c.get("isQueuePaused")]
        names = ", ".join(c["name"] for c in usable) or "-"
        if service not in wanted:
            ok = False
            lines.append(f"{service}: FAIL not in {channel.buffer_services} "
                         f"(\"{services}\"), so SOVEN would not post there")
        elif not usable:
            ok = False
            state = "disconnected or locked in Buffer" if mine else "not connected in Buffer"
            lines.append(f"{service}: FAIL {state}")
        elif len(paused) == len(usable):
            ok = False
            lines.append(f"{service}: FAIL queue paused in Buffer ({names})")
        else:
            lines.append(f"{service}: ok ({names})")
    summary = (f"{channel.name} Buffer account ({channel.buffer_key}): "
               + ("Instagram and TikTok connected" if ok else "needs attention"))
    return ok, lines + [summary]


def _youtube_creds(name: str):
    from soven.content import youtube_uploader as yu

    prefix = "CLIPS_" if "averageklips" in name else ""
    token = "YOUTUBE_STATS_REFRESH_TOKEN" if name.endswith("stats") else "YOUTUBE_REFRESH_TOKEN"
    return prefix, yu.load_credentials(prefix, token=token)


def _youtube_channel(creds) -> str:
    from googleapiclient.discovery import build

    service = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = service.channels().list(part="snippet", mine=True).execute().get("items") or []
    return items[0]["snippet"]["title"] if items else "(no channel on this account)"


def check(name: str) -> int:
    if name.startswith("youtube"):
        prefix, creds = _youtube_creds(name)  # raises if the token doesn't refresh
        if name.endswith("stats"):
            print("signed in (read-only analytics login)")
            return 0
        try:
            print(f"signed in as channel “{_youtube_channel(creds)}”")
        except Exception as error:
            if "insufficient" in str(error).lower() or "403" in str(error):
                print("signed in (upload-only login: reconnect to allow playlists and thumbnails)")
            else:
                raise
        return 0
    if name.startswith("tiktok"):
        from soven.content import tiktok_uploader as tt
        return 0 if tt.check() else 1
    ok, lines = buffer_report(name[len("buffer-"):])
    for line in lines:
        print(line)
    return 0 if ok else 1


def _test_video(folder: Path) -> Path:
    video = folder / "soven-local-test.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=3:r=30",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video),
    ], check=True)
    return video


def publish(name: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        video = _test_video(Path(folder))
        if name.startswith("youtube"):
            from soven.content import youtube_uploader as yu

            prefix, _ = _youtube_creds(name + "-publishing")
            uploader = yu.YouTubeUploader(prefix=prefix)
            video_id = uploader.upload_with(video, {
                "snippet": {"title": "SOVEN local test (private, deleted automatically)",
                            "description": "Local publishing test.", "categoryId": "22"},
                "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
            })
            print(f"Uploaded private test video {video_id}.")
            try:
                uploader.service.videos().delete(id=video_id).execute()
                print("Deleted it again.")
            except Exception as error:
                print(f"Could not delete it ({type(error).__name__}): delete {video_id} in YouTube Studio.")
            return 0
        from soven.content import tiktok_uploader as tt

        publish_id = tt.TikTokUploader().upload(video, {
            "script": {"title": "SOVEN local test - delete me", "tags": []}, "base_tags": []})
        print(f"Posted to TikTok as 'only me' (publish id {publish_id}). Delete it in the TikTok app.")
        return 0


if __name__ == "__main__":
    kind, target = sys.argv[1], sys.argv[2]
    try:
        sys.exit(check(target) if kind == "check" else publish(target))
    except Exception as error:
        print(f"{type(error).__name__}: {error}")
        sys.exit(1)

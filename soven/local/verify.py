"""
Prove the local setup works before the GitHub workflows are retired.

verify        signs in to every publishing and stats service; posts nothing.
test-publish  YouTube: uploads a 3-second PRIVATE test video, then deletes it.
              TikTok: posts a 3-second "only me" video (TikTok's API can't
              delete it: remove it in the app afterwards).

Each check runs in its own process with only the credentials it needs,
and its output has every credential value hidden.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from soven.local.credentials import Store
from soven.local.jobs import Step
from soven.local.runner import PROJECT_ROOT, Redactor, step_env

YT_MAIN = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
YT_CLIPS = ("CLIPS_YOUTUBE_CLIENT_ID", "CLIPS_YOUTUBE_CLIENT_SECRET") + YT_MAIN
TIKTOK = ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN")

CHECKS = {
    "youtube-lost-sheep-publishing": YT_MAIN + ("YOUTUBE_REFRESH_TOKEN",),
    "youtube-lost-sheep-stats": YT_MAIN + ("YOUTUBE_STATS_REFRESH_TOKEN",),
    "youtube-averageklips-publishing": YT_CLIPS + ("CLIPS_YOUTUBE_REFRESH_TOKEN",),
    "youtube-averageklips-stats": YT_CLIPS + ("CLIPS_YOUTUBE_STATS_REFRESH_TOKEN",),
    "tiktok-lost-sheep": TIKTOK,
    "buffer-lost-sheep": ("BUFFER_API_KEY",),
    "buffer-averageklips": ("BUFFER_CLIPS_API_KEY",),
}
PUBLISH_TESTS = {
    "youtube-lost-sheep": YT_MAIN + ("YOUTUBE_REFRESH_TOKEN",),
    "youtube-averageklips": YT_CLIPS + ("CLIPS_YOUTUBE_REFRESH_TOKEN",),
    "tiktok-lost-sheep": TIKTOK,
}


def _child(kind: str, name: str, secrets: tuple, store: Store, config: dict, run=subprocess.run):
    values = store.load(secrets)
    fixed = {"TIKTOK_PRIVACY": "SELF_ONLY"} if name.startswith("tiktok") else {}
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
    ok_all = True
    for name, secrets in CHECKS.items():
        ok, lines = _child("check", name, secrets, store, config, run)
        ok_all &= ok
        out(f"{'PASS' if ok else 'FAIL'}  {name}: {lines[-1] if lines else ''}")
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
    from soven.content import buffer_poster as bp
    if name == "buffer-lost-sheep":
        return 0 if bp.check() else 1
    import os
    return bp.list_channels(api_key=os.environ["BUFFER_CLIPS_API_KEY"])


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

"""Tests for pixel-art scenes (no network: OpenAI is faked)."""

import base64
import shutil
import subprocess

import pytest

from soven.content.pixel_art import PixelArtMaker, scene_prompt
from soven.content.script_writer import build_prompt, parse_script
from soven.content.visuals import Visual, VisualFinder

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class FakeImages:
    def __init__(self, fail_on=(), retired=()):
        self.prompts = []
        self.fail_on = fail_on
        self.retired = retired

    def generate(self, **kwargs):
        self.prompts.append(kwargs)
        if kwargs["model"] in self.retired:
            raise RuntimeError(f"The model '{kwargs['model']}' does not exist.")
        if any(word in kwargs["prompt"] for word in self.fail_on):
            raise RuntimeError("image refused")

        class Item:
            b64_json = base64.b64encode(PNG_1PX).decode()

        class Response:
            data = [Item()]

        return Response()


class FakeClient:
    def __init__(self, fail_on=(), retired=()):
        self.images = FakeImages(fail_on, retired)


def test_parse_script_keeps_scenes_in_order():
    script = parse_script(
        '{"title": "t", "hook": "h", "narration": "n", '
        '"scenes": ["Saint Nicholas drops gold through a window", '
        '"The family finds the gold at dawn"]}'
    )
    assert script.scenes == [
        "Saint Nicholas drops gold through a window",
        "The family finds the gold at dawn",
    ]


def test_scene_prompt_is_pixel_art_without_text():
    prompt = scene_prompt("Jesus calming the storm", portrait=True)
    assert "pixel art" in prompt.lower()
    assert "No text" in prompt
    assert "Jesus calming the storm" in prompt
    assert "vertical" in prompt.lower()


def test_paint_all_keeps_order_and_skips_failures(tmp_path):
    client = FakeClient(fail_on=("BROKEN",))
    maker = PixelArtMaker(client=client, model="m", quality="low")

    paths = maker.paint_all(["first", "BROKEN", "third"], tmp_path)

    assert [p.name for p in paths] == ["scene00.png", "scene02.png"]
    assert all(p.read_bytes() == PNG_1PX for p in paths)
    assert client.images.prompts[0]["size"] == "1024x1536"


def test_gather_uses_painted_scenes_in_order(tmp_path, monkeypatch):
    monkeypatch.delenv("SOVEN_VISUAL_STYLE", raising=False)
    maker = PixelArtMaker(client=FakeClient(), workers=1)
    finder = VisualFinder(fetch_json=lambda *a, **k: {}, painter=maker)

    visuals = finder.gather({"scenes": ["a", "b", "c"]}, tmp_path)

    assert [v.path.name for v in visuals] == ["scene00.png", "scene01.png", "scene02.png"]
    assert all(v.scene and v.kind == "image" and not v.credit for v in visuals)


def test_gather_falls_back_when_most_scenes_fail(tmp_path, monkeypatch):
    monkeypatch.delenv("SOVEN_VISUAL_STYLE", raising=False)
    maker = PixelArtMaker(client=FakeClient(fail_on=("a", "b", "c")), workers=1)
    called = []
    finder = VisualFinder(fetch_json=lambda *a, **k: called.append(1) or {},
                          painter=maker)

    visuals = finder.gather({"scenes": ["a", "b", "c"], "icon_subject": "x"}, tmp_path)

    assert visuals == []  # classic sources (faked empty) were used instead
    assert called  # the icon search ran


def test_classic_style_skips_pixel_art(tmp_path, monkeypatch):
    monkeypatch.setenv("SOVEN_VISUAL_STYLE", "classic")
    client = FakeClient()
    finder = VisualFinder(fetch_json=lambda *a, **k: {},
                          painter=PixelArtMaker(client=client))

    finder.gather({"scenes": ["a"]}, tmp_path)

    assert client.images.prompts == []


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_real_render_shows_each_scene_once_in_order(tmp_path):
    from soven.content.video_builder import SHORT, build_video

    audio = tmp_path / "voice.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=frequency=220:duration=4", str(audio)], check=True)

    scenes = []
    for i, color in enumerate(("red", "blue")):
        img = tmp_path / f"scene{i}.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", f"color=c={color}:s=64x96", "-frames:v", "1",
                        str(img)], check=True)
        scenes.append(Visual(img, "image", scene=True))

    out = build_video(audio, scenes, "one two three four", tmp_path / "out.mp4",
                      SHORT, tmp_path / "build")

    assert out.exists()
    clips = sorted((tmp_path / "build").glob("clip*.mp4"))
    assert len(clips) == 2  # one clip per scene, not cycled


def test_prompt_asks_for_scenes_matching_saint_and_scripture():
    from tests.test_content_pipeline import fake_calendar
    from datetime import date

    day = fake_calendar().get_day(date(2026, 12, 6))
    prompt = build_prompt(day, fmt="short", angle="saint")

    assert "scenes: 1 picture descriptions" in prompt
    assert "doing what they are known for" in prompt
    assert "event or teaching of the passage" in prompt
    assert build_prompt(day, fmt="long").count("12-16") == 1


def test_retired_model_falls_through_to_next(tmp_path, monkeypatch):
    monkeypatch.delenv("SOVEN_IMAGE_MODEL", raising=False)
    client = FakeClient(retired=("gpt-image-2.5-flare",))
    maker = PixelArtMaker(client=client, workers=1)

    paths = maker.paint_all(["a", "b"], tmp_path)

    assert len(paths) == 2
    used = [p["model"] for p in client.images.prompts]
    assert used == ["gpt-image-2.5-flare", "gpt-image-2", "gpt-image-2"]


def test_video_without_pictures_is_not_built(tmp_path):
    from soven.content import daily_run

    class Voice:
        def synthesize(self, text, out):
            return out

    class NoPictures:
        def gather(self, *args, **kwargs):
            return []

    package = {"id": "x-short-1", "format": "short",
               "script": {"hook": "h", "narration": "n"}}
    with pytest.raises(RuntimeError, match="No pictures"):
        daily_run.produce(package, Voice(), NoPictures(), tmp_path)


def test_lost_sheeps_two_looks_take_turns():
    from soven.content.pixel_art import ART_STYLES, art_for

    day = [art_for("2026-12-28", f"2026-12-28-short-{n}") for n in range(1, 6)]
    assert set(day) == set(ART_STYLES) and day[0] != day[1]
    assert art_for("2026-12-29", "2026-12-29-short-1") != day[0]

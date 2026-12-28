import shutil

import pytest

from soven.content import video_builder as vb

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed")


def test_one_picture_keeps_moving(tmp_path):
    vb.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            "color=c=0x5a3c1e:s=64x96", "-frames:v", "1", str(tmp_path / "scene.png")])
    layout = vb.Layout(108, 192, 5.0, 4, 10, 40, 2)
    vb.living_clip(tmp_path / "scene.png", tmp_path / "clip.mp4", 2.0, layout, tmp_path)
    assert abs(vb.media_duration(tmp_path / "clip.mp4") - 2.0) < 0.1

"""Add gameplay: dark bars around the picture are cut off."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import add_gameplay  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def make(path: Path, pad: bool) -> Path:
    vf = ["-vf", "pad=640:1000:0:300:black"] if pad else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=30", "-t", "3", *vf, str(path)],
                   check=True)
    return path


def test_bars_are_cut_off(tmp_path):
    crop = add_gameplay.bars_crop(make(tmp_path / "bars.mp4", pad=True))
    w, h, x, y = (int(n) for n in crop.removeprefix("crop=").split(":"))
    assert (h, y) == (360, 300)


def test_no_bars_no_crop(tmp_path):
    assert add_gameplay.bars_crop(make(tmp_path / "plain.mp4", pad=False)) == ""


def test_link_box_must_hold_a_link(capsys):
    assert add_gameplay.main(["not-a-link", "x"]) == 1
    assert "not-a-link" not in capsys.readouterr().out


def test_new_footage_is_added_after_old_never_replacing_it(tmp_path):
    folder = tmp_path / "gameplay"
    folder.mkdir()
    (folder / "parkour-00.mp4").write_bytes(b"old")
    (folder / "parkour-01.mp4").write_bytes(b"old")
    pieces = add_gameplay.convert(make(tmp_path / "src.mp4", pad=False),
                                  "parkour", folder)
    assert [p.name for p in pieces] == ["parkour-02.mp4"]
    assert (folder / "parkour-00.mp4").read_bytes() == b"old"
    assert (folder / "parkour-01.mp4").read_bytes() == b"old"

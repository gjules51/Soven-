import array
import math
import shutil

import pytest

from soven.content import handoff, video_builder as vb
from soven.learning import audio_report
from tools import measure_music

KNOWN = {"Ambient - X.mp3": {"mood": "tender"}}


def ev(video, **values):
    return {"video": video, "format": "short", "checkpoint": 2, "platform": "youtube",
            "source": "youtube_analytics",
            "metrics": {k: {"state": "ready", "value": v} for k, v in values.items()}}


def test_report_groups_and_never_counts_missing_as_zero():
    videos = [{"id": "a", "music": "Ambient - X.mp3", "art": "painting",
               "seconds": 28, "angle": "saint"}, {"id": "b", "seconds": 58}]
    text = audio_report.report(videos, [ev("a", retention_pct=60, likes=4,
                                           subscribers_gained=1), ev("b", likes=2)], KNOWN)
    assert "| tender | n/a | 60 (1*) | 4 (1*) | n/a | 1 (1*) |" in text
    assert "ambient (generated)" in text and "under 45s" in text and "saint" in text
    assert "1 of 2" in text


TREND = {"track": "Song", "artist": "", "platform": "tiktok", "url": "https://x",
         "evidence": "listed as rising", "found": "2026-12-28"}


def test_the_sheet_needs_evidence_and_a_link():
    text = handoff.sheet(TREND, {"title": "T", "tags": ["orthodox"]}, "v.mp4")
    for part in ("Song", "tiktok", "https://x", "listed as rising", "#orthodox", "v.mp4"):
        assert part in text
    with pytest.raises(ValueError):
        handoff.sheet({**TREND, "url": ""}, {}, "v.mp4")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed")
def test_handoff_video_carries_the_narration_and_no_music(tmp_path):
    vb.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            "color=c=0x5a3c1e:s=64x96", "-frames:v", "1", str(tmp_path / "p.png")])
    vb.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            "sine=frequency=300:duration=2", str(tmp_path / "v.wav")])
    out = handoff.build(tmp_path / "p.png", tmp_path / "v.wav", {"title": "T"}, TREND,
                        tmp_path / "out", layout=vb.Layout(108, 192, 5.0, 4, 10, 40, 2))
    assert abs(vb.media_duration(out) - 2.0) < 0.3
    assert (tmp_path / "out" / "tiktok-handoff.md").exists()


def test_a_sudden_rise_is_flagged():
    wave = [math.sin(i / 3) for i in range(8000 * 10)]
    data = array.array("h", (int((500 if i < 40000 else 20000) * v)
                             for i, v in enumerate(wave)))
    assert "sudden rise" in measure_music.flags(measure_music.measure(data), "tender")

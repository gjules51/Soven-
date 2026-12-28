"""Tests for background music."""

import shutil
import subprocess

import pytest

from soven.content import music
from soven.content.music import pick_track, track_credit, tracks
from soven.content.visuals import Visual


def make_tracks(folder, names):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")
    (folder / "README.md").write_text("not music")


def test_no_tracks_means_no_music(tmp_path):
    assert pick_track("2026-12-06-short-1", tmp_path / "missing") is None
    make_tracks(tmp_path, [])
    assert tracks(tmp_path) == []


def test_day_gets_different_tracks_and_same_video_same_track(tmp_path, monkeypatch):
    monkeypatch.delenv("SOVEN_MUSIC_VOLUME", raising=False)
    make_tracks(tmp_path, ["a.mp3", "b.m4a", "c.wav"])

    picks = [pick_track(f"2026-12-06-short-{i}", tmp_path).name for i in (1, 2, 3)]

    assert len(set(picks)) == 3
    assert pick_track("2026-12-06-short-1", tmp_path).name == picks[0]


def test_volume_zero_turns_music_off(tmp_path, monkeypatch):
    make_tracks(tmp_path, ["a.mp3"])
    monkeypatch.setenv("SOVEN_MUSIC_VOLUME", "0")
    assert pick_track("2026-12-06-short-1", tmp_path) is None


def test_credit_comes_from_matching_text_file(tmp_path):
    make_tracks(tmp_path, ["Hymn.mp3"])
    (tmp_path / "Hymn.txt").write_text("Hymn by Someone (CC BY 4.0)\n")
    assert track_credit(tmp_path / "Hymn.mp3") == "Hymn by Someone (CC BY 4.0)"
    assert track_credit(None) == ""


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_real_render_mixes_music_under_voice(tmp_path):
    from soven.content.video_builder import SHORT, build_video, media_duration

    def tone(path, freq, seconds):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", f"sine=frequency={freq}:duration={seconds}",
                        str(path)], check=True)

    voice, music = tmp_path / "voice.mp3", tmp_path / "music.mp3"
    tone(voice, 220, 4)
    tone(music, 660, 1.5)  # shorter than the voice: must loop
    img = tmp_path / "s.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "color=c=blue:s=64x96", "-frames:v", "1", str(img)],
                   check=True)

    out = build_video(voice, [Visual(img, "image", scene=True)], "one two",
                      tmp_path / "out.mp4", SHORT, tmp_path / "build",
                      music=music)

    assert abs(media_duration(out) - media_duration(voice)) < 0.4


def test_heavenly_effect_is_default_and_can_be_turned_off(monkeypatch):
    from soven.content.music import mix_filter

    monkeypatch.delenv("SOVEN_MUSIC_EFFECT", raising=False)
    assert "aecho" in mix_filter(30, 0.12)
    monkeypatch.setenv("SOVEN_MUSIC_EFFECT", "none")
    assert "aecho" not in mix_filter(30, 0.12)


def test_ambient_tracks_play_without_the_echo(monkeypatch):
    monkeypatch.delenv("SOVEN_MUSIC_EFFECT", raising=False)
    assert "aecho" in music.mix_filter(30, 0.1, "music/Byzantine Hymn 1.ogg")
    assert "aecho" not in music.mix_filter(30, 0.1, "music/Ambient - Grace Choir.mp3")


def test_a_music_level_evens_out_tracks_and_ducks_gently(monkeypatch):
    monkeypatch.delenv("SOVEN_MUSIC_LEVEL", raising=False)
    assert "loudnorm" not in music.mix_filter(30, 0.1)
    monkeypatch.setenv("SOVEN_MUSIC_LEVEL", "-23")
    graph = music.mix_filter(30, 0.1)
    assert "loudnorm=I=-23.0" in graph and "ratio=2" in graph

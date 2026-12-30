"""Tốc độ từng clip ở Ghép video (0.5x–4x): độ dài trên timeline, hình và tiếng xuất ra, bản xem trước, lưu dự án.

Mẫu thử: clip 4 giây, mỗi giây một độ sáng khác nhau → biết ngay khung ra lấy từ giây nào của clip gốc."""
import subprocess

import numpy as np
import pytest

from loopstation.core import ffmpeg_tools as ft, timeline
from loopstation.core.project import ClipItem, Project

LEVELS = (30, 90, 150, 210)  # độ sáng của giây 0, 1, 2, 3


def _run(*args):
    return subprocess.run([ft.ffmpeg(), "-v", "error", "-y", *args], check=True, capture_output=True)


@pytest.fixture()
def clip(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    p = tmp_path / "bac_thang.mp4"
    lum = "+".join(f"{v}*between(T,{k},{k}.999)" for k, v in enumerate(LEVELS))
    _run("-f", "lavfi", "-i", f"color=black:s=320x180:r=30:d=4,format=gray,geq=lum='{lum}'",
         "-f", "lavfi", "-i", "sine=f=1000:r=48000:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", str(p))
    return p


def _project(*clips, **video):
    p = Project(name="toc-do", output_kind="video_only")
    p.video.clips = list(clips)
    p.video.source_audio = "mix"
    p.video.source_level = False
    p.video.fade_out = 0.0
    for k, v in video.items():
        setattr(p.video, k, v)
    p.export.encoder, p.export.fps, p.export.resolution = "cpu", "30", "source"
    p.export.own_folder = p.export.markers = p.export.tracklist = p.export.save_project_copy = False
    return p


def _levels(path):
    """Độ sáng trung bình của từng khung trong file."""
    raw = subprocess.run([ft.ffmpeg(), "-v", "error", "-i", str(path), "-vf", "scale=16:16,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 256).mean(axis=1)


def _pcm(path):
    raw = subprocess.run([ft.ffmpeg(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def _pitch(pcm):
    mid = pcm[len(pcm) // 4: 3 * len(pcm) // 4]
    return float(np.argmax(np.abs(np.fft.rfft(mid))) * 48000 / len(mid))


def _export(proj, tmp_path):
    from loopstation.core.render import RenderJob
    return RenderJob(proj, {"h264": ["cpu"]}, str(tmp_path / "ra.mp4")).run()


@pytest.mark.parametrize("speed,frames", [(1.0, 120), (2.0, 60), (4.0, 30), (0.5, 240), (1.5, 80)])
def test_length_on_timeline_follows_speed(clip, speed, frames):
    tl = timeline.build(_project(ClipItem(str(clip), speed=speed)))
    assert tl.frames[0] == frames


def test_trim_is_measured_in_source_seconds(clip):
    """Đoạn lấy tính theo giây của clip gốc: bỏ 1 s đầu + 1 s cuối còn 2 s, phát 2x thành 1 s."""
    tl = timeline.build(_project(ClipItem(str(clip), speed=2.0, trim_start=1.0, trim_end=1.0)))
    assert (tl.offsets[0], tl.frames[0]) == (15, 30)


def test_play_seconds_loops_enough_at_new_speed(clip):
    """"Loop đủ 10 giây" với clip 4 s phát 2x (2 s mỗi lần) → 5 lần."""
    tl = timeline.build(_project(ClipItem(str(clip), speed=2.0, plays_mode="duration", play_seconds=10.0)))
    assert len(tl.video.plays) == 5 and tl.total == pytest.approx(10.0)


def test_export_picture_runs_faster(clip, tmp_path):
    lv = _levels(_export(_project(ClipItem(str(clip), speed=2.0)), tmp_path))
    assert len(lv) == 60
    for k, want in enumerate(LEVELS):  # mỗi giây gốc giờ chỉ còn 15 khung
        assert lv[15 * k + 7] == pytest.approx(want, abs=6)


def test_export_picture_runs_slower(clip, tmp_path):
    lv = _levels(_export(_project(ClipItem(str(clip), speed=0.5)), tmp_path))
    assert len(lv) == 240
    for k, want in enumerate(LEVELS):
        assert lv[60 * k + 30] == pytest.approx(want, abs=6)


def test_trim_and_speed_keep_the_chosen_part(clip, tmp_path):
    lv = _levels(_export(_project(ClipItem(str(clip), speed=2.0, trim_start=1.0, trim_end=1.0)), tmp_path))
    assert len(lv) == 30
    assert lv[7] == pytest.approx(LEVELS[1], abs=6) and lv[22] == pytest.approx(LEVELS[2], abs=6)


@pytest.mark.parametrize("speed", [0.5, 2.0, 4.0])
def test_sound_keeps_pitch_and_fills_the_clip(clip, tmp_path, speed):
    pcm = _pcm(_export(_project(ClipItem(str(clip), speed=speed)), tmp_path))
    assert len(pcm) / 48000 == pytest.approx(4 / speed, abs=0.06)
    assert _pitch(pcm) == pytest.approx(1000, abs=25)  # nhanh / chậm nhưng giọng không the thé / trầm đi
    tail = pcm[int(len(pcm) * 0.8): int(len(pcm) * 0.95)]
    assert np.sqrt(np.mean(tail ** 2)) > 0.02  # tiếng còn tới cuối đoạn, không im giữa chừng


def test_muted_when_speed_changed(clip):
    tl = timeline.build(_project(ClipItem(str(clip), speed=2.0, speed_mute=True), ClipItem(str(clip))))
    assert tl.audible == {0: False, 1: True}


def test_mute_choice_does_nothing_at_normal_speed(clip):
    assert timeline.build(_project(ClipItem(str(clip), speed_mute=True))).audible == {0: True}


def test_same_file_at_two_speeds_makes_two_blocks(clip, tmp_path):
    """Cùng một file ở hai tốc độ: khối đã mã hoá không bị dùng lẫn của nhau (bộ nhớ đệm khối)."""
    lv = _levels(_export(_project(ClipItem(str(clip), trim_end=2.0), ClipItem(str(clip), speed=2.0)), tmp_path))
    assert len(lv) == 120
    assert lv[45] == pytest.approx(LEVELS[1], abs=6)  # dòng 1: tốc độ gốc, giây thứ 2
    assert lv[60 + 52] == pytest.approx(LEVELS[3], abs=6)  # dòng 2: 2x, đã tới giây cuối của clip


def test_crossfade_between_two_speeds(clip, tmp_path):
    p = _project(ClipItem(str(clip), next_xfade=0.5), ClipItem(str(clip), speed=2.0))
    lv = _levels(_export(p, tmp_path))
    assert len(lv) == 120 + 60 - 15
    assert lv[-3] == pytest.approx(LEVELS[3], abs=6)


def test_preview_shows_the_same_frames(clip):
    """Bộ phát xem trước: tua tới giữa khối 2x vẫn ra đúng cảnh như bản xuất."""
    from loopstation.core import preview_engine as pe
    p = _project(ClipItem(str(clip), speed=2.0))
    sch = pe.make_schedule(p, timeline.build(p), 180)
    for frame, want in ((7, LEVELS[0]), (22, LEVELS[1]), (37, LEVELS[2]), (52, LEVELS[3])):
        q = pe.FrameQueue(4)
        pe.FrameProducer(sch, frame, q, count=1).run()
        _i, data = q.take_until(frame)
        assert not q.error and np.frombuffer(data, np.uint8).mean() == pytest.approx(want, abs=14)


def test_preview_cache_differs_by_speed(clip):
    from loopstation.core import preview_engine as pe
    a, b = (_project(ClipItem(str(clip), speed=s, trim_end=t)) for s, t in ((1.0, 2.0), (2.0, 0.0)))
    sa, sb = (pe.make_schedule(p, timeline.build(p), 180) for p in (a, b))
    assert sa.segs == sb.segs and sa.cache_key(sa.segs[0]) != sb.cache_key(sb.segs[0])


def test_project_file_remembers_speed(clip, tmp_path):
    p = _project(ClipItem(str(clip), speed=1.5, speed_mute=True), ClipItem(str(clip)))
    d = p.to_dict(str(tmp_path))
    assert "speed" not in d["video"]["clips"][1]  # tốc độ gốc: file dự án không đổi so với bản cũ
    back = Project.from_dict(d, str(tmp_path)).video.clips
    assert (back[0].speed, back[0].speed_mute) == (1.5, True) and back[1].speed == 1.0


@pytest.mark.parametrize("raw,want", [(99, 4.0), (0, 1.0), (-2, 1.0), (0.1, 0.5), ("abc", 1.0), (float("nan"), 1.0)])
def test_bad_speed_in_project_file_is_repaired(raw, want):
    d = {"video": {"clips": [{"path": "a.mp4", "speed": raw}]}}
    assert Project.from_dict(d, None).video.clips[0].speed == want


def test_photo_ignores_speed(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    img = tmp_path / "anh.png"
    _run("-f", "lavfi", "-i", "color=red:s=320x180", "-frames:v", "1", str(img))
    tl = timeline.build(_project(ClipItem(str(img), speed=2.0), image_duration=3.0))
    assert tl.frames[0] == 90 and not tl.speeds


def test_slow_clip_says_motion_may_stutter(clip):
    slow = timeline.build(_project(ClipItem(str(clip), speed=0.5)))
    assert any("0.5x" in n and "lặp khung" in n for n in slow.notes)
    fast = timeline.build(_project(ClipItem(str(clip), speed=2.0)))
    assert not any("lặp khung" in n for n in fast.notes) and not any("bỏ bớt khung" in w for w in fast.warnings)


def test_table_preset_keeps_speed(clip):
    from loopstation.core import table_preset as tp
    rows = tp.from_clips([ClipItem("1_loopA.mp4", speed=2.0, speed_mute=True)])
    built, _missing = tp.build(rows, ["7_loopA.mp4"])
    assert (built[0].speed, built[0].speed_mute) == (2.0, True)

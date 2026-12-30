"""Cắt video chạy thật bằng FFmpeg: chia đoạn đúng độ dài / kích thước, xuất ảnh, không ghi đè, Dừng không để file dở.
Video mẫu tạo bằng FFmpeg (testsrc + sine) trong thư mục tạm; dữ liệu app vào thư mục tạm."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="module")
def media():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_cutter_"))
    mp.setenv("KTLS_DATA_DIR", str(scratch / "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from loopstation.core import ffmpeg_tools
    src = scratch / "src"
    src.mkdir()
    sample = src / "Cảnh 'mưa' 100%.mp4"
    silent = src / "silent.mp4"
    ff = ffmpeg_tools.ffmpeg()
    r = ffmpeg_tools.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=6",
                          "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-g", "25",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(sample)])
    assert r.returncode == 0, r.stderr
    r = ffmpeg_tools.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=4",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)])
    assert r.returncode == 0, r.stderr
    yield sample, silent
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def run_split(src, out, runner=None, **kw):
    from loopstation.core import cutter, ffmpeg_tools, probe
    info = probe.probe(str(src))
    s = cutter.SplitSettings(**kw)
    segs, _ = cutter.plan_segments(info.duration, s)
    return cutter.split_video(runner or ffmpeg_tools.Runner(), str(src), info, s, out, "libx264", segs)


def dur(p):
    from loopstation.core import probe
    return probe.probe(str(p)).duration


def test_split_three_parts_exact(media, tmp_path):
    sample, _ = media
    r = run_split(sample, tmp_path, mode="parts", parts=3)
    assert r.folder == tmp_path / sample.stem and not r.errors
    assert [p.name for p in r.files] == [f"{sample.stem}_{i:02d}.mp4" for i in (1, 2, 3)]
    assert all(abs(dur(p) - 2.0) < 0.15 for p in r.files)


def test_split_9x16_blur_size(media, tmp_path):
    from loopstation.core import probe
    sample, _ = media
    r = run_split(sample, tmp_path, mode="parts", parts=2, aspect="9:16", fit="blur")
    info = probe.probe(str(r.files[0]))
    assert (info.width, info.height) == (180, 320) and info.has_audio


def test_split_fast_copy_and_silent(media, tmp_path):
    _, silent = media
    r = run_split(silent, tmp_path, mode="fixed", fixed=2, exact=False, per_video=False)
    assert len(r.files) == 2 and not r.errors and r.files[0].suffix == ".mp4" and r.folder == tmp_path
    assert all(dur(p) > 0.5 for p in r.files)


def test_split_exact_silent(media, tmp_path):
    _, silent = media
    r = run_split(silent, tmp_path, mode="parts", parts=2)
    assert len(r.files) == 2 and not r.errors


def test_second_run_no_overwrite(media, tmp_path):
    sample, _ = media
    a = run_split(sample, tmp_path, mode="parts", parts=2)
    b = run_split(sample, tmp_path, mode="parts", parts=2)
    assert a.folder != b.folder and b.folder.name == f"{sample.stem} (2)"
    c = run_split(sample, tmp_path, mode="parts", parts=2, per_video=False)
    d = run_split(sample, tmp_path, mode="parts", parts=2, per_video=False)
    assert c.files[0].name == f"{sample.stem}_01.mp4" and d.files[0].name == f"{sample.stem} (2)_01.mp4"


def test_progress_reported(media, tmp_path):
    sample, _ = media
    seen = []
    from loopstation.core import cutter, ffmpeg_tools, probe
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=2)
    segs, _ = cutter.plan_segments(info.duration, s)
    cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs,
                       on_progress=lambda f, t: seen.append((f, t)))
    assert seen and seen[-1][0] == pytest.approx(1.0) and all(0 <= f <= 1 for f, _ in seen)
    assert any("2/2" in t for _, t in seen)


def frames(src, out, **kw):
    from loopstation.core import cutter, ffmpeg_tools, probe
    return cutter.extract_frames(ffmpeg_tools.Runner(), str(src), probe.probe(str(src)), cutter.FrameSettings(**kw),
                                 out)


def test_frames_count(media, tmp_path):
    sample, _ = media
    r = frames(sample, tmp_path, mode="count", count=5)
    assert len(r.files) == 5 and r.files[0].name == f"{sample.stem}_0001.jpg"
    assert r.folder == tmp_path / sample.stem


def test_frames_every_sec_and_n(media, tmp_path):
    sample, _ = media
    assert len(frames(sample, tmp_path / "a", mode="every_sec", every_sec=2).files) in (3, 4)
    assert len(frames(sample, tmp_path / "b", mode="every_n", every_n=50).files) == 3  # 150 khung / 50


def test_frames_scene_png(media, tmp_path):
    sample, _ = media
    r = frames(sample, tmp_path, mode="scene", scene=10, fmt="png")
    assert r.files and r.files[0].suffix == ".png"


def test_frames_no_overwrite(media, tmp_path):
    sample, _ = media
    a = frames(sample, tmp_path, mode="count", count=2, per_video=False)
    b = frames(sample, tmp_path, mode="count", count=2, per_video=False)
    assert len(set(a.files) | set(b.files)) == 4


def test_cancel_leaves_no_partial(media, tmp_path):
    from loopstation.core import ffmpeg_tools, probe
    sample, _ = media
    runner = ffmpeg_tools.Runner()
    with pytest.raises(ffmpeg_tools.CancelledError) as ei:
        _cancel_mid(sample, tmp_path, runner)
    files = sorted((tmp_path / sample.stem).iterdir())
    assert files and all(probe.probe(str(p)).ok and probe.probe(str(p)).duration > 1 for p in files)
    assert sorted(getattr(ei.value, "files", [])) == files  # app biết file nào do lượt này tạo


def _cancel_mid(sample, out, runner):
    from loopstation.core import cutter, probe
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3)
    segs, _ = cutter.plan_segments(info.duration, s)

    def prog(frac, text):
        if "2/3" in text:
            runner.cancel()
    return cutter.split_video(runner, str(sample), info, s, out, "libx264", segs, on_progress=prog)


def test_reuse_folder_after_stop(media, tmp_path):
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=2)
    segs, _ = cutter.plan_segments(info.duration, s)
    first = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs)
    for f in first.files:  # trang Cắt video dọn file của lượt bị Dừng trước khi chạy lại
        f.unlink()
    again = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs,
                               reuse=(first.folder, sample.stem))
    assert again.folder == first.folder and [p.name for p in again.files] == [p.name for p in first.files]


def test_odd_size_keep_exact(tmp_path):
    from loopstation.core import ffmpeg_tools
    src = tmp_path / "odd.mp4"
    r = ffmpeg_tools.run([ffmpeg_tools.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                          "testsrc=size=321x181:rate=25:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv444p", str(src)])
    assert r.returncode == 0, r.stderr
    res = run_split(src, tmp_path / "out", mode="parts", parts=2)
    assert len(res.files) == 2 and not res.errors


def test_reuse_never_overwrites_other_results(media, tmp_path):
    """Lượt dừng dùng lại tên gốc, nhưng thư mục đã có kết quả của lượt khác cùng kiểu → ra tên mới, không ghi đè."""
    import os
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=2, per_video=False)
    segs, _ = cutter.plan_segments(info.duration, s)
    first = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs)
    stamps = {p: os.path.getmtime(p) for p in first.files}
    again = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs,
                               reuse=(tmp_path, sample.stem))
    assert not set(again.files) & set(first.files)
    assert all(os.path.getmtime(p) == t for p, t in stamps.items())


def test_frames_cancel_lists_only_new_files(media, tmp_path):
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.FrameSettings(mode="count", count=3, fmt="png", per_video=False)
    first = cutter.extract_frames(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path)
    runner = ffmpeg_tools.Runner()
    with pytest.raises(ffmpeg_tools.CancelledError) as ei:
        cutter.extract_frames(runner, str(sample), info, s, tmp_path, on_progress=lambda f, t: runner.cancel(),
                              reuse=(tmp_path, sample.stem))
    assert not set(ei.value.files) & set(first.files)
    assert all(p.exists() for p in first.files)


def test_parallel_split_same_result(media, tmp_path):
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3)
    segs, _ = cutter.plan_segments(info.duration, s)
    seen = []
    r = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs, jobs=3,
                           on_progress=lambda f, t: seen.append(f))
    assert [p.name for p in r.files] == [f"{sample.stem}_{i:02d}.mp4" for i in (1, 2, 3)] and not r.errors
    assert all(abs(dur(p) - 2.0) < 0.15 for p in r.files)
    assert seen[-1] == pytest.approx(1.0) and all(0 <= f <= 1 for f in seen)


def test_parallel_cancel_leaves_no_partial(media, tmp_path):
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3, aspect="9:16")
    segs, _ = cutter.plan_segments(info.duration, s)
    runner = ffmpeg_tools.Runner()
    with pytest.raises(ffmpeg_tools.CancelledError) as ei:
        cutter.split_video(runner, str(sample), info, s, tmp_path, "libx264", segs, jobs=3,
                           on_progress=lambda f, t: f > 0.2 and runner.cancel())
    left = sorted((tmp_path / sample.stem).iterdir())
    assert left == sorted(ei.value.files)  # chỉ còn đoạn đã xong hẳn
    assert all(probe.probe(str(p)).ok for p in left)


def test_hwdec_failure_falls_back_to_cpu(media, tmp_path):
    """Card không giải mã được video này (hoặc không có CUDA) → tự chạy lại bằng CPU, không báo lỗi."""
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=2)
    segs, _ = cutter.plan_segments(info.duration, s)
    r = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs,
                           hwdec="khong-co-that")
    assert len(r.files) == 2 and not r.errors
    f = cutter.extract_frames(ffmpeg_tools.Runner(), str(sample), info, cutter.FrameSettings(count=3), tmp_path / "a",
                              hwdec="khong-co-that")
    assert len(f.files) == 3 and not f.errors


@pytest.mark.parametrize("hw", ["d3d11va", "d3d11va:1", "cuda"])
def test_split_and_frames_with_card_decode(media, tmp_path, hw):
    """Giải mã bằng card thật (D3D11 = đường của card AMD, thử trên NVIDIA và Intel): đúng số đoạn, độ dài, số ảnh."""
    from loopstation.core import cutter, ffmpeg_tools, hwdec, probe
    sample, _ = media
    if not hwdec.works(hw, str(sample)):
        pytest.skip(f"máy này không giải mã được bằng {hw}")
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3, aspect="9:16")
    segs, _ = cutter.plan_segments(info.duration, s)
    r = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "libx264", segs, hwdec=hw, jobs=3)
    assert len(r.files) == 3 and not r.errors
    assert all(abs(dur(p) - 2.0) < 0.15 for p in r.files)
    assert all(probe.probe(str(p)).nb_frames in (None, 50) for p in r.files)
    f = cutter.extract_frames(ffmpeg_tools.Runner(), str(sample), info, cutter.FrameSettings(count=6), tmp_path / "a",
                              hwdec=hw)
    assert len(f.files) == 6 and not f.errors


def test_card_encoder_failure_retries_then_cpu(media, tmp_path):
    """Card mã hoá từ chối (AMD giới hạn số phiên cùng lúc, hoặc không có card): đoạn đó chạy lại một mình, vẫn lỗi
    thì mã hoá bằng CPU — không đoạn nào bị bỏ. Máy không có AMD: h264_amf luôn lỗi → phải ra đủ file bằng CPU."""
    from loopstation.core import cutter, encoders, ffmpeg_tools, probe
    if encoders._test("h264_amf"):
        pytest.skip("máy có card AMD chạy được — không giả lập lỗi được")
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3)
    segs, _ = cutter.plan_segments(info.duration, s)
    r = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "h264_amf", segs, jobs=3)
    assert len(r.files) == 3 and not r.errors
    assert all(abs(dur(p) - 2.0) < 0.15 for p in r.files)


def test_session_limit_runs_alone(media, tmp_path, monkeypatch):
    """Card chỉ cho 1 phiên: chạy 3 đoạn cùng lúc thì lỗi → các đoạn chạy lần lượt, vẫn bằng card (không sang CPU)."""
    import threading
    from loopstation.core import cutter, ffmpeg_tools, probe
    sample, _ = media
    info = probe.probe(str(sample))
    s = cutter.SplitSettings(mode="parts", parts=3)
    segs, _ = cutter.plan_segments(info.duration, s)
    real = ffmpeg_tools.Runner.ffmpeg
    live = {"n": 0, "max": 0}
    lock = threading.Lock()
    used = []

    def limited(self, args, on_progress=None):
        with lock:
            live["n"] += 1
            busy = live["n"]
        try:
            enc = args[args.index("-c:v") + 1]
            used.append(enc)
            if busy > 1:
                raise ffmpeg_tools.FFmpegError("ffmpeg lỗi", "[h264_amf @ 0] AMF failed to create encoder: too many "
                                                            "sessions")
            a = [*args]
            a[a.index("-c:v") + 1] = "libx264"  # "card" giả: thật ra chạy bằng CPU
            return real(self, a, on_progress)
        finally:
            with lock:
                live["n"] -= 1
    monkeypatch.setattr(ffmpeg_tools.Runner, "ffmpeg", limited)
    r = cutter.split_video(ffmpeg_tools.Runner(), str(sample), info, s, tmp_path, "h264_amf", segs, jobs=3)
    assert len(r.files) == 3 and not r.errors
    assert set(used) == {"h264_amf"}  # vẫn dùng card, chỉ bớt số phiên


# ---------- đổi tỉ lệ hàng loạt ----------
def _make(path, size, secs=2, audio=True, vcodec="libx264"):
    from loopstation.core import ffmpeg_tools
    cmd = [ffmpeg_tools.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=25:duration={secs}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}"]
    cmd += ["-c:v", vcodec, "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if audio else []) + [str(path)]
    assert ffmpeg_tools.run(cmd).returncode == 0


def run_reframe(src, out, aspect="1:1", size="720", fit="crop_l"):
    from loopstation.core import cutter, ffmpeg_tools, probe
    info = probe.probe(str(src))
    s = cutter.ReframeSettings(aspect, size, fit)
    return cutter.reframe_video(ffmpeg_tools.Runner(), str(src), info, s, out, "libx264")


def test_reframe_mixed_orientation(media, tmp_path):
    from loopstation.core import probe
    land, port = tmp_path / "ngang.mp4", tmp_path / "doc.mp4"
    _make(land, "320x180")
    _make(port, "180x320")
    out = tmp_path / "out"
    for f in (land, port):
        r = run_reframe(f, out)
        assert not r.errors and r.total == 1 and r.mode == "encode" and len(r.files) == 1
        assert r.files[0].name == f"{f.stem} 1x1.mp4"
        i = probe.probe(str(r.files[0]))
        assert (i.width, i.height) == (720, 720) and i.has_audio


def test_reframe_copy_when_already_right(media, tmp_path):
    src = tmp_path / "vuong.mp4"
    _make(src, "720x720")
    r = run_reframe(src, tmp_path / "out")
    assert r.mode == "copy" and not r.errors
    assert abs(dur(r.files[0]) - dur(src)) < 0.2


def test_reframe_right_size_not_h264_encodes(media, tmp_path):
    """Đúng cỡ nhưng không phải H.264 (ở đây MPEG-4): vẫn mã hoá lại → file ra là H.264."""
    from loopstation.core import probe
    src = tmp_path / "vuong_mpeg4.mp4"
    _make(src, "720x720", vcodec="mpeg4")
    assert probe.probe(str(src)).vcodec == "mpeg4"
    r = run_reframe(src, tmp_path / "out")
    assert r.mode == "encode" and not r.errors
    i = probe.probe(str(r.files[0]))
    assert i.vcodec == "h264" and (i.width, i.height) == (720, 720)


def test_reframe_twice_no_overwrite(media, tmp_path):
    src = tmp_path / "a.mp4"
    _make(src, "320x180")
    out = tmp_path / "out"
    r1, r2 = run_reframe(src, out), run_reframe(src, out)
    assert r1.files[0].name == "a 1x1.mp4" and r2.files[0].name == "a 1x1 (2).mp4"


# ---------- đổi tốc độ cả video ----------
def run_speed(src, out, speed=2.0, mute=False, root=None):
    from loopstation.core import cutter, ffmpeg_tools, probe
    info = probe.probe(str(src))
    return cutter.speed_video(ffmpeg_tools.Runner(), str(src), info, cutter.SpeedSettings(speed, mute), out, "libx264",
                              root=root)


def test_speed_fast_and_slow(media, tmp_path):
    from loopstation.core import probe
    src = tmp_path / "goc.mp4"
    _make(src, "320x180", secs=4)
    before = src.read_bytes()
    for speed, name, secs in ((2.0, "goc 2x.mp4", 2.0), (0.5, "goc 0.5x.mp4", 8.0), (4.0, "goc 4x.mp4", 1.0)):
        r = run_speed(src, tmp_path / "out", speed)
        assert not r.errors and [f.name for f in r.files] == [name]
        i = probe.probe(str(r.files[0]))
        assert abs(i.duration - secs) < 0.15 and i.has_audio
        assert (i.width, i.height, float(i.fps), i.vcodec) == (320, 180, 25.0, "h264")
    assert src.read_bytes() == before  # file gốc không đổi


def test_speed_mute_drops_sound(media, tmp_path):
    from loopstation.core import probe
    src = tmp_path / "goc.mp4"
    _make(src, "320x180")
    assert not probe.probe(str(run_speed(src, tmp_path / "out", 2.0, mute=True).files[0])).has_audio


def test_speed_no_audio_and_odd_size(media, tmp_path):
    """Video không tiếng và cạnh lẻ (quay màn hình) vẫn ra file."""
    from loopstation.core import ffmpeg_tools, probe
    src = tmp_path / "le.mkv"
    assert ffmpeg_tools.run([ffmpeg_tools.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                             "testsrc=size=321x181:rate=25:duration=2", "-c:v", "ffv1", str(src)]).returncode == 0
    r = run_speed(src, tmp_path / "out", 1.5)
    i = probe.probe(str(r.files[0]))
    assert not r.errors and (i.width, i.height) == (320, 180) and not i.has_audio


def test_speed_never_overwrites_and_keeps_tree(media, tmp_path):
    root = tmp_path / "nguon"
    (root / "con").mkdir(parents=True)
    src = root / "con" / "a.mp4"
    _make(src, "320x180")
    out = tmp_path / "out"
    r1, r2 = (run_speed(src, out, 1.25, root=str(root)) for _ in range(2))
    assert r1.files[0] == out / "nguon" / "con" / "a 1.25x.mp4" and r2.files[0].name == "a 1.25x (2).mp4"


def test_speed_card_fails_then_cpu(media, tmp_path, monkeypatch):
    """Card không mã hoá được → tự làm lại bằng CPU, không báo lỗi."""
    from loopstation.core import cutter, ffmpeg_tools, probe
    src = tmp_path / "a.mp4"
    _make(src, "320x180")
    real, used = ffmpeg_tools.Runner.ffmpeg, []

    def fake(self, args, **k):
        used.append("libx264" in args)
        if not used[-1]:
            raise ffmpeg_tools.FFmpegError("card hỏng")
        return real(self, args, **k)
    monkeypatch.setattr(ffmpeg_tools.Runner, "ffmpeg", fake)
    r = cutter.speed_video(ffmpeg_tools.Runner(), str(src), probe.probe(str(src)), cutter.SpeedSettings(2.0),
                           tmp_path / "out", "h264_nvenc")
    assert used == [False, True] and not r.errors and r.files[0].is_file()

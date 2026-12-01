"""Lõi trang Cắt video (loopstation/core/cutter.py): đọc thời gian, tính đoạn, kích thước, tham số FFmpeg, đặt tên.
Hàm thuần — không cần Qt, không chạy FFmpeg (chạy thật ở tests/test_cutter_ffmpeg.py)."""
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loopstation.core import cutter as c  # noqa: E402


def test_parse_time_formats():
    assert c.parse_time("00:01:15") == 75
    assert c.parse_time("1:15") == 75
    assert c.parse_time("75") == 75
    assert c.parse_time(" 00:01:15.5 ") == 75.5
    assert c.parse_time("1:00:00") == 3600
    assert c.parse_time("0:01:15,5") == 75.5  # dấu phẩy thập phân kiểu Việt


@pytest.mark.parametrize("bad", ["", "abc", "00:75:00", "1:2:3:4", "-5", "1:60", "00:01:60"])
def test_parse_time_bad(bad):
    with pytest.raises(ValueError):
        c.parse_time(bad)


def test_parse_marks_and_ranges():
    assert c.parse_marks("00:01:15, 00:05:30\n12:00;") == [75, 330, 720]
    assert c.parse_marks("  ") == []
    assert c.parse_ranges("00:01:10-00:01:45, 5:00 – 5:30") == [(70, 105), (300, 330)]
    assert c.parse_ranges("1:00—1:30\n2:00 - 2:10") == [(60, 90), (120, 130)]
    with pytest.raises(ValueError, match="00:02:00-00:01:00"):
        c.parse_ranges("00:02:00-00:01:00")
    with pytest.raises(ValueError, match="00:75:00"):
        c.parse_marks("00:01:00, 00:75:00")
    with pytest.raises(ValueError, match="00:01:00"):
        c.parse_ranges("00:01:00")  # thiếu điểm cuối


def test_fmt_time():
    assert c.fmt_time(75.9) == "00:01:15"
    assert c.fmt_time(3725) == "01:02:05"


def segs(d, **kw):
    out, note = c.plan_segments(d, c.SplitSettings(**kw), random.Random(1))
    return [(round(x.start, 3), round(x.dur, 3)) for x in out], note


def test_parts():
    assert segs(90, mode="parts", parts=3)[0] == [(0, 30), (30, 30), (60, 30)]
    s, note = segs(2.5, mode="parts", parts=10)  # mỗi phần < 1 s → hạ N
    assert len(s) == 2 and note


def test_fixed_tail():
    s, note = segs(95, mode="fixed", fixed=30)
    assert s[-1] == (90, 5) and len(s) == 4 and not note  # đoạn cuối dư giữ lại
    assert len(segs(90.5, mode="fixed", fixed=30)[0]) == 3  # dư < 1 s → bỏ
    with pytest.raises(ValueError):
        segs(90, mode="fixed", fixed=0)


def test_random_bounds_and_cover():
    for seed in range(20):
        out, _ = c.plan_segments(600, c.SplitSettings(mode="random", rmin=10, rmax=45), random.Random(seed))
        assert out[0].start == 0 and abs(sum(x.dur for x in out) - 600) < 1e-6
        assert all(10 - 1e-6 <= x.dur <= 45 + 1e-6 for x in out)
    with pytest.raises(ValueError):
        segs(600, mode="random", rmin=50, rmax=10)


def test_random_differs_between_runs():
    a, _ = c.plan_segments(600, c.SplitSettings(mode="random"), random.Random(1))
    b, _ = c.plan_segments(600, c.SplitSettings(mode="random"), random.Random(2))
    assert [x.dur for x in a] != [x.dur for x in b]


def test_random_short_video_one_piece():
    assert segs(8, mode="random", rmin=10, rmax=45)[0] == [(0, 8)]


def test_marks():
    s, note = segs(600, mode="marks", marks="00:05:30, 00:01:15, 00:01:15, 00:20:00")
    assert s == [(0, 75), (75, 255), (330, 270)] and "00:20:00" in note


def test_ranges():
    s, note = segs(100, mode="ranges", ranges="00:00:10-00:00:20, 00:01:30-00:02:00, 00:03:00-00:03:10")
    assert s == [(10, 10), (90, 10)] and "00:03:00" in note  # vượt cuối → cắt tới hết; ngoài video → bỏ


def test_empty_marks_or_ranges_is_error():
    with pytest.raises(ValueError):
        segs(100, mode="marks", marks="")
    with pytest.raises(ValueError):
        segs(100, mode="ranges", ranges=" ")


def test_all_marks_outside_is_error():
    with pytest.raises(ValueError):
        segs(100, mode="ranges", ranges="00:03:00-00:03:10")


# ---------- kích thước, filter, tham số FFmpeg, đặt tên ----------
from fractions import Fraction  # noqa: E402

from loopstation.core.probe import MediaInfo  # noqa: E402

INFO = MediaInfo(path="a.mp4", duration=100, has_video=True, width=1920, height=1080, fps=Fraction(30),
                 has_audio=True)


def test_out_size():
    assert c.out_size(1920, 1080, "9:16") == (1080, 1920)
    assert c.out_size(1080, 1920, "16:9") == (1920, 1080)
    assert c.out_size(1920, 1080, "1:1") == (1080, 1080)
    assert c.out_size(1920, 1080, "4:5") == (864, 1080)
    assert c.out_size(1281, 721, "9:16") == (720, 1280)  # số chẵn
    assert c.out_size(1080, 1920, "9:16") == (1080, 1920)  # video dọc (đã xoay) giữ nguyên
    assert c.out_size(1920, 1080, "keep") == (1920, 1080)


def test_aspect_filter_kinds():
    assert c.aspect_filter(1920, 1080, "keep", "blur") == ""
    blur = c.aspect_filter(1920, 1080, "9:16", "blur")
    assert "boxblur" in blur and "overlay" in blur and "split" in blur
    from loopstation.core.video_build import fit_chain
    assert c.aspect_filter(1920, 1080, "9:16", "black") == fit_chain("letterbox", 1080, 1920)
    assert "pad=1080:1920" in c.aspect_filter(1920, 1080, "9:16", "letterbox")
    assert c.aspect_filter(1920, 1080, "9:16", "crop") == fit_chain("crop", 1080, 1920)
    assert c.aspect_filter(1920, 1080, "9:16", "xyz") == fit_chain("blur", 1080, 1920)


def test_split_args_exact():
    a = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mp4"), INFO, c.SplitSettings(aspect="9:16"), "h264_nvenc")
    assert a[a.index("-ss") + 1] == "10.000" and a.index("-ss") < a.index("-i")
    assert a[a.index("-t") + 1] == "5.000"
    assert "h264_nvenc" in a and "0:a?" in a and "aac" in a
    assert "boxblur" in a[a.index("-vf") + 1]
    assert a[-1] == "o.mp4"
    assert "-vf" not in c.split_args("a.mp4", c.Segment(0, 5), Path("o.mp4"), INFO, c.SplitSettings(), "libx264")


def test_split_args_fast_ignores_aspect():
    f = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mkv"), INFO,
                     c.SplitSettings(exact=False, aspect="9:16"), "h264_nvenc")
    assert f[f.index("-c") + 1] == "copy" and "-vf" not in f and "h264_nvenc" not in f


def vf(args):
    return args[args.index("-vf") + 1]


def test_frame_args_modes():
    p = Path("x_%04d.jpg")
    a = c.frame_args("a.mp4", INFO, c.FrameSettings(mode="count", count=4), p)
    # ảnh thứ k ở khung đầu tiên từ (k + 0,5) × 100/4 giây: 12,5 s, 37,5 s… (chọn theo mốc tuyệt đối, không trôi)
    assert vf(a) == (r"select=gte(t\,12.5)*(isnan(prev_selected_t)"
                     r"+gt(floor((t-12.5)/25)\,floor((prev_selected_t-12.5)/25)))")
    assert a[a.index("-frames:v") + 1] == "4" and "vfr" in a and "-ss" not in a
    assert vf(c.frame_args("a.mp4", INFO, c.FrameSettings(mode="every_sec", every_sec=5), p)) == "fps=1/5"
    assert vf(c.frame_args("a.mp4", INFO, c.FrameSettings(mode="every_sec", every_sec=0.5), p)) == "fps=1/0.5"
    every_n = c.frame_args("a.mp4", INFO, c.FrameSettings(mode="every_n"), p)
    assert vf(every_n) == r"select=not(mod(n\,150))" and "vfr" in every_n
    scene = c.frame_args("a.mp4", INFO, c.FrameSettings(mode="scene", scene=10), p)
    assert vf(scene) == r"select=eq(n\,0)+gt(scene\,0.1)" and "vfr" in scene
    jpg = c.frame_args("a.mp4", INFO, c.FrameSettings(), p)
    assert jpg[jpg.index("-q:v") + 1] == "2" and jpg[-1] == str(p)
    assert "-q:v" not in c.frame_args("a.mp4", INFO, c.FrameSettings(fmt="png"), Path("x_%04d.png"))


def test_scene_threshold():
    assert c.scene_threshold(10) == 0.1
    assert c.scene_threshold(0) == 0.01
    assert c.scene_threshold(150) == 1.0


def test_frame_estimate():
    assert c.frame_estimate(INFO, c.FrameSettings(mode="count", count=100)) == 100
    assert c.frame_estimate(INFO, c.FrameSettings(mode="every_sec", every_sec=5)) == 20
    assert c.frame_estimate(INFO, c.FrameSettings(mode="every_n", every_n=150)) == 20  # 100 s × 30 fps / 150
    assert c.frame_estimate(INFO, c.FrameSettings(mode="scene")) is None


def test_names(tmp_path):
    assert c.out_dir(tmp_path, "D:/v/Cảnh mưa.mp4", True) == tmp_path / "Cảnh mưa"
    (tmp_path / "Cảnh mưa").mkdir()
    assert c.out_dir(tmp_path, "D:/v/Cảnh mưa.mp4", True) == tmp_path / "Cảnh mưa"  # thư mục rỗng: dùng luôn
    (tmp_path / "Cảnh mưa" / "x.mp4").write_bytes(b"1")
    assert c.out_dir(tmp_path, "D:/v/Cảnh mưa.mp4", True) == tmp_path / "Cảnh mưa (2)"
    assert c.out_dir(tmp_path, "a.mp4", False) == tmp_path
    (tmp_path / "a_01.mp4").write_bytes(b"1")
    assert c.unique_stem(tmp_path, "a", "mp4") == "a (2)"
    assert c.unique_stem(tmp_path, "a", "jpg") == "a"
    assert c.unique_stem(tmp_path, "b", "mp4") == "b"
    assert c.digits(9, 2) == 2 and c.digits(120, 2) == 3 and c.digits(50, 4) == 4


# ---------- sửa sau đọc soát ----------
@pytest.mark.parametrize("a,b,d", [(10, 15, 600), (20, 30, 754), (60, 90, 3600), (10, 45, 600), (5, 6, 61)])
def test_random_tight_bounds_stay_inside(a, b, d):
    for seed in range(200):
        out, _ = c.plan_segments(d, c.SplitSettings(mode="random", rmin=a, rmax=b), random.Random(seed))
        assert abs(sum(x.dur for x in out) - d) < 1e-6 and out[0].start == 0
        assert all(a - 1e-6 <= x.dur <= b + 1e-6 for x in out), (seed, [round(x.dur, 2) for x in out])


def test_random_impossible_range_falls_back():
    out, _ = c.plan_segments(25, c.SplitSettings(mode="random", rmin=20, rmax=22), random.Random(1))
    assert abs(sum(x.dur for x in out) - 25) < 1e-6


def test_split_args_start_zero_has_no_seek():
    a = c.split_args("a.flv", c.Segment(0, 5), Path("o.mp4"), INFO, c.SplitSettings(), "libx264")
    assert "-ss" not in a
    f = c.split_args("a.flv", c.Segment(0, 5), Path("o.flv"), INFO, c.SplitSettings(exact=False), "libx264")
    assert "-ss" not in f


def test_split_args_odd_size_keep_makes_even():
    odd = MediaInfo(path="a.mp4", duration=10, has_video=True, width=641, height=361, fps=Fraction(30))
    a = c.split_args("a.mp4", c.Segment(1, 5), Path("o.mp4"), odd, c.SplitSettings(), "libx264")
    assert vf(a) == "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def test_last_line_skips_generic_ffmpeg_tail():
    err = Exception("ffmpeg lỗi (mã 1):\n[libx264 @ 0x1] width not divisible by 2 (641x361)\n"
                    "Error while opening encoder - maybe incorrect parameters\nConversion failed!")
    assert "Error while opening encoder" in c._last_line(err) or "641x361" in c._last_line(err)
    assert c._last_line(err) != "Conversion failed!"


# ---------- tăng tốc ----------
def test_split_args_hwdec_before_input():
    a = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mp4"), INFO, c.SplitSettings(), "h264_nvenc", hwdec="cuda")
    assert a[:2] == ["-hwaccel", "cuda"] and a.index("-hwaccel") < a.index("-ss") < a.index("-i")
    fast = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mp4"), INFO, c.SplitSettings(exact=False), "h264_nvenc",
                        hwdec="cuda")
    assert "-hwaccel" not in fast  # chép nguyên: không giải mã


def test_split_args_cpu_uses_fast_preset():
    a = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mp4"), INFO, c.SplitSettings(), "libx264")
    assert a[a.index("-preset") + 1] == "veryfast" and a[a.index("-crf") + 1] == "18"


def test_speed_plan():
    assert c.speed_plan("h264_nvenc") == ("cuda", 3)
    assert c.speed_plan("h264_amf") == ("d3d11va", 3)  # AMD: giải mã D3D11, 3 đoạn cùng lúc như NVIDIA
    assert c.speed_plan("h264_qsv") == ("d3d11va", 2)
    assert c.speed_plan("libx264")[0] == "" and c.speed_plan("libx264")[1] >= 1


def test_split_args_hw_device():
    a = c.split_args("a.mp4", c.Segment(10, 5), Path("o.mp4"), INFO, c.SplitSettings(), "h264_amf",
                     hwdec="d3d11va:1")
    assert a[:4] == ["-hwaccel", "d3d11va", "-hwaccel_device", "1"] and a.index("-hwaccel_device") < a.index("-i")
    f = c.frame_args("a.mp4", INFO, c.FrameSettings(), Path("x_%04d.jpg"), hwdec="d3d11va:1")
    assert f[:4] == ["-hwaccel", "d3d11va", "-hwaccel_device", "1"]


def test_frame_args_hwdec():
    a = c.frame_args("a.mp4", INFO, c.FrameSettings(), Path("x_%04d.jpg"), hwdec="cuda")
    assert a[:2] == ["-hwaccel", "cuda"] and a.index("-hwaccel") < a.index("-i")


# ---------- đổi tỉ lệ hàng loạt ----------
def _info(w, h, vcodec="h264"):
    from loopstation.core.probe import MediaInfo
    return MediaInfo(path="a.mp4", duration=10.0, has_video=True, width=w, height=h, fps=25, has_audio=True,
                     vcodec=vcodec)


def test_reframe_size():
    rs = c.ReframeSettings
    assert c.reframe_size(1920, 1080, "1:1", "1080") == (1080, 1080)
    assert c.reframe_size(2560, 1440, "1:1", "source") == (1440, 1440)
    assert c.reframe_size(1080, 1920, "9:16", "720") == (720, 1280)
    assert rs().aspect == "1:1" and rs().size == "1080" and rs().fit == "blur" and not rs().open_after


def test_reframe_mode():
    s = c.ReframeSettings("1:1", "1080", "blur")
    assert c.reframe_mode(_info(1080, 1080), s) == "copy"
    assert c.reframe_mode(_info(1440, 1440), s) == "encode"


def test_reframe_mode_copies_only_h264():
    """Đúng cỡ nhưng không phải H.264 (HEVC, VP9, AV1…) hoặc chưa biết codec → mã hoá lại: cả loạt cùng kiểu."""
    from loopstation.core.probe import MediaInfo
    s = c.ReframeSettings("1:1", "1080", "blur")
    for codec in ("hevc", "vp9", "av1", "mpeg4", "prores", ""):
        assert c.reframe_mode(_info(1080, 1080, codec), s) == "encode", codec
    assert c.reframe_mode(_info(1440, 1440, "h264"), s) == "encode"
    # MediaInfo dựng kiểu cũ (không có vcodec) → "" → không chép
    old = MediaInfo(path="a.mp4", duration=10.0, has_video=True, width=1080, height=1080)
    assert old.vcodec == "" and c.reframe_mode(old, s) == "encode"


def test_probe_reads_vcodec(monkeypatch, tmp_path):
    """probe lấy codec_name của luồng video đầu (bỏ ảnh bìa attached_pic)."""
    import json
    from types import SimpleNamespace
    from loopstation.core import probe
    data = {"format": {"duration": "5"}, "streams": [
        {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}, "width": 10, "height": 10},
        {"codec_type": "video", "codec_name": "HEVC", "width": 1080, "height": 1080, "avg_frame_rate": "25/1"},
        {"codec_type": "audio", "codec_name": "aac"}]}
    monkeypatch.setattr(probe.ft, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps(data),
                                                                        stderr=""))
    monkeypatch.setattr(probe.ft, "ffprobe", lambda: "ffprobe")
    info = probe._probe_uncached(str(tmp_path / "x.mp4"))
    assert info.ok and info.vcodec == "hevc" and info.width == 1080


def test_reframe_args_uses_fit_chain():
    from loopstation.core.video_build import fit_chain
    s = c.ReframeSettings("1:1", "1080", "crop_l")
    a = c.reframe_args("a.mp4", _info(1920, 1080), s, Path("o.mp4"), "libx264")
    assert a[a.index("-vf") + 1] == fit_chain("crop_l", 1080, 1080)
    assert "-ss" not in a and "-t" not in a and "aac" in a
    b = c.reframe_args("a.mp4", _info(1080, 1080), s, Path("o.mp4"), "libx264", mode="copy")
    assert "-vf" not in b and b[b.index("-c") + 1] == "copy" and "+faststart" in b


def test_reframe_dir_mirrors_root(tmp_path):
    assert c.reframe_dir(tmp_path, "D:/Clip/con/a.mp4", "D:/Clip") == tmp_path / "Clip" / "con"
    assert c.reframe_dir(tmp_path, "D:/Clip/con/a.mp4", None) == tmp_path


def test_unique_file_never_overwrites(tmp_path):
    assert c.unique_file(tmp_path, "a 1x1", "mp4") == tmp_path / "a 1x1.mp4"
    (tmp_path / "a 1x1.mp4").write_bytes(b"x")
    assert c.unique_file(tmp_path, "a 1x1", "mp4") == tmp_path / "a 1x1 (2).mp4"


def test_normalize_fit_and_suffix():
    assert c.normalize_fit("black") == "letterbox"
    assert c.normalize_fit("crop") == "crop"
    assert c.normalize_fit("xyz") == "blur"
    assert c.reframe_suffix("1:1") == "1x1" and c.reframe_suffix("9:16") == "9x16"


# ---------- reframe_video: các đường lùi (runner giả) ----------
class _FakeRunner:
    """Ghi lại tham số; tạo file ra rồi mới ném lỗi / trả về, như FFmpeg ghi dở."""

    def __init__(self, *outcomes):
        self.calls, self.outcomes = [], list(outcomes)

    def ffmpeg(self, args, on_progress=None):
        self.calls.append(args)
        Path(args[-1]).write_bytes(b"x")
        o = self.outcomes.pop(0) if self.outcomes else None
        if o is not None:
            raise o


def _reframe(runner, tmp_path, w=1920, h=1080, enc="libx264", hw=""):
    return c.reframe_video(runner, "a.mp4", _info(w, h), c.ReframeSettings("1:1", "1080", "blur"), tmp_path, enc,
                           hwdec=hw)


def test_reframe_video_copy_failure_falls_back_to_encode(tmp_path):
    from loopstation.core.ffmpeg_tools import FFmpegError
    r = _FakeRunner(FFmpegError("x"), None)
    res = _reframe(r, tmp_path, 1080, 1080)
    assert "copy" in r.calls[0] and "copy" not in r.calls[1] and "-vf" in r.calls[1]
    assert res.mode == "encode" and not res.errors and len(res.files) == 1 and res.files[0].exists()


def test_reframe_video_hwdec_failure_retries_on_cpu(tmp_path):
    from loopstation.core.ffmpeg_tools import FFmpegError
    r = _FakeRunner(FFmpegError("x"), None)
    res = _reframe(r, tmp_path, hw="cuda")
    assert "-hwaccel" in r.calls[0] and "-hwaccel" not in r.calls[1]
    assert not res.errors and len(res.files) == 1


def test_reframe_video_hardware_encoder_failure_retries_libx264(tmp_path):
    from loopstation.core.ffmpeg_tools import FFmpegError
    r = _FakeRunner(FFmpegError("x"), None)
    res = _reframe(r, tmp_path, enc="h264_nvenc")
    assert "h264_nvenc" in r.calls[0] and "libx264" in r.calls[1]
    assert not res.errors and len(res.files) == 1


def test_reframe_video_cancel_removes_partial(tmp_path):
    from loopstation.core.ffmpeg_tools import CancelledError
    r = _FakeRunner(CancelledError())
    with pytest.raises(CancelledError) as ei:
        _reframe(r, tmp_path)
    e = ei.value
    assert e.files == [] and e.folder == tmp_path and e.stem == "a 1x1" and e.total == 1
    assert not list(tmp_path.glob("*.mp4"))

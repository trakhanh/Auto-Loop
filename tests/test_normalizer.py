"""Lõi chuẩn hoá video trước khi phát live (core/normalizer.py): chọn việc, dòng lệnh FFmpeg, mã lỗi, sổ bỏ qua tệp đã
làm, đặt tên, dừng giữa chừng. Bài thử ở đúng cỡ 4K nằm trong tests/normalize_check.py; ở đây dùng khung nhỏ cho nhanh."""
import os
import shutil
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loopstation.core import ffmpeg_tools as ft  # noqa: E402
from loopstation.core import normalizer as nz  # noqa: E402

ECO = nz.PROFILES["AV1_4K_ECO"]
SMALL = nz.Profile("THU_H264", "h264", 640, 360, 30, 1500, nz.SOUND)
SMALL_AV1 = nz.Profile("THU_AV1", "av1", 640, 360, 30, 1000, nz.SOUND)


def info(**kw):
    """Tệp đúng chuẩn AV1_4K_ECO; đổi từng điểm bằng tham số (video__fps=60, audio__codec="mp3", audio=None…)."""
    v = dict(codec="av1", width=3840, height=2160, pixels="yuv420p", fps=30.0, steady=True, seconds=60.0, interlaced=False,
             hdr=False, turned=False, square=True, keyframe_sec=2.0, tiles=2)
    a = dict(codec="aac", rate=44100, channels=2, seconds=60.0)
    top = dict(seconds=60.0, size=60 * 8128 * 125, container="mov,mp4,m4a,3gp,3g2,mj2")
    no_audio = "audio" in kw and kw.pop("audio") is None
    for k, val in kw.items():
        part, _, name = k.partition("__")
        ({"video": v, "audio": a}[part] if name else top)[name or part] = val
    return nz.Info(video=nz.VideoPart(**v), audio=None if no_audio else nz.AudioPart(**a), **top)


# ---------- chuẩn ----------
def test_profiles_are_exactly_the_document():
    got = {k: (p.codec, p.width, p.height, p.fps, p.video_kbps, p.audio.rate, p.audio.kbps, p.enlarge)
           for k, p in nz.PROFILES.items()}
    assert got == {
        "AV1_4K_ECO": ("av1", 3840, 2160, 30, 8000, 44100, 128, False),
        "AV1_4K": ("av1", 3840, 2160, 30, 12000, 44100, 128, False),
        "AV1_4K_HIGH": ("av1", 3840, 2160, 30, 20000, 44100, 128, False),
        "HEVC_4K_ECO": ("hevc", 3840, 2160, 30, 8000, 44100, 128, False),
        "HEVC_4K": ("hevc", 3840, 2160, 30, 12000, 44100, 128, False),
        "H264_4K": ("h264", 3840, 2160, 30, 16000, 44100, 128, False),
        "AV1_1440": ("av1", 2560, 1440, 30, 6000, 44100, 128, False),
        "AV1_1080": ("av1", 1920, 1080, 30, 4000, 44100, 128, False),
        "H264_1080": ("h264", 1920, 1080, 30, 8000, 48000, 160, True)}
    assert nz.DEFAULT_PROFILE == "AV1_4K_ECO"
    assert nz.LIMIT_KEYFRAME == 4.1 and nz.LIMIT_BYTES == 20 * 1024 ** 3


# ---------- chọn việc ----------
def test_decide_lightest_work():
    assert nz.decide(info(), ECO) == ("keep", [])
    assert nz.decide(info(container="matroska,webm"), ECO) == ("remux", ["đổi vỏ sang MP4"])
    assert nz.decide(info(audio=None), ECO)[0] == "audio"
    assert nz.decide(info(audio__codec="mp3"), ECO)[0] == "audio"
    assert nz.decide(info(audio__rate=48000), ECO)[0] == "audio"
    assert nz.decide(info(audio__channels=1), ECO)[0] == "audio"
    assert nz.decide(info(audio__seconds=59.0), ECO) == ("audio", ["tiếng và hình dài khác nhau"])
    assert nz.decide(info(audio__seconds=59.6), ECO)[0] == "keep"


@pytest.mark.parametrize("change, word", [
    ({"video__codec": "hevc"}, "H.265"), ({"video__tiles": 1}, "2 cột"), ({"video__pixels": "yuv420p10le"}, "8-bit"),
    ({"video__width": 1920, "video__height": 1080}, "1920×1080"), ({"video__fps": 60.0}, "60 hình"),
    ({"video__steady": False}, "thay đổi"), ({"video__keyframe_sec": 10.0}, "10.0 giây"),
    ({"video__interlaced": True}, "xen kẽ"), ({"video__turned": True}, "xoay"), ({"video__square": False}, "không vuông"),
])
def test_any_wrong_picture_means_encode(change, word):
    action, why = nz.decide(info(**change), ECO)
    assert action == "encode" and len(why) == 1 and word in why[0]


def test_bitrate_limit_depends_on_length():
    def at(times, sec):
        return nz.decide(info(seconds=sec, size=int(sec * 8128 * 125 * times), video__seconds=sec, audio__seconds=sec), ECO)[0]
    assert at(1.45, 60) == "keep" and at(1.55, 60) == "encode"
    assert at(2.4, 20) == "keep" and at(2.6, 20) == "encode"  # video dưới 30 giây: nới 2,5 lần


def test_problems_are_what_web_live_refuses():
    assert nz.problems(info()) == []
    assert len(nz.problems(info(video__codec="vp9", video__tiles=1, video__pixels="yuv420p10le", audio=None,
                                video__keyframe_sec=5.0, size=21 * 1024 ** 3))) == 6


# ---------- dòng lệnh ----------
def enc(eid):
    return next(e for e in nz.ENCODERS if e.id == eid)


def joined(i, action, profile, encoder=None):
    return " ".join(nz.command("vao.mp4", "ra.mp4", i, action, profile, encoder))


def test_command_nvidia_av1_same_as_document():
    line = joined(info(), "encode", ECO, enc("av1_nvenc"))
    assert ("-map 0:V:0 -map 0:a:0 -vf scale=3840:2160:force_original_aspect_ratio=decrease:force_divisible_by=2:"
            "out_color_matrix=bt709:out_range=tv,pad=3840:2160:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p "
            "-c:v av1_nvenc -preset p6 -tune hq -rc cbr -forced-idr 1 -no-scenecut 1 -rc-lookahead 32 -multipass fullres "
            "-b:v 8000k -maxrate 8000k -bufsize 16000k -g 60 -tile-columns 2 -color_primaries bt709 -color_trc bt709 "
            "-colorspace bt709 -color_range tv -af aresample=async=1:first_pts=0,apad -c:a aac -b:a 128k -ar 44100 -ac 2 "
            "-t 60.000 -map_metadata -1 -map_chapters -1 -dn -sn -movflags +faststart -f mp4 ra.mp4") in line


@pytest.mark.parametrize("eid, profile, want", [
    ("av1_qsv", "AV1_4K_ECO", "-c:v av1_qsv -preset medium -forced_idr 1 -bf 0 -b:v 8000k -maxrate 8000k -bufsize 16000k "
                              "-g 60 -tile_cols 2 "),
    ("libsvtav1", "AV1_4K_ECO", "-c:v libsvtav1 -preset 8 -b:v 8000k -g 60 -svtav1-params "
                                "rc=1:pred-struct=2:scd=0:tile-columns=1 "),
    ("libsvtav1", "AV1_1080", "-c:v libsvtav1 -preset 8 -b:v 4000k -g 60 -svtav1-params rc=1:pred-struct=2:scd=0 "),
    ("hevc_nvenc", "HEVC_4K_ECO", "-c:v hevc_nvenc -preset p6 -tune hq -rc cbr -forced-idr 1 -no-scenecut 1 -strict_gop 1 "
                                  "-rc-lookahead 32 -multipass fullres -b:v 8000k -maxrate 8000k -bufsize 16000k -g 60 "),
    ("hevc_qsv", "HEVC_4K_ECO", "-c:v hevc_qsv -preset medium -idr_interval 0 -forced_idr 1 -bf 0 -b:v 8000k -maxrate 8000k "
                                "-bufsize 16000k -g 60 "),
    ("libx264", "H264_1080", "-c:v libx264 -preset medium -keyint_min 60 -sc_threshold 0 -bf 2 -profile:v high -b:v 8000k "
                             "-maxrate 8000k -bufsize 16000k -g 60 "),
])
def test_command_other_encoders(eid, profile, want):
    line = joined(info(), "encode", nz.PROFILES[profile], enc(eid))
    assert want in line and ("-tag:v hvc1" in line) == profile.startswith("HEVC")


def test_command_copy_audio_and_silence():
    assert "-c:v copy -c:a copy -map_metadata" in joined(info(), "remux", ECO)
    line = joined(info(audio=None), "audio", ECO)
    assert "-i vao.mp4 -f lavfi -i anullsrc=r=44100:cl=stereo -map 0:V:0 -map 1:a:0 -c:v copy -af" in line


def test_filter_for_odd_sources():
    line = joined(info(video__interlaced=True, video__hdr=True, video__square=False), "encode", ECO, enc("libsvtav1"))
    assert ("-vf bwdif=mode=send_frame,zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,scale=iw*sar:ih,setsar=1,scale=3840:2160") in line


# ---------- tên tệp ra, tệp vào ----------
def test_names_do_not_collide_and_stay_put():
    assert nz.plan_names(["a.mkv", "a.mov", "con/A.mp4", "Mưa rừng.ts"], {}) == {
        "a.mkv": "a.mp4", "a.mov": "a (2).mp4", "con/A.mp4": "con/A.mp4", "Mưa rừng.ts": "Mưa rừng.mp4"}
    # thêm a.avi sau: hai tệp cũ giữ tên cũ
    seen = {"a.mkv": {"out": "a.mp4"}, "a.mov": {"out": "a (2).mp4"}}
    assert nz.plan_names(["a.avi", "a.mkv", "a.mov"], seen) == {"a.avi": "a (3).mp4", "a.mkv": "a.mp4", "a.mov": "a (2).mp4"}


def test_list_videos_sorted_with_subfolders(tmp_path):
    for n in ("tap 10.mp4", "tap 2.mp4", "con/x.MOV", ".an.mp4", "ghi chu.txt", "$RECYCLE.BIN/cu.mp4"):
        (tmp_path / n).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / n).write_bytes(b"1")
    assert nz.list_videos(tmp_path) == ["con/x.MOV", "tap 2.mp4", "tap 10.mp4"]


def test_folders_must_be_apart(tmp_path):
    a = tmp_path / "goc"
    (a / "con").mkdir(parents=True)
    for x, y in ((a, a), (a, a / "con"), (a / "con", a)):
        with pytest.raises(nz.VideoError) as e:
            nz.check_folders(x, y)
        assert e.value.code == "SAME_FILE"
    nz.check_folders(a, tmp_path / "goc 2")  # tên giống phần đầu nhưng không nằm trong nhau


def test_estimates():
    lo, hi = nz.encode_hours(3600, ECO, enc("libsvtav1"))
    assert (lo, hi) == (2.5, 3.5)
    assert nz.encode_hours(3600, nz.PROFILES["HEVC_4K_ECO"], enc("hevc_nvenc")) == (1.0, 1.0)
    assert nz.encode_hours(3600, ECO, enc("av1_nvenc")) is None  # chưa có máy để đo
    assert round(nz.output_bytes(3600, ECO) / 1e9, 1) == 3.7


# ---------- chạy thật, khung nhỏ ----------
@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("nz_src")

    def make(name, *args):
        out = d / name
        r = ft.run([ft.ffmpeg(), "-v", "error", "-y", *args, str(out)])
        assert r.returncode == 0, r.stderr
        old = time.time() - 60
        os.utime(out, (old, old))
        return out

    def src(secs=3, size="640x360", rate=30):
        return ["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={secs}"]

    def tone(secs=3):
        return ["-f", "lavfi", "-i", f"sine=440:r=44100:d={secs}"]
    x264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", "900k", "-maxrate", "1200k", "-bufsize", "1200k", "-g", "60",
            "-sc_threshold", "0"]
    aac = ["-c:a", "aac", "-ar", "44100", "-ac", "2"]
    make("dung.mp4", *src(), *tone(), *x264, *aac)
    make("vo.mkv", "-i", str(d / "dung.mp4"), "-c", "copy")
    make("tieng.mp4", *src(), *tone(1), *x264, "-c:a", "libmp3lame", "-ar", "44100", "-ac", "2")
    make("cam.mp4", *src(), *x264)
    make("60.mp4", *src(rate=60), *tone(), *x264, *aac)
    make("nho.mp4", *src(size="320x180"), *tone(), *x264, *aac)
    make("chitieng.mp4", *tone(), *aac)
    make("dai.mp4", *src(40), *tone(40), *x264, *aac)
    full = (d / "dung.mp4").read_bytes()
    (d / "cut.mp4").write_bytes(full[:len(full) // 2])  # moov ở cuối: không đọc được
    make("dau.mp4", "-i", str(d / "dai.mp4"), "-c", "copy", "-movflags", "+faststart")
    head = (d / "dau.mp4").read_bytes()
    (d / "cut2.mp4").write_bytes(head[:len(head) // 2])  # moov ở đầu: đọc được thông số nhưng thiếu nửa sau
    return d


@pytest.fixture
def space(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(nz, "BUSY_WAIT", 0.3)
    src = tmp_path / "Video gốc"
    src.mkdir()
    return src, tmp_path / "Kho nhận", tmp_path / "tam"


def put(clips, src, *names):
    for n in names:
        a, _, b = n.partition(">")
        dst = src / (b or a)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(clips / a, dst)


def go(space, profile=SMALL, runner=None, **kw):
    src, dst, work = space
    events = []
    encs = kw.pop("encoders", [enc("libx264" if profile.codec == "h264" else "libsvtav1")])
    total = nz.process_folder(src, dst, profile, encs, work_root=work, runner=runner or ft.Runner(),
                              on_event=events.append, **kw)
    return total, events


def by_name(events, kind):
    return {e["name"]: e for e in events if e["type"] == kind}


def tree(d):
    return sorted(p.relative_to(d).as_posix() for p in Path(d).rglob("*") if p.is_file()) if Path(d).exists() else []


def test_every_kind_of_work(clips, space):
    src, dst, work = space
    put(clips, src, "dung.mp4", "vo.mkv", "tieng.mp4>con/Tiếng Việt.mp4", "cam.mp4", "60.mp4", "nho.mp4", "chitieng.mp4", "cut.mp4",
        "cut2.mp4")
    total, ev = go(space)
    done, bad = by_name(ev, "done"), by_name(ev, "failed")
    assert {k: v["action"] for k, v in done.items()} == {"dung.mp4": "keep", "vo.mkv": "remux", "con/Tiếng Việt.mp4": "audio",
                                                         "cam.mp4": "audio", "60.mp4": "encode"}
    assert {k: v["code"] for k, v in bad.items()} == {"nho.mp4": "TOO_SMALL", "chitieng.mp4": "NO_VIDEO", "cut.mp4": "UNREADABLE",
                                                      "cut2.mp4": "UNREADABLE"}
    assert (total.done, total.skipped, total.failed) == (5, 0, 4)
    assert (dst / "dung.mp4").read_bytes() == (src / "dung.mp4").read_bytes()
    assert tree(dst) == ["60.mp4", "cam.mp4", "con/Tiếng Việt.mp4", "dung.mp4", "vo.mp4"]
    for f in tree(dst):
        i = nz.inspect(dst / f, ft.Runner())
        assert nz.problems(i) == [] and nz.decide(i, SMALL) == ("keep", []), f
        assert abs(i.audio.seconds - i.video.seconds) < 0.1
    assert done["60.mp4"]["encoder"] == "CPU"
    assert any(e.get("part", 0) > 0 for e in ev if e["type"] == "progress")
    assert tree(work) == []


def test_second_run_skips_and_changed_file_is_redone(clips, space):
    src, dst, _ = space
    put(clips, src, "dung.mp4", "vo.mkv")
    go(space)
    total, ev = go(space)
    assert (total.done, total.skipped, total.failed) == (0, 2, 0) and set(by_name(ev, "skipped")) == {"dung.mp4", "vo.mkv"}
    put(clips, src, "cam.mp4>dung.mp4")
    os.utime(src / "dung.mp4", (time.time() - 30,) * 2)
    total, _ = go(space)
    assert (total.done, total.skipped) == (1, 1) and tree(dst) == ["dung.mp4", "vo.mp4"]
    (dst / "vo.mp4").unlink()  # xoá ở kho → làm lại
    total, _ = go(space)
    assert (total.done, total.skipped) == (1, 1)
    assert not [f for f in tree(dst) + tree(src) if f.endswith(".json")]  # sổ không lẫn vào kho


def test_never_overwrites_a_file_it_did_not_make(clips, space):
    src, dst, _ = space
    put(clips, src, "dung.mp4")
    dst.mkdir()
    (dst / "dung.mp4").write_bytes(b"tep cua nguoi dung")
    total, ev = go(space)
    assert total.done == 1 and (dst / "dung.mp4").read_bytes() == b"tep cua nguoi dung"
    assert (dst / "dung (2).mp4").read_bytes() == (src / "dung.mp4").read_bytes()
    assert by_name(ev, "done")["dung.mp4"]["target"] == str(dst / "dung (2).mp4")
    total, _ = go(space)
    assert total.skipped == 1 and tree(dst) == ["dung (2).mp4", "dung.mp4"]


def test_only_ticked_files_keep_the_same_names(clips, space):
    src, dst, _ = space
    put(clips, src, "vo.mkv>a.mkv", "dung.mp4>a.mp4")
    total, _ = go(space, only={"a.mp4"})
    assert total.done == 1 and tree(dst) == ["a (2).mp4"]
    total, _ = go(space)
    assert (total.done, total.skipped) == (1, 1) and tree(dst) == ["a (2).mp4", "a.mp4"]


def test_stop_leaves_nothing_half_done(clips, space):
    src, dst, work = space
    put(clips, src, "dung.mp4>1.mp4", "dai.mp4>2.mp4")
    shutil.copy2(clips / "60.mp4", src / "3.mp4")
    runner = ft.Runner()
    slow = replace(SMALL, fps=24)  # tệp nào cũng phải làm lại hình

    def watch(e):
        if e["type"] == "progress" and e["name"] == "2.mp4" and e.get("part", 0) > 0:
            runner.cancel()
    with pytest.raises(ft.CancelledError):
        nz.process_folder(src, dst, slow, [enc("libx264")], work_root=work, runner=runner, on_event=watch)
    assert tree(dst) == ["1.mp4"] and tree(work) == []


def test_file_still_being_copied_is_busy(clips, space, monkeypatch):
    src, _, _ = space
    put(clips, src, "dung.mp4")
    os.utime(src / "dung.mp4")
    real = nz._pause

    def grow(sec, runner):
        with open(src / "dung.mp4", "ab") as f:
            f.write(b"x")
        real(0, runner)
    monkeypatch.setattr(nz, "_pause", grow)
    _, ev = go(space)
    assert by_name(ev, "failed")["dung.mp4"]["code"] == "BUSY"


def test_disk_full_and_too_long(clips, space, monkeypatch):
    src, _, _ = space
    put(clips, src, "60.mp4")
    monkeypatch.setattr(nz.ft, "disk_free", lambda p: 1024 ** 3)
    _, ev = go(space)
    assert by_name(ev, "failed")["60.mp4"]["code"] == "DISK_FULL"
    monkeypatch.setattr(nz, "LIMIT_BYTES", 1000)
    _, ev = go(space)
    assert by_name(ev, "failed")["60.mp4"]["code"] == "TOO_LONG"


def test_next_encoder_when_card_refuses(clips, space):
    put(clips, space[0], "60.mp4")
    broken = nz.Encoder("h264", "h264_khong_co", "Card hỏng", ())
    total, ev = go(space, encoders=[broken, enc("libx264")])
    assert total.done == 1 and by_name(ev, "done")["60.mp4"]["encoder"] == "CPU"
    (space[1] / "60.mp4").unlink()
    _, ev = go(space, encoders=[broken])
    bad = by_name(ev, "failed")["60.mp4"]
    assert bad["code"] == "FFMPEG" and "h264_khong_co" in bad["detail"]


def test_result_is_checked_again(clips, space, monkeypatch):
    put(clips, space[0], "60.mp4")
    real = nz.command
    monkeypatch.setattr(nz, "command", lambda *a: [x.replace("fps=30", "fps=25") for x in real(*a)])
    total, ev = go(space)
    assert total.failed == 1 and by_name(ev, "failed")["60.mp4"]["code"] == "CHECK_FAILED" and tree(space[1]) == []


def test_find_encoders_tries_for_real():
    runner = ft.Runner()
    assert "libsvtav1" in [e.id for e in nz.find_encoders(SMALL_AV1, runner)]
    with pytest.raises(nz.VideoError) as e:
        nz.find_encoders(replace(SMALL, codec="vvc"), runner)
    assert e.value.code == "NO_ENCODER"


def test_av1_4k_from_cpu_has_two_columns(tmp_path):
    """Chuẩn mặc định, đúng cỡ 4K, nén bằng CPU: phải chia ít nhất 2 cột."""
    out = tmp_path / "x.mp4"
    r = ft.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=gray:s=3840x2160:r=30:d=0.2",
                *nz.video_options(enc("libsvtav1"), ECO), "-pix_fmt", "yuv420p", str(out)])
    assert r.returncode == 0, r.stderr
    assert nz.tile_columns(out, ft.Runner()) == 2


def test_missing_ffmpeg_stops_the_whole_run(clips, space, monkeypatch):
    put(clips, space[0], "dung.mp4", "vo.mkv")

    def gone():
        raise FileNotFoundError("ffprobe.exe")
    monkeypatch.setattr(nz.ft, "ffprobe", gone)
    with pytest.raises(nz.VideoError) as e:
        go(space)
    assert e.value.code == "NO_FFMPEG"


def test_work_folder_choice(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    assert nz.work_root("") == tmp_path / "data" / "cache" / nz.WORK_NAME  # đang chạy thử: không đụng ổ thật
    assert nz.work_root(str(tmp_path / "rieng")) == tmp_path / "rieng"
    monkeypatch.delenv("KTLS_DATA_DIR")
    monkeypatch.setattr(nz, "_local_drives", lambda: ["C:\\", "D:\\", "E:\\"])
    monkeypatch.setattr(nz, "_system_drive", lambda: "C:\\")
    monkeypatch.setattr(nz.ft, "disk_free", lambda p: {"C": 20, "D": 300, "E": 80}[str(p)[0]] * 1024 ** 3)
    assert nz.work_root("") == Path("D:\\KTLoopStation-tam")

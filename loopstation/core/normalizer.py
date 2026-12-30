"""Chuẩn hoá video hàng loạt trước khi phát live: một thư mục video thô → một thư mục video cùng một chuẩn.

Viết lại từng bước theo tài liệu của Web Live (WebLive/docs/app-xu-ly-video.md, mục 1–6): chuẩn, bảng chọn việc, dòng lệnh
FFmpeg, mã lỗi giữ nguyên. Đổi ở đây mà không đổi ở đó thì Web Live có thể từ chối tệp. Phần này không dùng Qt.

Mỗi tệp: đọc thông số → chọn việc nhẹ nhất đủ dùng → kiểm tra chỗ trống → xử lý vào thư mục tạm → đọc lại, kiểm tra đủ
chuẩn → chép sang thư mục nhận dưới tên `.dang-chep` rồi mới đổi tên → ghi sổ. Tệp gốc không bao giờ bị sửa.

Khác tài liệu ở mấy chỗ, đều để an toàn hơn cho máy của người dùng:
  - thư mục tạm không nằm ở %TEMP% (ổ C: thường gần đầy) mà ở ổ còn trống nhiều nhất, người dùng đổi được (`work_root`);
  - không thay tệp trong thư mục nhận nếu tệp đó không phải do lượt trước làm ra: ghi sang tên "… (2).mp4";
  - tệp tải thiếu nửa sau mà đầu tệp vẫn đọc được cũng báo UNREADABLE ngay, không đợi nén xong mới biết;
  - thư mục nằm trên Google Drive / OneDrive: chép tệp gốc về máy rồi mới đọc, chép lên có thử lại, ổ C: gần đầy thì đợi
    Drive tải lên bớt. Chép lên không được thì giữ video đã làm xong, lượt sau chỉ chép, không nén lại."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import cloud
from . import ffmpeg_tools as ft


@dataclass(frozen=True)
class Sound:
    rate: int
    channels: int
    kbps: int


@dataclass(frozen=True)
class Profile:
    name: str
    codec: str
    width: int
    height: int
    fps: int
    video_kbps: int
    audio: Sound
    enlarge: bool = False  # video nhỏ hơn thì phóng lên cho cùng cỡ (chỉ chuẩn 1080p H.264 cũ)


SOUND = Sound(44100, 2, 128)  # theo khuyến nghị của YouTube
OLD_SOUND = Sound(48000, 2, 160)  # tiếng của các video H.264 làm trước đây
# Mỗi kho video chỉ dùng một chuẩn, để video nào cũng ghép được với video nào
PROFILES = {p.name: p for p in (
    Profile("AV1_4K_ECO", "av1", 3840, 2160, 30, 8000, SOUND),
    Profile("AV1_4K", "av1", 3840, 2160, 30, 12000, SOUND),
    Profile("AV1_4K_HIGH", "av1", 3840, 2160, 30, 20000, SOUND),
    Profile("HEVC_4K_ECO", "hevc", 3840, 2160, 30, 8000, SOUND),
    Profile("HEVC_4K", "hevc", 3840, 2160, 30, 12000, SOUND),
    Profile("H264_4K", "h264", 3840, 2160, 30, 16000, SOUND),
    Profile("AV1_1440", "av1", 2560, 1440, 30, 6000, SOUND),
    Profile("AV1_1080", "av1", 1920, 1080, 30, 4000, SOUND),
    Profile("H264_1080", "h264", 1920, 1080, 30, 8000, OLD_SOUND, enlarge=True))}
DEFAULT_PROFILE = "AV1_4K_ECO"
CODECS = {"h264": "H.264", "hevc": "H.265", "av1": "AV1"}
KEYFRAME_SEC = 2
LIMIT_KEYFRAME = 4.1  # mức Web Live từ chối
LIMIT_BYTES = 20 * 1024 ** 3
EXTENSIONS = {".mp4", ".mov", ".mkv", ".m4v", ".flv", ".ts", ".avi", ".webm", ".wmv", ".mpg", ".mpeg", ".m2ts", ".mts"}
GB = 1024 ** 3
WAITING = ".dang-chep"
WORK_NAME = "chuan-hoa"
WORK_PREFIX = "xu-ly-video-"
BUSY_WAIT = 3.0  # giây chờ xem tệp vừa đổi có còn lớn thêm không


class VideoError(Exception):
    """Lỗi có lời giải thích cho người dùng. `code` để app xử lý, `detail` là lời của FFmpeg cho người làm app."""

    def __init__(self, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail


def _no_ffmpeg() -> VideoError:
    return VideoError("NO_FFMPEG", "Không tìm thấy FFmpeg. Cài lại app hoặc chọn thư mục FFmpeg trong Cài đặt.")


def _exe(find: Callable[[], str]) -> str:
    try:
        return find()
    except FileNotFoundError as e:
        raise _no_ffmpeg() from e


# ---------- đọc thông số ----------
@dataclass(frozen=True)
class VideoPart:
    codec: str
    width: int
    height: int
    pixels: str
    fps: float
    steady: bool  # số hình mỗi giây đều
    seconds: float
    interlaced: bool
    hdr: bool
    turned: bool  # xoay bằng cờ (video điện thoại)
    square: bool
    keyframe_sec: float  # khoảng cách dài nhất giữa hai keyframe
    tiles: int | None  # AV1 rộng từ 3840: số cột; còn lại None


@dataclass(frozen=True)
class AudioPart:
    codec: str
    rate: int
    channels: int
    seconds: float


@dataclass(frozen=True)
class Info:
    seconds: float
    size: int
    container: str
    video: VideoPart
    audio: AudioPart | None

    @property
    def kbps(self) -> int:
        return round(self.size * 8 / self.seconds / 1000)


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _rate(text) -> float:
    up, _, down = str(text or "0/1").partition("/")
    return _num(up) / _num(down or 1) if _num(down or 1) else 0.0


def _packets(file: Path, runner: ft.Runner) -> tuple[float | None, float, float]:
    """(keyframe cuối, khoảng cách dài nhất giữa hai keyframe, chỗ hết hình), tính bằng giây."""
    last: float | None = None
    longest = end = 0.0

    def line(text: str) -> None:
        nonlocal last, longest, end
        parts = text.strip().split(",")
        try:
            at = float(parts[0])
        except ValueError:
            return
        end = max(end, at + (_num(parts[1]) if len(parts) > 2 else 0.0))
        if not parts[-1].startswith("K"):
            return
        if last is not None:
            longest = max(longest, at - last)
        last = at
    runner.tool([_exe(ft.ffprobe), "-v", "error", "-select_streams", "V:0", "-show_entries",
                 "packet=pts_time,duration_time,flags", "-of", "csv=p=0", str(file)], on_line=line)
    return last, longest, end


def tile_columns(file: Path, runner: ft.Runner) -> int:
    """AV1 chia hình thành mấy cột. YouTube cần ít nhất 2 khi hình rộng từ 3840."""
    r = runner.tool([_exe(ft.ffmpeg), "-hide_banner", "-nostdin", "-i", str(file), "-map", "0:V:0", "-c", "copy", "-bsf:v",
                     "trace_headers", "-frames:v", "1", "-f", "null", "-"], timeout=60)
    return 2 ** max([0, *(int(x) for x in re.findall(r"tile_cols_log2\s+[01]+\s+=\s+(\d+)", r.stderr))])


def inspect(file: Path | str, runner: ft.Runner) -> Info:
    """Mọi thông số cần để quyết định làm gì với một tệp."""
    file = Path(file)
    r = runner.tool([_exe(ft.ffprobe), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(file)], timeout=120)
    try:
        if r.returncode != 0:
            raise ValueError(r.stderr)
        info = json.loads(r.stdout)
    except ValueError as e:
        raise VideoError("UNREADABLE", "Không đọc được tệp. Tệp có thể bị hỏng, chưa chép xong hoặc không phải video.",
                         str(e)[-2000:]) from e
    streams, fmt = info.get("streams") or [], info.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise VideoError("NO_VIDEO", "Tệp không có hình ảnh.")
    own = _num(video.get("duration"))
    seconds = _num(fmt.get("duration")) or own
    if seconds <= 0:
        raise VideoError("NO_DURATION", "Không biết video dài bao lâu. Tệp có thể bị hỏng.")
    average, nominal = _rate(video.get("avg_frame_rate")), _rate(video.get("r_frame_rate"))
    last, longest, end = _packets(file, runner)
    if own and last is not None and own - end > max(1.0, own * 0.01):  # đầu tệp ghi dài hơn phần hình có thật
        raise VideoError("UNREADABLE", f"Tệp bị thiếu phần sau: ghi dài {own:.0f} giây nhưng chỉ có hình tới giây "
                                       f"{end:.0f}. Hãy tải hoặc xuất lại tệp gốc.")
    codec, width = str(video.get("codec_name") or ""), int(video.get("width") or 0)
    return Info(
        seconds=seconds, size=file.stat().st_size, container=str(fmt.get("format_name") or ""),
        video=VideoPart(
            codec=codec, width=width, height=int(video.get("height") or 0), pixels=str(video.get("pix_fmt") or ""),
            fps=average or nominal, steady=bool(average) and abs(average - nominal) < 0.1, seconds=own or seconds,
            interlaced=video.get("field_order") not in ("progressive", "unknown", None),
            hdr=video.get("color_transfer") in ("smpte2084", "arib-std-b67"),
            turned=any(_num(d.get("rotation")) for d in video.get("side_data_list") or []),
            square=video.get("sample_aspect_ratio") in (None, "", "1:1", "0:1"),
            keyframe_sec=seconds if last is None else max(longest, seconds - last),
            tiles=tile_columns(file, runner) if codec == "av1" and width >= 3840 else None),
        audio=AudioPart(str(audio.get("codec_name") or ""), int(_num(audio.get("sample_rate"))),
                        int(audio.get("channels") or 0), _num(audio.get("duration")) or seconds) if audio else None)


# ---------- chọn việc ----------
def problems(info: Info) -> list[str]:
    """Những lý do Web Live sẽ từ chối tệp. Rỗng là phát được."""
    v, a, found = info.video, info.audio, []
    if v.codec not in CODECS:
        found.append(f"Hình ảnh phải là AV1, H.265 hoặc H.264, tệp này là {v.codec}.")
    if v.tiles == 1:
        found.append("AV1 4K phải chia hình thành ít nhất 2 cột (tile columns) thì YouTube mới nhận.")
    if v.pixels not in ("yuv420p", "yuvj420p"):
        found.append(f"Màu phải là 8-bit 4:2:0, tệp này là {v.pixels or 'không rõ'}.")
    if a is None:
        found.append("Tệp không có âm thanh. YouTube cần có luồng tiếng, kể cả im lặng.")
    elif a.codec != "aac":
        found.append(f"Âm thanh phải là AAC, tệp này là {a.codec}.")
    if v.keyframe_sec > LIMIT_KEYFRAME:
        found.append(f"Keyframe cách nhau tối đa 4 giây, tệp này tới {v.keyframe_sec:.1f} giây.")
    if info.size > LIMIT_BYTES:
        found.append("Tệp lớn hơn 20 GB.")
    return found


def decide(info: Info, profile: Profile) -> tuple[str, list[str]]:
    """Việc nhẹ nhất đủ để tệp đúng chuẩn + lý do: keep (giữ nguyên), remux (đổi vỏ), audio (làm lại tiếng), encode (làm
    lại hình và tiếng)."""
    v, a, want, why = info.video, info.audio, profile.audio, []
    if v.codec != profile.codec:
        why.append(f"hình là {CODECS.get(v.codec, v.codec)}, cần {CODECS.get(profile.codec, profile.codec)}")
    if v.tiles == 1:
        why.append("AV1 4K chưa chia hình thành 2 cột")
    if v.pixels != "yuv420p":
        why.append(f"màu là {v.pixels or 'không rõ'}, cần 8-bit 4:2:0")
    if (v.width, v.height) != (profile.width, profile.height):
        why.append(f"cỡ {v.width}×{v.height}, cần {profile.width}×{profile.height}")
    if not v.steady or abs(v.fps - profile.fps) > 0.1:
        why.append((f"{round(v.fps, 2):g} hình mỗi giây" if v.steady else "số hình mỗi giây thay đổi")
                   + f", cần đều {profile.fps}")
    if v.keyframe_sec > LIMIT_KEYFRAME:
        why.append(f"keyframe cách nhau {v.keyframe_sec:.1f} giây, cần tối đa 4")
    if v.interlaced:
        why.append("hình quét xen kẽ")
    if v.turned:
        why.append("hình được xoay bằng cờ")
    if not v.square:
        why.append("điểm ảnh không vuông")
    if info.kbps > (profile.video_kbps + want.kbps) * (2.5 if info.seconds < 30 else 1.5):
        why.append(f"bitrate {info.kbps / 1000:.0f} Mbps, cao hơn mức {profile.video_kbps / 1000:g} Mbps")
    if why:
        return "encode", why
    if a is None:
        return "audio", ["chưa có tiếng, thêm tiếng im lặng"]
    if (a.codec, a.rate, a.channels) != ("aac", want.rate, want.channels):
        return "audio", [f"tiếng là {a.codec} {a.rate} Hz {a.channels} kênh, cần AAC {want.rate} Hz {want.channels} kênh"]
    if abs(a.seconds - v.seconds) > 0.5:
        return "audio", ["tiếng và hình dài khác nhau"]
    if "mp4" not in info.container:
        return "remux", ["đổi vỏ sang MP4"]
    return "keep", []


# ---------- bộ mã hoá ----------
@dataclass(frozen=True)
class Encoder:
    codec: str
    id: str
    name: str
    options: tuple[str, ...]
    tiles: tuple[str, ...] = ()
    params: str = ""  # -svtav1-params
    software: bool = False  # không nhận -maxrate / -bufsize


def _opts(text: str) -> tuple[str, ...]:
    return tuple(text.split())


# Theo thứ tự ưu tiên trong từng loại. Có tên trong FFmpeg chưa chắc máy chạy được, nên phải thử thật (find_encoders).
# tile-columns của CPU tính theo luỹ thừa (1 = 2 cột), của NVIDIA là số cột (2 = 2 cột).
ENCODERS = (
    Encoder("av1", "av1_nvenc", "Card NVIDIA", _opts("-preset p6 -tune hq -rc cbr -forced-idr 1 -no-scenecut 1 "
                                                     "-rc-lookahead 32 -multipass fullres"), _opts("-tile-columns 2")),
    Encoder("av1", "av1_qsv", "Chip đồ hoạ Intel", _opts("-preset medium -forced_idr 1 -bf 0"), _opts("-tile_cols 2")),
    Encoder("av1", "libsvtav1", "CPU", _opts("-preset 8"), params="rc=1:pred-struct=2:scd=0", software=True),
    Encoder("hevc", "hevc_nvenc", "Card NVIDIA", _opts("-preset p6 -tune hq -rc cbr -forced-idr 1 -no-scenecut 1 "
                                                       "-strict_gop 1 -rc-lookahead 32 -multipass fullres")),
    Encoder("hevc", "hevc_qsv", "Chip đồ hoạ Intel", _opts("-preset medium -idr_interval 0 -forced_idr 1 -bf 0")),
    Encoder("hevc", "hevc_amf", "Card AMD", _opts("-usage transcoding -quality quality -rc cbr")),
    Encoder("hevc", "libx265", "CPU", _opts("-preset fast -x265-params scenecut=0:open-gop=0:log-level=error")),
    Encoder("h264", "h264_nvenc", "Card NVIDIA", _opts("-preset p5 -tune hq -rc cbr -forced-idr 1 -no-scenecut 1 "
                                                       "-strict_gop 1 -bf 2 -profile:v high")),
    Encoder("h264", "h264_qsv", "Chip đồ hoạ Intel", _opts("-preset medium -idr_interval 0 -bf 2 -profile:v high")),
    Encoder("h264", "h264_amf", "Card AMD", _opts("-usage transcoding -quality quality -rc cbr -profile:v high")),
    Encoder("h264", "libx264", "CPU", _opts("-preset medium -keyint_min 60 -sc_threshold 0 -bf 2 -profile:v high")),
)


def is_cpu(encoder: Encoder) -> bool:
    return encoder.id.startswith("lib")


def video_options(e: Encoder, p: Profile) -> list[str]:
    wide, rate = p.width >= 3840, f"{p.video_kbps}k"
    params = f"{e.params}:tile-columns=1" if wide else e.params
    return ["-c:v", e.id, *e.options, "-b:v", rate,
            *([] if e.software else ["-maxrate", rate, "-bufsize", f"{p.video_kbps * 2}k"]), "-g", str(p.fps * KEYFRAME_SEC),
            *(e.tiles if wide else ()), *(["-svtav1-params", params] if e.params else [])]


def find_encoders(profile: Profile, runner: ft.Runner) -> list[Encoder]:
    """Những bộ mã hoá làm được chuẩn này trên máy này, đã thử nén nửa giây hình đúng cỡ."""
    exe, working, said = _exe(ft.ffmpeg), [], []
    for e in (x for x in ENCODERS if x.codec == profile.codec):
        r = runner.tool([exe, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                         f"color=s={profile.width}x{profile.height}:r={profile.fps}:d=0.5", *video_options(e, profile),
                         "-pix_fmt", "yuv420p", "-f", "null", "-"], timeout=60)
        if r.returncode == 0:
            working.append(e)
        else:
            said.append(f"{e.id}: {r.stderr.strip()[-300:]}")
    if not working:
        raise VideoError("NO_ENCODER", f"FFmpeg trên máy này không nén được {CODECS.get(profile.codec, profile.codec)}. Hãy "
                                       "cài lại app hoặc chọn FFmpeg bản đầy đủ trong Cài đặt.", "\n".join(said))
    return working


# ---------- ước lượng cho người dùng ----------
# Giờ xử lý cho 1 giờ video 4K, đo trong tài liệu trên máy GTX 1660 Ti + chip Intel. Máy khác sẽ khác.
_HOURS_4K = {"libsvtav1": (2.5, 3.5), "hevc_nvenc": (1.0, 1.0), "hevc_qsv": (1.0, 1.0), "h264_nvenc": (0.67, 0.67)}


def encode_hours(seconds: float, profile: Profile, encoder: Encoder) -> tuple[float, float] | None:
    """(ít nhất, nhiều nhất) số giờ nén; None = chưa có số đo cho bộ mã hoá / cỡ hình này."""
    if profile.width < 3840 or encoder.id not in _HOURS_4K:
        return None
    lo, hi = _HOURS_4K[encoder.id]
    return lo * seconds / 3600, hi * seconds / 3600


def output_bytes(seconds: float, profile: Profile) -> float:
    return seconds * (profile.video_kbps + profile.audio.kbps) * 125


# ---------- dòng lệnh FFmpeg ----------
_SDR = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
        "zscale=t=bt709:m=bt709:r=tv,")


def _filter(v: VideoPart, p: Profile) -> str:
    return (("bwdif=mode=send_frame," if v.interlaced else "") + (_SDR if v.hdr else "")
            + ("" if v.square else "scale=iw*sar:ih,setsar=1,")
            + f"scale={p.width}:{p.height}:force_original_aspect_ratio=decrease:force_divisible_by=2:"
              f"out_color_matrix=bt709:out_range=tv,pad={p.width}:{p.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={p.fps},"
              "format=yuv420p")


def command(source, target, info: Info, action: str, profile: Profile, encoder: Encoder | None) -> list[str]:
    """Tham số FFmpeg cho một tệp (Runner tự thêm -hide_banner -nostdin -y -progress)."""
    want = profile.audio
    silent = [] if info.audio else ["-f", "lavfi", "-i", f"anullsrc=r={want.rate}:cl=stereo"]
    if action == "encode":
        picture = ["-vf", _filter(info.video, profile), *video_options(encoder, profile), "-color_primaries", "bt709",
                   "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
    else:
        picture = ["-c:v", "copy"]
    # tiếng ngắn hơn hình thì thêm im lặng, dài hơn thì cắt: lệch nhau thì phát lặp sẽ lệch dần
    sound = ["-c:a", "copy"] if action == "remux" else [
        "-af", "aresample=async=1:first_pts=0,apad", "-c:a", "aac", "-b:a", f"{want.kbps}k", "-ar", str(want.rate), "-ac",
        str(want.channels), "-t", f"{info.video.seconds:.3f}"]
    return ["-v", "error", "-i", str(source), *silent, "-map", "0:V:0", "-map", "0:a:0" if info.audio else "1:a:0", *picture,
            *(["-tag:v", "hvc1"] if profile.codec == "hevc" else []), *sound, "-map_metadata", "-1", "-map_chapters", "-1",
            "-dn", "-sn", "-movflags", "+faststart", "-f", "mp4", str(target)]


def _run(args: list[str], seconds: float, on_progress, runner: ft.Runner) -> None:
    def block(b: dict[str, str]) -> None:
        at = _num(b.get("out_time_us"))
        speed = _num((b.get("speed") or "").strip().rstrip("x"))
        if at > 0:
            on_progress({"part": min(1.0, at / 1e6 / seconds), **({"speed": speed} if speed else {})})
    try:
        runner.ffmpeg(args, on_progress=block)
    except FileNotFoundError as e:
        raise _no_ffmpeg() from e
    except ft.FFmpegError as e:
        said = e.stderr[-4000:]
        if re.search(r"No space left|ENOSPC", said, re.IGNORECASE):
            raise VideoError("DISK_FULL", "Ổ đĩa đã đầy.", said) from e
        raise VideoError("FFMPEG", "FFmpeg không xử lý được tệp này.", said) from e


# ---------- thư mục tạm, chỗ trống ----------
def _system_drive() -> str:
    return (os.environ.get("SystemDrive") or "C:") + "\\"


def _local_drives() -> list[str]:
    """Các ổ cứng trong máy (không tính USB, ổ mạng, ổ ảo của Google Drive)."""
    if os.name != "nt":
        return []
    import ctypes
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    roots = [f"{chr(65 + i)}:\\" for i in range(26) if mask >> i & 1]
    return [r for r in roots if k32.GetDriveTypeW(ctypes.c_wchar_p(r)) == 3 and not cloud.provider(r)]


def work_root(custom: str = "") -> Path:
    """Nơi đặt thư mục tạm: chỗ người dùng chọn ở trang → bộ nhớ đệm đã chuyển ổ trong Cài đặt → ổ trống nhiều nhất."""
    if custom:
        return Path(custom)
    cache = Path(ft.OPTIONS.get("cache_dir") or ft.data_dir() / "cache") / WORK_NAME
    if ft.OPTIONS.get("cache_dir") or os.environ.get("KTLS_DATA_DIR"):
        return cache
    best = max(_local_drives(), key=ft.disk_free, default="")
    return Path(best + "KTLoopStation-tam") if best and best.upper() != _system_drive().upper() else cache


def _same_volume(a: Path, b: Path) -> bool:
    return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def _need_space(place: Path, size: float) -> None:
    free = ft.disk_free(place)
    if 0 <= free < size + GB:
        raise VideoError("DISK_FULL", f"Ổ đĩa chứa {place} không đủ chỗ, cần trống khoảng {int(-(-size // GB)) + 1} GB "
                                      f"(đang còn {free / GB:.1f} GB).")


def _clean_leftovers(root: Path) -> None:
    """Thư mục tạm của lượt trước bị tắt ngang (mất điện, app bị kết thúc): xoá khi đã hơn một ngày không ai ghi."""
    for d in root.glob(WORK_PREFIX + "*") if root.is_dir() else ():
        try:
            newest = max([d.stat().st_mtime, *(f.stat().st_mtime for f in d.iterdir())])
            if time.time() - newest > 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _pause(seconds: float, runner: ft.Runner) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        runner.check()
        time.sleep(0.05)
    runner.check()


def _copy(src: Path, dst: Path, on_progress, runner: ft.Runner) -> None:
    total, done = max(1, src.stat().st_size), 0
    try:
        with open(src, "rb") as a, open(dst, "wb") as b:
            while chunk := a.read(8 * 1024 * 1024):
                runner.check()
                b.write(chunk)
                done += len(chunk)
                on_progress({"part": done / total, "phase": "copy"})
    except OSError as e:
        if getattr(e, "winerror", None) in (39, 112) or e.errno == 28:
            raise VideoError("DISK_FULL", "Ổ đĩa đã đầy.", str(e)) from e
        raise


def _retry(fn: Callable[[], None], runner: ft.Runner, tries: int = 8) -> None:
    """Đổi tên tệp vừa ghi: phần mềm diệt virus / đồng bộ có thể đang giữ tệp vài giây."""
    for k in range(tries):
        try:
            return fn()
        except PermissionError:
            if k == tries - 1:
                raise
            _pause(min(0.5 + k * 0.5, 5), runner)


# ---------- Google Drive / OneDrive ----------
DRIVE_TRIES = 3
DRIVE_PAUSE = 10.0  # giây nghỉ trước khi thử lại, lần sau lâu hơn lần trước
DRIVE_ROOM_EVERY = 10.0
DRIVE_ROOM_LIMIT = 1800.0  # từng này giây mà ổ đĩa không trống thêm chút nào thì thôi đợi
KEPT_DIR = "Chưa chép lên Drive"  # trong chỗ làm tạm: video đã làm xong mà Drive không nhận


class NotDelivered(VideoError):
    """Video đã làm xong nhưng không chép lên được; `kept` là chỗ đang giữ (None = chỉ là bản chép của tệp gốc)."""
    kept: Path | None = None
    result: "Result | None" = None


def _drive_off(where: str, folder: Path) -> VideoError:
    return VideoError("DRIVE", f"Không mở được {folder}. Hãy mở {where} trên máy này, đợi đăng nhập xong rồi chạy lại.")


def _drive_tries(job: Callable[[], Path], runner: ft.Runner) -> Path:
    """Làm một việc trên Drive, lỗi mạng / Drive đang bận thì thử lại; hết lượt thì ném lỗi cuối."""
    for k in range(DRIVE_TRIES):
        try:
            return job()
        except OSError:
            if k == DRIVE_TRIES - 1:
                raise
            _pause(DRIVE_PAUSE * (k + 1), runner)
    raise AssertionError


def _same_size(a: Path, b: Path) -> None:
    if a.stat().st_size != b.stat().st_size:
        raise OSError(f"{b.name}: chép thiếu ({b.stat().st_size} / {a.stat().st_size} byte)")


def _fetch(source: Path, box: Path, where: str, on_progress, runner: ft.Runner) -> Path:
    """Chép tệp gốc từ Drive về máy: FFmpeg đọc thẳng trên Drive dễ đứng hoặc thiếu dữ liệu khi mạng chập chờn."""
    local = box / ("goc" + source.suffix.lower())

    def job() -> Path:
        _need_space(box, source.stat().st_size)
        _copy(source, local, lambda step: on_progress({**step, "phase": "fetch"}), runner)
        _same_size(source, local)
        return local
    try:
        return _drive_tries(job, runner)
    except OSError as e:
        raise VideoError("DRIVE", f"Không lấy được video từ {where}. Hãy kiểm tra mạng rồi chạy lại.", str(e)) from e


def _wait_room(place: Path, size: int, where: str, on_progress, runner: ft.Runner) -> None:
    """Drive giữ tạm tệp trên ổ C: tới khi tải lên xong. Hết chỗ thì đợi Drive tải bớt thay vì báo lỗi ngay."""
    best, since = ft.disk_free(place), time.monotonic()
    free = best
    while 0 <= free < size + GB:
        on_progress({"phase": "room"})
        if time.monotonic() - since > DRIVE_ROOM_LIMIT:
            raise VideoError("DISK_FULL", f"{where} hết chỗ trên máy: cần trống khoảng {int(-(-size // GB)) + 1} GB, đang còn "
                                          f"{free / GB:.1f} GB. Hãy đợi {where} tải lên xong hoặc dọn ổ đĩa rồi chạy lại.")
        _pause(DRIVE_ROOM_EVERY, runner)
        free = ft.disk_free(place)
        if free > best:
            best, since = free, time.monotonic()


def _keep(made: Path, name: str, work: Path) -> Path:
    spot = work / KEPT_DIR / name
    spot.parent.mkdir(parents=True, exist_ok=True)
    spot = free_name(spot) if spot.exists() else spot
    os.replace(made, spot)
    return spot


def _kept_note(kept: Path) -> str:
    return f" Video đã làm xong đang nằm ở {kept}. Bấm Bắt đầu lại là app chép lên, không phải nén lại."


def _drop_kept(kept: Path) -> None:
    try:
        kept.unlink(missing_ok=True)
        kept.parent.rmdir()  # chỉ xoá được khi trống
    except OSError:
        pass


def _place(made: Path, target: Path, replace: bool, move: bool, tries: int, on_progress, runner: ft.Runner) -> Path:
    """Đưa tệp đã xong vào thư mục nhận dưới tên `.dang-chep`, đủ rồi mới đổi sang tên thật."""
    waiting = target.with_name(target.name + WAITING)
    try:
        if move:
            _retry(lambda: os.replace(made, waiting), runner)  # cùng ổ: khỏi chép lại hàng chục GB
        else:
            _copy(made, waiting, on_progress, runner)
            _same_size(made, waiting)
        runner.check()
        while True:
            try:
                _retry(lambda: (os.replace if replace else os.rename)(waiting, target), runner, tries)
                return target
            except FileExistsError:  # vừa có tệp khác mang tên này: không đè
                target = free_name(target)
    finally:
        try:
            waiting.unlink(missing_ok=True)
        except OSError:
            pass


def _upload(made: Path, target: Path, replace: bool, where: str, on_progress, runner: ft.Runner) -> Path:
    def job() -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        _wait_room(target.parent, made.stat().st_size, where, on_progress, runner)
        return _place(made, target, replace, False, 30, on_progress, runner)
    try:
        return _drive_tries(job, runner)
    except OSError as e:
        raise NotDelivered("DRIVE", f"Không chép được lên {where}.", str(e)) from e
    except VideoError as e:
        raise NotDelivered(e.code, e.message, e.detail) from e


# ---------- một tệp ----------
@dataclass(frozen=True)
class Result:
    action: str
    why: list[str]
    encoder: str | None
    seconds: float
    before: int
    after: int
    target: Path


def process_file(source: Path, target: Path, profile: Profile, encoders: list[Encoder], work: Path, runner: ft.Runner,
                 on_progress=lambda step: None, on_plan=lambda action, why: None, replace: bool = False) -> Result:
    """Xử lý một tệp. Tệp gốc không bao giờ bị sửa. Tệp đích chỉ xuất hiện khi đã xong và đã kiểm tra lại.
    `replace`: tệp đang có ở `target` là bản cũ do chính app làm → thay; không thì ghi sang tên khác."""
    origin, there = cloud.provider(str(source)), cloud.provider(str(target))
    work.mkdir(parents=True, exist_ok=True)
    box = Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=work))
    made = box / "ra.mp4"
    try:
        local = _fetch(source, box, origin, on_progress, runner) if origin else source
        info = inspect(local, runner)
        action, why = decide(info, profile)
        v = info.video
        # phóng to chỉ làm tệp nặng hơn, không nét hơn
        if not profile.enlarge and v.width and v.height and min(profile.width / v.width, profile.height / v.height) > 1.05:
            raise VideoError("TOO_SMALL", f"Video gốc chỉ {v.width}×{v.height}, nhỏ hơn chuẩn {profile.width}×{profile.height}. "
                                          "Hãy dùng bản gốc lớn hơn hoặc chọn chuẩn nhỏ hơn.")
        on_plan(action, why)
        size = output_bytes(info.seconds, profile) * 1.05 if action == "encode" else info.size * 1.05
        if size > LIMIT_BYTES:
            raise VideoError("TOO_LONG", f"Video dài {info.seconds / 3600:.1f} giờ, xử lý xong sẽ lớn hơn 20 GB. Hãy cắt thành "
                                         "nhiều phần.")
        if action != "keep":
            _need_space(box, size)
        if not there:  # trên Drive thì tới lúc chép mới xem: trong lúc nén Drive còn tải lên bớt
            target.parent.mkdir(parents=True, exist_ok=True)
            _need_space(target.parent, size)
        used = None
        if action != "keep":
            tries: list[Encoder | None] = list(encoders) if action == "encode" else [None]
            for i, e in enumerate(tries):
                try:
                    _run(command(local, made, info, action, profile, e), v.seconds, on_progress, runner)
                    used = e.name if e else None
                    break
                except VideoError as err:  # card đồ hoạ có thể từ chối một tệp mà bộ mã hoá khác làm được
                    if err.code != "FFMPEG" or i == len(tries) - 1:
                        raise
            on_progress({"phase": "check"})
            after = inspect(made, runner)
            wrong = problems(after) + decide(after, profile)[1]
            if abs(after.seconds - v.seconds) > max(1.0, info.seconds * 0.01):
                wrong.append(f"Tệp mới dài {after.seconds:.1f} giây, tệp gốc {v.seconds:.1f} giây.")
            if wrong:
                raise VideoError("CHECK_FAILED", "Xử lý xong nhưng tệp mới vẫn chưa đúng chuẩn.", "\n".join(wrong))
        ready = local if action == "keep" else made
        result = Result(action, why, used, info.seconds, info.size, ready.stat().st_size, target)
        if not there:
            move = ready is not source and _same_volume(ready, target)
            return dataclasses.replace(result, target=_place(ready, target, replace, move, 8, on_progress, runner))
        try:
            return dataclasses.replace(result, target=_upload(ready, target, replace, there, on_progress, runner))
        except NotDelivered as e:
            if action != "keep":  # đã nén hàng giờ: giữ lại, lượt sau chỉ việc chép lên
                e.kept, e.result = _keep(made, target.name, work), result
                e.message += _kept_note(e.kept)
            raise
    finally:
        shutil.rmtree(box, ignore_errors=True)


# ---------- cả thư mục ----------
def _natural(name: str) -> list:
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", name.casefold()) if x]


SKIP_DIRS = {"System Volume Information", "KTLoopStation-tam", ".shortcut-targets-by-id", ".Trash"}  # hai cái sau: của Drive


def list_videos(folder: Path | str) -> list[str]:
    """Video trong thư mục và các thư mục con, đường dẫn tương đối viết bằng "/"."""
    folder, out = Path(folder), []
    for d, subs, files in os.walk(folder):
        subs[:] = [s for s in subs if not s.startswith("$") and s not in SKIP_DIRS]
        out += [(Path(d) / f).relative_to(folder).as_posix() for f in files
                if os.path.splitext(f)[1].lower() in EXTENSIONS and not f.startswith(".")]
    return sorted(out, key=_natural)


def _next(stem: str, used: Callable[[str], bool]) -> str:
    out, n = f"{stem}.mp4", 2
    while used(out):
        out, n = f"{stem} ({n}).mp4", n + 1
    return out


def free_name(target: Path) -> Path:
    return target.with_name(_next(target.stem, lambda n: target.with_name(n).exists()))


def plan_names(names: list[str], seen: dict) -> dict[str, str]:
    """Tên tệp ra của từng tệp vào. a.mov và a.mkv cùng chỗ không đè lên nhau; tệp đã làm giữ nguyên tên lần trước."""
    out = {n: seen[n]["out"] for n in names if n in seen}
    taken = {x.lower() for x in out.values()}
    for n in names:
        if n not in out:
            out[n] = _next(n[:-len(os.path.splitext(n)[1])], lambda x: x.lower() in taken)
            taken.add(out[n].lower())
    return out


def _real(path: Path | str) -> str:
    return os.path.normcase(os.path.realpath(path))


def check_folders(source: Path | str, target: Path | str) -> None:
    a, b = _real(source), _real(target)
    if a == b or (a.rstrip(os.sep) + os.sep).startswith(b.rstrip(os.sep) + os.sep) \
            or (b.rstrip(os.sep) + os.sep).startswith(a.rstrip(os.sep) + os.sep):
        raise VideoError("SAME_FILE", "Thư mục nhận phải nằm ngoài thư mục nguồn, và ngược lại. Hãy chọn thư mục khác.")


def _book_path(source: Path, target: Path, profile: Profile) -> Path:
    key = hashlib.sha256(f"{_real(source)}\n{_real(target)}\n{profile.name}".encode()).hexdigest()[:16]
    return ft.data_dir() / WORK_NAME / f"{key}.json"


def _read_book(book: Path) -> dict:
    try:
        data = json.loads(book.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and {"mark", "out", "size"} <= v.keys()} \
        if isinstance(data, dict) else {}


def _write_book(book: Path, seen: dict) -> None:
    book.parent.mkdir(parents=True, exist_ok=True)
    tmp = book.with_suffix(".tmp")
    tmp.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, book)


@dataclass
class Total:
    done: int = 0
    skipped: int = 0
    failed: int = 0


def process_folder(source: Path | str, target: Path | str, profile: Profile, encoders: list[Encoder] | None = None,
                   work_root: Path | None = None, runner: ft.Runner | None = None, on_event=lambda event: None,
                   only: set[str] | None = None) -> Total:
    """Xử lý cả thư mục, từng tệp một. Chạy lại thì chỉ làm phần mới hoặc phần đã đổi. `only`: chỉ làm các tệp này.

    `on_event` nhận {type, name, index, count, …}, type là start, plan (đã chọn việc), progress, done, skipped, failed.
    Bấm Dừng → ném CancelledError, tệp đang làm dở đã xoá, tệp xong vẫn còn."""
    source, target = Path(os.path.abspath(source)), Path(os.path.abspath(target))
    runner = runner or ft.Runner(low_priority=True)
    check_folders(source, target)
    work = work_root or globals()["work_root"]()
    if where := cloud.provider(str(work)):
        raise VideoError("DRIVE", f"Chỗ làm tạm đang nằm trên {where}. Hãy chọn một thư mục trên ổ đĩa của máy.")
    origin, there = cloud.provider(str(source)), cloud.provider(str(target))
    if origin and not source.is_dir():
        raise _drive_off(origin, source)
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise (_drive_off(there, target) if there else e) from e
    _clean_leftovers(work)
    book = _book_path(source, target, profile)
    seen = _read_book(book)
    encoders = encoders or find_encoders(profile, runner)
    outs = plan_names(list_videos(source), seen)
    todo = [n for n in outs if only is None or n in only]
    total = Total()
    try:
        for i, name in enumerate(todo, 1):
            runner.check()
            about = {"name": name, "index": i, "count": len(todo)}
            src, dst, old = source / name, target / outs[name], seen.get(name)

            def emit(kind: str, about=about, **more) -> None:
                on_event({"type": kind, **about, **more})
            try:
                st = src.stat()
                mark = f"{st.st_size} {st.st_mtime_ns}"
                if time.time() - st.st_mtime < 10:
                    _pause(BUSY_WAIT, runner)
                    if src.stat().st_size != st.st_size:
                        raise VideoError("BUSY", "Tệp đang được chép vào. Hãy chạy lại khi chép xong.")
                kept = Path(old["kept"]) if old and old.get("kept") else None  # làm xong lượt trước nhưng Drive không nhận
                ours = old is not None and dst.is_file() and dst.stat().st_size in (old["size"], old.get("was"))
                if ours and old["mark"] == mark and not kept:
                    total.skipped += 1
                    emit("skipped", target=str(dst))
                    continue
                if not ours and dst.exists():
                    dst = free_name(dst)
                emit("start")
                step = lambda step, emit=emit: emit("progress", **step)  # noqa: E731
                if kept and there and old["mark"] == mark and kept.is_file() and kept.stat().st_size == old["size"]:
                    emit("plan", action=old["action"], why=old["why"])
                    try:
                        placed = _upload(kept, dst, ours, there, step, runner)
                    except NotDelivered as e:
                        e.message += _kept_note(kept)
                        raise
                    res = Result(old["action"], old["why"], None, old["seconds"], st.st_size, old["size"], placed)
                else:
                    try:
                        res = process_file(src, dst, profile, encoders, work, runner, replace=ours, on_progress=step,
                                           on_plan=lambda action, why, emit=emit: emit("plan", action=action, why=why))
                    except NotDelivered as e:
                        if e.kept and e.result:
                            if kept:
                                _drop_kept(kept)
                            seen[name] = {"mark": mark, "out": outs[name], "size": e.result.after, "kept": str(e.kept),
                                          "action": e.result.action, "why": e.result.why, "seconds": e.result.seconds,
                                          "was": old["size"] if ours and not kept else (old or {}).get("was")}
                            _write_book(book, seen)
                        raise
                if kept:
                    _drop_kept(kept)
                seen[name] = {"mark": mark, "out": res.target.relative_to(target).as_posix(), "size": res.after}
                _write_book(book, seen)
                total.done += 1
                emit("done", action=res.action, why=res.why, encoder=res.encoder, seconds=res.seconds, before=res.before,
                     after=res.after, target=str(res.target))
            except VideoError as e:
                if e.code == "NO_FFMPEG":
                    raise
                total.failed += 1
                emit("failed", code=e.code, message=e.message, detail=e.detail)
            except ft.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — một tệp lỗi lạ không làm hỏng cả lượt
                total.failed += 1
                where = (origin or there) if isinstance(e, OSError) else ""
                emit("failed", code="DRIVE" if where else "UNKNOWN", detail=f"{type(e).__name__}: {e}",
                     message=f"{where} không phản hồi. Hãy kiểm tra mạng và {where} rồi chạy lại." if where
                     else "Có lỗi ngoài dự kiến.")
    finally:
        try:
            work.rmdir()  # chỉ xoá được khi trống
        except OSError:
            pass
    return total

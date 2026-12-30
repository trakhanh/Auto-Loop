"""Đọc thông tin media bằng ffprobe (có cache trong bộ nhớ)."""
from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction

from . import ffmpeg_tools as ft

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")  # HLG, PQ


@dataclass
class MediaInfo:
    path: str
    duration: float = 0.0
    has_video: bool = False
    width: int = 0
    height: int = 0
    fps: Fraction = Fraction(0)
    nb_frames: int | None = None
    has_audio: bool = False
    is_image: bool = False  # ảnh tĩnh: thời lượng lấy từ cài đặt, không từ file
    error: str | None = None
    retry: bool = False  # lỗi do không chạy được ffprobe (thiếu file / quá giờ): đừng ghi nhớ, lần sau thử lại
    # hệ màu ghi trong file ("" = không ghi) — clip HD không ghi thì coi là bt709, không để ffmpeg tự đổi
    color_space: str = ""
    color_primaries: str = ""
    color_transfer: str = ""
    color_range: str = ""
    # điểm ảnh không vuông (DV, HDV): width / height ở trên đã quy về điểm ảnh vuông = hình thật người xem thấy; khung
    # trong file là cỡ khác → phải co giãn (video_build.square_chain), không chép nguyên được
    square: bool = True
    # codec hình của luồng video đầu (codec_name của ffprobe: "h264", "hevc", "vp9", "av1"…; "" = chưa biết)
    vcodec: str = ""

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def hdr(self) -> bool:
        """Clip HDR (HLG — điện thoại quay mặc định, hoặc PQ / HDR10): phải chuyển sang SDR, nếu không hình xỉn, tối."""
        return self.color_transfer in HDR_TRANSFERS

    @property
    def wide_gamut(self) -> bool:
        """Gam màu rộng bt2020 (HDR hoặc SDR 10-bit): phải đổi gam màu sang bt709."""
        return self.hdr or self.color_primaries == "bt2020"

    def fps_text(self) -> str:
        if not self.fps:
            return "?"
        f = float(self.fps)
        return f"{f:.3f}".rstrip("0").rstrip(".")


_cache: dict[tuple, MediaInfo] = {}
_lock = threading.Lock()


def _key(path: str) -> tuple:
    st = os.stat(path)
    return (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)


def cold_keys(paths) -> dict[tuple, str]:
    """Các file chưa có trong bộ nhớ đệm probe (key → path). File không tồn tại không tính: probe() trả lỗi ngay."""
    keyed: list[tuple[tuple, str]] = []
    for p in paths:
        try:
            keyed.append((_key(p), p))
        except OSError:
            continue
    if not keyed:
        return {}
    with _lock:
        return {k: p for k, p in keyed if k not in _cache}


def _parse_rate(text: str | None) -> Fraction:
    if not text or text in ("0/0", "0"):
        return Fraction(0)
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return Fraction(0)


def probe(path: str) -> MediaInfo:
    try:
        key = _key(path)
    except OSError:
        return MediaInfo(path=path, error="Không tìm thấy file")
    with _lock:
        if key in _cache:
            return _cache[key]
    info = _probe_uncached(path)
    if info.ok or not info.retry:  # file hỏng cũng ghi nhớ (theo đường dẫn + cỡ + giờ sửa): không chạy ffprobe lại mỗi lần
        with _lock:
            _cache[key] = info
    return info


def _rotation(stream: dict) -> int:
    """Góc xoay hiển thị (0/90/180/270) từ side data (Display Matrix) hoặc thẻ rotate kiểu cũ."""
    rot = 0.0
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            try:
                rot = float(sd["rotation"])
            except (TypeError, ValueError):
                pass
    tag = (stream.get("tags") or {}).get("rotate")
    if not rot and tag:
        try:
            rot = float(tag)
        except (TypeError, ValueError):
            pass
    return int(round(rot)) % 360


SAR_TOL = 0.02  # tỉ lệ điểm ảnh lệch dưới 2 % là do làm tròn lúc xuất (vd 3413:3412): coi như vuông


def _square_size(width: int, height: int, sar: str) -> tuple[int, int] | None:
    """Cỡ khung khi quy về điểm ảnh vuông (chỉ phóng ra, không bỏ điểm ảnh nào); None = điểm ảnh đã vuông."""
    r = float(_parse_rate(sar.replace(":", "/")))
    if r <= 0 or abs(r - 1) < SAR_TOL:
        return None
    return (round(width * r / 2) * 2, height) if r > 1 else (width, round(height / r / 2) * 2)


def _probe_uncached(path: str) -> MediaInfo:
    info = MediaInfo(path=path, is_image=os.path.splitext(path)[1].lower() in IMAGE_EXTS)
    try:
        r = ft.run([ft.ffprobe(), "-v", "error", "-print_format", "json",
                    "-show_format", "-show_streams", path], timeout=60)
    except Exception as e:  # noqa: BLE001
        info.error, info.retry = str(e), True
        return info
    if r.returncode != 0:
        info.error = (r.stderr.strip().splitlines() or ["ffprobe lỗi"])[-1]
        return info
    data = json.loads(r.stdout or "{}")
    fmt_dur = float(data.get("format", {}).get("duration", 0) or 0)
    v_dur = 0.0
    for s in data.get("streams", []):
        kind = s.get("codec_type")
        disposition = s.get("disposition", {})
        if kind == "video" and not info.has_video and not disposition.get("attached_pic"):
            info.has_video = True
            info.width = int(s.get("width", 0))
            info.height = int(s.get("height", 0))
            size = None if info.is_image else _square_size(info.width, info.height,
                                                           str(s.get("sample_aspect_ratio") or ""))
            if size:  # quy về điểm ảnh vuông trước khi xoay (ffmpeg xoay cả khung lẫn tỉ lệ điểm ảnh)
                info.width, info.height, info.square = *size, False
            info.vcodec = str(s.get("codec_name", "") or "").lower()
            for f in ("color_space", "color_primaries", "color_transfer", "color_range"):
                val = str(s.get(f, "") or "")
                setattr(info, f, "" if val in ("unknown", "unspecified", "reserved") else val)
            if _rotation(s) in (90, 270):  # ffmpeg tự xoay khi giải mã → kích thước hiển thị đổi chiều
                info.width, info.height = info.height, info.width
            fps = _parse_rate(s.get("avg_frame_rate"))
            if not fps or fps > 240:
                fps = _parse_rate(s.get("r_frame_rate"))
            info.fps = fps
            if s.get("nb_frames", "").isdigit():
                info.nb_frames = int(s["nb_frames"])
            v_dur = float(s.get("duration", 0) or 0)
        elif kind == "audio" and not info.has_audio:
            info.has_audio = True
    info.duration = v_dur or fmt_dur
    if info.is_image:
        info.duration, info.nb_frames, info.fps, info.has_audio = 0.0, None, Fraction(0), False
        if not info.has_video:
            info.error = "Không đọc được ảnh"
        return info
    if info.duration <= 0:
        info.error = "Không đọc được thời lượng"
    return info


def probe_many(paths: list[str]) -> list[MediaInfo]:
    if not paths:
        return []
    cold = list(cold_keys(paths).values())
    if len(cold) >= 2:
        with ThreadPoolExecutor(max_workers=min(8, len(cold))) as ex:
            list(ex.map(probe, cold))
    return [probe(p) for p in paths]


def frames_at(info: MediaInfo, fps: Fraction, image_duration: float = 8.0, speed: float = 1.0) -> int:
    """Số frame của clip khi chuẩn hoá về `fps` (ảnh tĩnh: theo `image_duration`). `speed`: phát nhanh / chậm."""
    if info.is_image:
        return max(2, round(image_duration * fps))
    if speed != 1.0:
        return max(1, round(info.duration / speed * fps))
    by_dur = max(1, round(info.duration * fps))
    # nb_frames bỏ qua edit list của MP4 (clip cắt bằng -ss -c copy / LosslessCut: ghi 240 nhưng chỉ giải mã ra 195)
    # → lệch quá 1 frame thì tin thời lượng (thời lượng có tính edit list), không thì tpad đóng băng mỗi vòng lặp
    if info.nb_frames and info.fps == fps and abs(info.nb_frames - by_dur) <= 1:
        return max(1, info.nb_frames)
    return by_dur

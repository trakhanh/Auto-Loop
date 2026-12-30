"""Trang "Cắt video": chia video thành nhiều đoạn + xuất ảnh từ video (FFmpeg đi kèm).

Xem docs/superpowers/specs/2026-11-20-chia-video-xuat-khung-design.md. Phần này không dùng Qt: đọc thời gian gõ tay,
tính danh sách đoạn (5 cách), kích thước + filter đổi tỉ lệ, tham số FFmpeg, đặt tên không ghi đè, chạy thật."""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from . import encoders
from . import hwdec as hwdec_mod  # tham số các hàm dưới cũng tên "hwdec"
from . import speed as speed_mod
from .probe import MediaInfo
from .video_build import fit_chain, square_chain

EPS = 1e-6
MIN_PIECE = 1.0  # đoạn ngắn hơn 1 giây thì bỏ (hoặc nhập vào đoạn trước)


# ---------- thời gian gõ tay ----------
def parse_time(text: str) -> float:
    """"00:01:15" / "1:15" / "75" / "00:01:15.5" (cả "75,5") → giây. Sai → ValueError (câu tiếng Việt)."""
    t = (text or "").strip()
    m = re.fullmatch(r"(\d+)(?::(\d+))?(?::(\d+))?(?:[.,](\d+))?", t)
    if not m:
        raise ValueError(f"Thời gian «{t}» sai")
    parts = [int(g) for g in m.groups()[:3] if g is not None]
    frac = float("0." + m.group(4)) if m.group(4) else 0.0
    if len(parts) == 3:
        h, mi, s = parts
        if mi >= 60 or s >= 60:
            raise ValueError(f"Thời gian «{t}» sai")
        return h * 3600 + mi * 60 + s + frac
    if len(parts) == 2:
        mi, s = parts
        if s >= 60:
            raise ValueError(f"Thời gian «{t}» sai")
        return mi * 60 + s + frac
    return parts[0] + frac


def _items(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,;\n]+", text or "") if x.strip()]


def parse_marks(text: str) -> list[float]:
    """"00:01:15, 00:05:30" (phẩy / chấm phẩy / xuống dòng) → [75, 330]. Ô trống → []."""
    out = []
    for item in _items(text):
        try:
            out.append(parse_time(item))
        except ValueError:
            raise ValueError(f"Mốc «{item}» sai") from None
    return out


def parse_ranges(text: str) -> list[tuple[float, float]]:
    """"00:01:10-00:01:45, 5:00 – 5:30" → [(70, 105), (300, 330)]. Đầu ≥ cuối hoặc gõ sai → ValueError."""
    out = []
    for item in _items(text):
        ab = re.split(r"\s*[-–—]\s*", item)
        if len(ab) != 2:
            raise ValueError(f"Khoảng «{item}» sai — gõ dạng 00:01:10-00:01:45")
        try:
            a, b = parse_time(ab[0]), parse_time(ab[1])
        except ValueError:
            raise ValueError(f"Khoảng «{item}» sai") from None
        if a >= b:
            raise ValueError(f"Khoảng «{item}» sai: đầu phải trước cuối")
        out.append((a, b))
    return out


def fmt_time(sec: float) -> str:
    s = max(0, int(sec + EPS))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


# ---------- danh sách đoạn ----------
@dataclass
class Segment:
    start: float
    dur: float


SPLIT_MODES = ("parts", "fixed", "random", "marks", "ranges")


@dataclass
class SplitSettings:
    mode: str = "fixed"
    parts: int = 2
    fixed: float = 30.0
    rmin: float = 10.0
    rmax: float = 45.0
    marks: str = ""
    ranges: str = ""
    exact: bool = True
    aspect: str = "keep"
    fit: str = "blur"
    per_video: bool = True
    open_after: bool = False


def _even(duration: float, n: int) -> list[Segment]:
    step = duration / n
    return [Segment(i * step, step) for i in range(n)]


def _random(duration: float, rmin: float, rmax: float, rng: random.Random) -> list[Segment]:
    """Mỗi đoạn dài ngẫu nhiên trong [rmin, rmax], phủ kín video. Chọn trước số đoạn k sao cho chia được (k × rmin ≤
    thời lượng ≤ k × rmax), rồi rải phần dư ngẫu nhiên (mỗi đoạn thêm tối đa rmax − rmin) — tham lam từng đoạn hay
    để lại đoạn cuối quá ngắn khi khoảng hẹp (vd 20–30 giây). Không có k nào hợp lệ → cách tham lam cũ."""
    kmin = max(1, math.ceil(duration / rmax - EPS))
    kmax = math.floor(duration / rmin + EPS)
    if kmin <= kmax:
        k = rng.randint(kmin, kmax)
        rest, cap = duration - k * rmin, rmax - rmin
        extra = _spread(rest, k, cap, rng)
        out, t = [], 0.0
        for e in extra:
            out.append(Segment(t, rmin + e))
            t += rmin + e
        out[-1].dur = duration - out[-1].start  # khử sai số cộng dồn
        return out
    return _greedy(duration, rmin, rmax, rng)


def _spread(total: float, k: int, cap: float, rng: random.Random) -> list[float]:
    """k số ngẫu nhiên ≥ 0, mỗi số ≤ cap, tổng = total (giả định total ≤ k × cap)."""
    if total <= EPS:
        return [0.0] * k
    w = [rng.random() + 1e-9 for _ in range(k)]
    out = [0.0] * k
    free = list(range(k))
    left = total
    while left > EPS and free:
        sw = sum(w[i] for i in free)
        over = []
        for i in free:
            out[i] += left * w[i] / sw
        left = 0.0
        for i in free:
            if out[i] > cap:
                left += out[i] - cap
                out[i] = cap
                over.append(i)
        free = [i for i in free if i not in over]
    return out


def _greedy(duration: float, rmin: float, rmax: float, rng: random.Random) -> list[Segment]:
    out: list[Segment] = []
    t = 0.0
    while duration - t > EPS:
        rest = duration - t
        if rest <= rmax:
            d = rest
        else:
            hi = min(rmax, rest - rmin)  # phần còn lại sau đoạn này vẫn ≥ ngắn nhất
            if hi >= rmin:
                d = rng.uniform(rmin, hi)
            else:  # không chia được cho đủ dài: đoạn dài nhất, phần dư giữ riêng
                d = rmax
                if rest - d < MIN_PIECE:
                    d = rest
        out.append(Segment(t, d))
        t += d
    return out


def plan_segments(duration: float, s: SplitSettings, rng: random.Random | None = None) -> tuple[list[Segment], str]:
    """Danh sách đoạn cho một video + ghi chú (vàng) nếu app phải bỏ / đổi gì. Cài đặt sai → ValueError."""
    note = ""
    if duration <= EPS:
        raise ValueError("Video không có thời lượng")
    if s.mode == "parts":
        n = max(1, int(s.parts))
        if duration / n < MIN_PIECE:
            n = max(1, int(duration))
            note = f"Video dài {fmt_time(duration)} — chia tối đa {n} phần"
        return _even(duration, n), note
    if s.mode == "fixed":
        if s.fixed < MIN_PIECE:
            raise ValueError("Độ dài mỗi đoạn phải từ 1 giây")
        out = []
        t = 0.0
        while duration - t > EPS:
            d = min(s.fixed, duration - t)
            if d < MIN_PIECE and out:
                break
            out.append(Segment(t, d))
            t += d
        return out, note
    if s.mode == "random":
        if s.rmin < MIN_PIECE:
            raise ValueError("Đoạn ngắn nhất phải từ 1 giây")
        if s.rmin > s.rmax:
            raise ValueError("Khoảng ngẫu nhiên sai: số đầu phải nhỏ hơn số sau")
        return _random(duration, s.rmin, s.rmax, rng or random.Random()), note
    if s.mode == "marks":
        marks = parse_marks(s.marks)
        if not marks:
            raise ValueError("Chưa nhập mốc nào")
        outside = [m for m in marks if m <= EPS or m >= duration - EPS]
        cuts = sorted({round(m, 3) for m in marks if m not in outside})
        if outside:
            note = "Bỏ mốc ngoài video: " + ", ".join(fmt_time(m) for m in outside)
        edges = [0.0, *cuts, duration]
        return [Segment(a, b - a) for a, b in zip(edges, edges[1:])], note
    if s.mode == "ranges":
        ranges = parse_ranges(s.ranges)
        if not ranges:
            raise ValueError("Chưa nhập khoảng nào")
        out, skipped = [], []
        for a, b in ranges:
            if a >= duration - EPS:
                skipped.append(a)
                continue
            out.append(Segment(a, min(b, duration) - a))
        if not out:
            raise ValueError("Mọi khoảng đều nằm ngoài video")
        if skipped:
            note = "Bỏ khoảng ngoài video: " + ", ".join(fmt_time(a) for a in skipped)
        return out, note
    raise ValueError(f"Cách cắt không rõ: {s.mode}")


# ---------- kích thước + đổi tỉ lệ khung ----------
ASPECTS = ("keep", "9:16", "16:9", "1:1", "4:5")
FITS = ("letterbox", "blur", "crop", "crop_l", "crop_r")  # cách lấp khung — cùng tên với video_build.fit_chain
_RATIOS = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5)}


def _ev(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def out_size(w: int, h: int, aspect: str) -> tuple[int, int]:
    """Kích thước ra. 9:16 / 16:9: cạnh dài = cạnh dài nguồn; 1:1 / 4:5: cạnh dài = cạnh ngắn nguồn (không phóng
    to quá nguồn). Luôn số chẵn (H.264 yêu cầu)."""
    if aspect not in _RATIOS:
        return w, h
    rw, rh = _RATIOS[aspect]
    long = max(w, h) if aspect in ("9:16", "16:9") else min(w, h)
    if rw >= rh:
        return _ev(long), _ev(long * rh / rw)
    return _ev(long * rw / rh), _ev(long)


def normalize_fit(v: str) -> str:
    """Giá trị cũ "black" → "letterbox"; giá trị lạ → "blur"."""
    if v == "black":
        return "letterbox"
    return v if v in FITS else "blur"


def aspect_filter(w: int, h: int, aspect: str, fit: str) -> str:
    """Chuỗi -vf đổi tỉ lệ: nền mờ / viền đen / cắt. "" = giữ nguyên."""
    if aspect not in _RATIOS:
        return ""
    W, H = out_size(w, h, aspect)  # noqa: N806
    return fit_chain(normalize_fit(fit), W, H)


def speed_plan(encoder: str) -> tuple[str, int]:
    """(nên thử giải mã bằng gì, mấy đoạn cùng lúc) theo encoder đã dò. Khi card mã hoá, CPU giải mã là phần chậm
    nhất: NVIDIA → CUDA, AMD / Intel → D3D11 (hwdec.candidate) + nhiều đoạn song song — đo trên 1080p: nhanh gấp ~2
    lần. Không có card mã hoá → CPU. Trang Cắt video thử thật từng video (hwdec.choose) trước khi dùng."""
    return hwdec_mod.candidate(encoder), encoders.parallel_jobs(encoder)


def split_args(src: str, seg: Segment, out: Path, info: MediaInfo, s: SplitSettings, encoder: str,
               hwdec: str = "") -> list[str]:
    """Tham số FFmpeg cắt một đoạn (không gồm tên chương trình). Nhanh = chép nguyên (-c copy), bỏ qua đổi tỉ lệ.
    `hwdec` (vd "cuda"): giải mã bằng card đồ hoạ — chỉ khi mã hoá lại."""
    # đoạn đầu: không tua (-ss 0 làm hỏng đoạn đầu của file .flv — mất hình / thiếu giây)
    seek = ["-ss", f"{seg.start:.3f}"] if seg.start > EPS else []
    head = [*seek, "-i", src, "-t", f"{seg.dur:.3f}", "-map", "0:v:0", "-map", "0:a?"]
    if not s.exact:
        return [*head, "-c", "copy", "-avoid_negative_ts", "make_zero", str(out)]
    if hwdec:
        head = [*hwdec_mod.args(hwdec), *head]  # khung giải mã tự chép về RAM cho bộ lọc / encoder
    flt = aspect_filter(info.width, info.height, s.aspect, s.fit)
    if flt:
        flt = square_chain(info) + flt
    elif info.width % 2 or info.height % 2 or not info.square:
        # H.264 4:2:0 không nhận cạnh lẻ (quay màn hình, clip đã cắt; điểm ảnh không vuông: không biết cạnh gốc)
        flt = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    return [*head, *_encode_tail(info, flt, encoder, out)]


def _encode_tail(info: MediaInfo, flt: str, encoder: str, out: Path) -> list[str]:
    """Phần mã hoá chung của cắt đoạn và đổi tỉ lệ: -vf, encoder, âm thanh AAC, đích."""
    gop = max(1, round(float(info.fps or 30) * 2))
    enc = encoders.encoder_args(encoder, "high", gop)
    if encoder == "libx264":  # máy không có card: "slow" của bản xuất dài chậm ~7 lần, clip ngắn up mạng không cần
        enc[enc.index("-preset") + 1] = "veryfast"
    return [*(["-vf", flt] if flt else []), *enc,
            "-pix_fmt", encoders.pix_fmt(encoder), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(out)]


# ---------- đổi tỉ lệ hàng loạt (cả video, không cắt đoạn) ----------
REFRAME_ASPECTS = ("9:16", "1:1", "4:5", "16:9")
REFRAME_SIZES = ("1080", "720", "source")


@dataclass
class ReframeSettings:
    aspect: str = "1:1"
    size: str = "1080"
    fit: str = "blur"
    open_after: bool = False


def reframe_size(w: int, h: int, aspect: str, size: str) -> tuple[int, int]:
    """Cỡ khung ra. "source" = theo cạnh của clip gốc (out_size); còn lại cạnh ngắn = 1080 / 720."""
    if size == "source":
        return out_size(w, h, aspect)
    return encoders.frame_size(aspect, size)


def reframe_mode(info: MediaInfo, s: ReframeSettings) -> str:
    """"copy" khi clip đã đúng cỡ khung ra VÀ là H.264 (chép nguyên, không mã hoá lại), ngược lại "encode". Điểm
    ảnh không vuông thì khung trong file chưa phải cỡ đó → mã hoá lại.
    Codec khác (HEVC, VP9, AV1…) hoặc chưa biết ("") thì mã hoá lại: cả loạt 500 file ra cùng một kiểu, mở được
    trong Premiere."""
    same = reframe_size(info.width, info.height, s.aspect, s.size) == (info.width, info.height)
    return "copy" if same and info.square and getattr(info, "vcodec", "") == "h264" else "encode"


def reframe_suffix(aspect: str) -> str:
    return aspect.replace(":", "x")


def reframe_dir(folder: Path, src: str, root: str | None) -> Path:
    """Thư mục ra. Có `root` (thêm cả thư mục): giữ nguyên cây con <thư mục>/<tên root>/<đường con>."""
    folder = Path(folder)
    if root is None:
        return folder
    try:
        rel = Path(src).parent.relative_to(root)
    except ValueError:  # clip nằm ngoài root: gom vào thư mục root
        rel = Path()
    return folder / Path(root).name / rel


def unique_file(d: Path, stem: str, ext: str) -> Path:
    """<stem>.<ext>; đã có thì "<stem> (2).<ext>", (3)… — không bao giờ ghi đè."""
    d = Path(d)
    k = 1
    while True:
        cand = d / (f"{stem}.{ext}" if k == 1 else f"{stem} ({k}).{ext}")
        if not cand.exists():
            return cand
        k += 1


def reframe_args(src: str, info: MediaInfo, s: ReframeSettings, out: Path, encoder: str,
                 hwdec: str = "", mode: str = "encode") -> list[str]:
    """Tham số FFmpeg đổi tỉ lệ cả video. copy: chép nguyên vào .mp4; encode: mã hoá lại theo fit_chain."""
    maps = ["-map", "0:v:0", "-map", "0:a?"]
    if mode == "copy":
        return ["-i", src, *maps, "-c", "copy", "-movflags", "+faststart", str(out)]
    W, H = reframe_size(info.width, info.height, s.aspect, s.size)  # noqa: N806
    head = [*(hwdec_mod.args(hwdec) if hwdec else []), "-i", src, *maps]
    return [*head, *_encode_tail(info, square_chain(info) + fit_chain(normalize_fit(s.fit), W, H), encoder, out)]


# ---------- đổi tốc độ hàng loạt (cả video) ----------
@dataclass
class SpeedSettings:
    speed: float = 2.0
    mute: bool = False  # True = bỏ tiếng; False = tiếng nhanh / chậm theo hình, giữ cao độ giọng
    open_after: bool = False


def speed_args(src: str, info: MediaInfo, s: SpeedSettings, out: Path, encoder: str, hwdec: str = "") -> list[str]:
    """Tham số FFmpeg đổi tốc độ cả video: giữ cỡ khung và số khung hình / giây của video gốc."""
    fps = info.fps or 30
    # khung lấy lại theo fps gốc ngay sau khi đổi mốc thời gian: nhanh thì bớt khung, chậm thì lặp khung
    flt = f"setpts=PTS/{s.speed:g},fps={Fraction(fps).numerator}/{Fraction(fps).denominator}"
    if info.width % 2 or info.height % 2 or not info.square:  # H.264 không nhận cạnh lẻ (như split_args)
        flt += ",scale=trunc(iw/2)*2:trunc(ih/2)*2"
    head = [*(hwdec_mod.args(hwdec) if hwdec else []), "-i", src, "-map", "0:v:0"]
    if info.has_audio and not s.mute:
        # tiếng bắt đầu trễ hơn hình: chèn im lặng ở đầu trước khi đổi tốc độ để khỏi lệch
        head += ["-map", "0:a?", "-af", "aresample=async=1:first_pts=0," + speed_mod.tempo(s.speed).rstrip(",")]
    return [*head, *_encode_tail(info, flt, encoder, out)]


# ---------- xuất ảnh ----------
FRAME_MODES = ("count", "every_sec", "every_n", "scene")


@dataclass
class FrameSettings:
    mode: str = "count"
    count: int = 100
    every_sec: float = 5.0
    every_n: int = 150
    scene: int = 10
    fmt: str = "jpg"
    per_video: bool = True
    open_after: bool = False


def scene_threshold(pct: int) -> float:
    """% thay đổi giữa hai khung → ngưỡng điểm đổi cảnh của FFmpeg (10 % → 0,10). Số nhỏ = nhiều ảnh."""
    return max(1, min(100, int(pct))) / 100


def frame_args(src: str, info: MediaInfo, s: FrameSettings, pattern: Path, hwdec: str = "") -> list[str]:
    """Tham số FFmpeg xuất ảnh ra `pattern` (vd …/tên_%04d.jpg)."""
    d = max(info.duration, 0.001)
    pre: list[str] = []
    post: list[str] = []
    if s.mode == "count":
        n = max(1, int(s.count))
        # ảnh thứ k = khung đầu tiên từ mốc t0 + k × bước (giữa từng khoảng đều nhau). Chọn theo mốc tuyệt đối:
        # bộ lọc fps hay rơi mất ảnh cuối ở video ngắn, còn "cách ảnh trước ≥ bước" thì trôi dần.
        t0, step = f"{d / (2 * n):.4f}".rstrip("0").rstrip("."), f"{d / n:.6f}".rstrip("0").rstrip(".")
        flt = ("select=gte(t\\," + t0 + ")*(isnan(prev_selected_t)+gt(floor((t-" + t0 + ")/" + step
               + ")\\,floor((prev_selected_t-" + t0 + ")/" + step + ")))")
        post = ["-fps_mode", "vfr", "-frames:v", str(n)]
    elif s.mode == "every_sec":
        flt = f"fps=1/{max(0.01, float(s.every_sec)):g}"
    elif s.mode == "every_n":
        flt = "select=not(mod(n\\," + f"{max(1, int(s.every_n))}))"
        post = ["-fps_mode", "vfr"]
    else:
        flt = "select=eq(n\\,0)+gt(scene\\," + f"{scene_threshold(s.scene):g})"
        post = ["-fps_mode", "vfr"]
    if square_chain(info):  # điểm ảnh không vuông: ảnh ra đúng hình thật, không bị bóp ngang
        flt += "," + square_chain(info).rstrip(",")
    q = ["-q:v", "2"] if s.fmt == "jpg" else []
    return [*hwdec_mod.args(hwdec), *pre, "-i", src, "-map", "0:v:0", "-vf", flt, *post, *q, str(pattern)]


def frame_estimate(info: MediaInfo, s: FrameSettings) -> int | None:
    """Số ảnh dự kiến (đổi cảnh: không biết trước → None)."""
    if s.mode == "count":
        return max(1, int(s.count))
    if s.mode == "every_sec":
        return max(1, int(info.duration / max(0.01, s.every_sec) + EPS))
    if s.mode == "every_n":
        frames = info.nb_frames or info.duration * float(info.fps or 30)
        return max(1, int(frames / max(1, s.every_n) + EPS))
    return None


# ---------- đặt tên, không ghi đè ----------
def out_dir(folder: Path, src: str, per_video: bool) -> Path:
    """Thư mục ra. Thư mục riêng mỗi video: <thư mục>/<tên gốc>, đã có file thì "<tên gốc> (2)", (3)…"""
    folder = Path(folder)
    if not per_video:
        return folder
    stem = Path(src).stem
    k = 1
    while True:
        cand = folder / (stem if k == 1 else f"{stem} ({k})")
        if not cand.exists() or (cand.is_dir() and not any(cand.iterdir())):
            return cand
        k += 1


def unique_stem(folder: Path, stem: str, ext: str) -> str:
    """Tên gốc cho các file "<stem>_01.<ext>"…; đã có file cùng kiểu trong thư mục → "<stem> (2)"…"""
    folder = Path(folder)
    k = 1
    while True:
        cand = stem if k == 1 else f"{stem} ({k})"
        if not own_files(folder, cand, ext):
            return cand
        k += 1


def digits(n: int, minimum: int) -> int:
    return max(minimum, len(str(max(0, int(n)))))


def own_files(folder: Path, stem: str, ext: str) -> list[Path]:
    """Các file "<stem>_<số>.<ext>" trong thư mục (đúng tên gốc này, không lẫn video khác)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    pat = re.compile(re.escape(stem) + r"_\d+\." + re.escape(ext) + r"$", re.IGNORECASE)
    return sorted(p for p in folder.iterdir() if pat.match(p.name))


# ---------- chạy thật ----------
@dataclass
class RunResult:
    files: list[Path]
    errors: list[str]
    folder: Path
    total: int | None = None  # số đoạn dự định (xuất ảnh: None)
    mode: str = ""  # đổi tỉ lệ: "copy" (chép nguyên) hay "encode" (mã hoá lại)


def _out_seconds(block: dict) -> float | None:
    raw = block.get("out_time_us") or block.get("out_time_ms") or ""
    try:
        return int(raw) / 1e6  # cả hai trường đều là micro giây
    except ValueError:
        return None


_GENERIC = ("Conversion failed", "Terminating thread", "Task finished", "Nothing was written", "ffmpeg lỗi (mã")


def _last_line(err: Exception) -> str:
    """Dòng lỗi có ích nhất của FFmpeg (bỏ các dòng chung chung như "Conversion failed!")."""
    lines = [x.strip() for x in str(err).strip().splitlines() if x.strip()]
    useful = [x for x in lines if not any(g in x for g in _GENERIC)]
    for x in reversed(useful):
        if any(k in x for k in ("Error", "Invalid", "No such", "Could not", "not divisible", "Permission")):
            return x
    return useful[-1] if useful else (lines[-1] if lines else "lỗi không rõ")


def _place(folder: Path, src: str, per_video: bool, ext: str, reuse: tuple[Path, str] | None) -> tuple[Path, str]:
    """(thư mục, tên gốc) cho lượt chạy. `reuse` (chỗ của lượt bị Dừng, file của lượt đó đã được dọn) chỉ dùng lại khi
    ở đó không còn file cùng tên gốc + cùng kiểu — tức không có kết quả của lượt khác → không bao giờ ghi đè."""
    if reuse:
        d, stem = Path(reuse[0]), reuse[1]
        if stem and not own_files(d, stem, ext):
            return d, stem
    d = out_dir(folder, src, per_video)
    return d, unique_stem(d, Path(src).stem, ext)


def split_video(runner, src: str, info: MediaInfo, s: SplitSettings, folder: Path, encoder: str,
                segments: list[Segment], on_progress=None, on_file=None,
                reuse: tuple[Path, str] | None = None, hwdec: str = "", jobs: int = 1) -> RunResult:
    """Cắt `segments` của một video ra <thư mục>/<tên gốc>_01.mp4…; đoạn lỗi ghi vào errors rồi chạy tiếp.
    `reuse` = (thư mục, tên gốc) của lượt bị Dừng trước đó (đã dọn): ghi lại đúng chỗ đó nếu không đụng file khác.
    `jobs` đoạn chạy cùng lúc; `hwdec` giải mã bằng card — card lỗi với video này thì tự chạy lại bằng CPU.
    Bị Dừng → xoá các file đang ghi dở, ném CancelledError có thuộc tính `files` (các đoạn đã xong)."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from .ffmpeg_tools import CancelledError, FFmpegError
    ext = ".mp4" if s.exact else (Path(src).suffix.lower() or ".mp4")
    d, stem = _place(folder, src, s.per_video, ext[1:], reuse)
    d.mkdir(parents=True, exist_ok=True)
    n = len(segments)
    nd = digits(n, 2)
    total = sum(x.dur for x in segments) or 1.0
    lock = threading.Lock()
    got = [0.0] * n  # giây đã cắt của từng đoạn (tiến độ chung = tổng / tổng thời lượng)
    ok: dict[int, Path] = {}
    errs: dict[int, str] = {}
    hw = {"on": bool(hwdec) and s.exact}

    def report(text: str) -> None:
        if on_progress:
            on_progress(min(1.0, sum(got) / total), text)

    # cổng chạy: bình thường nhiều đoạn cùng lúc; sau khi card từ chối phiên ("serial") thì mỗi lúc một đoạn
    gate = threading.Condition()
    gate_state = {"serial": False, "active": 0, "excl": False}

    def run(args: list[str], prog) -> None:
        with gate:
            while gate_state["excl"] or (gate_state["serial"] and gate_state["active"] > 0):
                gate.wait()
            gate_state["active"] += 1
            gate_state["excl"] = gate_state["serial"]
        try:
            runner.ffmpeg(args, on_progress=prog)
        finally:
            with gate:
                gate_state["active"] -= 1
                gate_state["excl"] = False
                gate.notify_all()

    def one(i: int) -> None:
        seg = segments[i]
        text = f"đoạn {i + 1}/{n}"
        out = d / f"{stem}_{i + 1:0{nd}d}{ext}"
        with lock:
            report(text)

        def prog(block):
            t = _out_seconds(block)
            if t is not None:
                with lock:
                    got[i] = min(max(t, 0.0), seg.dur)
                    report(text)
        enc = encoder
        while True:
            use_hw = hw["on"]
            try:
                run(split_args(src, seg, out, info, s, enc, hwdec if use_hw else ""), prog)
            except CancelledError:
                out.unlink(missing_ok=True)
                raise
            except FFmpegError as e:
                out.unlink(missing_ok=True)
                with lock:
                    got[i] = 0.0
                if use_hw:  # card không giải mã được video này → CPU, cho cả các đoạn sau
                    hw["on"] = False
                    continue
                if encoders.is_hardware(enc) and not gate_state["serial"]:
                    # card từ chối thêm phiên mã hoá (AMD / card phổ thông giới hạn số phiên): từ giờ chạy lần lượt
                    with gate:
                        gate_state["serial"] = True
                    continue
                if encoders.is_hardware(enc):  # chạy một mình vẫn lỗi → card không làm được: mã hoá bằng CPU
                    enc = "libx264"
                    continue
                with lock:
                    errs[i] = f"Đoạn {i + 1}: {_last_line(e)}"
                    got[i] = seg.dur
                    report(text)
                return
            with lock:
                ok[i] = out
                got[i] = seg.dur
                report(text)
            if on_file:
                on_file(out)
            return

    cancelled: CancelledError | None = None
    with ThreadPoolExecutor(max(1, min(int(jobs), n or 1))) as ex:
        futs = [ex.submit(one, i) for i in range(n)]
        for f in futs:
            try:
                f.result()
            except CancelledError as e:
                cancelled = cancelled or e
                runner.cancel()  # dừng nốt các đoạn đang chạy cùng lúc
    files = [ok[i] for i in sorted(ok)]
    if cancelled is not None:
        cancelled.files, cancelled.folder, cancelled.stem, cancelled.total = files, d, stem, n
        raise cancelled
    if on_progress:
        on_progress(1.0, f"đoạn {n}/{n}")
    return RunResult(files, [errs[i] for i in sorted(errs)], d, n)


def extract_frames(runner, src: str, info: MediaInfo, s: FrameSettings, folder: Path,
                   on_progress=None, reuse: tuple[Path, str] | None = None, hwdec: str = "") -> RunResult:
    """Xuất ảnh ra <thư mục>/<tên gốc>_0001.jpg…; bị Dừng → CancelledError có `files` (ảnh đã ra)."""
    from .ffmpeg_tools import CancelledError, FFmpegError
    ext = "png" if s.fmt == "png" else "jpg"
    d, stem = _place(folder, src, s.per_video, ext, reuse)
    d.mkdir(parents=True, exist_ok=True)
    nd = digits(frame_estimate(info, s) or 9999, 4)
    # mẫu tên của FFmpeg: mọi "%" có sẵn trong đường dẫn (cả tên thư mục) phải viết thành "%%"
    pattern = Path(str(d / stem).replace("%", "%%") + f"_%0{nd}d.{ext}")
    total = max(info.duration, 0.001)

    def prog(block):
        t = _out_seconds(block)
        if t is not None and on_progress:
            on_progress(min(1.0, max(t, 0.0) / total), "")
    if on_progress:
        on_progress(0.0, "")
    errors: list[str] = []
    try:
        try:
            runner.ffmpeg(frame_args(src, info, s, pattern, hwdec), on_progress=prog)
        except FFmpegError:
            if not hwdec:
                raise
            for f in own_files(d, stem, ext):  # card không giải mã được → xoá ảnh dở, chạy lại bằng CPU
                f.unlink(missing_ok=True)
            runner.ffmpeg(frame_args(src, info, s, pattern), on_progress=prog)
    except CancelledError as e:
        e.files, e.folder, e.stem, e.total = own_files(d, stem, ext), d, stem, None
        raise
    except FFmpegError as e:
        errors.append(_last_line(e))
    files = own_files(d, stem, ext)
    if on_progress:
        on_progress(1.0, "")
    if not files and not errors:
        errors.append("Không lấy được ảnh nào")
    return RunResult(files, errors, d)


def reframe_video(runner, src: str, info: MediaInfo, s: ReframeSettings, folder: Path, encoder: str,
                  root: str | None = None, on_progress=None, hwdec: str = "") -> RunResult:
    """Đổi tỉ lệ cả một video ra <thư mục>/<tên gốc> <tỉ lệ>.mp4 (không ghi đè). Chép nguyên lỗi → mã hoá lại; card
    lỗi → CPU. Bị Dừng → xoá file dở, ném CancelledError có `files` rỗng."""
    return _whole_video(runner, src, f"{Path(src).stem} {reframe_suffix(s.aspect)}", info.duration, folder, encoder,
                        lambda out, enc, hw, mode: reframe_args(src, info, s, out, enc, hw, mode), root, on_progress,
                        hwdec, reframe_mode(info, s))


def speed_video(runner, src: str, info: MediaInfo, s: SpeedSettings, folder: Path, encoder: str,
                root: str | None = None, on_progress=None, hwdec: str = "") -> RunResult:
    """Đổi tốc độ cả một video ra <thư mục>/<tên gốc> <tốc độ>.mp4 (vd "a 2x.mp4"). Không ghi đè; Dừng và lỗi card như
    reframe_video."""
    s = replace(s, speed=speed_mod.clamp(s.speed))
    return _whole_video(runner, src, f"{Path(src).stem} {speed_mod.label(s.speed)}", info.duration / s.speed, folder,
                        encoder, lambda out, enc, hw, _mode: speed_args(src, info, s, out, enc, hw), root, on_progress,
                        hwdec, "encode")


def _whole_video(runner, src: str, stem: str, seconds: float, folder: Path, encoder: str, make_args, root: str | None,
                 on_progress, hwdec: str, mode: str) -> RunResult:
    """Một video vào → một file ra dài `seconds` giây. `make_args(out, encoder, hwdec, mode)` trả tham số FFmpeg."""
    from .ffmpeg_tools import CancelledError, FFmpegError
    d = reframe_dir(folder, src, root)
    d.mkdir(parents=True, exist_ok=True)
    out = unique_file(d, stem, "mp4")
    total = max(seconds, 0.001)

    def prog(block):
        t = _out_seconds(block)
        if t is not None and on_progress:
            on_progress(min(1.0, max(t, 0.0) / total), "")
    if on_progress:
        on_progress(0.0, "")
    enc, hw = encoder, hwdec
    err = ""
    while True:
        try:
            runner.ffmpeg(make_args(out, enc, hw, mode), on_progress=prog)
            break
        except CancelledError as e:
            out.unlink(missing_ok=True)
            e.files, e.folder, e.stem, e.total = [], d, stem, 1
            raise
        except FFmpegError as e:
            out.unlink(missing_ok=True)
            if mode == "copy":  # không chép nguyên được → mã hoá lại
                mode = "encode"
            elif hw:  # card không giải mã được → CPU
                hw = ""
            elif encoders.is_hardware(enc):  # card không mã hoá được → CPU
                enc = "libx264"
            else:
                err = _last_line(e)
                break
    if on_progress:
        on_progress(1.0, "")
    if err:
        return RunResult([], [err], d, 1, mode)
    return RunResult([out], [], d, 1, mode)

"""Tốc độ phát của clip (Ghép video: từng dòng; Cắt & đổi tỉ lệ: cả loạt). 1.0 = tốc độ gốc, 2.0 = nhanh gấp đôi.

Hình: đổi mốc thời gian của khung (setpts) rồi lấy khung theo fps xuất. Tiếng: atempo — nhanh / chậm mà giữ cao độ giọng.
Đoạn lấy (bỏ đầu / bỏ cuối) luôn tính theo giây của clip GỐC."""
from __future__ import annotations

import math

MIN, MAX = 0.5, 4.0
STEPS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)  # các mức hay dùng


def clamp(value) -> float:
    """Giá trị đọc từ file dự án / mẫu / ô nhập → tốc độ dùng được (sai kiểu, ≤ 0 → 1.0)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(v) or v <= 0:
        return 1.0
    return round(min(MAX, max(MIN, v)), 2)


def changed(value: float) -> bool:
    return abs(value - 1.0) > 1e-6


def parse(text: str) -> float | None:
    """"1.5x" / "1,5" → 1.5; ô trống, "—" hoặc gõ sai → None."""
    t = (text or "").strip().lower().rstrip("x×").strip().replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return clamp(v) if math.isfinite(v) and v > 0 else None


def label(value: float) -> str:
    return f"{value:g}x"


def play_length(duration: float, clip, min_keep: float = 0.5) -> float:
    """Một lần phát của clip video dài bao nhiêu giây trong video xuất: đoạn lấy (tối thiểu `min_keep` giây gốc) chia
    tốc độ. `duration`: thời lượng file gốc."""
    kept = max(min(min_keep, duration), duration - clip.trim_start - clip.trim_end)
    return kept / clamp(clip.speed)


def pts(value: float = 1.0) -> str:
    """Bộ lọc hình: đưa mốc thời gian về 0 và chia cho tốc độ."""
    return f"setpts=(PTS-STARTPTS)/{value:g}" if changed(value) else "setpts=PTS-STARTPTS"


def tempo(value: float = 1.0) -> str:
    """Bộ lọc tiếng (kết thúc bằng dấu phẩy, "" = tốc độ gốc). Trên 2x atempo bỏ hẳn mẫu thay vì trộn mềm → chia hai
    bậc bằng nhau cho êm tai."""
    if not changed(value):
        return ""
    if value > 2.0:
        return f"atempo={math.sqrt(value):.6f}," * 2
    return f"atempo={value:g},"

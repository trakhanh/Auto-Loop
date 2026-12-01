"""Khung xuất (thẻ Khung hình của trang Video): tỉ lệ + cỡ cạnh ngắn, dòng gợi ý theo clip gốc + nút "Theo clip gốc".

Lưu bằng khoá khung của encoders: tổ hợp trùng khoá cũ (1080p / vertical / square…) lưu bằng khoá cũ để bản cũ vẫn mở
đúng; còn lại "tỉ lệ@cỡ" (vd "4:5@1080"). Cách lấp khung cho clip khác tỉ lệ (`fit`) cũng đặt tên ở đây để trang Video,
trang Xuất và hộp Xuất hàng loạt gọi cùng một tên."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from ..core import encoders
from . import theme
from .download_page import Segmented

# cách lấp khung khi clip khác tỉ lệ khung xuất (giá trị lưu trong VideoSettings.fit)
FIT_CHOICES = [("letterbox", "Viền đen"), ("blur", "Nền mờ"), ("crop", "Cắt · giữa"),
               ("crop_l", "Cắt · giữ trái/trên"), ("crop_r", "Cắt · giữ phải/dưới"), ("stretch", "Kéo giãn đầy khung")]

RATIOS = [("16:9", "16:9"), ("9:16", "9:16"), ("1:1", "1:1"), ("4:5", "4:5"), ("source", "Theo clip đầu")]
RATIO_TIPS = {"16:9": "Ngang 16:9 — YouTube, màn hình máy tính / TV",
              "9:16": "Dọc 9:16 — YouTube Shorts, TikTok, Reels",
              "1:1": "Vuông 1:1 — bài đăng Facebook / Instagram",
              "4:5": "Dọc 4:5 — bài đăng Instagram / Facebook (chiếm nhiều chỗ trên điện thoại hơn 1:1)",
              "source": "Khung bằng đúng cỡ clip đầu tiên trong bảng"}
SIZES = [("720", "720"), ("1080", "1080"), ("2k", "2K"), ("4k", "4K")]
SIZE_TIPS = {k: f"Cạnh ngắn của khung = {encoders.FRAME_SIZES[k]} điểm ảnh" + extra for k, extra in (
    ("720", " — file nhẹ"), ("1080", " — phổ biến nhất"), ("2k", " — YouTube nén đẹp hơn, file nặng hơn"),
    ("4k", " — nét nhất, file nặng nhất, xuất lâu nhất"))}


def fit_name(fit: str) -> str:
    return dict(FIT_CHOICES).get(fit, dict(FIT_CHOICES)["letterbox"])


def frame_summary(key: str, fit: str, size: tuple[int, int] | None = None) -> str:
    """"Khung 1080×1080 (1:1) · Nền mờ". Theo clip đầu: cỡ thật nếu đã biết (`size`)."""
    if encoders.parse_frame_key(key)[0] == "source":
        frame = f"{size[0]}×{size[1]} (theo clip đầu)" if size and min(size) > 0 else "theo clip đầu"
    else:
        frame = encoders.frame_label(key)
    return f"Khung {frame} · {fit_name(fit)}"


def match_key(width: int, height: int) -> str:
    """Khoá khung đúng bằng width×height; không có tổ hợp nào bằng thì "source" (theo clip đầu)."""
    for r in encoders.FRAME_RATIOS:
        for s in encoders.FRAME_SIZES:
            if encoders.frame_size(r, s) == (width, height):
                return encoders.frame_key(r, s)
    return "source"


class FramePanel(QWidget):
    """Tỉ lệ (16:9 · 9:16 · 1:1 · 4:5 · Theo clip đầu) + cỡ (720 · 1080 · 2K · 4K, ẩn khi Theo clip đầu) + dòng gợi ý."""
    changed = Signal()
    fpsMatchRequested = Signal()  # "Theo clip gốc": fps nằm ở trang Xuất — cửa sổ chính đặt giúp

    def __init__(self, parent=None):
        super().__init__(parent)
        self._key = "1080p"
        self._src: tuple[int, int, float] | None = None
        self._out_fps = 30.0
        self._out_size: tuple[int, int] | None = None
        self.ratio = Segmented(RATIOS, "16:9", RATIO_TIPS)
        self.size = Segmented(SIZES, "1080", SIZE_TIPS)
        self.dims = QLabel()
        self.dims.setObjectName("muted")
        self.dims.setToolTip("Cỡ khung video sẽ xuất (rộng × cao)")
        self.lbl_ratio = QLabel("Tỉ lệ")
        self.lbl_size = QLabel("Cỡ")
        for lb in (self.lbl_ratio, self.lbl_size):
            lb.setProperty("role", "fieldlabel")
        # gợi ý theo clip gốc: đổi cỡ / fps là làm lại từng khung (phóng to không nét hơn, tăng fps chỉ lặp khung)
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.hint.setToolTip("Đổi cỡ khung / khung hình mỗi giây là làm lại từng khung hình:\n"
                             "• lớn hơn clip gốc: hình to ra nhưng không nét thêm, file nặng hơn\n"
                             "• fps cao hơn clip gốc: chỉ lặp lại khung cũ, không mượt hơn\n"
                             "Mẹo YouTube: tải bản 2K thì YouTube nén tốt hơn — chỉ chọn khi cố ý (nhớ hạ bitrate).")
        self.hint.hide()
        self.match_btn = QPushButton("Theo clip gốc")
        theme.tag(self.match_btn, variant="tonal")
        self.match_btn.setToolTip("Đặt cỡ khung và khung hình/giây bằng clip gốc (clip phát nhiều nhất)")
        self.match_btn.clicked.connect(self._match_source)
        self.match_btn.hide()

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(theme.SP["lg"])
        grid.setVerticalSpacing(6)
        grid.addWidget(self.lbl_ratio, 0, 0)
        grid.addWidget(self.ratio, 0, 1, 1, 2)
        grid.addWidget(self.lbl_size, 1, 0)
        grid.addWidget(self.size, 1, 1)
        grid.addWidget(self.dims, 1, 2)
        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(theme.SP["md"])
        hint_row.addWidget(self.hint, 1)
        hint_row.addWidget(self.match_btn, 0, Qt.AlignmentFlag.AlignTop)
        grid.addLayout(hint_row, 2, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        self.ratio.currentIndexChanged.connect(self._picked)
        self.size.currentIndexChanged.connect(self._picked)
        self._sync()

    # ---------- khoá ----------
    def key(self) -> str:
        return self._key

    def set_key(self, key) -> None:
        """Nạp từ dự án: không phát `changed`. Khoá lạ / hỏng → 16:9 · 1080 (như lúc xuất)."""
        ratio, size = encoders.parse_frame_key(key)
        self._set_parts(ratio, size)
        self._key = encoders.frame_key(ratio, size)
        self._sync()

    def _set_parts(self, ratio: str, size: str) -> None:
        for seg, val in ((self.ratio, ratio), (self.size, size)):
            seg.blockSignals(True)
            seg.setCurrentIndex(max(0, seg.findData(val)))
            seg.blockSignals(False)

    def _picked(self, *_) -> None:
        key = encoders.frame_key(self.ratio.currentData() or "16:9", self.size.currentData() or "1080")
        if key == self._key:
            return  # bấm lại nút đang chọn
        self._key = key
        self._sync()
        self.changed.emit()

    def _sync(self) -> None:
        ratio, size = encoders.parse_frame_key(self._key)
        src = ratio == "source"
        for wd in (self.lbl_size, self.size, self.dims):
            wd.setHidden(src)
        if not src:
            w, h = encoders.frame_size(ratio, size)
            self.dims.setText(f"= {w}×{h}")
        self._update_hint()

    # ---------- gợi ý theo clip gốc ----------
    def set_source(self, src: tuple[int, int, float] | None, out_fps: float,
                   out_size: tuple[int, int] | None = None) -> None:
        """Clip gốc (clip phát nhiều nhất) so với khung / fps sẽ xuất → dòng gợi ý + nút "Theo clip gốc".
        `out_size`: cỡ thật sẽ xuất (cửa sổ chính biết khi Theo clip đầu); không có thì tính từ khoá."""
        self._src, self._out_fps, self._out_size = src, float(out_fps or 0), out_size
        self._update_hint()

    def _update_hint(self) -> None:
        src = self._src
        # khoá cố định: cỡ tính từ khoá (vừa đổi khung thì gợi ý đổi ngay, không chờ cửa sổ chính tính lại);
        # theo clip đầu: cỡ thật cửa sổ chính báo
        out = encoders.resolution_size(self._key)
        if out == (0, 0):
            out = self._out_size or ((src[0], src[1]) if src else (0, 0))
        text, tone, mismatch = encoders.output_advice(*src, *out, self._out_fps) if src else ("", "", False)
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        theme.tag(self.hint, tone=tone)
        self.match_btn.setVisible(mismatch)
        if src:
            self.match_btn.setToolTip(f"Đặt khung {encoders.res_name(src[0], src[1])} và {src[2]:g} fps "
                                      "bằng clip gốc (clip phát nhiều nhất)")

    def _match_source(self) -> None:
        if not self._src:
            return
        key = match_key(self._src[0], self._src[1])
        ratio, size = encoders.parse_frame_key(key)
        self._set_parts(ratio, size)
        changed = key != self._key
        self._key = key
        self._sync()
        self.fpsMatchRequested.emit()
        if changed:
            self.changed.emit()

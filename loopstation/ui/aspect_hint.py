"""Gợi ý cách lấp khung khi clip khác tỉ lệ khung xuất (vd clip ngang 16:9 trong khung vuông 1:1 hay dọc 9:16):
"Viền đen" (mặc định) để lại dải đen to. Dải gợi ý hiện ảnh xem trước của từng cách — Viền đen, Nền mờ, Cắt giữ phần
giữa / một bên — dựng bằng đúng bộ lọc lúc xuất. Người dùng bấm chọn; app không tự đổi."""
from __future__ import annotations

import math
import os
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from ..core import ffmpeg_tools as ft
from ..core.probe import IMAGE_EXTS
from ..core.video_build import fit_chain
from . import icons
from . import widgets as w

TOL = 0.08  # lệch tỉ lệ dưới ~8% (vd 1920×1080 vs 1920×1040) thì viền đen mảnh, không cần gợi ý
TILE_H = 76


def shape(width: int, height: int) -> str:
    r = width / height if height else 1
    if abs(math.log(r)) < TOL:
        return "vuông"
    return "ngang" if r > 1 else "dọc"


def differs(cw: int, ch: int, out_w: int, out_h: int) -> bool:
    if min(cw, ch, out_w, out_h) <= 0:
        return False
    return abs(math.log((cw / ch) / (out_w / out_h))) > TOL


def choices(wider: bool) -> list[tuple[str, str]]:
    """(giá trị fit, nhãn ô). `wider`: clip rộng hơn khung → cắt bỏ hai bên (giữ trái / phải); hẹp hơn → trên / dưới."""
    a, b = ("trái", "phải") if wider else ("trên", "dưới")
    return [("letterbox", "Viền đen"), ("blur", "Nền mờ"), ("crop", "Cắt · giữa"),
            ("crop_l", f"Cắt · giữ {a}"), ("crop_r", f"Cắt · giữ {b}")]


def preview_png(path: str, fit: str, pw: int, ph: int, at: float) -> bytes:
    """Một khung hình của `path` dựng bằng đúng bộ lọc lấp khung lúc xuất, cỡ pw×ph (PNG)."""
    is_img = os.path.splitext(path)[1].lower() in IMAGE_EXTS
    # dựng ở cỡ ≥ 360 điểm ảnh rồi mới thu nhỏ: Nền mờ làm mờ trên ảnh 1/8 khung — khung tí hon thì bộ lọc mờ báo lỗi
    k = max(1.0, 360 / max(1, min(pw, ph)))
    big_w, big_h = max(2, int(pw * k) // 2 * 2), max(2, int(ph * k) // 2 * 2)
    vf = f"{fit_chain(fit, big_w, big_h)},scale={pw}:{ph}:flags=area"
    args = [ft.ffmpeg(), "-v", "error", "-nostdin"] + ([] if is_img else ["-ss", f"{at:.3f}"]) + [
        "-i", path, "-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-vcodec", "png", "-"]
    r = subprocess.run(args, capture_output=True, timeout=30, creationflags=ft.CREATE_NO_WINDOW)
    return r.stdout if r.returncode == 0 else b""


class _Bridge(QObject):
    image = Signal(int, str, bytes)  # (lượt, fit, png)


class AspectHintBar(QFrame):
    picked = Signal(str)  # giá trị fit người dùng chọn

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("suggestBar")
        self._gen = 0
        self._sig = None
        self._dismissed: set = set()
        self._tiles: dict[str, QToolButton] = {}
        self._bridge = _Bridge(self)
        self._bridge.image.connect(self._on_image)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 8, 8)
        outer.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        ic = QLabel()
        icons.bind(ic, "image", 15, "warn_text")
        top.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        self.text = QLabel()
        self.text.setWordWrap(True)
        top.addWidget(self.text, 1)
        later = QPushButton("Để sau")
        later.setObjectName("ghost")
        later.clicked.connect(self._dismiss)
        top.addWidget(later, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(top)
        self.row_box = QWidget()
        self.row = w.FlowLayout(self.row_box, spacing=8)
        outer.addWidget(self.row_box)
        self.setVisible(False)

    # ----- dữ liệu -----
    def update_hint(self, out_w: int, out_h: int, clips: list[tuple[str, int, int, float]], fit: str) -> None:
        """`clips`: [(đường dẫn, rộng, cao, thời lượng)] các clip / ảnh đang dùng. Chỉ hiện khi đang Viền đen mà có
        clip khác tỉ lệ khung xuất."""
        odd = [c for c in clips if differs(c[1], c[2], out_w, out_h)]
        if fit != "letterbox" or not odd:
            self._sig = None
            self.setVisible(False)
            return
        p, cw, ch, dur = odd[0]
        wider = cw / ch > out_w / out_h
        sig = (out_w, out_h, os.path.normcase(p), len(odd))
        if sig in self._dismissed:
            self.setVisible(False)
            return
        bars = "trên và dưới" if wider else "hai bên"
        n = len(odd)
        self.text.setText(
            f"Khung xuất <b>{out_w}×{out_h}</b> ({shape(out_w, out_h)}) nhưng <b>{n} clip</b> là hình "
            f"{shape(cw, ch)} — với <b>Viền đen</b> sẽ có dải đen {bars}. <b>Chọn cách lấp khung</b> "
            f"(ảnh xem trước từ <i>{Path(p).name}</i>):")
        self.setVisible(True)
        if sig == self._sig:
            return
        self._sig = sig
        self._gen += 1
        gen = self._gen
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._tiles = {}
        ph = TILE_H
        pw = max(2, int(round(ph * out_w / out_h / 2)) * 2)
        for value, label in choices(wider):
            b = QToolButton()
            b.setObjectName("aspectTile")
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setText(label + ("  (đang dùng)" if value == "letterbox" else ""))
            b.setIconSize(QSize(pw, ph))
            b.setMinimumSize(pw + 16, ph + 34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip("Giữ như hiện tại" if value == "letterbox" else
                         f"Đổi 'Clip khác tỉ lệ' sang {label} (đổi lại được ở thẻ Khung & Tiếng)")
            b.clicked.connect(lambda _=False, v=value: self._pick(v))
            self.row.addWidget(b)
            self._tiles[value] = b
        at = min(1.0, max(0.0, dur / 2)) if dur else 0.0
        values = list(self._tiles)

        def work() -> None:
            for v in values:
                try:
                    png = preview_png(p, v, pw, ph, at)
                except (OSError, subprocess.SubprocessError):
                    png = b""
                try:
                    self._bridge.image.emit(gen, v, png)
                except RuntimeError:  # dải gợi ý đã bị xoá
                    return

        threading.Thread(target=work, daemon=True).start()

    def _on_image(self, gen: int, value: str, png: bytes) -> None:
        if gen != self._gen or value not in self._tiles or not png:
            return
        img = QImage.fromData(png, "PNG")
        if not img.isNull():
            self._tiles[value].setIcon(QIcon(QPixmap.fromImage(img)))

    def _pick(self, value: str) -> None:
        if value == "letterbox":
            self._dismiss()
            return
        self.picked.emit(value)

    def _dismiss(self) -> None:
        if self._sig is not None:
            self._dismissed.add(self._sig)
        self.setVisible(False)

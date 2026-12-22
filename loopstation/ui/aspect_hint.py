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
from ..core.probe import IMAGE_EXTS, probe
from ..core.video_build import fit_chain, square_chain
from . import icons
from . import widgets as w

TOL = 0.08  # lệch tỉ lệ dưới ~8% (vd 1920×1080 vs 1920×1040) thì viền đen mảnh, không cần gợi ý
TILE_H = 76
_cache: dict[tuple, bytes] = {}  # ảnh xem trước đã dựng (dải gợi ý và thẻ Khung hình dùng chung)
_lock = threading.Lock()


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
    vf = f"{square_chain(probe(path))}{fit_chain(fit, big_w, big_h)},scale={pw}:{ph}:flags=area"
    args = [ft.ffmpeg(), "-v", "error", "-nostdin"] + ([] if is_img else ["-ss", f"{at:.3f}"]) + [
        "-i", path, "-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    key = (os.path.normcase(path), mtime, fit, pw, ph, round(at, 2))
    with _lock:
        if key in _cache:
            return _cache[key]
    r = subprocess.run(args, capture_output=True, timeout=30, creationflags=ft.CREATE_NO_WINDOW)
    png = r.stdout if r.returncode == 0 else b""
    with _lock:
        _cache[key] = png
        if len(_cache) > 200:
            _cache.pop(next(iter(_cache)))
    return png


class _Bridge(QObject):
    image = Signal(int, str, bytes)  # (lượt, fit, png)


class AspectTiles(QWidget):
    """Hàng ô ảnh xem trước từng cách lấp khung (Viền đen, Nền mờ, Cắt giữa / một bên). Ô đang dùng được đánh dấu;
    bấm ô khác → `picked`."""
    picked = Signal(str)

    def __init__(self, tile_h: int = TILE_H, parent=None, note: str = " (đổi lại được ở thẻ Khung hình)"):
        super().__init__(parent)
        self.tile_h = tile_h
        self.note = note  # câu thêm cuối chú thích từng ô (trang Cắt & đổi tỉ lệ: không có)
        self._gen = 0
        self._sig = None
        self._current = ""
        self._tiles: dict[str, QToolButton] = {}
        self._bridge = _Bridge(self)
        self._bridge.image.connect(self._on_image)
        self.row = w.FlowLayout(self, spacing=8)

    def show_for(self, out_w: int, out_h: int, clip: tuple[str, int, int, float], current: str) -> None:
        p, cw, ch, dur = clip
        wider = cw / ch > out_w / out_h
        sig = (out_w, out_h, os.path.normcase(p), wider, self.tile_h)
        if sig != self._sig:
            self._sig = sig
            self._build(out_w, out_h, p, dur, wider)
        self.set_current(current)

    def set_current(self, current: str) -> None:
        self._current = current
        for value, b in self._tiles.items():
            on = value == current
            b.setChecked(on)
            b.setText(("✓ " if on else "") + b.property("label"))

    def _build(self, out_w: int, out_h: int, p: str, dur: float, wider: bool) -> None:
        self._gen += 1
        gen = self._gen
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._tiles = {}
        ph = self.tile_h
        pw = max(2, int(round(ph * out_w / out_h / 2)) * 2)
        for value, label in choices(wider):
            b = QToolButton()
            b.setObjectName("aspectTile")
            b.setCheckable(True)
            b.setProperty("label", label)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setText(label)
            b.setIconSize(QSize(pw, ph))
            b.setMinimumSize(pw + 16, ph + 34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"{label}: xem trước khung xuất {out_w}×{out_h}. Bấm để dùng cách này{self.note}.")
            b.clicked.connect(lambda _=False, v=value: self._click(v))
            self.row.addWidget(b)
            self._tiles[value] = b
        at = min(1.0, max(0.0, dur / 2)) if dur else 0.0
        values = list(self._tiles)

        def work() -> None:
            for v in values:
                if gen != self._gen:  # đã đổi sang clip / khung khác: thôi lượt này
                    return
                try:
                    png = preview_png(p, v, pw, ph, at)
                except RuntimeError:  # app đang đóng, không mở thêm luồng được
                    return
                except (OSError, subprocess.SubprocessError):
                    png = b""
                try:
                    self._bridge.image.emit(gen, v, png)
                except RuntimeError:  # đã bị xoá
                    return

        threading.Thread(target=work, daemon=True).start()

    def _click(self, value: str) -> None:
        self.set_current(self._current)  # ô chỉ đổi dấu chọn khi cài đặt thật sự đổi (qua set_current)
        if value != self._current:
            self.picked.emit(value)

    def _on_image(self, gen: int, value: str, png: bytes) -> None:
        if gen != self._gen or value not in self._tiles or not png:
            return
        img = QImage.fromData(png, "PNG")
        if not img.isNull():
            self._tiles[value].setIcon(QIcon(QPixmap.fromImage(img)))

    def loaded(self) -> bool:
        return bool(self._tiles) and not any(b.icon().isNull() for b in self._tiles.values())


class AspectHintBar(QFrame):
    """Dải gợi ý phía trên bảng clip: chỉ hiện khi đang Viền đen mà có clip khác tỉ lệ khung xuất."""
    picked = Signal(str)  # giá trị fit người dùng chọn

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("suggestBar")
        self._sig = None
        self._dismissed: set = set()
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
        self.tiles = AspectTiles(TILE_H)
        self.tiles.picked.connect(self.picked.emit)
        outer.addWidget(self.tiles)
        self.setVisible(False)

    @property
    def _tiles(self) -> dict:
        return self.tiles._tiles

    def update_hint(self, out_w: int, out_h: int, clips: list[tuple[str, int, int, float]], fit: str) -> None:
        """`clips`: [(đường dẫn, rộng, cao, thời lượng)] các clip / ảnh đang dùng."""
        odd = [c for c in clips if differs(c[1], c[2], out_w, out_h)]
        if fit != "letterbox" or not odd:
            self._sig = None
            self.setVisible(False)
            return
        p, cw, ch, _dur = odd[0]
        wider = cw / ch > out_w / out_h
        sig = (out_w, out_h, os.path.normcase(p), len(odd))
        if sig in self._dismissed:
            self.setVisible(False)
            return
        self._sig = sig
        bars = "trên và dưới" if wider else "hai bên"
        self.text.setText(
            f"Khung xuất <b>{out_w}×{out_h}</b> ({shape(out_w, out_h)}) nhưng <b>{len(odd)} clip</b> là hình "
            f"{shape(cw, ch)} — với <b>Viền đen</b> sẽ có dải đen {bars}. <b>Chọn cách lấp khung</b> "
            f"(ảnh xem trước từ <i>{Path(p).name}</i>; lúc nào cũng xem lại được ở thẻ Khung hình):")
        self.tiles.show_for(out_w, out_h, odd[0], fit)
        self.setVisible(True)

    def _dismiss(self) -> None:
        if self._sig is not None:
            self._dismissed.add(self._sig)
        self.setVisible(False)

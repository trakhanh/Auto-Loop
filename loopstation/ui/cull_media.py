"""Phần media của trang Lọc hình: ảnh bìa lớn (FFmpeg, luồng nền, có cache), khung ảnh phóng / kéo đồng bộ, ô phát video
(QtMultimedia), cặp 1-vs-1 chạy cùng nhau, ô lưới và nút có in sẵn phím.

Hành vi theo ChonHinh (D:\\ChonHinh ui_widgets.py MediaPanel / InteractiveImageViewer / ThumbnailWidget): video tự phát,
tua đồng bộ, bên ngắn hết thì đứng chờ, cả hai hết thì cùng phát lại; ảnh con lăn phóng ×1,25 dưới con trỏ (tối đa 32×),
kéo đi đồng bộ hai bên; đổi cặp mờ dần 250 ms. Không có cv2: ảnh đầu video lấy bằng FFmpeg."""
from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QObject, QRectF, QSize, Qt, QTimer, QUrl, QVariantAnimation, Signal
from PySide6.QtGui import QFont, QFontMetrics, QImage, QImageReader, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
    QStackedWidget, QVBoxLayout, QWidget,
)

from ..core import ffmpeg_tools as ft
from ..core import scenes
from . import icons, theme
from . import widgets as w

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    HAS_PLAYER = True
except ImportError:  # máy thiếu Qt Multimedia: video chỉ hiện ảnh bìa
    HAS_PLAYER = False

POSTER = 480  # cạnh dài ảnh bìa ô lưới (px)
ZOOM_STEP = 1.25
ZOOM_MAX = 32.0
FADE_MS = 250
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0)
_IMG_POOL = ThreadPoolExecutor(max_workers=2)  # giải mã ảnh lớn cho cặp 1-vs-1


def fmt_time(ms: int) -> str:
    s = max(0, int(ms // 1000))
    return f"{s // 60:02d}:{s % 60:02d}"


def fmt_mb(n: int) -> str:
    mb = n / (1024 * 1024)
    if mb > 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.1f} MB" if mb >= 0.1 else f"{max(1, round(n / 1024))} KB" if n else "0 MB"


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _read_image(path: str, box: int = 0) -> QImage:
    """Đọc ảnh (xoay theo EXIF). `box` > 0: thu về vừa khung box × box ngay lúc giải mã."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    if box > 0:
        sz = reader.size()
        if sz.isValid() and (sz.width() > box or sz.height() > box):
            reader.setScaledSize(sz.scaled(box, box, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


# ---------------------------------------------------------------- ảnh bìa
class PosterLoader(QObject):
    """Ảnh bìa ~480 px cho ô lưới, làm ở luồng nền. Video: một khung hình bằng FFmpeg, lưu cache trên đĩa (thư mục
    "thumbs" của app — tự dọn cùng bộ nhớ đệm). Ảnh: thu nhỏ ngay lúc giải mã. Cả hai giữ trong bộ nhớ (tối đa 96)."""
    ready = Signal(str, QImage)  # (đường dẫn, ảnh — rỗng nếu lỗi)
    _MEM_MAX = 96

    def __init__(self, parent=None):
        super().__init__(parent)
        self._closed = False
        self._inflight: dict[str, int] = {}  # file đang được FFmpeg / bộ giải mã đọc (đừng chuyển vào rác lúc này)
        self._mem: OrderedDict[str, QImage] = OrderedDict()
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=3)
        self._pending: set = set()  # việc đã xếp hàng (huỷ được nếu chưa bắt đầu)

    def shutdown(self) -> None:
        self._closed = True
        try:
            self._pool.shutdown(wait=False, cancel_futures=True)
        except Exception:  # noqa: BLE001
            pass
        with self._lock:
            self._mem.clear()

    @staticmethod
    def _key(path: str) -> str:
        try:
            st = os.stat(path)
        except OSError:
            return ""
        return hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}|p{POSTER}".encode("utf-8")).hexdigest()[:20]

    def cached(self, path: str) -> QImage | None:
        key = self._key(path)
        with self._lock:
            img = self._mem.get(key)
            if img is not None:
                self._mem.move_to_end(key)
            return img

    def request(self, path: str) -> None:
        if self._closed:
            return
        try:
            fut = self._pool.submit(self._work, path)
        except RuntimeError:
            return
        with self._lock:
            self._pending.add(fut)
        fut.add_done_callback(self._forget)

    def _forget(self, fut) -> None:
        with self._lock:
            self._pending.discard(fut)

    def cancel_pending(self) -> int:
        """Huỷ các ảnh bìa đang xếp hàng, chưa bắt đầu (vd trước khi sang Đổi tên: FFmpeg không mở file sắp đổi).
        Việc đang chạy thì để xong — người gọi chờ bằng busy(). Trả số việc đã huỷ."""
        with self._lock:
            futs = list(self._pending)
        return sum(1 for f in futs if f.cancel())

    @staticmethod
    def _norm(path) -> str:
        return os.path.normcase(os.path.abspath(str(path)))

    def busy(self, paths) -> bool:
        """Có file nào trong `paths` đang được đọc để làm ảnh bìa không."""
        keys = {self._norm(p) for p in paths}
        with self._lock:
            return any(self._inflight.get(k) for k in keys)

    def _work(self, path: str) -> None:
        if self._closed:
            return
        key = self._norm(path)
        with self._lock:
            self._inflight[key] = self._inflight.get(key, 0) + 1
        try:
            img = self._render(path) or QImage()
        finally:
            with self._lock:
                n = self._inflight.get(key, 1) - 1
                if n > 0:
                    self._inflight[key] = n
                else:
                    self._inflight.pop(key, None)
        if self._closed:
            return
        try:
            self.ready.emit(path, img)
        except RuntimeError:  # trang đã đóng
            pass

    def _remember(self, key: str, img: QImage) -> None:
        with self._lock:
            self._mem[key] = img
            self._mem.move_to_end(key)
            while len(self._mem) > self._MEM_MAX:
                self._mem.popitem(last=False)

    def _render(self, path: str) -> QImage | None:
        key = self._key(path)
        if not key:
            return None
        with self._lock:
            hit = self._mem.get(key)
        if hit is not None:
            return hit
        if not scenes.is_video(path):
            img = _read_image(path, POSTER)
            if img.isNull():
                return None
            self._remember(key, img)
            return img
        out = ft.cache_dir("thumbs") / f"p-{key}.jpg"
        if not out.is_file():
            from ..core.video_build import color_fix, tone_chain
            vf = (f"{color_fix(path)}scale={POSTER}:{POSTER}:force_original_aspect_ratio=decrease,"
                  f"{tone_chain(path)}format=yuvj420p")
            tmp = out.with_name(f"{out.stem}.{os.getpid()}.{threading.get_ident()}.tmp.jpg")
            common = [ft.ffmpeg(), "-v", "error", "-y", "-threads", "1"]
            tail = ["-an", "-sn", "-dn", "-frames:v", "1", "-vf", vf, "-q:v", "3", str(tmp)]
            try:
                ft.run([*common, "-ss", "1", "-i", path, *tail], timeout=30)
                if not tmp.is_file() and not self._closed:  # clip ngắn hơn 1 giây: khung đầu
                    ft.run([*common, "-i", path, *tail], timeout=30)
                if tmp.is_file():
                    os.replace(tmp, out)
            except Exception:  # noqa: BLE001
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                return None
        img = QImage(str(out)) if out.is_file() else QImage()
        if img.isNull():
            return None
        self._remember(key, img)
        return img


# ---------------------------------------------------------------- phím in trên nút
class KeyCap(QWidget):
    """Ô phím nhỏ ("1", "Del") vẽ như phím bàn phím — in sẵn trên nút và ô lưới để biết bấm phím nào."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_text(self, text: str) -> None:
        self._text = text
        self.updateGeometry()
        self.update()

    def _font(self) -> QFont:
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.9))
        return f

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self._font())
        h = fm.height() + 6
        return QSize(max(h, fm.horizontalAdvance(self._text) + 12), h)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -1.5)
        p.setPen(QPen(theme.qcolor("line_strong"), 1))
        p.setBrush(theme.qcolor("field"))
        p.drawRoundedRect(r.adjusted(0, 1, 0, 1), 4, 4)  # bóng đáy phím
        p.setBrush(theme.qcolor("raised"))
        p.drawRoundedRect(r, 4, 4)
        p.setFont(self._font())
        p.setPen(theme.qcolor("text"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class KeyButton(QPushButton):
    """Nút có phím in sẵn: [1] Giữ trái."""

    def __init__(self, key: str, text: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.key_text, self.label_text = key, text
        self.setAccessibleName(f"{text} ({key})")
        self.setToolTip(tip or f"{text} — phím {key}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(8)
        self.cap = KeyCap(key)
        self.label = QLabel(text)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        lay.addStretch(1)
        lay.addWidget(self.cap, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch(1)
        self.setMinimumHeight(theme.px(36))

    def set_danger(self) -> None:
        """Nút loại: viền / nền kiểu danger, chữ màu nguy hiểm."""
        theme.tag(self, variant="danger")
        self.label.setObjectName("muted")
        theme.tag(self.label, tone="danger")

    def text(self) -> str:  # cho bộ kiểm tra nút / chữ bị cắt: chữ thật nằm trong nhãn con
        return f"{self.key_text} {self.label_text}"

    def sizeHint(self) -> QSize:  # noqa: N802
        lay = self.layout()
        hint = lay.sizeHint() if lay is not None else QSize(80, 30)
        return QSize(hint.width() + 8, max(theme.px(36), hint.height()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()


# ---------------------------------------------------------------- khung ảnh phóng / kéo
class ImageView(QGraphicsView):
    """Ảnh vừa khung; con lăn phóng ×1,25 ngay dưới con trỏ (tối đa 32×), kéo để di chuyển.

    Đồng bộ hai bên theo TỈ LỆ SO VỚI VỪA KHUNG của từng bên (ảnh 400×300 và 1600×1200 cùng "vừa khung", phóng ×1,25
    bên này thì bên kia cũng ×1,25 so với vừa khung của nó) cùng vị trí kéo (%). `viewChanged(hệ số, ngang %, dọc %)`
    chỉ phát khi người dùng lăn / kéo — nạp ảnh, Vừa khung, 100% không phát (hai nút đó bấm cho cả hai bên)."""
    viewChanged = Signal(float, float, float)
    scaleShown = Signal(float)  # tỉ lệ thật đang hiện (cho nhãn %), phát cả khi nạp ảnh / vừa khung

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._item)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setProperty("wheelZoom", True)  # con lăn = phóng, không để bộ cuộn mượt của app giành
        self.scale_now = 1.0
        self.fit_scale = 1.0
        self._fit_mode = True  # đang "vừa khung": đổi cỡ khung thì vừa lại
        self._quiet = 0  # đang tự đổi (nạp ảnh, vừa khung, theo bên kia): không phát viewChanged
        self.horizontalScrollBar().valueChanged.connect(self._panned)
        self.verticalScrollBar().valueChanged.connect(self._panned)
        self._paint_bg()
        theme.on_change(self, lambda v: v._paint_bg())

    def _paint_bg(self) -> None:
        self.setBackgroundBrush(theme.qcolor("field"))

    def set_image(self, img: QImage | None) -> None:
        pix = QPixmap.fromImage(img) if img is not None and not img.isNull() else QPixmap()
        self._quiet += 1
        try:
            self._item.setPixmap(pix)
            self._scene.setSceneRect(self._item.boundingRect())
        finally:
            self._quiet -= 1
        self.fit()

    def has_image(self) -> bool:
        return not self._item.pixmap().isNull()

    def is_fit(self) -> bool:
        return self._fit_mode

    def zoom(self) -> float:
        """Hệ số phóng so với vừa khung (1 = vừa khung)."""
        return self.scale_now / self.fit_scale if self.fit_scale > 0 else 1.0

    def _calc_fit(self) -> float:
        r = self._scene.sceneRect()
        vp = self.viewport().rect()
        if r.width() <= 0 or r.height() <= 0 or vp.width() <= 0 or vp.height() <= 0:
            return 1.0
        return min((vp.width() - 2) / r.width(), (vp.height() - 2) / r.height())

    def _set_scale(self, scale: float) -> None:
        self._quiet += 1
        try:
            self.setTransform(QTransform().scale(scale, scale))
            self.scale_now = scale
        finally:
            self._quiet -= 1
        self.scaleShown.emit(scale)

    def fit(self) -> None:
        """Vừa khung (không phát cho bên kia — nút Vừa khung bấm cho cả hai bên)."""
        self._fit_mode = True
        if not self.has_image():
            return
        self.fit_scale = self._calc_fit()
        self._set_scale(self.fit_scale)
        self._quiet += 1
        try:
            self.centerOn(self._item)
        finally:
            self._quiet -= 1

    def actual(self) -> None:
        if not self.has_image():
            return
        self._fit_mode = False
        self.fit_scale = self._calc_fit()
        self._set_scale(1.0)

    def _min_scale(self) -> float:
        return min(self.fit_scale * 0.5, 1.0)

    def wheelEvent(self, e) -> None:  # noqa: N802
        if not self.has_image():
            return
        dy = e.angleDelta().y()
        if not dy:
            return
        e.accept()
        target = max(self._min_scale(), min(ZOOM_MAX, self.scale_now * (ZOOM_STEP if dy > 0 else 1 / ZOOM_STEP)))
        f = target / self.scale_now
        if abs(f - 1.0) < 1e-6:
            return  # chạm biên
        self._fit_mode = False
        self._quiet += 1
        try:
            self.scale(f, f)  # neo dưới con trỏ
            self.scale_now = target
        finally:
            self._quiet -= 1
        self.scaleShown.emit(target)
        self._emit()

    def _pos(self) -> tuple[float, float]:
        h, v = self.horizontalScrollBar(), self.verticalScrollBar()
        hp = (h.value() - h.minimum()) / (h.maximum() - h.minimum()) if h.maximum() > h.minimum() else 0.5
        vp = (v.value() - v.minimum()) / (v.maximum() - v.minimum()) if v.maximum() > v.minimum() else 0.5
        return hp, vp

    def _panned(self, *_a) -> None:
        if not self._quiet:
            self._emit()

    def _emit(self) -> None:
        hp, vp = self._pos()
        self.viewChanged.emit(self.zoom(), hp, vp)

    def sync_from(self, zoom: float, hp: float, vp: float) -> None:
        """Theo bên kia: cùng hệ số so với vừa khung của bên này, cùng vị trí kéo."""
        if not self.has_image():
            return
        self.fit_scale = self._calc_fit()
        target = max(self._min_scale(), min(ZOOM_MAX, self.fit_scale * zoom))
        self._fit_mode = False
        self._set_scale(target)
        self._quiet += 1
        try:
            h, v = self.horizontalScrollBar(), self.verticalScrollBar()
            h.setValue(round(h.minimum() + hp * (h.maximum() - h.minimum())))
            v.setValue(round(v.minimum() + vp * (v.maximum() - v.minimum())))
        finally:
            self._quiet -= 1

    def resizeEvent(self, e) -> None:  # noqa: N802
        rel, (hp, vp) = self.zoom(), self._pos()
        self._quiet += 1  # Qt tự dời thanh cuộn khi đổi cỡ: không phát với tỉ lệ vừa khung cũ
        try:
            super().resizeEvent(e)
        finally:
            self._quiet -= 1
        if not self.has_image():
            return
        if self._fit_mode:
            self.fit()  # vẫn vừa khung khi khung đổi cỡ
            return
        # đang phóng: giữ hệ số so với vừa khung MỚI và vị trí kéo, rồi báo bên kia một lần
        self.fit_scale = self._calc_fit()
        self._set_scale(max(self._min_scale(), min(ZOOM_MAX, self.fit_scale * rel)))
        self._quiet += 1
        try:
            h, v = self.horizontalScrollBar(), self.verticalScrollBar()
            h.setValue(round(h.minimum() + hp * (h.maximum() - h.minimum())))
            v.setValue(round(v.minimum() + vp * (v.maximum() - v.minimum())))
        finally:
            self._quiet -= 1
        self._emit()


# ---------------------------------------------------------------- một bên của cặp 1-vs-1
class MediaPanel(QFrame):
    """Một bên của cặp so sánh: tên file, thông số, ảnh (phóng / kéo) hoặc video (thanh thời gian, tiếng)."""
    viewChanged = Signal(float, float, float)
    seekRequested = Signal(int)  # người dùng kéo thanh thời gian bên này → bên kia theo
    finished = Signal()  # video phát tới cuối
    _imageDone = Signal(int, QImage)

    def __init__(self, side: str, parent=None):
        super().__init__(parent)
        self.setObjectName("playerPanel")
        self.side = side
        self._path: Path | None = None
        self._token = 0
        self._intent = False  # người dùng muốn đang phát (bên đã hết đứng chờ vẫn giữ ý định này)
        self._was_playing = False
        self._speed = 1.0
        self._muted = True
        self.player = None
        self.audio = None
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.side_label = QLabel(side)
        self.side_label.setObjectName("fieldLabel")
        self.name_label = w.ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        theme.tag(self.name_label, role="strong")
        head.addWidget(self.side_label)
        head.addWidget(self.name_label, 1)
        v.addLayout(head)
        self.meta_label = w.ElidedLabel("")
        self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
        self.meta_label.setObjectName("muted")
        v.addWidget(self.meta_label)

        self.stack = QStackedWidget()
        self.image = ImageView()
        self.image.viewChanged.connect(self.viewChanged.emit)
        self.image.scaleShown.connect(lambda sc: self.zoom_label.setText(f"{round(sc * 100)}%"))
        self.message = QLabel("")
        self.message.setObjectName("muted")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.stack.addWidget(self.image)
        self.stack.addWidget(self.message)
        self.video = None
        if HAS_PLAYER:
            self.video = QVideoWidget()
            self.stack.addWidget(self.video)
        self.stack.setMinimumHeight(theme.px(200))
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v.addWidget(self.stack, 1)

        # thanh dưới: ảnh = Vừa khung / 100% / %; video = Phát / thời gian / thanh / tiếng
        self.img_bar = QWidget()
        ib = QHBoxLayout(self.img_bar)
        ib.setContentsMargins(0, 0, 0, 0)
        ib.setSpacing(6)
        self.fit_btn = QPushButton("Vừa khung")
        theme.tag(self.fit_btn, variant="ghost")
        self.fit_btn.setToolTip("Ảnh vừa khung (cả hai bên)")
        self.fit_btn.clicked.connect(self.image.fit)
        self.one_btn = QPushButton("100%")
        theme.tag(self.one_btn, variant="ghost")
        self.one_btn.setToolTip("Xem đúng 100% điểm ảnh (cả hai bên). Lăn chuột để phóng, kéo để di chuyển")
        self.one_btn.clicked.connect(self.image.actual)
        self.zoom_label = QLabel("")
        self.zoom_label.setObjectName("muted")
        ib.addWidget(self.fit_btn)
        ib.addWidget(self.one_btn)
        ib.addStretch(1)
        ib.addWidget(self.zoom_label)
        v.addWidget(self.img_bar)

        self.vid_bar = QWidget()
        vb = QHBoxLayout(self.vid_bar)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(6)
        self.play_btn = QPushButton()
        theme.tag(self.play_btn, variant="ghost")
        self.play_btn.setToolTip("Phát / Dừng cả hai bên (phím Space)")
        self.play_btn.setIconSize(QSize(16, 16))
        self.time_label = QLabel("00:00 / 00:00")
        theme.tag(self.time_label, role="mono")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.setToolTip("Kéo để tua — bên kia tua theo. ← / → tua 5 giây cả hai bên")
        self.slider.sliderPressed.connect(self._slider_pressed)
        self.slider.sliderMoved.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._slider_released)
        self.mute_btn = QPushButton()
        theme.tag(self.mute_btn, variant="ghost")
        self.mute_btn.setToolTip("Tắt / bật tiếng cả hai bên (phím M)")
        self.mute_btn.setIconSize(QSize(16, 16))
        vb.addWidget(self.play_btn)
        vb.addWidget(self.time_label)
        vb.addWidget(self.slider, 1)
        vb.addWidget(self.mute_btn)
        v.addWidget(self.vid_bar)
        self.vid_bar.hide()
        self._imageDone.connect(self._image_done)
        self._paint_icons()
        theme.on_change(self, lambda pn: pn._paint_icons())

    # ---------- nạp / nhả ----------
    def _ensure_player(self) -> None:
        if self.player is not None or not HAS_PLAYER:
            return
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self._position)
        self.player.durationChanged.connect(self._duration)
        self.player.mediaStatusChanged.connect(self._status)
        self.player.playbackStateChanged.connect(lambda *_: self._paint_icons())
        self.player.errorOccurred.connect(self._error)
        self.player.metaDataChanged.connect(self._meta_video)

    def path(self) -> Path | None:
        return self._path

    def is_video(self) -> bool:
        return self._path is not None and scenes.is_video(self._path)

    def source(self) -> str:
        """Nguồn trình phát đang giữ ("" = không giữ file nào)."""
        if self.player is None:
            return ""
        return self.player.source().toLocalFile()

    def load(self, path: Path, speed: float = 1.0, muted: bool = True, autoplay: bool = True) -> None:
        self.release()
        self._token += 1
        self._path = Path(path)
        self._speed, self._muted = speed, muted
        self.name_label.set_full_text(self._path.name, str(self._path))
        size = fmt_mb(_size(self._path))
        ext = self._path.suffix.lstrip(".").upper()
        if self.is_video():
            self.img_bar.hide()
            self.vid_bar.show()
            self.meta_label.set_full_text(f"{size} · {ext}")
            self.slider.setRange(0, 0)
            self.time_label.setText("00:00 / 00:00")
            if not HAS_PLAYER:
                self._show_message("Máy thiếu Qt Multimedia — không phát được video ở đây")
                return
            self._ensure_player()
            self.stack.setCurrentWidget(self.video)
            self.audio.setMuted(muted)
            self.player.setPlaybackRate(speed)
            self.player.setSource(QUrl.fromLocalFile(str(self._path)))
            self._intent = autoplay
            if autoplay:
                self.player.play()
        else:
            self.vid_bar.hide()
            self.img_bar.show()
            self.meta_label.set_full_text(f"Đang đọc… · {size} · {ext}")
            self.image.set_image(None)
            self.stack.setCurrentWidget(self.image)
            self.zoom_label.setText("")
            token, p = self._token, str(self._path)

            def work():
                img = _read_image(p)
                try:
                    self._imageDone.emit(token, img)
                except RuntimeError:  # khung đã đóng
                    pass

            _IMG_POOL.submit(work)
        self._paint_icons()

    def _image_done(self, token: int, img: QImage) -> None:
        if token != self._token or self._path is None:
            return
        size = fmt_mb(_size(self._path))
        ext = self._path.suffix.lstrip(".").upper()
        if img.isNull():
            self._show_message("Không đọc được ảnh")
            self.meta_label.set_full_text(f"{size} · {ext}")
            return
        self.meta_label.set_full_text(f"{img.width()}×{img.height()} · {size} · {ext}")
        self.stack.setCurrentWidget(self.image)
        self.image.set_image(img)

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self.stack.setCurrentWidget(self.message)

    def release(self) -> None:
        """Dừng và nhả file (Windows khoá file đang phát — phải nhả trước khi chuyển vào rác)."""
        self._intent = False
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())

    def clear(self) -> None:
        self.release()
        self._token += 1
        self._path = None
        self.name_label.set_full_text("")
        self.meta_label.set_full_text("")
        self.image.set_image(None)

    # ---------- phát ----------
    def wants_play(self) -> bool:
        return self._intent

    def is_playing(self) -> bool:
        return self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def at_end(self) -> bool:
        return self.player is not None and self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia

    def set_play(self, on: bool, wait_at_end: bool = False) -> None:
        """Phát / dừng. `wait_at_end`: bên đã hết đứng chờ ở cuối (chỉ giữ ý định phát) để không lệch bên kia."""
        if not self.is_video() or self.player is None:
            return
        self._intent = on
        if on:
            if self.at_end():
                if wait_at_end:
                    self._paint_icons()
                    return
                self.player.setPosition(0)
            self.player.play()
        elif not self.at_end():
            self.player.pause()
        # bên đã hết đang đứng chờ ở cuối: KHÔNG pause() — bản FFmpeg của Qt pause từ cuối thì tua về 0, lần phát sau
        # bên ngắn chạy lại từ đầu lệch bên dài. Chỉ bỏ ý định phát; lần chạy lại duy nhất là khi cả hai cùng hết.
        self._paint_icons()

    def position(self) -> int:
        return self.player.position() if self.player is not None else 0

    def seek_to(self, ms: int) -> None:
        """Tua theo lệnh đồng bộ (không phát lại seekRequested). Bên đang đứng chờ ở cuối thì chạy tiếp."""
        if not self.is_video() or self.player is None:
            return
        dur = self.player.duration()
        ms = max(0, min(ms, dur) if dur > 0 else ms)
        self.player.setPosition(ms)
        if self._intent and not self.slider.isSliderDown() and not self.is_playing():
            self.player.play()

    def restart(self) -> None:
        if self.player is not None and self.is_video():
            self.player.setPosition(0)
            if self._intent:
                self.player.play()

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        if self.player is not None:
            self.player.setPlaybackRate(speed)

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        if self.audio is not None:
            self.audio.setMuted(muted)
        self._paint_icons()

    def muted(self) -> bool:
        return self._muted

    def _paint_icons(self) -> None:
        self.play_btn.setIcon(icons.icon("pause" if self._intent else "play", 16, "accent_text"))
        self.mute_btn.setIcon(icons.icon("volume_x" if self._muted else "volume", 16))

    def _position(self, ms: int) -> None:
        if not self.slider.isSliderDown():
            self.slider.setValue(ms)
        dur = self.player.duration() if self.player is not None else 0
        self.time_label.setText(f"{fmt_time(ms)} / {fmt_time(dur)}")

    def _duration(self, ms: int) -> None:
        if ms > 0:
            self.slider.setRange(0, ms)
            self._meta_video()

    def _meta_video(self) -> None:
        if self.player is None or self._path is None:
            return
        parts = []
        res = self.player.metaData().value(QMediaMetaData.Key.Resolution)
        if isinstance(res, QSize) and res.isValid():
            parts.append(f"{res.width()}×{res.height()}")
        if self.player.duration() > 0:
            parts.append(fmt_time(self.player.duration()))
        parts += [fmt_mb(_size(self._path)), self._path.suffix.lstrip(".").upper()]
        self.meta_label.set_full_text(" · ".join(parts))

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finished.emit()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._show_message("Không phát được video này")

    def _error(self, *_a) -> None:
        if self.player is not None and self.player.error() != QMediaPlayer.Error.NoError and self._path is not None:
            self._show_message(f"Không phát được video: {self.player.errorString() or self._path.name}")

    def _slider_pressed(self) -> None:
        self._was_playing = self._intent
        if self.player is not None:
            self.player.pause()

    def _slider_moved(self, ms: int) -> None:
        if self.player is not None:
            self.player.setPosition(ms)
        self.seekRequested.emit(ms)

    def _slider_released(self) -> None:
        ms = self.slider.value()
        if self.player is not None:
            self.player.setPosition(ms)
            if self._was_playing:
                self.player.play()
        self.seekRequested.emit(ms)

    def sync_view(self, zoom: float, hp: float, vp: float) -> None:
        if not self.is_video():
            self.image.sync_from(zoom, hp, vp)


class _Fade(QWidget):
    """Lớp phủ màu nền mờ dần khi đổi cặp (0,85 → 0 trong 250 ms) — mắt thấy có cặp mới."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._a = 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(FADE_MS)
        self.anim.setStartValue(0.85)
        self.anim.setEndValue(0.0)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self.hide)
        self.hide()

    def _step(self, v) -> None:
        self._a = float(v)
        self.update()

    def run(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.anim.stop()
        self.anim.start()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), theme.qcolor("bg", int(255 * self._a)))
        p.end()


class PairView(QWidget):
    """Hai bên trái / phải chạy cùng nhau: phát / dừng cả hai, tua đồng bộ, bên ngắn hết thì chờ, cả hai hết thì cùng
    phát lại; ảnh phóng / kéo đồng bộ."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(theme.SP['lg'])
        self.left = MediaPanel("TRÁI")
        self.right = MediaPanel("PHẢI")
        for a, b in ((self.left, self.right), (self.right, self.left)):
            lay.addWidget(a, 1)
            a.seekRequested.connect(b.seek_to)
            a.viewChanged.connect(b.sync_view)
            a.finished.connect(self._finished)
            a.play_btn.clicked.connect(self.toggle_play)
            a.mute_btn.clicked.connect(self.toggle_mute)
            a.fit_btn.clicked.connect(b.image.fit)
            a.one_btn.clicked.connect(b.image.actual)
        self._fade = _Fade(self)

    def panels(self) -> tuple[MediaPanel, MediaPanel]:
        return self.left, self.right

    def show_pair(self, a: Path, b: Path, speed: float, muted: bool, fade: bool = True) -> None:
        self.left.load(a, speed, muted)
        self.right.load(b, speed, muted)
        if fade:
            self.fade()

    def fade(self) -> None:
        if self.isVisible():
            self._fade.run()

    def release(self) -> None:
        for pn in self.panels():
            pn.release()

    def clear(self) -> None:
        for pn in self.panels():
            pn.clear()

    def videos(self) -> list[MediaPanel]:
        return [pn for pn in self.panels() if pn.is_video()]

    def playing(self) -> bool:
        return any(pn.wants_play() for pn in self.videos())

    def toggle_play(self) -> None:
        """Space: phát / dừng CẢ HAI cùng lúc (ChonHinh bật từng bên riêng nên hay lệch nhau)."""
        on = not self.playing()
        vids = self.videos()
        ended = [pn for pn in vids if pn.at_end()]
        # bên ngắn đã hết đứng chờ: phát tiếp thì nó vẫn chờ tới khi bên dài hết rồi cùng phát lại từ đầu
        # (không cho nó chạy lại từ 0 lệch với bên dài); cả hai đã hết thì cùng phát lại từ đầu
        wait = on and 0 < len(ended) < len(vids)
        for pn in vids:
            pn.set_play(on, wait_at_end=wait and pn in ended)

    def seek_by(self, ms: int) -> None:
        vids = self.videos()
        if not vids:
            return
        target = max(0, vids[0].position() + ms)
        for pn in vids:
            pn.seek_to(target)

    def toggle_mute(self) -> None:
        muted = not self.left.muted()
        for pn in self.panels():
            pn.set_muted(muted)

    def set_speed(self, speed: float) -> None:
        for pn in self.panels():
            pn.set_speed(speed)

    def set_muted(self, muted: bool) -> None:
        for pn in self.panels():
            pn.set_muted(muted)

    def _finished(self) -> None:
        vids = self.videos()
        if vids and all(pn.at_end() for pn in vids):
            for pn in vids:
                pn.restart()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fade.setGeometry(self.rect())


# ---------------------------------------------------------------- ô lưới
class GridTile(QFrame):
    """Một bản trong lưới: ảnh bìa (video: rê chuột hoặc luôn phát, tự lặp), phím số, tên, nút loại."""
    trashClicked = Signal(object)

    def __init__(self, path: Path, index: int, loader: PosterLoader, play_mode: str, speed: float, muted: bool,
                 parent=None):
        super().__init__(parent)
        self.setObjectName("playerPanel")
        self.path = Path(path)
        self._loader = loader
        self._mode, self._speed, self._muted = play_mode, speed, muted
        self.player = None
        self.audio = None
        self._released = False
        self._poster: QPixmap | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        self.stack = QStackedWidget()
        self.poster = QLabel("…")
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setObjectName("muted")
        self.poster.setMinimumSize(theme.px(120), theme.px(80))
        self.poster.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.stack.addWidget(self.poster)
        self.video = None
        if HAS_PLAYER and scenes.is_video(self.path):
            self.video = QVideoWidget()
            self.stack.addWidget(self.video)
        v.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.cap = KeyCap(str(index + 1))
        self.name_label = w.ElidedLabel(self.path.name, Qt.TextElideMode.ElideMiddle)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.trash_btn = QPushButton("Loại")
        theme.tag(self.trash_btn, variant="danger")
        self.trash_btn.setIcon(icons.icon("trash", 14, "danger_text"))
        self.trash_btn.clicked.connect(lambda: self.trashClicked.emit(self.path))
        foot.addWidget(self.cap)
        foot.addWidget(self.name_label, 1)
        foot.addWidget(self.trash_btn)
        v.addLayout(foot)
        self.set_index(index)
        self._rescale = QTimer(self)
        self._rescale.setSingleShot(True)
        self._rescale.setInterval(60)
        self._rescale.timeout.connect(self._fit_poster)
        self._listening = True
        loader.ready.connect(self._poster_ready)
        hit = loader.cached(str(self.path))
        if hit is not None:
            self._poster_ready(str(self.path), hit)
        else:
            loader.request(str(self.path))
        if self.video is not None and play_mode == "all":
            QTimer.singleShot(0, self._start)

    def set_index(self, i: int) -> None:
        self.index = i
        has_key = i < 9
        self.cap.set_text(str(i + 1) if has_key else "")
        self.cap.setVisible(has_key)
        self.trash_btn.setToolTip(f"Loại bản này (phím {i + 1})" if has_key else "Loại bản này")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(theme.px(300), theme.px(240))  # mọi ô cùng cỡ, không theo độ phân giải file

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(theme.px(160), theme.px(140))

    def _poster_ready(self, path: str, img: QImage) -> None:
        if path != str(self.path):
            return
        self._unlisten()
        if img.isNull():
            self.poster.setText("Không đọc được ảnh" if not scenes.is_video(self.path) else "Video")
            return
        self._poster = QPixmap.fromImage(img)
        self._fit_poster()

    def _fit_poster(self) -> None:
        if self._poster is None:
            return
        sz = self.poster.size()
        self.poster.setPixmap(self._poster.scaled(max(40, sz.width() - 4), max(40, sz.height() - 4),
                                                  Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._rescale.start()

    # ---------- video trong ô ----------
    def _start(self) -> None:
        if self.video is None or self._released:
            return
        if self.player is None:
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.audio.setMuted(self._muted)
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.video)
            self.player.setPlaybackRate(self._speed)
            self.player.mediaStatusChanged.connect(self._status)
            self.player.setSource(QUrl.fromLocalFile(str(self.path)))
        self.player.play()

    def _status(self, status) -> None:
        # giữ ảnh bìa tới khi có khung hình (không chớp đen); hết thì lặp lại
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            if self.stack.currentWidget() is not self.video:
                self.stack.setCurrentWidget(self.video)
        elif status == QMediaPlayer.MediaStatus.EndOfMedia and self.player is not None:
            self.player.setPosition(0)
            self.player.play()

    def enterEvent(self, e) -> None:  # noqa: N802
        super().enterEvent(e)
        if self.video is not None and self._mode == "hover":
            self._start()

    def leaveEvent(self, e) -> None:  # noqa: N802
        super().leaveEvent(e)
        if self.player is not None and self._mode == "hover":
            self.player.pause()

    def source(self) -> str:
        return self.player.source().toLocalFile() if self.player is not None else ""

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        if self.player is not None:
            self.player.setPlaybackRate(speed)

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        if self.audio is not None:
            self.audio.setMuted(muted)

    def pause(self) -> None:
        if self.player is not None:
            self.player.pause()

    def release(self) -> None:
        """Dừng và nhả file trước khi chuyển vào rác / dựng lại lưới."""
        self._released = True
        if self.player is not None:
            try:
                self.player.mediaStatusChanged.disconnect(self._status)
            except (RuntimeError, TypeError):
                pass
            self.player.stop()
            self.player.setSource(QUrl())
        self._unlisten()

    def _unlisten(self) -> None:
        if self._listening:
            self._listening = False
            try:
                self._loader.ready.disconnect(self._poster_ready)
            except (RuntimeError, TypeError):
                pass

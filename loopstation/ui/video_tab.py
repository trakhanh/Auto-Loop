"""Tab Video: danh sách clip, số lần phát, crossfade, thứ tự, độ dài, intro/outro, âm thanh gốc."""
from __future__ import annotations

import os
import random
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QTimer, QRegularExpression, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QIcon, QKeySequence, QPixmap, QRegularExpressionValidator, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QTabWidget, QTextEdit, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import seam as seam_mod
from ..core import speed as speed_mod
from ..core.probe import MediaInfo
from ..core.project import ClipItem, VideoSettings, format_hms, is_sample_file, parse_hms
from . import effects, icons, motion, theme
from . import widgets as w
from .timeline_bar import TimelineBar
from .interleave_dialog import InterleaveDialog, has_base_candidate
from .trim_dialog import MIN_KEEP, TrimDialog, clamp_trim, trim_text
from .frame_panel import FIT_CHOICES, FramePanel

COL_NAME, COL_INFO, COL_TRIM, COL_PLAYS, COL_STRETCH, COL_LOOPXF, COL_NEXTXF, COL_DUR, COL_MUSIC, COL_MARK, COL_SPEED = range(11)
# biểu tượng bấm được trên từng dòng (cột COL_MARK, đứng ngay sau ô tick): ghim · clip mở đầu
PIN_TIP = "Ghim chỗ này khi trộn ngẫu nhiên: thứ tự trộn vẫn giữ clip ở đúng vị trí trong bảng. Ctrl+Z để hoàn tác"
PIN_ONLY_SHUFFLE = "\n(chỉ có tác dụng khi Thứ tự clip là Ngẫu nhiên — thẻ Độ dài)"
OPENER_TIP = ("Clip mở đầu: Thêm nhiều bản / Trộn bản mới cho mỗi bản mở đầu bằng một clip mở đầu (theo thứ tự đánh "
              "dấu), phía sau trộn ngẫu nhiên. Ctrl+Z để hoàn tác")
ROLE_MUSIC = Qt.ItemDataRole.UserRole + 40  # ô Nhạc: (có nhạc, đường dẫn bài mở đầu hoặc "")

ORDER = [("list", "Theo thứ tự trong bảng"), ("shuffle", "Ngẫu nhiên — xem thứ tự ngay trên bảng clip")]
LENGTH = [("manual", "Thủ công — đúng số lần phát trong bảng"),
          ("target", "Thời lượng mục tiêu (ví dụ 1h, 3h, 10h)"),
          ("music", "Theo độ dài nhạc (1 lượt playlist)")]
FILL = [("repeat_sequence", "Lặp lại cả chuỗi (V1→Vn, V1→Vn…)"),
        ("stretch_marked", "Tăng số lần phát của clip tick 'Tự giãn'")]
FIT = FIT_CHOICES  # Viền đen · Nền mờ · Cắt giữa / giữ trái-trên / giữ phải-dưới · Kéo giãn (frame_panel)
SOURCE = [("mix", "Giữ tiếng gốc clip, trộn với nhạc (mặc định)"), ("only", "Chỉ tiếng gốc clip — không dùng nhạc"),
          ("off", "Tắt tiếng gốc clip")]
DENOISE = [("off", "Tắt"), ("light", "Nhẹ — bớt ù, gió"), ("medium", "Vừa — giống mẫu Premiere"),
           ("strong", "Mạnh — sạch hẳn")]


def combo(options: list[tuple[str, str]]) -> QComboBox:
    cb = QComboBox()
    cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    cb.setMinimumContentsLength(10)
    for key, label in options:
        cb.addItem(label, key)
    return cb


def set_combo(cb: QComboBox, key: str) -> None:
    cb.setCurrentIndex(max(0, cb.findData(key)))


def hms_edit() -> QWidget:
    """Ô thời lượng 3 ô giờ / phút / giây — xem widgets.DurationEdit."""
    return w.DurationEdit()


def quick_buttons(target: QWidget, presets) -> QVBoxLayout:
    """Ô thời lượng (giờ / phút / giây) + hàng nút đặt nhanh bên dưới."""
    box = QVBoxLayout()
    box.setSpacing(theme.SP['sm'])
    box.addWidget(target)
    row = QHBoxLayout()
    row.setSpacing(4)
    box.addLayout(row)
    for label, sec in presets:
        b = QPushButton(label)
        b.setObjectName("pill")
        b.setMaximumWidth(44)
        b.setToolTip(f"Đặt nhanh {format_hms(sec)}")
        b.clicked.connect(lambda _=False, s=sec: target.setText(format_hms(s)))
        row.addWidget(b)
    row.addStretch(1)
    return box


def flow_row(hbox: QHBoxLayout) -> QWidget:
    """Chuyển một hàng QHBoxLayout thành hàng tự xuống dòng (FlowLayout). Nhãn được dính với ô nhập ngay sau
    nó để khi xuống dòng không bị tách rời."""
    widgets = [hbox.itemAt(i).widget() for i in range(hbox.count()) if hbox.itemAt(i).widget()]
    box = QWidget()
    fl = w.FlowLayout(box, spacing=6)
    group: list[QWidget] = []
    for wd in widgets:
        group.append(wd)
        if isinstance(wd, QLabel):
            continue  # chờ ô nhập / nút phía sau
        if len(group) == 1:
            fl.addWidget(wd)
        else:
            pair = QWidget()
            pl = QHBoxLayout(pair)
            pl.setContentsMargins(0, 0, 0, 0)
            pl.setSpacing(6)
            for g in group:
                pl.addWidget(g)
            fl.addWidget(pair)
        group = []
    for g in group:
        fl.addWidget(g)
    return box


def slider_spin_row(spin: QSpinBox) -> QWidget:
    """Thanh trượt đi kèm ô số % đồng bộ hai chiều."""
    wrap = QWidget()
    lay = QHBoxLayout(wrap)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    sl = QSlider(Qt.Orientation.Horizontal)
    sl.setRange(spin.minimum(), spin.maximum())
    sl.setValue(spin.value())
    sl.valueChanged.connect(spin.setValue)
    spin.valueChanged.connect(sl.setValue)
    spin.setMinimumWidth(78)
    lay.addWidget(sl, 1)
    lay.addWidget(spin)
    return wrap


class BookendRow(QWidget):
    """Chọn file intro/outro + crossfade."""
    changed = Signal()

    def __init__(self, title: str, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings, self.title = settings, title
        self._path = ""
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("Chưa chọn file")
        self.path.setMinimumWidth(56)  # co được khi cột hẹp; tên đầy đủ trong tooltip
        pick = QPushButton("Chọn…")
        pick.setObjectName("pill")
        pick.clicked.connect(self._pick)
        self.clear = QPushButton()  # chỉ biểu tượng thùng rác: hàng gọn, vừa cột cài đặt hẹp
        self.clear.setObjectName("ghost")
        icons.bind(self.clear, "trash", 14)
        self.clear.setIconSize(QSize(14, 14))
        self.clear.setFixedWidth(30)
        self.clear.setToolTip("Bỏ " + title.lower())
        self.clear.setEnabled(False)
        self.clear.clicked.connect(lambda: self.set_path(""))
        self.xf = w.xf_spin()
        self.xf.setMinimumWidth(64)
        self.xf.setMaximumWidth(78)
        self.xf.setEnabled(False)
        self.xf.setToolTip("Hoà hình khi nối " + title.lower() + " với phần chính (Cắt = nối thẳng)")
        self.xf.valueChanged.connect(lambda *_: self.changed.emit())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.path, 1)
        row.addWidget(pick)
        row.addWidget(self.clear)
        row.addWidget(self.xf)

    def value(self) -> str:
        return self._path

    def set_path(self, path: str) -> None:
        self._path = path
        has_file = bool(path)
        sample = has_file and is_sample_file(path)
        self.path.setText((f"{Path(path).name} · MẪU" if sample else Path(path).name) if has_file else "")
        self.path.setToolTip((f"{self.title} MẪU để tập dùng (màn hình chữ “KT Loop Station”) — bấm thùng rác để bỏ, "
                              f"hoặc Chọn… để thay bằng {self.title.lower()} của kênh.\n" if sample else "") + path)
        theme.tag(self.path, sample="true" if sample else "false")
        self.clear.setEnabled(has_file)
        self.xf.setEnabled(has_file)
        self.changed.emit()

    def _pick(self) -> None:
        files = w.pick_files(self, f"Chọn {self.title.lower()}", w.VISUAL_EXTS, self.settings.value("dir/clips", ""))
        if files:
            self.set_path(os.path.normpath(files[0]))


class VideoTab(QWidget):
    changed = Signal()
    previewSeamRequested = Signal(int)
    switchModeRequested = Signal(str)
    notify = Signal(str, str)  # (nội dung, kiểu ok|info|warn|error) → thông báo nổi của cửa sổ chính
    nextStepRequested = Signal()
    mixerRequested = Signal()  # mở Bảng trộn âm (trang 2)
    queueAddRequested = Signal()  # nút "Thêm vào hàng đợi" ngay trên dải Sẵn sàng
    shuffleDetailsRequested = Signal()  # cửa sổ riêng "Thứ tự sẽ xuất" (40–50 clip vẫn đọc rõ)
    seasonDropped = Signal(list, str)  # thả file của nhiều tập (33_…, 34_…): (đường dẫn, tên mẫu bảng hợp nhất)
    # sắp mở hộp thoại / cửa sổ tự phát hình, tiếng (Đoạn lấy, mở file bằng app khác) → cửa sổ chính dừng trình phát
    media_dialog_opening = Signal()
    _seamMeasured = Signal()  # đo xong chỗ nối của một clip (luồng nền → giao diện)
    TAB_KEYS = ("length", "frame", "audio", "look")  # thứ tự các thẻ cài đặt (Độ dài / Khung hình / Tiếng / Màu & Logo)

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._loading = False
        # đọc file theo từng lượt thả; nhiều lượt chồng nhau đều về đủ (xem widgets.ProbeQueue)
        self._probe = w.ProbeQueue(self)
        self._probe.progress.connect(lambda i, n: self.status.setText(f"Đang đọc {i}/{n} file…"))
        self._probe.batchDone.connect(lambda infos, g: self._on_probed(infos, g))
        self._mode = "video_music"

        # ----- bảng clip -----
        self.list = w.MediaList(["Clip", "Thông tin nguồn", "Đoạn lấy", "Số lần phát", "Tự giãn",
                                 "Nối loop", "Sang clip", "Thời lượng", "Nhạc", "", "Tốc độ"])
        theme.on_change(self.list, lambda _wd: self._refresh_rows())  # cột có màu nhấn (số lần phát…) đổi theo bộ màu
        self.list.setObjectName("clips")
        self.list.setIconSize(QSize(w.ThumbLoader.W, w.ThumbLoader.H))
        self.list.placeholder = (
            "Chưa có video hoặc ảnh nào trong dự án\n"
            "Kéo thả file hoặc thư mục vào đây, hoặc bấm nút bên dưới"
        )
        self.list.placeholder_action = "Thêm file"
        self.thumbs = w.ThumbLoader(self)
        self._thumb_waiting: dict[str, list] = {}  # đường dẫn → các dòng đang chờ ảnh nhỏ
        self.thumbs.image.connect(self._on_thumb)
        self.list.setItemDelegateForColumn(COL_PLAYS, w.PlaysDelegate(self.list))
        self.list.setItemDelegateForColumn(COL_LOOPXF, w.XfadeDelegate(self.list))
        self.list.setItemDelegateForColumn(COL_NEXTXF, w.XfadeDelegate(self.list))
        self.list.setItemDelegateForColumn(COL_SPEED, w.SpeedDelegate(self.list))
        # cột tên vẽ 2 dòng (tên + thông số) nên cột "Thông tin nguồn" riêng được ẩn đi cho rộng chỗ
        self.list.setItemDelegateForColumn(COL_NAME, w.TwoLineNameDelegate(self.list))
        self.list.setColumnHidden(COL_INFO, True)
        self.list.viewport().installEventFilter(self)
        theme.on_change(self.list, lambda _w: self._fit_cols())
        hdr = self.list.header()
        hdr.setStretchLastSection(False)
        hdr.setMinimumSectionSize(56)
        hdr.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        for col in (COL_TRIM, COL_PLAYS, COL_STRETCH, COL_LOOPXF, COL_NEXTXF, COL_DUR, COL_MUSIC, COL_SPEED):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)  # luôn vừa chữ, không bị cắt
        hdr.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        head = self.list.headerItem()
        head.setToolTip(COL_PLAYS, "Bấm đúp để sửa. 70 = phát 70 lần · 1 = không loop · 0 = bỏ qua · "
                                   "50-80 = ngẫu nhiên từ 50 đến 80 · 10p / 10:00 = loop cho đủ 10 phút "
                                   "(cũng nhận 90s, 1h, 1:30:00)")
        head.setToolTip(COL_TRIM, "Bấm đúp để chọn đoạn lấy: bỏ phần đầu / phần cuối, chỉ dùng đoạn giữa của clip")
        head.setToolTip(COL_NAME, "Tên file và thông số của clip (độ phân giải · fps · thời lượng gốc)")
        head.setToolTip(COL_LOOPXF, "Crossfade giữa các lần loop của clip này. Cắt = nối thẳng")
        head.setToolTip(COL_NEXTXF, "Crossfade khi chuyển sang clip kế tiếp. Cắt = nối thẳng")
        head.setToolTip(COL_SPEED, "Tốc độ phát của clip: 2x = nhanh gấp đôi, 0.5x = chậm một nửa. Bấm đúp để gõ số "
                                   "bất kỳ từ 0.5 đến 4. Nhiều dòng một lúc: bôi đen rồi bấm nút Tốc độ dưới bảng")
        head.setToolTip(COL_MARK, "📌 Ghim chỗ này khi trộn ngẫu nhiên · ★ Clip mở đầu — bấm biểu tượng trên dòng để "
                                  "bật / tắt (đang bôi đen nhiều dòng: áp cho cả các dòng đó). Chuột phải vẫn có")
        head.setTextAlignment(COL_NAME, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        head.setTextAlignment(COL_TRIM, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col in (COL_PLAYS, COL_LOOPXF, COL_NEXTXF, COL_DUR, COL_SPEED):  # cột số: tiêu đề và giá trị cùng căn phải
            head.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.changed.connect(self._emit)
        self.list.filesDropped.connect(self.add_paths)
        self.list.emptyClicked.connect(self._add_files)
        self.list.openRequested.connect(self._open_file)
        self.list.itemDoubleClicked.connect(self._on_double_click)
        self.list.keep_pinned = True  # "Xáo ngẫu nhiên thứ tự" của bảng cũng giữ chỗ dòng ghim
        self._pin_mark = w.Mark("pin", "pin", PIN_TIP + PIN_ONLY_SHUFFLE,
                                lambda it: bool(getattr(it.data(0, w.ROLE_DATA), "pinned", False)), self._toggle_pin)
        self._opener_mark = w.Mark("opener", "star", OPENER_TIP,
                                   lambda it: getattr(it.data(0, w.ROLE_DATA), "opener", 0) > 0, self._toggle_opener)
        self.list.set_marks(COL_MARK, [self._pin_mark, self._opener_mark])
        hdr.moveSection(hdr.visualIndex(COL_MARK), 1)  # ngay sau ô tick + tên clip
        hdr.moveSection(hdr.visualIndex(COL_SPEED), hdr.visualIndex(COL_TRIM) + 1)  # cạnh Đoạn lấy, trước Số lần phát
        self.list.menu_extras = [("pin", "Ghim / bỏ ghim chỗ này khi trộn ngẫu nhiên", self._toggle_pin),
                                 ("to_start", "Đánh dấu / bỏ đánh dấu clip mở đầu (mỗi bản trộn một clip)",
                                  self._toggle_opener),
                                 ("scissors", "Chọn đoạn lấy (cắt đầu/cuối)…", self._open_trim),
                                 ("zap", "Tốc độ phát (nhanh / chậm)…", self._speed_menu_for),
                                 ("copy", "Nhân bản dòng (Ctrl+D) — dùng lại clip này ở chỗ khác", self._duplicate),
                                 ("copy", "Chép các dòng đang chọn (Ctrl+C)", lambda _it: self._copy_rows()),
                                 ("file_plus", "Dán bên dưới (Ctrl+V)", lambda _it: self._paste_rows()),
                                 ("repeat", "Xen kẽ clip nền giữa các cảnh…", lambda _it: self._open_interleave()),
                                 ("refresh", "Tạo bản lặp xuôi–ngược (hết giật chỗ nối)…", self._boomerang_rows)]
        self.toolbar = w.ListToolbar(self.list, self._add_files, self._add_folder, random.Random)

        # ----- thanh "Dòng đã chọn" (luôn hiện dưới bảng): mọi thao tác trên các dòng đang bôi đen -----
        self.bulk = QLineEdit("70")
        self.bulk.setValidator(QRegularExpressionValidator(QRegularExpression(w.PLAYS_RE)))
        self.bulk.setProperty("selectOnFocus", True)
        self.bulk.setToolTip("Nhập số lần (70), khoảng ngẫu nhiên (50-80), hoặc thời lượng muốn loop (10p, 10:00, 1h)")
        self.bulk.setPlaceholderText("Số lần")
        self.bulk.setMinimumWidth(56)
        self.bulk.setMaximumWidth(84)
        self.bulk.returnPressed.connect(self._apply_bulk)
        # giá trị hay dùng ×1 ×10 ×70 10p 1h: menu mở bằng nút ▾ riêng ngay cạnh ô (nhìn thấy rõ, không giấu trong ô)
        self.bulk_presets = QMenu(self.bulk)
        for p_txt, p_val, note in (("×1", "1", "không loop"), ("×10", "10", "10 lần"), ("×70", "70", "70 lần"),
                                   ("10p", "10p", "loop đủ 10 phút"), ("1h", "1h", "loop đủ 1 giờ")):
            act = self.bulk_presets.addAction(f"{p_txt}   {note}")
            act.triggered.connect(lambda _=False, v=p_val: self._quick_plays(v))
        self.bulk_drop = QPushButton()
        self.bulk_drop.setObjectName("ghost")
        self.bulk_drop.setProperty("icononly", True)
        icons.bind(self.bulk_drop, "down", 14, "text_2")
        self.bulk_drop.setIconSize(QSize(14, 14))
        self.bulk_drop.setFixedWidth(30)
        self.bulk_drop.setToolTip("Giá trị hay dùng: ×1, ×10, ×70, 10 phút, 1 giờ (chọn là áp luôn cho các dòng đang chọn)")
        self.bulk_drop.clicked.connect(
            lambda: self.bulk_presets.exec(self.bulk.mapToGlobal(self.bulk.rect().bottomLeft())))
        self.bulk_apply = b_apply = QPushButton("Áp dụng")
        b_apply.setObjectName("accentBtn")
        b_apply.clicked.connect(self._apply_bulk)

        st_on = QPushButton("Bật")
        st_on.setObjectName("pill")
        st_on.setIcon(icons.icon("check", 13))
        st_on.setIconSize(QSize(13, 13))
        st_on.clicked.connect(lambda: self._set_stretch(True))
        st_off = QPushButton("Bỏ")
        st_off.setObjectName("pill")
        st_off.clicked.connect(lambda: self._set_stretch(False))
        self.stretch_buttons = (st_on, st_off)
        self.stretch_box = QWidget()  # "Tự giãn: Bật / Bỏ" — chỉ khi chế độ độ dài là tự giãn (ẩn / hiện cả cụm)
        sbl = QHBoxLayout(self.stretch_box)
        sbl.setContentsMargins(0, 0, 0, 0)
        sbl.setSpacing(4)
        sbl.addWidget(QLabel("Tự giãn"))
        sbl.addWidget(st_on)
        sbl.addWidget(st_off)

        self.bulk_loop = w.xf_spin()
        self.bulk_next = w.xf_spin()
        self.bulk_loop.setValue(1.0)
        self.bulk_next.setValue(1.0)
        for sb in (self.bulk_loop, self.bulk_next):
            sb.setMaximumWidth(78)
        x_apply = QPushButton("Áp dụng nối")
        x_apply.clicked.connect(self._apply_xfade)
        x_clear = QPushButton("Bỏ nối")
        x_clear.setObjectName("pill")
        x_clear.clicked.connect(lambda: self._apply_xfade(clear=True))
        self.undo_btn = QPushButton()
        self.undo_btn.setObjectName("ghost")
        self.undo_btn.setProperty("icononly", True)
        self.undo_btn.setFixedSize(30, 30)
        self.undo_btn.setIcon(icons.icon("undo", 15, "text_2"))
        self.undo_btn.setIconSize(QSize(15, 15))
        self.undo_btn.setToolTip("Hoàn tác (Ctrl+Z): quay lại bước trước trong bảng clip — số lần phát, cắt đoạn, nối, "
                                 "ghim, nhân bản, xoá dòng, đổi thứ tự…")
        self.undo_btn.setEnabled(False)
        self.undo_btn.clicked.connect(self.undo)
        # Ctrl+Z dùng được khi đang ở trang Video dù đang bấm ở trình phát / dòng thời gian (nằm ngoài trang này);
        # đang gõ chữ / số trong một ô thì Ctrl+Z vẫn là hoàn tác chữ của ô đó
        undo_key = QShortcut(QKeySequence.StandardKey.Undo, self)
        undo_key.setContext(Qt.ShortcutContext.WindowShortcut)
        undo_key.activated.connect(self._undo_key)
        self._history: list[list[ClipItem]] = []
        self._pending: list[ClipItem] | None = None  # bước sửa chữ / số đang chờ ghi (gộp các lần gõ liên tiếp)
        self._restoring = False
        self._hist_timer = QTimer(self)
        self._hist_timer.setSingleShot(True)
        self._hist_timer.setInterval(250)
        self._hist_timer.timeout.connect(self._flush_pending)
        preview_btn = QPushButton("Xem thử nối")
        preview_btn.setObjectName("pill")
        preview_btn.setIcon(icons.icon("play", 13))
        preview_btn.setIconSize(QSize(13, 13))
        preview_btn.clicked.connect(self._preview_seam)

        self.bulk_cut_start = QDoubleSpinBox()
        self.bulk_cut_end = QDoubleSpinBox()
        for sb in (self.bulk_cut_start, self.bulk_cut_end):
            sb.setRange(0, 600)
            sb.setDecimals(1)
            sb.setSingleStep(0.5)
            sb.setSuffix(" s")
            sb.setMaximumWidth(84)
            sb.setValue(2.0)
        cut_apply = QPushButton("Áp dụng cắt")
        cut_apply.clicked.connect(self._apply_cut)
        cut_reset = QPushButton("Lấy toàn bộ")
        cut_reset.setObjectName("pill")
        cut_reset.clicked.connect(lambda: self._apply_cut(reset=True))
        dup_btn = QPushButton("Nhân bản")
        dup_btn.setObjectName("pill")
        dup_btn.setIcon(icons.icon("copy", 13))
        dup_btn.setIconSize(QSize(13, 13))
        dup_btn.clicked.connect(self._duplicate_selected)
        dup_key = QShortcut(QKeySequence("Ctrl+D"), self.list)
        dup_key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        dup_key.activated.connect(self._duplicate_selected)
        # Ctrl+C / Ctrl+V: chép các dòng đang chọn rồi dán xuống dưới dòng đang chọn (giữ số lần phát, cắt, crossfade).
        # Chỉ khi đang chọn trong bảng (đang sửa chữ trong một ô thì Ctrl+C / V vẫn là chép / dán chữ như thường).
        self._clipboard: list[tuple] = []
        for seq, fn in ((QKeySequence.StandardKey.Copy, self._copy_rows), (QKeySequence.StandardKey.Paste, self._paste_rows)):
            sc = QShortcut(QKeySequence(seq), self.list)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(fn)
        cut_dialog = QPushButton("Chọn đoạn…")
        cut_dialog.setObjectName("pill")
        cut_dialog.setIcon(icons.icon("scissors", 13))
        cut_dialog.setIconSize(QSize(13, 13))
        cut_dialog.clicked.connect(self._open_trim_selected)
        # tốc độ phát: một nút mở danh sách mức hay dùng, chọn là áp luôn cho các dòng đang chọn
        self.speed_menu = QMenu(self)
        self.speed_menu.setToolTipsVisible(True)
        notes = {0.5: "chậm một nửa · hình có thể hơi giật", 0.75: "chậm nhẹ · hình có thể hơi giật", 1.0: "tốc độ gốc",
                 2.0: "nhanh gấp đôi", 4.0: "nhanh gấp 4"}
        for v in speed_mod.STEPS:
            act = self.speed_menu.addAction(speed_mod.label(v) + (f"   {notes[v]}" if v in notes else ""))
            act.setData(v)
            act.triggered.connect(lambda _=False, x=v: self._set_speed(x))
        self.speed_other = self.speed_menu.addAction("Tốc độ khác…")
        self.speed_other.triggered.connect(self._ask_speed)
        self.speed_menu.addSeparator()
        self.speed_sound = self.speed_menu.addAction("Giữ tiếng gốc (không đổi giọng)")
        self.speed_sound.setCheckable(True)
        self.speed_sound.setToolTip("Bật: tiếng của clip nhanh / chậm theo hình nhưng giọng không the thé hay trầm đi.\n"
                                    "Tắt: clip đã đổi tốc độ sẽ im tiếng gốc. Nhạc nền không bị ảnh hưởng.")
        self.speed_sound.triggered.connect(self._set_speed_sound)
        self.speed_menu.aboutToShow.connect(self._sync_speed_menu)
        self.speed_btn = QPushButton("Tốc độ")
        self.speed_btn.setObjectName("pill")
        self.speed_btn.setIcon(icons.icon("zap", 13))
        self.speed_btn.setIconSize(QSize(13, 13))
        self.speed_btn.clicked.connect(
            lambda: self.speed_menu.exec(self.speed_btn.mapToGlobal(self.speed_btn.rect().bottomLeft())))
        # nút chỉ làm việc trên dòng đang chọn: chưa chọn thì mờ, chú thích nói lý do (xem _sync_sel_bar)
        self._sel_buttons: list[tuple[QPushButton, str]] = [
            (b_apply, "Gán số lần phát này cho các dòng đang chọn"),
            (cut_dialog, "Mở hộp thoại kéo chọn đoạn lấy, có ảnh khung đầu/cuối và xem thử"),
            (self.speed_btn, "Phát nhanh / chậm các dòng đang chọn (0.5x–4x), giữ hoặc tắt tiếng gốc của clip"),
            (dup_btn, "(Ctrl+D) Tạo bản sao của các dòng đang chọn ngay bên dưới — dùng khi muốn phát lại clip đó ở chỗ "
                      "khác, ví dụ A 10 phút → B → A 10 phút"),
            (cut_apply, "Bỏ số giây này ở đầu và cuối của các clip đang chọn (chỉ lấy đoạn giữa)"),
            (cut_reset, "Bỏ cắt: dùng nguyên clip cho các dòng đang chọn"),
            (x_apply, "Gán thời gian hoà hình (crossfade) Nối loop / Sang clip cho các dòng đang chọn"),
            (x_clear, "Bỏ hoà hình: các dòng đang chọn quay về nối thẳng (Cắt) ở cả 2 cột"),
            (preview_btn, "Xuất nhanh đoạn ngắn (clip đang chọn phát 2 lần rồi chuyển sang clip kế) để kiểm tra chỗ nối"),
            (st_on, "Đánh dấu Tự giãn cho các dòng đang chọn"),
            (st_off, "Bỏ đánh dấu Tự giãn cho các dòng đang chọn"),
        ]

        self.sel_bar = QFrame()
        self.sel_bar.setObjectName("quickBar")
        gl = QVBoxLayout(self.sel_bar)
        gl.setContentsMargins(theme.SP['lg'], theme.SP['sm'], theme.SP['sm'], theme.SP['sm'])
        gl.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(6)
        sel_ic = QLabel()
        icons.bind(sel_ic, "sliders", 14, "accent_text")
        self.sel_label = QLabel()
        self.sel_label.setProperty("role", "strong")
        self.sel_label.setMinimumWidth(40)
        self.sel_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.next_btn = w.ShrinkButton("Tiếp theo: Chọn nhạc")
        self.next_btn.setObjectName("nextStepBtn")
        self.next_btn.setIcon(icons.icon("arrow_right", 14, "text_on_accent"))
        self.next_btn.setIconSize(QSize(14, 14))
        self.next_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.next_btn.clicked.connect(lambda: self.nextStepRequested.emit())  # clicked(bool) → tín hiệu không đối số
        head.addWidget(sel_ic)
        head.addWidget(self.sel_label, 1)
        head.addWidget(self.next_btn)
        gl.addLayout(head)

        r_loop = QHBoxLayout()  # Lặp
        r_loop.addWidget(QLabel("Số lần phát"))
        r_loop.addWidget(self.bulk)
        for b in (self.bulk_drop, b_apply, self.speed_btn, cut_dialog, dup_btn, self.undo_btn):
            r_loop.addWidget(b)
        r_cut = QHBoxLayout()  # Cắt đoạn
        for wd in (QLabel("Cắt đoạn:"), QLabel("Bỏ đầu"), self.bulk_cut_start, QLabel("Bỏ cuối"), self.bulk_cut_end,
                   cut_apply, cut_reset):
            r_cut.addWidget(wd)
        r_join = QHBoxLayout()  # Nối / hoà hình
        for wd in (QLabel("Nối loop"), self.bulk_loop, QLabel("Sang clip"), self.bulk_next, x_apply, x_clear,
                   preview_btn, self.stretch_box):
            r_join.addWidget(wd)
        for row in (r_loop, r_cut, r_join):
            gl.addWidget(flow_row(row))  # tự xuống dòng khi khung hẹp → nút không bị cắt chữ
        self.list.itemSelectionChanged.connect(self._sync_sel_bar)

        self.count_label = QLabel("0 clip")
        self.count_label.setObjectName("chip")
        self.status = w.ElidedLabel("")  # thông báo ngắn trên thanh tiêu đề bảng: dài thì rút gọn, không chèn nút
        self.status.setObjectName("muted")
        # mẹo dùng bảng: chú thích khi rê chuột vào bảng (trước đây là một dòng chữ riêng dưới bảng)
        self.list.setToolTip("Kéo dòng để đổi thứ tự · Bấm đúp tên file để mở xem · Bấm đúp ô số để sửa · "
                             "Bấm 📌 / ★ trên dòng để ghim / đánh dấu clip mở đầu · Chuột phải mở menu · Ctrl+A chọn hết")

        # ----- dòng trạng thái một dòng: Sẵn sàng / lỗi + Xem thứ tự · Trộn lại · Thêm vào hàng đợi -----
        self._ready_html = ""
        self._ready_line = ""
        self._ready_warn = False
        self._problem = ""
        self._problem_busy = False  # _problem là "Đang đọc file…" (chờ, không phải lỗi): tông trung tính
        self.status_line = QFrame()
        self.status_line.setObjectName("statusLine")
        sl = QHBoxLayout(self.status_line)
        sl.setContentsMargins(10, 3, 4, 3)
        sl.setSpacing(6)
        self.status_icon = QLabel()  # ✓ sẵn sàng / ⓘ cần làm gì đó (vẽ bằng icon: chữ ✓ không phải phông nào cũng có)
        self.status_icon.setFixedSize(16, 16)
        self._status_ic: tuple[str, str] | None = None  # (icon, tone) đang vẽ — đổi bộ màu thì vẽ lại từ đây
        theme.on_change(self.status_icon, lambda _wd: self._paint_status_icon())  # đăng ký một lần duy nhất
        sl.addWidget(self.status_icon)
        self.status_text = w.ElidedLabel("")
        self.status_text.setTextFormat(Qt.TextFormat.PlainText)
        sl.addWidget(self.status_text, 1)
        self.preview_toggle = QPushButton("Xem thứ tự")
        self.preview_toggle.setObjectName("pill")
        self.preview_toggle.setIcon(icons.icon("eye", 13))
        self.preview_toggle.setIconSize(QSize(13, 13))
        self.preview_toggle.setCheckable(True)
        self.preview_toggle.setToolTip("Thứ tự sẽ xuất theo từng lượt, cảnh báo; khi trộn ngẫu nhiên: Xem đủ thứ tự, "
                                       "Dùng thứ tự này. Đổi mẫu xếp bảng")
        self.preview_toggle.toggled.connect(self._toggle_preview)
        self.reshuffle_btn = QPushButton("Trộn lại")
        self.reshuffle_btn.setObjectName("pill")
        self.reshuffle_btn.setIcon(icons.icon("refresh", 13))
        self.reshuffle_btn.setIconSize(QSize(13, 13))
        self.reshuffle_btn.setToolTip("Ra thứ tự ngẫu nhiên khác (đổi số mầm)")
        self.reshuffle_btn.clicked.connect(lambda: self.seed.setValue(random.randint(0, 999_999)))
        self.reshuffle_btn.setVisible(False)
        self.ready_add = w.ShrinkButton("Thêm vào hàng đợi")
        self.ready_add.setObjectName("accentBtn")
        self.ready_add.setIcon(icons.icon("plus", 13, "accent_text"))
        self.ready_add.setIconSize(QSize(13, 13))
        self.ready_add.setToolTip(self._ADD_TIP)
        self.ready_add.clicked.connect(self.queueAddRequested.emit)
        for b in (self.preview_toggle, self.reshuffle_btn, self.ready_add):
            sl.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        self.ready, self.ready_text = self.status_line, self.status_text  # tên cũ (kiểm thử luồng, ảnh hướng dẫn)

        # ----- khối chi tiết thứ tự (bấm "Xem thứ tự"): thứ tự trộn + lượt phát + Dùng thứ tự này / Đổi mẫu… -----
        self.order_detail = QFrame()
        self.order_detail.setObjectName("quickBar")
        od = QVBoxLayout(self.order_detail)
        od.setContentsMargins(theme.SP['md'], theme.SP['sm'], theme.SP['md'], theme.SP['sm'])
        od.setSpacing(6)
        self.shuffle_bar = QWidget()  # thứ tự trộn ngẫu nhiên (cùng số mầm luôn ra cùng thứ tự)
        sbv = QHBoxLayout(self.shuffle_bar)
        sbv.setContentsMargins(0, 0, 0, 0)
        sbv.setSpacing(8)
        sb_ic = QLabel()
        icons.bind(sb_ic, "shuffle", 15, "accent_text")
        sbv.addWidget(sb_ic, 0, Qt.AlignmentFlag.AlignTop)
        self.shuffle_text = QLabel()
        self.shuffle_text.setWordWrap(True)
        sbv.addWidget(self.shuffle_text, 1)
        self.shuffle_bar.setVisible(False)
        self._shuffle_order: list[int] = []
        od.addWidget(self.shuffle_bar)
        self.preview = QPlainTextEdit()
        self.preview.setMinimumHeight(56)
        self.preview.setMaximumHeight(84)
        self.preview.setReadOnly(True)
        self.preview.setMaximumBlockCount(500)
        od.addWidget(self.preview)
        self.shuffle_more = QPushButton("Xem đủ thứ tự…")
        self.shuffle_more.setObjectName("pill")
        self.shuffle_more.setIcon(icons.icon("queue", 13))
        self.shuffle_more.setToolTip("Mở cửa sổ riêng: mỗi clip một dòng — số thứ tự, tên, số lần, bắt đầu ở phút nào")
        self.shuffle_more.clicked.connect(self.shuffleDetailsRequested.emit)
        self.shuffle_keep = QPushButton("Dùng thứ tự này")
        self.shuffle_keep.setObjectName("accentBtn")
        self.shuffle_keep.setToolTip("Chép thứ tự đang thấy vào bảng (chuyển sang Theo thứ tự trong bảng) để sửa tay "
                                     "tiếp. Ctrl+Z để quay lại.")
        self.shuffle_keep.clicked.connect(lambda: self._freeze_order())
        self.template_btn = QPushButton("Đổi mẫu…")
        self.template_btn.setObjectName("pill")
        self.template_btn.setToolTip("Thư viện mẫu: chọn mẫu xếp khác cho bảng này")
        self.template_btn.clicked.connect(self._open_library)
        od_row = QHBoxLayout()
        od_row.setSpacing(6)
        for b in (self.shuffle_more, self.shuffle_keep):
            b.setVisible(False)
            od_row.addWidget(b)
        od_row.addStretch(1)
        od_row.addWidget(self.template_btn)
        od.addLayout(od_row)
        self.order_detail.setVisible(False)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        # hàng tiêu đề tự xuống dòng khi cột hẹp / chữ to (trước đây các nút bị ép hẹp, cắt chữ)
        top_box = QWidget()
        top_bar = w.FlowLayout(top_box, spacing=8)
        top_title = QLabel("Danh sách Clip & Ảnh")
        top_title.setObjectName("h2")
        top_bar.addWidget(top_title)
        top_bar.addWidget(self.count_label)
        # một nút "Xếp clip ▾" thay cho 3 nút rời (Xen kẽ nền / Xếp lần lượt / Thư viện mẫu) — bớt nút đứng ngang hàng
        self.arrange_btn = QPushButton("Xếp clip")
        self.arrange_btn.setObjectName("pill")
        self.arrange_btn.setIcon(icons.icon("repeat", 13))
        self.arrange_btn.setIconSize(QSize(13, 13))
        self.arrange_btn.setToolTip("Tự xếp bảng clip theo mẫu: xen kẽ clip nền, lần lượt từng loop, hoặc mẫu đã lưu")
        arrange_menu = QMenu(self.arrange_btn)
        arrange_menu.setToolTipsVisible(True)
        for ic, text, tip, fn in (
                ("repeat", "Xen kẽ clip nền…", "Nền ×70 → cảnh 2 → nền ×70 → cảnh 3 … theo tên file (clip nền có chữ "
                 "'loop' trong tên, cảnh chèn xếp theo số đầu tên)", self._open_interleave),
                ("sort", "Xếp lần lượt từng loop…", "Content → Loop1 ×60 → Loop2 ×60 → … : mỗi clip loop lặp N lần, clip "
                 "nội dung (không có chữ 'loop') ở đầu / cuối", self._open_sequence),
                ("queue", "Thư viện mẫu…", "Mọi mẫu xếp clip (có sẵn + của bạn) kèm ví dụ · tạo mẫu mới · lưu bảng hiện "
                 "tại thành mẫu (STT_loopB ×1 → STT_loopA ×57 → …)", self._open_library)):
            act = arrange_menu.addAction(icons.icon(ic, 14), text)
            act.setToolTip(tip)
            act.triggered.connect(lambda _=False, f=fn: f())
        self.arrange_btn.setMenu(arrange_menu)
        # tên cũ vẫn trỏ về nút xếp (ảnh hướng dẫn, code khác)
        self.interleave_btn = self.sequence_btn = self.table_preset_btn = self.arrange_btn
        top_bar.addWidget(self.arrange_btn)
        top_bar.addWidget(self.status)
        lv.addWidget(top_box)
        lv.addWidget(self.toolbar)
        # gợi ý khi vừa thêm file có clip nền (loop…) cùng các cảnh khác
        self.suggest = QFrame()
        self.suggest.setObjectName("suggestBar")
        sg = QHBoxLayout(self.suggest)
        sg.setContentsMargins(10, 6, 6, 6)
        sg_ic = QLabel()
        icons.bind(sg_ic, "repeat", 14, "accent_text")
        sg.addWidget(sg_ic)
        self.suggest_text = QLabel()
        self.suggest_text.setWordWrap(True)
        sg.addWidget(self.suggest_text, 1)
        self.suggest_go = sg_go = QPushButton("Xen kẽ ngay…")
        sg_go.setObjectName("accentBtn")
        sg_go.clicked.connect(lambda: self._open_library() if self._suggest_kind == "table"
                              else self._open_sequence() if self._suggest_kind == "sequence"
                              else self._open_interleave())
        self._suggest_kind = "interleave"
        sg.addWidget(sg_go)
        sg_close = QPushButton("Để sau")
        sg_close.setObjectName("ghost")
        sg_close.clicked.connect(lambda: motion.slide_visible(self.suggest, False))
        sg.addWidget(sg_close)
        self.suggest.setVisible(False)
        lv.addWidget(self.suggest)
        lv.addWidget(self.status_line)
        lv.addWidget(self.order_detail)
        lv.addWidget(self._build_seam_bar())
        from .aspect_hint import AspectHintBar
        self.aspect_bar = AspectHintBar()
        self.aspect_bar.picked.connect(self._apply_fit_choice)
        lv.addWidget(self.aspect_bar)
        self.list.setMinimumHeight(210)
        lv.addWidget(self.list, 1)
        lv.addWidget(self.sel_bar)
        self._sync_sel_bar()
        self._render_status()

        # ----- Khung cài đặt (inspector): cửa sổ chính đặt dưới trình phát, 4 thẻ -----
        # 1. Độ dài video
        self.length_mode = combo(LENGTH)
        self.target = hms_edit()
        self.fill = combo(FILL)
        self.reshuffle = QCheckBox("Mỗi lượt lặp lại xáo thứ tự mới")
        self.exact_end = QCheckBox("Cắt chính xác đúng thời lượng đích (kèm mờ dần)")
        self.stretch_hint = w.muted("Tick cột <b>Tự giãn</b> trong bảng cho các clip được phép tăng số lần phát. "
                                    "Clip không tick sẽ giữ nguyên số lần phát.")
        g_len = QGroupBox("Độ dài tổng của video")
        self.form_len = QFormLayout(g_len)
        self.form_len.setVerticalSpacing(8)
        self.form_len.addRow("Chế độ độ dài", self.length_mode)
        self.target_wrap = QWidget()
        self.target_wrap.setLayout(quick_buttons(
            self.target, (("30p", 1800), ("1h", 3600), ("2h", 7200), ("3h", 10800), ("10h", 36000))
        ))
        self.target_wrap.layout().setContentsMargins(0, 0, 0, 0)
        self.lbl_target = QLabel("Dài bao lâu")
        self.form_len.addRow(self.lbl_target, self.target_wrap)
        self.lbl_fill = QLabel("Cách lấp đầy")
        self.form_len.addRow(self.lbl_fill, self.fill)
        self.form_len.addRow(self.stretch_hint)
        self.form_len.addRow(self.reshuffle)
        self.form_len.addRow(self.exact_end)

        # 2. Thứ tự và ngẫu nhiên
        self.order = combo(ORDER)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2_000_000_000)
        dice = QPushButton("Đổi mầm")
        dice.setIcon(icons.icon("refresh", 13))
        dice.setIconSize(QSize(13, 13))
        dice.setToolTip("Tạo kết quả ngẫu nhiên khác (cùng số mầm luôn cho ra cùng kết quả)")
        dice.clicked.connect(lambda: self.seed.setValue(random.randint(0, 999_999)))
        self.seed_wrap = QWidget()
        seed_row = QHBoxLayout(self.seed_wrap)
        seed_row.setContentsMargins(0, 0, 0, 0)
        seed_row.setSpacing(6)
        seed_row.addWidget(self.seed, 1)
        seed_row.addWidget(dice)
        self.lbl_seed = QLabel("Số mầm (Seed)")
        g_order = QGroupBox("Thứ tự phát && Ngẫu nhiên")
        f_ord = QFormLayout(g_order)
        f_ord.setVerticalSpacing(8)
        f_ord.addRow("Thứ tự clip", self.order)
        f_ord.addRow(self.lbl_seed, self.seed_wrap)

        # 3. Intro / Outro
        self.intro = BookendRow("Intro", settings)
        self.outro = BookendRow("Outro", settings)
        self.bookend_audio = QCheckBox("Giữ nguyên tiếng gốc của Intro / Outro")
        g_book = QGroupBox("Intro / Outro cố định (đầu && cuối video)")
        f_book = QFormLayout(g_book)
        f_book.setVerticalSpacing(8)
        f_book.addRow("Intro", self.intro)  # nhãn ngắn: thẻ đã ghi rõ "đầu & cuối video"
        f_book.addRow("Outro", self.outro)
        f_book.addRow(self.bookend_audio)

        # 4. Hình ảnh & Khung hình
        self.frame = FramePanel()  # khung xuất: tỉ lệ + cỡ (lưu ở ExportSettings.resolution, cửa sổ chính đọc / ghi)
        self.frame.changed.connect(self._on_frame_changed)
        self.fit = combo(FIT)
        self.fit.setToolTip("Clip khác tỉ lệ khung xuất (vd clip ngang trong khung vuông) lấp khung thế nào:\n"
                            "• Viền đen: giữ nguyên hình, thêm dải đen\n"
                            "• Nền mờ: chính clip đó phóng to, làm mờ làm nền\n"
                            "• Cắt: bỏ bớt hai bên (clip rộng hơn khung) hoặc trên dưới (clip cao hơn), giữ phần giữa / "
                            "một bên\n"
                            "• Kéo giãn: kéo hình cho đầy khung (hình bị méo)")
        self.fade_out = QDoubleSpinBox()
        self.fade_out.setRange(0, 60)
        self.fade_out.setSingleStep(0.5)
        self.fade_out.setSuffix(" giây")
        self.fade_out.setDecimals(1)
        self.image_dur = QDoubleSpinBox()
        self.image_dur.setRange(0.5, 600)
        self.image_dur.setSingleStep(1)
        self.image_dur.setDecimals(1)
        self.image_dur.setSuffix(" giây")
        self.image_dur.setToolTip("Ảnh tĩnh (jpg, png…) trong bảng: mỗi lần phát dài bao nhiêu giây")
        g_frame = QGroupBox("Khung xuất")
        gf = QVBoxLayout(g_frame)
        gf.addWidget(self.frame)
        g_img = QGroupBox("Clip khác tỉ lệ && Ảnh tĩnh")
        f_img = QFormLayout(g_img)
        f_img.setVerticalSpacing(8)
        f_img.addRow("Cách lấp khung", self.fit)
        from .aspect_hint import AspectTiles
        self.fit_note = QLabel()  # có clip khác tỉ lệ: câu dẫn cho ô xem trước; không có: "Mọi clip đúng tỉ lệ…"
        self.fit_note.setObjectName("muted")
        self.fit_note.setWordWrap(True)
        self.fit_tiles = AspectTiles(58, note="")  # đang ở chính thẻ Khung hình
        self.fit_tiles.picked.connect(self._apply_fit_choice)
        f_img.addRow(self.fit_note)
        f_img.addRow(self.fit_tiles)
        f_img.setRowVisible(self.fit_note, False)
        f_img.setRowVisible(self.fit_tiles, False)
        self._f_img = f_img
        f_img.addRow("Mỗi ảnh tĩnh hiện", self.image_dur)
        f_img.addRow("Mờ dần cuối video", self.fade_out)

        # 5. Âm thanh gốc & Trộn nhạc
        self.source = combo(SOURCE)
        # âm lượng nhạc / tiếng gốc chỉnh ở Bảng trộn âm (trang 2, dùng chung mọi chế độ); ở đây chỉ giữ giá trị
        self._source_volume = 100
        self._music_volume = 100
        mix_btn = QPushButton("Chỉnh âm lượng ở Bảng trộn âm…")
        mix_btn.setObjectName("pill")
        mix_btn.setIcon(icons.icon("sliders", 13))
        mix_btn.setIconSize(QSize(13, 13))
        mix_btn.setToolTip("Âm lượng nhạc, tiếng gốc clip, từng lớp tiếng nền + nghe thử 20 giây")
        mix_btn.clicked.connect(self.mixerRequested.emit)
        g_audio = QGroupBox("Âm thanh clip && Phối trộn")
        f_aud = QFormLayout(g_audio)
        f_aud.setVerticalSpacing(8)
        f_aud.addRow("Tiếng gốc clip", self.source)
        self.denoise = combo(DENOISE)
        self.denoise.setToolTip("Lọc tạp âm trong tiếng gốc clip: gió, ù nền, tiếng xì — giữ tiếng bước chân, nước, "
                                "lửa… (như Premiere: Essential Sound → Reduce Noise).\n"
                                "Lần xuất đầu mỗi clip mất vài giây (≈ 3 giây cho 1 phút tiếng), lần sau dùng lại.\n"
                                "Nghe thử ở Bảng trộn âm.")
        f_aud.addRow(self._denoise_card())
        f_aud.addRow(w.muted("Âm lượng nhạc, tiếng gốc và tiếng nền chỉnh chung ở <b>Bảng trộn âm</b> (trang 2) — "
                             "có nút nghe thử 20 giây."))
        f_aud.addRow(mix_btn)

        # Tổ chức thành 2 sub-tab trên cột phải để không cần cuộn dọc
        tab1 = QWidget()
        t1_lay = QVBoxLayout(tab1)
        t1_lay.setContentsMargins(0, 4, 4, 0)
        t1_lay.setSpacing(8)
        t1_lay.addWidget(g_len)
        t1_lay.addWidget(g_order)
        t1_lay.addWidget(g_book)
        t1_lay.addStretch(1)

        def page_of(*groups: QWidget) -> QWidget:
            pg = QWidget()
            pl = QVBoxLayout(pg)
            pl.setContentsMargins(0, 4, 4, 0)
            pl.setSpacing(8)
            for g in groups:
                pl.addWidget(g)
            pl.addStretch(1)
            return pg

        tab_frame = page_of(g_frame, g_img)
        tab_audio = page_of(g_audio)

        from .look_panel import LookPanel
        self.look = LookPanel(settings, slider_spin_row)
        self.look.changed.connect(self._emit)
        look_scroll = QScrollArea()
        look_scroll.setWidgetResizable(True)
        look_scroll.setFrameShape(QFrame.Shape.NoFrame)
        look_scroll.setWidget(self.look)
        look_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        def scrolled(page: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(page)
            return sa

        self.right_tabs = QTabWidget()
        # thứ tự thẻ = TAB_KEYS; nhãn ngắn + biểu tượng (biểu tượng giúp nhận ra thẻ nhanh hơn đọc chữ)
        for page, text, tip in (
                (scrolled(tab1), "Độ dài", "Video dài bao lâu, thứ tự phát, Intro / Outro"),
                (scrolled(tab_frame), "Khung hình", "Khung xuất (tỉ lệ, cỡ), clip khác tỉ lệ lấp khung thế nào, ảnh tĩnh hiện "
                                                    "bao lâu, mờ dần cuối video"),
                (scrolled(tab_audio), "Tiếng", "Tiếng gốc clip, lọc tiếng gốc clip, âm lượng ở Bảng trộn âm"),
                (look_scroll, "Màu && Logo", "Chỉnh màu, đóng logo / khung PNG — có ảnh xem trước")):
            self.right_tabs.setTabToolTip(self.right_tabs.addTab(page, text), tip)
        self._tab_texts = {k: self.right_tabs.tabText(i) for i, k in enumerate(self.TAB_KEYS)}
        self._tab_icons = ("clock", "crop", "volume", "palette")
        self.right_tabs.setIconSize(QSize(15, 15))
        self.right_tabs.setDocumentMode(True)  # thanh tab trải hết bề ngang cột
        bar = self.right_tabs.tabBar()
        bar.setExpanding(False)  # thẻ rộng vừa chữ: biểu tượng đứng sát chữ, không bị đẩy ra mép
        bar.setElideMode(Qt.TextElideMode.ElideNone)  # không cắt chữ thành “Khung…”
        bar.setUsesScrollButtons(False)
        bar.setDrawBase(False)
        self._tabs_compact = None
        self._fit_tabs()
        self.right_tabs.installEventFilter(self)
        self.right_tabs.setMinimumWidth(390)
        left.setMinimumWidth(420)

        # khung cài đặt không nằm trong trang: cửa sổ chính đặt nó dưới trình phát (cột phải), bảng clip chiếm trọn trang
        self._inspector = QWidget(self)  # thuộc trang (cùng sống / chết); cửa sổ chính lấy sang khung dưới trình phát
        self._inspector.setObjectName("inspector")
        self._inspector.hide()  # trang đứng riêng (test): không đè lên bảng
        rp_lay = QVBoxLayout(self._inspector)
        rp_lay.setContentsMargins(0, 0, 0, 0)
        rp_lay.setSpacing(0)
        rp_lay.addWidget(self.right_tabs, 1)
        self.left_col = left
        self.timeline = TimelineBar()
        self.timeline.clipMoveRequested.connect(self.move_clip_row)  # kéo khối clip = đổi chỗ dòng

        # thông báo khi ở kiểu "Chỉ nhạc": trang này không dùng
        self.mode_banner = QWidget()
        mb = QHBoxLayout(self.mode_banner)
        mb.setContentsMargins(0, 0, 0, 0)
        mb_text = QLabel("Đang ở chế độ <b>Chỉ nhạc</b>: trang Video đã được bỏ qua. "
                         "Vào trang <b>Nhạc</b> để chọn bài, rồi trang <b>Xuất</b> để xuất file nhạc.")
        mb_text.setObjectName("info")
        mb_text.setWordWrap(True)
        mb_btn = QPushButton("Chuyển sang Video có nhạc")
        mb_btn.setIcon(icons.icon("video_music", 14))
        mb_btn.clicked.connect(lambda: self.switchModeRequested.emit("video_music"))
        mb.addWidget(mb_text, 1)
        mb.addWidget(mb_btn)
        self.mode_banner.hide()

        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        lay.addWidget(self.mode_banner)
        lay.addWidget(left, 1)

        self.source.currentIndexChanged.connect(self._on_source_changed)  # trước _emit: collect() thấy ngay
        for wdg in (self.order, self.length_mode, self.fill, self.fit, self.source, self.denoise):
            wdg.currentIndexChanged.connect(self._emit)
        self.fit.currentIndexChanged.connect(self._sync_fit)
        self._sync_fit()
        for wdg in (self.seed,):
            wdg.valueChanged.connect(self._emit)
        self.fade_out.valueChanged.connect(self._emit)
        self.image_dur.valueChanged.connect(self._on_image_dur)
        self.target.valueChanged.connect(self._emit)
        for wdg in (self.reshuffle, self.exact_end, self.bookend_audio):
            wdg.toggled.connect(self._emit)
        self.intro.changed.connect(self._emit)
        self.outro.changed.connect(self._emit)

    def inspector(self) -> QWidget:
        """Khung cài đặt của trang (các thẻ). Cửa sổ chính đặt nó dưới trình phát; luôn trả cùng một khung."""
        return self._inspector

    def show_tab(self, key: str) -> None:
        """Mở thẻ cài đặt theo khoá trong TAB_KEYS ("length" / "frame" / "audio" / "look")."""
        self.right_tabs.setCurrentIndex(self.TAB_KEYS.index(key))

    def _fit_tabs(self) -> None:
        """Thanh tab cài đặt vừa bề ngang cột: đủ chỗ thì chữ to + biểu tượng; chật thì bỏ biểu tượng (chữ vẫn to);
        rất chật (cỡ chữ lớn) mới thu chữ nhỏ một bậc — 4 thẻ không bao giờ bị cắt mép."""
        bar = self.right_tabs.tabBar()
        avail = max(1, self.right_tabs.width())
        for mode in ("full", "noicon", "small"):
            self._set_tab_mode(mode)
            if bar.sizeHint().width() <= avail:  # đo bằng cỡ thật (đã theo QSS), không ước lượng
                break

    def _set_tab_mode(self, mode: str) -> None:
        if mode == self._tabs_compact:
            return
        self._tabs_compact = mode
        bar = self.right_tabs.tabBar()
        for k, ic in enumerate(self._tab_icons):
            self.right_tabs.setTabIcon(k, icons.icon(ic, 15, "text", active_color="text_hi") if mode == "full" else QIcon())
        bar.setProperty("compact", mode)
        bar.style().unpolish(bar)
        bar.style().polish(bar)
        bar.updateGeometry()
        bar.update()

    def _toggle_preview(self, checked: bool) -> None:
        """Nút "Xem thứ tự" trên dòng trạng thái: mở / gập khối chi tiết thứ tự (lượt phát, thứ tự trộn, Đổi mẫu…)."""
        if self.isVisible():
            motion.slide_visible(self.order_detail, checked, 200)
        else:
            self.order_detail.setVisible(checked)
        self.preview_toggle.setText("Ẩn thứ tự" if checked else "Xem thứ tự")

    def _sync_sel_bar(self) -> None:
        """Thanh "Dòng đã chọn": đầu thanh nói đang chọn mấy dòng; nút chỉ làm trên dòng chọn thì mờ khi chưa chọn,
        chú thích nói lý do."""
        n = len(self.list.selectedItems())
        self.sel_label.setText(f"{n} dòng đã chọn" if n else "Bôi đen dòng để chỉnh nhiều dòng một lúc")
        self.sel_label.setToolTip("Ctrl / Shift + bấm để chọn nhiều dòng · Ctrl+A chọn hết")
        why = "\nChưa chọn dòng nào: bôi đen một hoặc nhiều dòng trong bảng trước (Ctrl / Shift + bấm, Ctrl+A chọn hết)."
        for b, tip in self._sel_buttons:
            b.setEnabled(n > 0)
            b.setToolTip(tip if n else tip + why)

    def _quick_plays(self, val: str) -> None:
        self.bulk.setText(val)
        if self.list.selectedItems():
            self._apply_bulk()

    # ---------- dữ liệu ----------
    def load(self, vs: VideoSettings) -> None:
        self._loading = True
        # lựa chọn nhớ tạm của dự án trước (khi đổi sang Chỉ video) không được lẫn sang dự án mới mở
        self._saved_length = None
        self._saved_source = None
        self._load_gen = getattr(self, "_load_gen", 0) + 1  # file đang đọc dở của dự án cũ: bỏ
        self.list.blockSignals(True)
        self.list.clear()
        self._thumb_waiting.clear()
        infos = w.probe.probe_many([c.path for c in vs.clips])
        for c, info in zip(vs.clips, infos):
            self.list.addTopLevelItem(self._make_item(c, info))
        self.list.blockSignals(False)
        set_combo(self.order, vs.order)
        self.seed.setValue(vs.seed)
        set_combo(self.length_mode, vs.length_mode)
        self.target.set_seconds(vs.target_duration, emit=False)
        set_combo(self.fill, vs.fill)
        self.reshuffle.setChecked(vs.reshuffle_each_round)
        self.exact_end.setChecked(vs.exact_end)
        self.fade_out.setValue(vs.fade_out)
        self.image_dur.setValue(vs.image_duration)
        set_combo(self.fit, vs.fit)  # crop / crop_l / crop_r / stretch… đều là mục của ô; giá trị lạ → Viền đen
        self._sync_fit()
        set_combo(self.source, vs.source_audio)
        set_combo(self.denoise, vs.denoise)
        self._source_volume, self._music_volume = vs.source_volume, vs.music_volume
        self.intro.set_path(vs.intro)
        self.intro.xf.setValue(vs.intro_xfade)
        self.outro.set_path(vs.outro)
        self.outro.xf.setValue(vs.outro_xfade)
        self.bookend_audio.setChecked(vs.bookend_audio)
        self.look.load(vs)
        self.list.blockSignals(True)
        self._refresh_rows()
        self.list.blockSignals(False)
        self._loading = False
        self._update_enabled()
        self._reset_history()
        self.suggest.setVisible(False)

    def collect(self) -> VideoSettings:
        vs = VideoSettings()
        vs.clips = [self._clip_from_item(it) for it in self.list.items()]
        vs.order = self.order.currentData()
        vs.seed = self.seed.value()
        vs.length_mode = self.length_mode.currentData()
        vs.target_duration = self.target.seconds()
        vs.fill = self.fill.currentData()
        vs.reshuffle_each_round = self.reshuffle.isChecked()
        vs.exact_end = self.exact_end.isChecked()
        vs.fade_out = self.fade_out.value()
        vs.fit = self.collect_fit()
        vs.image_duration = self.image_dur.value()
        vs.source_audio = self.source.currentData()
        vs.denoise = self.denoise.currentData() or "off"
        # kiểu Chỉ video tạm đổi ô hiển thị; khi lưu vẫn giữ lựa chọn của người dùng (Chỉ video không dùng nhạc nên
        # "trộn nhạc" = giữ tiếng gốc, "theo nhạc" = theo số lần phát) — quay lại kiểu có nhạc không bị mất
        if getattr(self, "_saved_source", None) and vs.source_audio == "only":
            vs.source_audio = self._saved_source
        if getattr(self, "_saved_length", None) and vs.length_mode == "manual":
            vs.length_mode = self._saved_length
        vs.source_volume, vs.music_volume = self._source_volume, self._music_volume
        vs.intro, vs.intro_xfade = self.intro.value(), self.intro.xf.value()
        vs.outro, vs.outro_xfade = self.outro.value(), self.outro.xf.value()
        vs.bookend_audio = self.bookend_audio.isChecked()
        self.look.fill(vs)
        return vs

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        music_only = mode == "music_only"
        video_only = mode == "video_only"
        self.mode_banner.setVisible(music_only)
        self.timeline.setEnabled(not music_only)
        self.left_col.setEnabled(not music_only)
        self._inspector.setEnabled(not music_only)
        # "Theo độ dài nhạc" vô nghĩa khi không có nhạc
        item = self.length_mode.model().item(self.length_mode.findData("music"))
        if item is not None:
            item.setEnabled(not video_only)
        # nhớ lựa chọn cũ để khi quay lại kiểu có nhạc thì trả lại đúng như trước
        if video_only and self.length_mode.currentData() == "music":
            self._saved_length = "music"
            set_combo(self.length_mode, "manual")
        elif not video_only and getattr(self, "_saved_length", None):
            if self.length_mode.currentData() == "manual":
                set_combo(self.length_mode, self._saved_length)
            self._saved_length = None
        # "Trộn tiếng gốc với nhạc nền" vô nghĩa khi ở chế độ Chỉ video
        mix_item = self.source.model().item(self.source.findData("mix"))
        if mix_item is not None:
            mix_item.setEnabled(not video_only)
        self._switching = True  # đổi ô do đổi kiểu sản phẩm, không phải người dùng chọn
        if video_only and self.source.currentData() == "mix":
            self._saved_source = "mix"
            set_combo(self.source, "only")
        elif not video_only and getattr(self, "_saved_source", None):
            if self.source.currentData() == "only":
                set_combo(self.source, self._saved_source)
            self._saved_source = None
        self._switching = False
        self._update_enabled()

    def _denoise_card(self) -> QFrame:
        """Thẻ Lọc tạp âm: viền nhấn + nhãn MỚI (tới khi dùng lần đầu) để dễ thấy; bật thì thẻ sáng hẳn."""
        card = QFrame()
        card.setObjectName("featureCard")
        self.denoise_card = card
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        ic = QLabel()
        icons.bind(ic, "waves", 18, "accent_text")
        ic.setFixedSize(18, 18)
        title = QLabel("Lọc tiếng gốc clip")
        title.setObjectName("featureTitle")
        self.denoise_new = QLabel("MỚI")
        self.denoise_new.setObjectName("newTag")
        self.denoise_new.setVisible(str(self.settings.value("new/denoise_seen", "")) != "1")
        head.addWidget(ic)
        head.addWidget(title)
        head.addWidget(self.denoise_new)
        head.addStretch(1)
        lay.addLayout(head)
        lay.addWidget(self.denoise)
        note = w.muted("Bỏ <b>gió, ù nền, tiếng xì</b> — giữ tiếng bước chân, nước, lửa… Như Premiere "
                       "<i>Reduce Noise</i>. Nghe thử ở Bảng trộn âm.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.denoise.currentIndexChanged.connect(self._on_denoise_changed)
        return card

    def _on_denoise_changed(self, *_) -> None:
        on = self.denoise.isEnabled() and self.denoise.currentData() not in (None, "off")
        theme.tag(self.denoise_card, state="on" if on else "")
        if on and not self._loading and self.denoise_new.isVisible():
            self.denoise_new.hide()  # đã thấy và dùng rồi: thôi nhắc MỚI
            self.settings.setValue("new/denoise_seen", "1")

    def _on_source_changed(self, *_) -> None:
        """Ở kiểu Chỉ video, người dùng tự chọn tiếng gốc (ô ở trang này hoặc Bảng trộn âm) → đó là lựa chọn mới:
        bỏ "trộn nhạc" đã nhớ, để Bảng trộn âm không bật ngược về và quay lại kiểu có nhạc vẫn giữ lựa chọn này."""
        if self._mode == "video_only" and not self._loading and not getattr(self, "_switching", False):
            self._saved_source = None
        self.denoise.setEnabled(self.source.currentData() != "off")  # tắt tiếng gốc thì không có gì để lọc
        self._on_denoise_changed()

    def set_preview(self, text: str) -> None:
        self.preview.setPlainText(text)

    # ---------- dòng ----------
    def _make_item(self, c: ClipItem, info: MediaInfo) -> QTreeWidgetItem:
        single_play = c.plays_mode == "fixed" and c.count <= 1
        plays = (w.fmt_play_seconds(c.play_seconds) if c.plays_mode == "duration"
                 else w.plays_text(c.plays_mode, c.count, c.min, c.max))
        it = self.list.new_item([Path(c.path).name, "", "", plays,
                                 "", "—" if single_play else w.xf_text(c.loop_xfade),
                                 w.xf_text(c.next_xfade), "", "", "",
                                 "—" if info.is_image else speed_mod.label(c.speed)], c.enabled)
        it.setCheckState(COL_STRETCH, Qt.CheckState.Checked if c.stretch else Qt.CheckState.Unchecked)
        it.setData(COL_MUSIC, ROLE_MUSIC, (bool(c.music), c.music_start or ""))
        self._show_music_cell(it)
        it.setData(0, w.ROLE_DATA, c)
        it.setData(0, w.ROLE_INFO, info)
        it.setToolTip(COL_NAME, c.path)
        waiting = self._thumb_waiting.setdefault(c.path, [])
        waiting[:] = [i for i in waiting if shiboken6.isValid(i)]  # dòng đã xoá khỏi bảng: bỏ
        first = not waiting
        waiting.append(it)
        if first:
            self.thumbs.request([c.path])
        it.setTextAlignment(COL_TRIM, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col in (COL_PLAYS, COL_LOOPXF, COL_NEXTXF, COL_DUR, COL_SPEED):  # số: căn phải, chữ số đều nhau (tabular)
            it.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return it

    def _clip_from_item(self, it: QTreeWidgetItem) -> ClipItem:
        old: ClipItem = it.data(0, w.ROLE_DATA)
        mode, lo, hi = w.parse_plays(it.text(COL_PLAYS)) or ("fixed", 1, 1)
        loop_txt = (it.text(COL_LOOPXF) or "").strip()
        loop_xf = old.loop_xfade if loop_txt in ("—", "-") else w.parse_xf(loop_txt)
        play_seconds = 0.0
        if mode == "duration":  # loop cho đủ thời lượng → ước tính số lần để hiển thị; số chính xác tính khi xuất
            play_seconds = float(lo)
            now = replace(old, speed=speed_mod.parse(it.text(COL_SPEED)) or old.speed)  # vừa sửa ô Tốc độ: theo số mới
            est = self._estimate_loops(it, play_seconds, now, loop_xf)
            lo = hi = est
        return ClipItem(path=old.path, enabled=it.checkState(0) == Qt.CheckState.Checked,
                        plays_mode=mode, count=lo if mode in ("fixed", "duration") else old.count, min=lo, max=hi,
                        play_seconds=play_seconds,
                        stretch=it.checkState(COL_STRETCH) == Qt.CheckState.Checked,
                        loop_xfade=loop_xf,
                        next_xfade=w.parse_xf(it.text(COL_NEXTXF)),
                        trim_start=old.trim_start, trim_end=old.trim_end,
                        music=self._music_of(it)[0], music_start=self._music_of(it)[1], pinned=old.pinned,
                        opener=old.opener, speed=speed_mod.parse(it.text(COL_SPEED)) or old.speed,
                        speed_mute=old.speed_mute)

    def _estimate_loops(self, it: QTreeWidgetItem, seconds: float, c: ClipItem, loop_xf: float) -> int:
        info: MediaInfo = it.data(0, w.ROLE_INFO)
        if info is None or not info.ok:
            return 1
        d = self.image_dur.value() if info.is_image else speed_mod.play_length(info.duration, c, MIN_KEEP)
        if seconds <= 0:
            return 0
        if seconds <= d:
            return 1
        x = min(loop_xf, d * 0.45)
        return 1 + int(-(-(seconds - d) // max(0.05, d - x)))

    def _refresh_rows(self) -> None:
        items = self.list.items()
        ref = next((it.data(0, w.ROLE_INFO) for it in items
                    if it.data(0, w.ROLE_INFO).ok and not it.data(0, w.ROLE_INFO).is_image), None)
        active = 0
        for it in items:
            self._refresh_row(it, ref)
            c: ClipItem = it.data(0, w.ROLE_DATA)
            if c.enabled and (c.count > 0 if c.plays_mode == "fixed" else c.max > 0):
                active += 1
        total = len(items)
        self.count_label.setText(f"{active}/{total} clip bật" if total else "0 clip")
        if hasattr(self, "timeline"):  # dòng thời gian cần biết dòng nào có nhạc (kéo mép đoạn nhạc, chuột phải khối)
            self.timeline.music_rows = [self._music_of(it)[0] for it in items]
        for it in items:
            self._show_music_cell(it)
        if hasattr(self, "seam_bar"):
            self._mark_seams()
            self._seam_timer.start()  # clip lặp mới / đổi đoạn lấy: đo chỗ nối ở luồng nền
        if hasattr(self, "sel_label"):  # thêm / xoá / hoàn tác dựng lại bảng khi đang chặn tín hiệu chọn dòng
            self._sync_sel_bar()

    def _refresh_row(self, it: QTreeWidgetItem, ref: MediaInfo | None) -> None:
        self._refresh_row_inner(it, ref)
        c: ClipItem = it.data(0, w.ROLE_DATA)
        pos = self._pin_pos(it) if c.pinned else 0
        lead, n_lead = self._opener_pos(it) if c.opener > 0 else (0, 0)
        speed = speed_mod.changed(c.speed) and not it.data(0, w.ROLE_INFO).is_image
        tag = (f"Ghim · vị trí {pos} · " if pos else "") + (f"Mở đầu · {lead}/{n_lead} · " if lead else "")
        tag += (f"{speed_mod.label(c.speed)}{' · tắt tiếng' if c.speed_mute else ''} · " if speed else "")
        it.setData(COL_NAME, w.ROLE_SUB, tag + it.text(COL_INFO))
        it.setData(COL_NAME, w.ROLE_SUB_COLOR, theme.qcolor("warn_text") if tag else it.foreground(COL_INFO).color())
        tip = c.path + (f"\nGhim: khi trộn ngẫu nhiên clip này luôn phát ở vị trí {pos} (thứ {pos} trong các dòng "
                        "bật) — kéo dòng để đổi chỗ; chuột phải → Ghim / bỏ ghim" if pos else "")
        tip += (f"\nClip mở đầu {lead}/{n_lead}: Thêm nhiều bản / Trộn bản mới cho mỗi bản mở đầu bằng một clip mở "
                "đầu (theo thứ tự đánh dấu), phía sau trộn ngẫu nhiên" if lead else "")
        if it.toolTip(COL_INFO):
            tip += "\n" + it.toolTip(COL_INFO)
        it.setToolTip(COL_NAME, tip)

    def _pin_pos(self, it: QTreeWidgetItem) -> int:
        """Vị trí của dòng ghim khi trộn: thứ mấy trong các dòng đang bật (0 = dòng tắt, không tính)."""
        if it.checkState(0) != Qt.CheckState.Checked:
            return 0
        k = 0
        for row in self.list.items():
            if row.checkState(0) == Qt.CheckState.Checked:
                k += 1
            if row is it:
                return k
        return 0

    def _opener_pos(self, it: QTreeWidgetItem) -> tuple[int, int]:
        """(thứ tự, tổng số) của clip mở đầu trong các clip mở đầu đang bật, theo thứ tự đánh dấu; (0, 0) nếu không."""
        rows = [r for r in self.list.items() if r.checkState(0) == Qt.CheckState.Checked
                and r.data(0, w.ROLE_DATA).opener > 0]
        rows.sort(key=lambda r: r.data(0, w.ROLE_DATA).opener)
        return (rows.index(it) + 1, len(rows)) if it in rows else (0, 0)

    def _toggle_opener(self, it: QTreeWidgetItem) -> None:
        """Đánh dấu / bỏ đánh dấu clip mở đầu (cả các dòng đang bôi đen): mỗi bản trộn mở đầu bằng một clip trong số
        này, theo thứ tự đánh dấu."""
        rows = self.list.selectedItems() if it.isSelected() else [it]
        on = it.data(0, w.ROLE_DATA).opener <= 0
        rank = max((r.data(0, w.ROLE_DATA).opener for r in self.list.items()), default=0)
        for row in sorted(rows, key=self.list.indexOfTopLevelItem):
            c = row.data(0, w.ROLE_DATA)
            if on and c.opener <= 0:
                rank += 1
                c.opener = rank
            elif not on:
                c.opener = 0
        self.list.blockSignals(True)
        self._refresh_rows()
        self.list.blockSignals(False)
        n = sum(1 for r in self.list.items() if r.data(0, w.ROLE_DATA).opener > 0)
        names = ", ".join(Path(r.data(0, w.ROLE_DATA).path).name for r in rows[:3]) + ("…" if len(rows) > 3 else "")
        if on:
            self.status.setText(f"Đã đánh dấu clip mở đầu: {names} ({n} clip mở đầu) — Thêm vào hàng đợi → Thêm nhiều "
                                "bản: mỗi bản mở đầu một clip.")
        else:
            self.status.setText(f"Đã bỏ đánh dấu mở đầu: {names} (còn {n} clip mở đầu).")
        self._emit(step=True)

    def _toggle_pin(self, it: QTreeWidgetItem) -> None:
        """Ghim / bỏ ghim (cả các dòng đang bôi đen nếu bấm vào một trong số đó): trộn ngẫu nhiên vẫn giữ đúng chỗ."""
        rows = self.list.selectedItems() if it.isSelected() else [it]
        on = not it.data(0, w.ROLE_DATA).pinned
        for row in rows:
            row.data(0, w.ROLE_DATA).pinned = on
        self.list.blockSignals(True)
        self._refresh_rows()
        self.list.blockSignals(False)
        names = ", ".join(Path(r.data(0, w.ROLE_DATA).path).name for r in rows[:3]) + ("…" if len(rows) > 3 else "")
        if not on:
            self.status.setText(f"Đã bỏ ghim {names} — trộn ngẫu nhiên sẽ xáo cả clip này.")
        elif self.order.currentData() == "shuffle":
            self.status.setText(f"Đã ghim {names}: trộn ngẫu nhiên vẫn giữ đúng chỗ (kéo dòng để đổi vị trí).")
        else:
            self.status.setText(f"Đã ghim {names} — chỉ có tác dụng khi Thứ tự clip là Ngẫu nhiên (thẻ Độ dài).")
        self._emit(step=True)

    def _refresh_row_inner(self, it: QTreeWidgetItem, ref: MediaInfo | None) -> None:
        info: MediaInfo = it.data(0, w.ROLE_INFO)
        c = self._clip_from_item(it)
        it.setData(0, w.ROLE_DATA, c)
        skipped = not c.enabled or (c.plays_mode == "fixed" and c.count == 0)
        it.setForeground(COL_NAME, theme.qcolor("text_disabled") if skipped else theme.qcolor("text"))
        it.setForeground(COL_PLAYS, theme.qcolor("text_disabled") if skipped else QColor(theme.T['accent_soft']))

        if not info.ok:
            it.setText(COL_INFO, f"LỖI: {info.error}")
            it.setForeground(COL_INFO, theme.qcolor("danger_text"))
            return
        if info.is_image:
            it.setText(COL_TRIM, "—")
            it.setForeground(COL_TRIM, theme.qcolor("text_disabled"))
            it.setToolTip(COL_TRIM, "Ảnh tĩnh: không cần cắt đoạn")
            d = self.image_dur.value()
            it.setText(COL_INFO, f"Ảnh {info.width}×{info.height} · {d:g}s/lần")
            it.setForeground(COL_INFO, theme.qcolor("text_disabled") if skipped else theme.qcolor("info_text"))
            it.setToolTip(COL_INFO, "Ảnh tĩnh — thời lượng mỗi lần phát chỉnh ở thẻ Khung hình")
        else:
            d = info.duration
            text = f"{info.width}×{info.height} · {info.fps_text()} fps · {info.duration:.1f}s"
            if info.has_audio:
                text += " · Có tiếng"
            if info.hdr:
                text += " · HDR"
            it.setText(COL_INFO, text)
            differs = ref is not None and (info.width, info.height, info.fps_text()) != (
                ref.width, ref.height, ref.fps_text())
            it.setForeground(COL_INFO, theme.qcolor("text_disabled") if skipped else (
                theme.qcolor("warn_text") if differs else
                theme.qcolor("info_text") if info.wide_gamut else theme.qcolor("text_muted")))
            tips = (["Khác thông số clip đầu tiên — sẽ được chuẩn hoá tự động khi xuất"] if differs else []) + (
                ["Clip HDR (điện thoại quay HDR / HDR10): app tự chuyển sang màu thường (SDR) khi xem trước và khi "
                 "xuất, nên màu không bị xỉn, tối. Xuất chậm hơn clip thường một chút."] if info.hdr else
                ["Clip gam màu rộng (bt2020): app tự đổi sang gam màu thường (bt709) khi xuất."] if info.wide_gamut
                else [])
            it.setToolTip(COL_INFO, "\n".join(tips))
            # đoạn lấy: thời lượng hiệu dụng sau khi bỏ đầu/cuối
            trimmed = c.trim_start > 0 or c.trim_end > 0
            d = speed_mod.play_length(info.duration, c, MIN_KEEP)
            it.setText(COL_TRIM, trim_text(info.duration, c.trim_start, c.trim_end))
            it.setForeground(COL_TRIM, theme.qcolor("text_disabled") if skipped else (
                theme.qcolor("warn_text") if trimmed else theme.qcolor("text_muted")))
            it.setToolTip(COL_TRIM, (f"Bỏ {c.trim_start:g}s đầu, {c.trim_end:g}s cuối → mỗi lần phát dài {d:.1f}s. "
                                     if trimmed else "Lấy toàn bộ clip. ") + "Bấm đúp để chọn đoạn lấy.")

        fast = speed_mod.changed(c.speed) and not info.is_image
        it.setText(COL_SPEED, "—" if info.is_image else speed_mod.label(c.speed))
        it.setForeground(COL_SPEED, theme.qcolor("text_disabled") if skipped or info.is_image else
                         theme.qcolor("warn_text") if fast else theme.qcolor("text_muted"))
        it.setToolTip(COL_SPEED, "Ảnh tĩnh: không có tốc độ" if info.is_image else
                      (f"Phát {speed_mod.label(c.speed)}: mỗi lần phát dài {d:.1f}s"
                       + (", tắt tiếng gốc" if c.speed_mute else ", giữ tiếng gốc") + ". " if fast else "Tốc độ gốc. ")
                      + "Bấm đúp để đổi.")

        # Cảnh báo crossfade vượt d <= L/2 hoặc khoá ô nối vòng lặp khi chỉ phát <= 1 lần
        single_play = c.plays_mode == "fixed" and c.count <= 1
        if single_play:
            it.setText(COL_LOOPXF, "—")
            it.setForeground(COL_LOOPXF, theme.qcolor("text_disabled"))
            it.setToolTip(COL_LOOPXF, "Clip phát 1 lần (không lặp) nên không có Nối loop")
        else:
            it.setText(COL_LOOPXF, w.xf_text(c.loop_xfade))
            if c.loop_xfade > d * 0.5:
                it.setForeground(COL_LOOPXF, theme.qcolor("danger_text"))
                it.setToolTip(COL_LOOPXF, f"Vượt quá 1/2 độ dài clip ({d * 0.5:.1f}s) — sẽ tự giới hạn khi xuất")
            else:
                it.setForeground(COL_LOOPXF, theme.qcolor("text_disabled") if skipped else theme.qcolor("text"))
                it.setToolTip(COL_LOOPXF, "")

        if c.next_xfade > d * 0.5:
            it.setForeground(COL_NEXTXF, theme.qcolor("danger_text"))
            it.setToolTip(COL_NEXTXF, f"Vượt quá 1/2 độ dài clip ({d * 0.5:.1f}s) — sẽ tự giới hạn khi xuất")
        else:
            it.setForeground(COL_NEXTXF, theme.qcolor("text_disabled") if skipped else theme.qcolor("text"))
            it.setToolTip(COL_NEXTXF, "")

        x = min(c.loop_xfade, d * 0.45)
        if c.plays_mode == "duration":
            n = c.count
            it.setText(COL_DUR, f"{w.fmt_dur(n * d - max(0, n - 1) * x)} · {n} lần" if n else "bỏ qua")
            it.setToolTip(COL_PLAYS, f"Loop cho đủ {w.fmt_play_seconds(c.play_seconds)} → khoảng {n} lần phát "
                                     f"(mỗi lần {d:.1f}s)")
        elif c.plays_mode == "fixed":
            it.setText(COL_DUR, w.fmt_dur(c.count * d - max(0, c.count - 1) * x) if c.count else "bỏ qua")
        else:
            lo = c.min * d - max(0, c.min - 1) * x
            hi = c.max * d - max(0, c.max - 1) * x
            it.setText(COL_DUR, f"{w.fmt_dur(lo)}–{w.fmt_dur(hi)}")
        it.setForeground(COL_DUR, theme.qcolor("text_disabled") if skipped else theme.qcolor("text"))

    # ---------- clip khác tỉ lệ khung xuất: cách lấp khung ----------
    def _sync_fit(self, *_) -> None:
        if hasattr(self, "_f_img"):
            self.fit_tiles.set_current(self.collect_fit())

    def _on_frame_changed(self) -> None:
        """Đổi khung xuất ở thẻ Khung hình: cửa sổ chính tính lại (khung nằm ở ExportSettings, không vào Hoàn tác của
        bảng clip)."""
        if not self._loading:
            self._update_enabled()
            self.changed.emit()

    def set_aspect_hint(self, out_w: int, out_h: int, clips: list[tuple[str, int, int, float]]) -> None:
        """Khung xuất và các clip đang dùng (cửa sổ chính gọi sau mỗi lần tính lại dòng thời gian): dải gợi ý phía
        trên bảng (chỉ khi đang Viền đen) + ô ảnh xem trước ở thẻ Khung hình khi có clip khác tỉ lệ (đổi bao nhiêu lần
        cũng được); mọi clip đúng tỉ lệ thì chỉ một dòng nhỏ báo chưa cần lấp khung."""
        from .aspect_hint import differs, shape
        fit = self.collect_fit()
        self.aspect_bar.update_hint(out_w, out_h, clips, fit)
        odd = [c for c in clips if differs(c[1], c[2], out_w, out_h)]
        show = bool(odd)
        self._f_img.setRowVisible(self.fit_note, show or bool(clips))
        self._f_img.setRowVisible(self.fit_tiles, show)
        if show:
            wider = odd[0][1] / odd[0][2] > out_w / out_h
            a, b = ("trái", "phải") if wider else ("trên", "dưới")  # ô chọn nói đúng phía của clip đang có
            self.fit.setItemText(self.fit.findData("crop_l"), f"Cắt · giữ {a}")
            self.fit.setItemText(self.fit.findData("crop_r"), f"Cắt · giữ {b}")
            self.fit_note.setText(f"Khung xuất {out_w}×{out_h} ({shape(out_w, out_h)}), {len(odd)} clip "
                                  f"{shape(odd[0][1], odd[0][2])} — xem trước, bấm để chọn:")
            self.fit_tiles.show_for(out_w, out_h, odd[0], fit)
        else:
            for value, label in FIT:
                self.fit.setItemText(self.fit.findData(value), label)
            self.fit_note.setText("Mọi clip đúng tỉ lệ khung — chưa cần lấp khung")

    def collect_fit(self) -> str:
        return self.fit.currentData() or "letterbox"

    def _apply_fit_choice(self, value: str) -> None:
        """Người dùng chọn một ô xem trước (dải gợi ý / thẻ Khung hình): đổi 'Clip khác tỉ lệ'."""
        self.fit.blockSignals(True)
        set_combo(self.fit, value)
        self.fit.blockSignals(False)
        self._sync_fit()
        label = self.fit.currentText()
        self.status.setText(f"Clip khác tỉ lệ: {label}. Đổi lại ở thẻ Khung hình.")
        self.notify.emit(f"Đã đổi cách lấp khung: {label}", "ok")
        self._emit()

    # ---------- chỗ nối khi lặp: đo, đánh dấu, đề xuất ----------
    def _build_seam_bar(self) -> QFrame:
        """Dải gợi ý khi clip lặp nhiều lần mà khung cuối khác hẳn khung đầu (lặp lại sẽ thấy giật). Chỉ đề xuất:
        hoà hình ở chỗ nối, làm bản xuôi–ngược, hoặc xem thử — người dùng chọn."""
        self._seam_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="seam")
        self._seam_pending: set[tuple] = set()
        self._seam_dismissed: set[tuple] = set()
        self._seam_rows: list[QTreeWidgetItem] = []
        self._seam_shown = False
        self._seam_timer = QTimer(self)
        self._seam_timer.setSingleShot(True)
        self._seam_timer.setInterval(700)
        self._seam_timer.timeout.connect(self._check_seams)
        self._seamMeasured.connect(self._mark_seams)
        bar = QFrame()
        bar.setObjectName("suggestBar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(12, 8, 8, 8)
        outer.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        ic = QLabel()
        icons.bind(ic, "repeat", 15, "warn_text")
        top.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        self.seam_text = QLabel()
        self.seam_text.setWordWrap(True)
        top.addWidget(self.seam_text, 1)
        outer.addLayout(top)
        lay = QHBoxLayout()  # nút ở dòng riêng: chung dòng với chữ thì chữ bị ép thành cột hẹp
        lay.setSpacing(8)
        lay.addStretch(1)
        xf = QPushButton("Hoà 1 s ở chỗ nối")
        xf.setObjectName("accentBtn")
        xf.setToolTip("Đặt Nối loop 1 s cho các clip bị giật: cuối lần phát mờ dần sang đầu lần sau (Ctrl+Z để bỏ)")
        xf.clicked.connect(self._seam_fix_xfade)
        boom = QPushButton("Xuôi–ngược…")
        boom.setObjectName("pill")
        boom.setIcon(icons.icon("refresh", 13))
        boom.setIconSize(QSize(13, 13))
        boom.setToolTip("Tạo bản clip chạy xuôi rồi chạy ngược (lưu cạnh file gốc): mỗi lần lặp nối khớp khung, "
                        "hợp với khói, nước, lửa, mây. Tiếng phần sau phát ngược.")
        boom.clicked.connect(lambda: self._boomerang_rows(None, self._seam_rows))
        look = QPushButton("Xem thử")
        look.setObjectName("pill")
        look.setIcon(icons.icon("play", 13))
        look.setIconSize(QSize(13, 13))
        look.setToolTip("Xuất nhanh đoạn ngắn: clip giật đầu tiên phát 2 lần để xem chỗ nối")
        look.clicked.connect(self._seam_preview)
        later = QPushButton("Để sau")
        later.setObjectName("ghost")
        later.clicked.connect(self._seam_dismiss)
        for b in (look, boom, xf, later):
            lay.addWidget(b)
        outer.addWidget(flow_row(lay))  # khung hẹp: nút tự xuống dòng
        bar.setVisible(False)
        self.seam_bar = bar
        return bar

    @staticmethod
    def _loops(c: ClipItem) -> bool:
        return c.enabled and ((c.plays_mode in ("fixed", "duration") and c.count > 1)
                              or (c.plays_mode == "random" and c.max > 1))

    def _seam_target(self, it: QTreeWidgetItem):
        """(ClipItem, MediaInfo) nếu dòng này là video được lặp nhiều lần; không thì None."""
        c: ClipItem = it.data(0, w.ROLE_DATA)
        info: MediaInfo = it.data(0, w.ROLE_INFO)
        if c is None or info is None or not info.ok or info.is_image or not info.has_video or not self._loops(c):
            return None
        return c, info

    def _check_seams(self) -> None:
        for it in self.list.items():
            t = self._seam_target(it)
            if t is None:
                continue
            c, info = t
            k = seam_mod.key(c.path, c.trim_start, c.trim_end)
            done, _res = seam_mod.cached(c.path, c.trim_start, c.trim_end)
            if done or k in self._seam_pending:
                continue
            self._seam_pending.add(k)

            def job(c=c, info=info, k=k) -> None:
                try:
                    seam_mod.measure_cached(c.path, info.duration, float(info.fps or 0), c.trim_start, c.trim_end)
                finally:
                    self._seam_pending.discard(k)
                    try:
                        self._seamMeasured.emit()
                    except RuntimeError:  # cửa sổ đã đóng
                        pass

            self._seam_pool.submit(job)

    def _mark_seams(self) -> None:
        """Ô "Nối loop" của clip lặp bị giật (đang Cắt thẳng): tô cảnh báo + lời khuyên; dải gợi ý phía trên bảng."""
        rows: list[tuple[QTreeWidgetItem, seam_mod.Seam]] = []
        was = self.list.blockSignals(True)
        for it in self.list.items():
            t = self._seam_target(it)
            if t is None:
                continue
            c, _info = t
            done, res = seam_mod.cached(c.path, c.trim_start, c.trim_end)
            if not (done and res and res.jumpy and c.loop_xfade <= 0):
                continue
            rows.append((it, res))
            it.setForeground(COL_LOOPXF, theme.qcolor("warn_text"))
            it.setToolTip(COL_LOOPXF, f"Chỗ nối bị giật: khung cuối khác khung đầu ~{res.times:.0f} lần mức bình "
                                      "thường giữa hai khung liền nhau. Đề xuất: Nối loop 1 s, hoặc chuột phải → Tạo "
                                      "bản lặp xuôi–ngược.")
        self.list.blockSignals(was)
        self._seam_rows = [it for it, _r in rows]
        keys = {seam_mod.key(c.path, c.trim_start, c.trim_end)
                for c in (it.data(0, w.ROLE_DATA) for it in self._seam_rows)}
        show = bool(keys - self._seam_dismissed)
        if show:
            names = list(dict.fromkeys(Path(it.data(0, w.ROLE_DATA).path).stem for it in self._seam_rows))
            few = ", ".join(f"<b>{n}</b>" for n in names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
            worst = max(r.times for _it, r in rows)
            self.seam_text.setText(
                f"Lặp lại sẽ thấy <b>giật ở chỗ nối</b>: {few} — khung cuối khác khung đầu tới ~{worst:.0f} lần mức "
                "bình thường. <b>Đề xuất:</b> hoà 1 s ở chỗ nối (mờ dần sang lần lặp sau), hoặc làm bản "
                "<b>xuôi–ngược</b> (chạy xuôi rồi ngược, nối khớp từng khung).")
        if show != self._seam_shown:  # theo trạng thái muốn có (đang trượt dở thì isVisible chưa đúng)
            self._seam_shown = show
            if self.isVisible():
                motion.slide_visible(self.seam_bar, show)
            else:
                self.seam_bar.setVisible(show)

    def _seam_dismiss(self) -> None:
        for it in self._seam_rows:
            c: ClipItem = it.data(0, w.ROLE_DATA)
            self._seam_dismissed.add(seam_mod.key(c.path, c.trim_start, c.trim_end))
        self._seam_shown = False
        motion.slide_visible(self.seam_bar, False)

    def _seam_fix_xfade(self) -> None:
        rows = [it for it in self._seam_rows if shiboken6.isValid(it)]
        if not rows:
            return
        self.list.blockSignals(True)
        for it in rows:
            c: ClipItem = it.data(0, w.ROLE_DATA)
            info: MediaInfo = it.data(0, w.ROLE_INFO)
            d = max(0.2, speed_mod.play_length(info.duration, c, MIN_KEEP))
            c.loop_xfade = min(1.0, round(d * 0.45, 1))
            it.setData(0, w.ROLE_DATA, c)
            it.setText(COL_LOOPXF, w.xf_text(c.loop_xfade))
        self._refresh_rows()
        self.list.blockSignals(False)
        self.status.setText(f"Đã đặt Nối loop 1 s cho {len(rows)} clip — Ctrl+Z để bỏ.")
        self._emit(step=True)

    def _seam_preview(self) -> None:
        rows = [it for it in self._seam_rows if shiboken6.isValid(it)]
        if rows:
            self.list.setCurrentItem(rows[0])
            self.previewSeamRequested.emit(self.list.indexOfTopLevelItem(rows[0]))

    def _boomerang_rows(self, it: QTreeWidgetItem | None, rows: list[QTreeWidgetItem] | None = None) -> None:
        """Tạo bản xuôi–ngược cho các dòng (chuột phải: các dòng đang chọn) rồi cho các dòng đó dùng file mới.
        File mới nằm cạnh file gốc (…_XuoiNguoc.mp4), lấy đúng đoạn đang cắt; Ctrl+Z quay lại file cũ."""
        from .boomerang_runner import job_key, make_all
        if rows is None:
            rows = self.list.selectedItems()
            if it is not None and it not in rows:
                rows = [it]
        vids = []
        for r in rows:
            if not shiboken6.isValid(r):
                continue
            info: MediaInfo = r.data(0, w.ROLE_INFO)
            if info is not None and info.ok and info.has_video and not info.is_image:
                vids.append(r)
        if not vids:
            QMessageBox.information(self, "Lặp xuôi–ngược", "Chọn ít nhất một video (ảnh tĩnh không cần).")
            return
        jobs = [(c.path, c.trim_start, c.trim_end) for c in (r.data(0, w.ROLE_DATA) for r in vids)]
        self._flush_pending()
        self._push_history()
        results, errors, cancelled = make_all(self.window(), jobs)
        made = {k: (out, info) for k, out, info in results}
        changed = 0
        self.list.blockSignals(True)
        for row in vids:  # chỉ các dòng được chọn: dòng khác dùng cùng file (vd phát 1 lần) giữ nguyên
            if not shiboken6.isValid(row) or (idx := self.list.indexOfTopLevelItem(row)) < 0:
                continue
            c: ClipItem = row.data(0, w.ROLE_DATA)
            hit = made.get(job_key(c.path, c.trim_start, c.trim_end))
            if not hit:
                continue
            out, info = hit
            was_sel = row.isSelected()
            new = self._make_item(replace(c, path=out, trim_start=0.0, trim_end=0.0), info)
            self.list.takeTopLevelItem(idx)
            self.list.insertTopLevelItem(idx, new)
            new.setSelected(was_sel)
            changed += 1
        self._refresh_rows()
        self.list.blockSignals(False)
        if changed:
            names = ", ".join(Path(o).name for o, _i in list(made.values())[:2])
            self.status.setText(f"Đã tạo {names} cạnh file gốc — {changed} dòng dùng bản xuôi–ngược. "
                                "Ctrl+Z để quay lại.")
            self.notify.emit(f"Xong bản lặp xuôi–ngược ({len(made)} clip)", "ok")
            self._emit(step=True)
        if errors:
            QMessageBox.warning(self, "Lặp xuôi–ngược", "Không tạo được:\n" + "\n".join(errors[:5]))
        elif cancelled and not changed:
            self.status.setText("Đã huỷ tạo bản xuôi–ngược.")

    def _on_thumb(self, path: str, img) -> None:
        items = self._thumb_waiting.pop(path, None)
        if not items or img.isNull():
            return
        icon = QIcon(QPixmap.fromImage(img))  # giải mã đã làm ở luồng nền; ở đây chỉ đổi sang QPixmap
        self.list.blockSignals(True)
        for it in items:
            if shiboken6.isValid(it):  # dòng đã bị xoá khỏi bảng thì bỏ qua
                it.setIcon(COL_NAME, icon)
        self.list.blockSignals(False)

    def _fit_cols(self) -> None:
        """Narrow table (big fonts / small window): the name column keeps ~16 readable characters; the least
        important columns (Tốc độ, Sang clip, Đoạn lấy, Nối loop) hide until it fits. Their values stay in the cell
        tooltips; a changed speed is also written under the clip name."""
        lst, fm = self.list, self.list.fontMetrics()
        need = fm.horizontalAdvance("0") * 18 + w.ThumbLoader.W + 44
        shown = [c for c in (COL_PLAYS, COL_DUR, COL_TRIM, COL_LOOPXF, COL_NEXTXF, COL_SPEED)]
        if not lst.isColumnHidden(COL_MUSIC):
            shown.append(COL_MUSIC)
        for c in (COL_SPEED, COL_NEXTXF, COL_TRIM, COL_LOOPXF):
            lst.setColumnHidden(c, False)
        sizes = {c: max(lst.header().sectionSizeHint(c), lst.sizeHintForColumn(c) + 16) for c in shown}
        free = lst.viewport().width() - sum(sizes.values()) - lst.columnWidth(COL_MARK)
        hide = []
        for c in (COL_SPEED, COL_NEXTXF, COL_TRIM, COL_LOOPXF):
            if free >= need:
                break
            free += sizes[c]
            hide.append(c)
        for c in hide:
            lst.setColumnHidden(c, True)

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.list.viewport() and ev.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._fit_cols)
        elif ev.type() == QEvent.Type.Resize and obj is getattr(self, "right_tabs", None):
            self._fit_tabs()  # cột cài đặt đổi bề ngang: thanh tab gọn / đầy đủ cho vừa
        return super().eventFilter(obj, ev)

    def _side_need(self) -> int:
        """Bề rộng tối thiểu thật của cột cài đặt = thẻ rộng nhất (đo theo cỡ chữ đang dùng) + thanh cuộn."""
        need = 0
        for i in range(self.right_tabs.count()):
            pg = self.right_tabs.widget(i)
            inner = pg.widget() if hasattr(pg, "widget") and pg.widget() is not None else pg
            need = max(need, inner.minimumSizeHint().width())
        return max(390, need + self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent) + 6)

    def adapt(self, width: int, height: int = 0) -> None:
        """Gọi từ cửa sổ chính khi đổi kích thước. Bảng clip chiếm trọn trang (khung cài đặt nằm dưới trình phát, không
        còn xếp xuống dưới bảng); ở đây chỉ giữ khung cài đặt không hẹp hơn nội dung thẻ rộng nhất (đo theo cỡ chữ đang
        dùng) để ô không bị cắt mép."""
        side = self._side_need()
        if self._inspector.minimumWidth() != side:
            self._inspector.setMinimumWidth(side)

    def _open_file(self, path: str) -> None:
        """Bấm đúp tên file: mở bằng app mặc định (tự phát) → trình phát chính dừng trước."""
        self.media_dialog_opening.emit()
        w.open_with_default_app(path)

    # ---------- cắt đoạn lấy ----------
    def _on_double_click(self, it: QTreeWidgetItem, column: int) -> None:
        if column == COL_TRIM:
            self._open_trim(it)

    def _open_trim_selected(self) -> None:
        sel = self.list.selectedItems()
        if not sel:
            QMessageBox.information(self, "Chưa chọn clip", "Bôi đen một (hoặc nhiều) clip để chọn đoạn lấy.")
            return
        self._open_trim(sel[0])

    def _open_trim(self, it: QTreeWidgetItem) -> None:
        info: MediaInfo = it.data(0, w.ROLE_INFO)
        c: ClipItem = it.data(0, w.ROLE_DATA)
        if not info.ok or info.is_image:
            QMessageBox.information(self, "Không cắt được", "Ảnh tĩnh hoặc file lỗi thì không cần cắt đoạn.")
            return
        sel = [s for s in self.list.selectedItems() if not s.data(0, w.ROLE_INFO).is_image]
        if it not in sel:
            sel = [it]
        self.media_dialog_opening.emit()  # hộp thoại tự phát đoạn cắt: trình phát chính dừng, không kêu chồng
        dlg = TrimDialog(c.path, info.duration, c.trim_start, c.trim_end, len(sel), self)
        ok = dlg.exec() == TrimDialog.DialogCode.Accepted
        values = dlg.result_values
        w.dispose(dlg)  # nhả QMediaPlayer + ảnh khung hình (trước đây mỗi lần mở lại đọng thêm một bộ)
        if not ok or not values:
            return
        a, b, all_sel = values
        self._set_trim(sel if all_sel else [it], a, b)

    def _apply_cut(self, reset: bool = False) -> None:
        sel = self._selected_or_warn()
        if sel:
            a, b = (0.0, 0.0) if reset else (self.bulk_cut_start.value(), self.bulk_cut_end.value())
            self._set_trim(sel, a, b)

    def _set_trim(self, items: list[QTreeWidgetItem], a: float, b: float) -> None:
        """Gán đoạn lấy cho nhiều clip. Số giây áp cho từng clip được kẹp theo độ dài clip đó (giống lúc xuất,
        core.timeline): clip ngắn hơn đoạn cắt không hiện "7.8–8.3s" trong khi xuất thật lấy 7.5–8.0s."""
        self.list.blockSignals(True)
        for it in items:
            info: MediaInfo = it.data(0, w.ROLE_INFO)
            if not info.ok or info.is_image:
                continue
            c: ClipItem = it.data(0, w.ROLE_DATA)
            c.trim_start, c.trim_end = clamp_trim(info.duration, a, b)
            it.setData(0, w.ROLE_DATA, c)
        self._refresh_rows()
        self.list.blockSignals(False)
        self._emit(step=True)

    # ---------- tốc độ phát ----------
    def _speed_rows(self) -> list[QTreeWidgetItem]:
        """Các dòng video đang chọn (ảnh tĩnh / file lỗi không có tốc độ)."""
        return [it for it in self.list.selectedItems()
                if it.data(0, w.ROLE_INFO).ok and not it.data(0, w.ROLE_INFO).is_image]

    def _speed_menu_for(self, it: QTreeWidgetItem) -> None:
        """Chuột phải một dòng: danh sách tốc độ cho dòng đó (hoặc cả các dòng đang bôi đen)."""
        if not it.isSelected():
            self.list.clearSelection()
            it.setSelected(True)
        self.speed_menu.exec(QCursor.pos())

    def _sync_speed_menu(self) -> None:
        rows = [it.data(0, w.ROLE_DATA) for it in self._speed_rows()]
        for act in self.speed_menu.actions():
            if act.data() is not None:
                act.setEnabled(bool(rows))
        self.speed_other.setEnabled(bool(rows))
        self.speed_sound.setEnabled(bool(rows))
        self.speed_sound.setChecked(not rows or not all(c.speed_mute for c in rows))

    def _ask_speed(self) -> None:
        rows = self._speed_rows()
        if not rows:
            return
        value, ok = QInputDialog.getDouble(self, "Tốc độ khác", f"Tốc độ cho {len(rows)} clip (0.5 đến 4):",
                                           rows[0].data(0, w.ROLE_DATA).speed, speed_mod.MIN, speed_mod.MAX, 2)
        if ok:
            self._set_speed(value)

    def _set_speed(self, value: float) -> None:
        """Phát nhanh / chậm các dòng đang chọn (một bước Hoàn tác)."""
        if not self._selected_or_warn():
            return
        rows = self._speed_rows()
        if not rows:
            self.status.setText("Ảnh tĩnh không có tốc độ — thời lượng ảnh chỉnh ở thẻ Khung hình.")
            return
        value = speed_mod.clamp(value)
        self.list.blockSignals(True)
        for it in rows:
            it.setText(COL_SPEED, speed_mod.label(value))
        self._refresh_rows()
        self.list.blockSignals(False)
        what = "về tốc độ gốc" if not speed_mod.changed(value) else f"phát {speed_mod.label(value)}"
        slow = " Phát chậm thì khung hình được lặp lại nên chuyển động có thể hơi giật." if value < 1 else ""
        self.status.setText(f"{len(rows)} clip {what} — Ctrl+Z để hoàn tác.{slow}")
        self._emit(step=True)

    def _set_speed_sound(self, keep: bool) -> None:
        """Giữ / tắt tiếng gốc của các dòng đang chọn khi đã đổi tốc độ."""
        rows = self._speed_rows()
        if not rows:
            return
        self.list.blockSignals(True)
        for it in rows:
            c: ClipItem = it.data(0, w.ROLE_DATA)
            c.speed_mute = not keep
            it.setData(0, w.ROLE_DATA, c)
        self._refresh_rows()
        self.list.blockSignals(False)
        self.status.setText(f"{len(rows)} clip: " + ("giữ tiếng gốc khi đổi tốc độ, giọng không đổi." if keep else
                                                     "tắt tiếng gốc khi đã đổi tốc độ."))
        self._emit(step=True)

    # ---------- nhân bản dòng ----------
    def _copy_rows(self) -> None:
        sel = sorted(self.list.selectedItems(), key=self.list.indexOfTopLevelItem)
        if not sel:
            return
        self._clipboard = [(self._clip_from_item(it), it.data(0, w.ROLE_INFO), it.text(COL_PLAYS), it.text(COL_LOOPXF),
                            it.text(COL_NEXTXF)) for it in sel]
        self.status.setText(f"Đã chép {len(sel)} dòng — chọn chỗ muốn dán rồi bấm Ctrl+V (dán ngay bên dưới).")

    def _paste_rows(self) -> None:
        if not self._clipboard:
            self.status.setText("Chưa chép dòng nào — bôi đen các dòng rồi bấm Ctrl+C trước.")
            return
        sel = self.list.selectedItems()
        pos = max(self.list.indexOfTopLevelItem(it) for it in sel) + 1 if sel else self.list.topLevelItemCount()
        self.list.blockSignals(True)
        new_items = []
        for k, (c, info, plays, loop_xf, next_xf) in enumerate(self._clipboard):
            it = self._make_item(ClipItem(**c.__dict__), info)
            self.list.insertTopLevelItem(pos + k, it)
            it.setText(COL_PLAYS, plays)
            it.setText(COL_LOOPXF, loop_xf)
            it.setText(COL_NEXTXF, next_xf)
            new_items.append(it)
        self._refresh_rows()
        self.list.blockSignals(False)
        self.list.clearSelection()
        for it in new_items:
            it.setSelected(True)
        self.list.scrollToItem(new_items[-1])
        self.status.setText(f"Đã dán {len(new_items)} dòng — Ctrl+Z để hoàn tác.")
        self._emit(step=True)

    def _duplicate_selected(self) -> None:
        sel = self._selected_or_warn()
        if not sel:
            return
        news = [self._duplicate(it, emit=False) for it in sorted(sel, key=self.list.indexOfTopLevelItem, reverse=True)]
        self.list.clearSelection()
        for new in news:
            new.setSelected(True)
        if len(news) > 1:
            self.status.setText(f"Đã nhân bản {len(news)} dòng — kéo các dòng mới tới vị trí muốn phát lại.")
        self._emit(step=True)  # nhân bản nhiều dòng một lượt = một bước Hoàn tác

    def _duplicate(self, it: QTreeWidgetItem, emit: bool = True) -> QTreeWidgetItem:
        """Bản sao ngay dưới dòng gốc (cùng file, cùng cài đặt) — kéo đi chỗ khác nếu cần."""
        c = self._clip_from_item(it)
        info: MediaInfo = it.data(0, w.ROLE_INFO)
        new = self._make_item(ClipItem(**{**c.__dict__, "pinned": False, "opener": 0}), info)  # bản sao: không ghim
        self.list.blockSignals(True)
        self.list.insertTopLevelItem(self.list.indexOfTopLevelItem(it) + 1, new)
        new.setText(COL_PLAYS, it.text(COL_PLAYS))
        new.setText(COL_LOOPXF, it.text(COL_LOOPXF))
        new.setText(COL_NEXTXF, it.text(COL_NEXTXF))
        self._refresh_rows()
        self.list.blockSignals(False)
        self.list.clearSelection()
        new.setSelected(True)
        self.status.setText(f"Đã nhân bản {Path(c.path).name} — kéo dòng mới tới vị trí muốn phát lại.")
        if emit:
            self._emit(step=True)
        return new

    def move_clip_row(self, src: int, target: int, after: bool) -> None:
        """Kéo khối clip trên dòng thời gian: đặt dòng `src` ngay trước / sau dòng `target` (một bước Hoàn tác)."""
        n = self.list.topLevelItemCount()
        if not (0 <= src < n and 0 <= target < n) or src == target:
            return
        dest = target + (1 if after else 0)
        if src < dest:
            dest -= 1  # sau khi rút dòng nguồn ra, các dòng phía sau lùi lên một
        if dest == src:
            return
        self._flush_pending()
        self.list.blockSignals(True)
        it = self.list.takeTopLevelItem(src)
        self.list.insertTopLevelItem(dest, it)
        self._refresh_rows()
        self.list.blockSignals(False)
        self.list.clearSelection()
        it.setSelected(True)
        self.list.scrollToItem(it)
        self.timeline.flash_clip(dest)
        self.status.setText(f"Đã chuyển {it.text(COL_NAME)} tới dòng {dest + 1} — Ctrl+Z để hoàn tác.")
        self._emit(step=True)

    def clear_legacy_music(self) -> None:
        """Dự án cũ đã quy về dòng "Nhạc chạy từ clip …": bỏ cờ nhạc theo từng clip (không ghi bước Hoàn tác)."""
        self.list.blockSignals(True)
        for it in self.list.items():
            it.setData(COL_MUSIC, ROLE_MUSIC, (True, ""))
        self.list.blockSignals(False)
        self._reset_history()

    # ---------- ô Nhạc: Tiếp tục / Không nhạc / Bắt đầu bằng bài X ----------
    @staticmethod
    def _music_of(it: QTreeWidgetItem) -> tuple[bool, str]:
        v = it.data(COL_MUSIC, ROLE_MUSIC)
        return (bool(v[0]), str(v[1] or "")) if v else (True, "")

    def _track_no(self, path: str) -> int | None:
        if not path:
            return None
        key = os.path.normcase(os.path.abspath(path))
        return next((i for i, (p, _n) in enumerate(getattr(self, "_tracks", []))
                     if os.path.normcase(os.path.abspath(p)) == key), None)

    def _show_music_cell(self, it: QTreeWidgetItem) -> None:
        on, start = self._music_of(it)
        i = self._track_no(start) if on else None
        if not on:
            text, tip, col = "Không nhạc", "Clip này không có nhạc nền (nhạc ngừng, tới clip có nhạc thì sang bài kế)", "text_disabled"
        elif i is not None:
            name = self._tracks[i][1]
            text, tip, col = f"▶ Bài {i + 1}", f"Tới clip này phát bài {i + 1} · {name} từ đầu, rồi tiếp playlist", "accent_text"
        else:
            text = "Tiếp tục"
            tip = ("Nhạc tiếp tục theo playlist" if not start else
                   "Bài đã chọn không còn trong playlist — nhạc tiếp tục theo playlist")
            col = "text_2"
        it.setText(COL_MUSIC, text)
        it.setToolTip(COL_MUSIC, tip + "\nBấm để đổi")
        it.setForeground(COL_MUSIC, theme.qcolor(col))
        it.setTextAlignment(COL_MUSIC, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def _on_image_dur(self, *_) -> None:
        self.list.blockSignals(True)
        self._refresh_rows()
        self.list.blockSignals(False)
        self._emit()

    def _on_item_changed(self, it: QTreeWidgetItem, column: int) -> None:
        if self._loading:
            return
        self.list.blockSignals(True)
        if column == COL_PLAYS:
            parsed = w.parse_plays(it.text(COL_PLAYS))
            if not parsed:
                it.setText(COL_PLAYS, "1")
            elif parsed[0] == "duration":  # "10p", "600s"… → hiển thị thống nhất "10:00"
                it.setText(COL_PLAYS, w.plays_text(*parsed[:1], parsed[1], parsed[1], parsed[2]))
        self._refresh_rows()
        self.list.blockSignals(False)
        self._update_enabled()  # vd. vừa nhập "50-80" → hiện ngay ô Số mầm

    def _selected_or_warn(self) -> list[QTreeWidgetItem]:
        sel = self.list.selectedItems()
        if not sel:
            QMessageBox.information(self, "Chưa chọn dòng",
                                    "Hãy bôi đen các dòng muốn đặt (Ctrl/Shift + bấm chuột, hoặc Ctrl+A để chọn hết), "
                                    "rồi bấm Áp dụng.")
        return sel

    def _apply_bulk(self) -> None:
        parsed = w.parse_plays(self.bulk.text())
        sel = self._selected_or_warn()
        if not parsed or not sel:
            return
        mode, lo, hi = parsed
        self.list.blockSignals(True)
        for it in sel:
            it.setText(COL_PLAYS, w.plays_text(mode, lo, lo, hi))
        self._refresh_rows()
        self.list.blockSignals(False)
        self._emit(step=True)

    def _apply_xfade(self, clear: bool = False) -> None:
        sel = self._selected_or_warn()
        if not sel:
            return
        loop_v, next_v = (0.0, 0.0) if clear else (self.bulk_loop.value(), self.bulk_next.value())
        self.list.blockSignals(True)
        for it in sel:
            c: ClipItem = it.data(0, w.ROLE_DATA)
            c.loop_xfade = loop_v
            it.setData(0, w.ROLE_DATA, c)
            if not (c.plays_mode == "fixed" and c.count <= 1):
                it.setText(COL_LOOPXF, w.xf_text(loop_v))
            it.setText(COL_NEXTXF, w.xf_text(next_v))
        self._refresh_rows()
        self.list.blockSignals(False)
        self._emit(step=True)

    def _set_stretch(self, on: bool) -> None:
        sel = self._selected_or_warn()
        if not sel:
            return
        self.list.blockSignals(True)
        for it in sel:
            it.setCheckState(COL_STRETCH, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        self._emit(step=True)

    def _preview_seam(self) -> None:
        sel = self.list.selectedItems()
        if not sel:
            QMessageBox.information(self, "Chưa chọn clip", "Bôi đen một clip để xem thử chỗ nối của nó.")
            return
        self.previewSeamRequested.emit(self.list.indexOfTopLevelItem(sel[0]))

    # ---------- thêm file ----------
    def _add_files(self) -> None:
        files = w.pick_files(self, "Chọn video hoặc ảnh", w.VISUAL_EXTS, self.settings.value("dir/clips", ""))
        if files:
            self.settings.setValue("dir/clips", os.path.dirname(files[0]))
            self.add_paths(files)

    def _add_folder(self) -> None:
        folder = w.pick_folder(self, "Chọn thư mục video", self.settings.value("dir/clips", ""))
        if folder:
            self.settings.setValue("dir/clips", folder)
            self.add_paths(w.scan_folder(folder, w.VISUAL_EXTS, self.toolbar.recursive.isChecked()))

    def add_paths(self, paths: list[str]) -> None:
        recursive = self.toolbar.recursive.isChecked()
        found = w.expand_dropped(paths, w.VISUAL_EXTS, recursive)
        if not found:
            self.status.setText(w.no_media_message(paths, recursive, "video / ảnh"))
            return
        gen = getattr(self, "_load_gen", 0)
        files = w.new_paths(found, self.list.paths() | self._probe.reading(gen))
        if not files:
            self.status.setText("File đã có trong bảng (hoặc đang đọc). Muốn phát lại clip ở chỗ khác: "
                                "chuột phải → Nhân bản dòng.")
            return
        self.status.setText(f"Đang đọc 0/{len(files)} file…")
        self._probe.start(files, gen)

    def _on_probed(self, infos: list[MediaInfo], gen: int | None = None) -> None:
        if gen is not None and gen != getattr(self, "_load_gen", 0):
            return  # đã mở / tạo dự án khác trong lúc đang đọc file
        bad = [i for i in infos if not (i.ok and i.has_video)]
        self.list.blockSignals(True)
        for info in infos:
            if info.ok and info.has_video:
                # chưa tick: người dùng tự chọn clip nào đưa vào video (ô đầu dòng hoặc “Chọn tất cả”)
                self.list.addTopLevelItem(self._make_item(ClipItem(path=info.path, enabled=False), info))
        self._refresh_rows()
        self.list.blockSignals(False)
        msg = f"Đã thêm {len(infos) - len(bad)} clip/ảnh — tick dòng cần dùng hoặc bấm “Chọn tất cả”."
        if bad:
            msg += f" Bỏ qua {len(bad)} file lỗi."
            QMessageBox.warning(self, "Có file không đọc được",
                                "\n".join(f"• {b.path}: {b.error or 'không có hình'}" for b in bad[:15]))
        self.status.setText(msg)
        self._emit(step=True)
        if not self._auto_table():
            self._maybe_suggest_interleave()

    # ---------- trộn ngẫu nhiên: xem trước thứ tự ----------
    def set_shuffle(self, html: str, order: list[int], more: str = "") -> None:
        """Trộn ngẫu nhiên: thứ tự sẽ xuất nằm trong khối chi tiết (Xem thứ tự); dòng trạng thái có Trộn lại."""
        self.shuffle_text.setText(html)
        self._shuffle_order = order
        self.shuffle_more.setText(more or "Xem đủ thứ tự…")
        on = bool(html)
        for wd in (self.shuffle_bar, self.shuffle_more, self.shuffle_keep, self.reshuffle_btn):
            wd.setVisible(on)
        self._render_status()

    def _freeze_order(self, order: list[int] | None = None) -> None:
        """Chép thứ tự trộn đang thấy vào bảng → Theo thứ tự trong bảng (sửa tay tiếp được, Ctrl+Z quay lại)."""
        clips, infos, _d = self._table_media()
        seen: list[int] = []
        for k in self._shuffle_order if order is None else order:
            if 0 <= k < len(clips) and k not in seen:
                seen.append(k)
        new = [clips[k] for k in seen] + [c for k, c in enumerate(clips) if k not in seen]
        if not new:
            return
        set_combo(self.order, "list")
        self._apply_arranged(new, infos, "Đã chép thứ tự trộn vào bảng")

    # ---------- dải Sẵn sàng + tự áp mẫu bảng ----------
    def set_ready(self, html: str, add_text: str | None = None, line: str = "", warn: bool = False) -> None:
        """Tóm tắt video sẽ xuất (cửa sổ chính tính) → dòng trạng thái "✓ Sẵn sàng · …" một dòng (dài thì cắt bằng …).
        `line`: chữ gọn cho dòng (điều quan trọng trước); `html`: đầy đủ, hiện khi rê chuột. Rỗng = chưa tính xong.
        `add_text`: chữ nút thêm ("Thêm vào hàng đợi" / "Cập nhật “…”" lúc đang sửa mục); None = giữ nguyên."""
        self._ready_html = html
        self._ready_line = line
        self._ready_warn = warn  # vẫn xuất được nhưng thiếu một việc (vd chưa chọn thư mục lưu): tông cảnh báo
        if html or self._problem_busy:  # có kết quả mới (hoặc đã đọc file xong): bỏ dòng cũ
            self._problem, self._problem_busy = "", False
        if add_text is not None:
            self.ready_add.setText(add_text)
        self._render_status()

    def set_problem(self, text: str, busy: bool = False) -> None:
        """Chưa xuất được (chưa có clip, chưa tick clip…): dòng trạng thái chuyển tông cảnh báo, nói việc cần làm.
        `busy`: đang chờ (vd "Đang đọc file…") — tông trung tính, nút thêm vẫn khoá tới khi tính xong."""
        self._problem = text
        self._problem_busy = bool(text) and busy
        self._render_status()

    _ADD_TIP = "Thêm video này vào hàng đợi xuất (trang Hàng đợi chạy lần lượt)"

    def _paint_status_icon(self) -> None:
        if self._status_ic:
            ic, tone = self._status_ic
            color = {"ok": "success_text", "warn": "warn_text"}.get(tone, "text_2")
            self.status_icon.setPixmap(icons.pixmap(ic, 14, color))

    def _render_status(self) -> None:
        tone, text, tip, ic = "", "", "", ""
        if self._problem:
            tone, text, ic = ("", self._problem, "clock") if self._problem_busy else ("warn", self._problem, "info")
        elif self._ready_html:
            tip = w.plain_text(self._ready_html)
            text = " ".join((self._ready_line or tip).split())
            text = re.sub(r"^Sẵn sàng\s*:\s*", "Sẵn sàng · ", text)
            if not self.reshuffle_btn.isHidden() and "Ngẫu nhiên" not in text:  # đang trộn ngẫu nhiên
                text, n = re.subn(r"số mầm (\d+)", r"Ngẫu nhiên (mầm \1)", text)
                if not n:
                    text += " · Ngẫu nhiên"
            tone, ic = ("warn", "info") if self._ready_warn else ("ok", "check")
        self.status_text.set_full_text(text, tip if tip and tip != text else "")
        self.status_icon.setVisible(bool(ic))
        if ic and self._status_ic != (ic, tone):
            self._status_ic = (ic, tone)
            self._paint_status_icon()
        # có vấn đề thì chưa thêm được vào hàng đợi: khoá nút, chú thích nói lý do
        self.ready_add.setEnabled(not self._problem)
        self.ready_add.setToolTip(self._problem or self._ADD_TIP)
        if self.status_line.property("tone") != tone:
            theme.tag(self.status_line, tone=tone)
            theme.tag(self.status_text, tone=tone)

    def _auto_table(self) -> bool:
        """Vừa thả file đánh số (33_4_LOOP A, 5_loopB…): tự áp mẫu bảng hợp nhất (mẫu dùng lần trước nếu khớp) —
        khỏi mở Thư viện mẫu mỗi tập. Nhiều tập một lúc: báo cửa sổ chính hỏi đưa cả mùa vào hàng đợi."""
        from ..core import table_preset as tp
        from .interleave_dialog import all_table_presets
        clips = [it.data(0, w.ROLE_DATA) for it in self.list.items()]
        paths = list(dict.fromkeys(c.path for c in clips))
        if len(clips) != len(paths) or len(paths) < 2:  # bảng đã xếp (có dòng lặp): không tự xếp lại
            return False
        if sum(1 for p in paths if tp.stt_of(p) is not None) < max(2, len(paths) - 1):
            return False
        preset = tp.best_preset(all_table_presets(self.settings), paths, str(self.settings.value("table/last", "")))
        if preset is None:
            return False
        if len(tp.episodes(paths)) > 1:
            self.seasonDropped.emit(paths, preset["name"])
            return True
        built, missing = tp.build(preset["rows"], paths)
        if not built:
            return False
        for c in built:  # xếp theo mẫu nhưng không tự chọn: người dùng tick (hoặc “Chọn tất cả”) rồi mới xuất
            c.enabled = False
        _clips, infos, _d = self._table_media()
        self._apply_arranged(built, infos, "Đã tự áp mẫu")
        self.settings.setValue("table/last", preset["name"])
        stts = sorted({n for n in map(tp.stt_of, paths) if n is not None})
        eps = tp.episodes(paths)
        what = (f"Tập {eps[0]} · " if eps else "") + (f"tình huống {stts[0]} → {stts[-1]} · " if len(stts) > 1 else "")
        warn = ""
        extra = tp.unused(preset["rows"], paths)
        if missing or extra:
            bits = ([f"thiếu {', '.join(tp.missing_names(preset['rows'], missing, paths)[:3])}"] if missing else []) + \
                   ([f"chưa có trong mẫu: {', '.join(extra[:3])}"] if extra else [])
            from .interleave_dialog import TABLE_BUILTIN
            orig = next((t for t in TABLE_BUILTIN if t["name"] == preset["name"]), None)
            if extra and preset.get("user") and orig and not tp.unused(orig["rows"], paths):
                # bản của bạn cùng tên đang che mẫu có sẵn — mẫu có sẵn (bản mới) đã có dòng cho các file này
                bits.append("mẫu có sẵn bản mới đã có dòng này: Thư viện mẫu → Khôi phục mẫu gốc")
            warn = f" <span style='color:{theme.css_color('warn_text')}'>({'; '.join(bits)})</span>"
        self._suggest_kind = "table"
        self.suggest_go.setText("Đổi mẫu…")
        self.suggest_text.setText(f"Đã tự áp mẫu <b>{preset['name']}</b>: {what}{len(built)} dòng, chưa chọn — bấm <b>Chọn tất cả</b>.{warn} "
                                  "Không đúng ý: <b>Đổi mẫu…</b> hoặc Ctrl+Z.")
        motion.slide_visible(self.suggest, True)
        return True

    # ---------- xen kẽ clip nền ----------
    def _maybe_suggest_interleave(self) -> None:
        clips = self._arrange_pool([self._clip_from_item(it) for it in self.list.items()])
        unique = {os.path.normcase(c.path): c.path for c in clips}
        from ..core import interleave as il
        if len(clips) == len(unique) and il.looks_like_sequence(list(unique.values())):
            # nhiều clip loop (Loop1, Loop2…): gợi ý phát lần lượt từng loop thay cho "nền xen cảnh"
            contents, loops = il.split_loops(clips)
            names = " → ".join(Path(c.path).stem for c in loops[:3]) + (" → …" if len(loops) > 3 else "")
            head = (", ".join(Path(c.path).stem for c in contents[:2]) + " → ") if contents else ""
            self._suggest_kind = "sequence"
            self.suggest_go.setText("Xếp lần lượt…")
            self.suggest_text.setText(f"Có <b>{len(loops)} clip loop</b>"
                                      + (f" và {len(contents)} clip nội dung" if contents else "")
                                      + f". Xếp <b>{head}{names}</b>, mỗi loop lặp nhiều lần?")
            motion.slide_visible(self.suggest, True)
            return
        self._suggest_kind = "interleave"
        self.suggest_go.setText("Xen kẽ ngay…")
        if len(unique) < 3 or len(clips) > len(unique) or not has_base_candidate(list(unique.values())):
            self.suggest.setVisible(False)  # đã xen kẽ (có dòng trùng) hoặc không có clip nền theo tên
            return
        base = il.detect_base(clips)
        self.suggest_text.setText(f"Có clip nền <b>{Path(clips[base].path).name}</b> và {len(unique) - 1} cảnh khác. "
                                  "Tự xếp thành <b>nền → cảnh → nền → cảnh … → nền</b>?")
        motion.slide_visible(self.suggest, True)

    def _open_interleave(self) -> None:
        items = self.list.items()
        if len({os.path.normcase(it.data(0, w.ROLE_DATA).path) for it in items}) < 2:
            QMessageBox.information(self, "Xen kẽ clip nền",
                                    "Cần ít nhất 2 file khác nhau trong bảng: 1 clip nền (ví dụ loop_….mp4) và "
                                    "các cảnh chèn (2_….mp4, 3_….mp4…).")
            return
        clips = [self._clip_from_item(it) for it in items]
        infos: dict[str, MediaInfo] = {}
        durations: dict[str, float] = {}
        for it, c in zip(items, clips):
            key = os.path.normcase(c.path)
            info: MediaInfo = it.data(0, w.ROLE_INFO)
            infos.setdefault(key, info)
            if key not in durations and info is not None and info.ok:
                durations[key] = (self.image_dur.value() if info.is_image
                                  else speed_mod.play_length(info.duration, c, MIN_KEEP))
        dlg = InterleaveDialog(clips, durations, self.settings, self)
        result = dlg.result_clips if dlg.exec() else None
        w.dispose(dlg)
        if result:
            self._apply_arranged(result, infos, "Đã xen kẽ")

    @staticmethod
    def _arrange_pool(clips: list[ClipItem]) -> list[ClipItem]:
        """Clip đưa vào các hộp thoại xếp (xen kẽ, lần lượt, mẫu bảng). File mới thêm vào chưa tick dòng nào: coi như
        xếp từ tất cả các file — kết quả xếp do người dùng bấm áp dụng nên được bật như cũ."""
        if clips and not any(c.enabled for c in clips):
            return [replace(c, enabled=True) for c in clips]
        return clips

    def _table_media(self):
        """(clip của bảng, MediaInfo theo file, thời lượng một lần phát theo file) cho các hộp thoại xếp kịch bản."""
        items = self.list.items()
        clips = self._arrange_pool([self._clip_from_item(it) for it in items])
        infos: dict[str, MediaInfo] = {}
        durations: dict[str, float] = {}
        for it, c in zip(items, clips):
            key = os.path.normcase(c.path)
            info: MediaInfo = it.data(0, w.ROLE_INFO)
            infos.setdefault(key, info)
            if key not in durations and info is not None and info.ok:
                durations[key] = (self.image_dur.value() if info.is_image
                                  else speed_mod.play_length(info.duration, c, MIN_KEEP))
        return clips, infos, durations

    def _open_sequence(self) -> None:
        from .sequence_dialog import SequenceDialog
        clips, infos, durations = self._table_media()
        if not clips:
            QMessageBox.information(self, "Xếp lần lượt", "Thêm clip vào bảng trước (ví dụ Content.mp4, Loop1.mp4, "
                                    "Loop2.mp4…).")
            return
        dlg = SequenceDialog(clips, durations, self.settings, self)
        result = dlg.result_clips if dlg.exec() else None
        w.dispose(dlg)
        if result:
            self._apply_arranged(result, infos, "Đã xếp lần lượt")

    def _open_library(self) -> None:
        from .preset_library import PresetLibraryDialog, interleave_key, kind_of
        clips, infos, durations = self._table_media()
        dlg = PresetLibraryDialog(clips, self.settings, self)
        p = dlg.choice if dlg.exec() else None
        w.dispose(dlg)
        if not p:
            return
        k = kind_of(p)
        if k == "table":
            self.settings.setValue("table/last", p["name"])
            self._open_table_preset()
            return
        if not clips:
            QMessageBox.information(self, "Thư viện mẫu", "Thêm clip vào bảng trước, rồi chọn lại mẫu này.")
            return
        if k == "sequence":
            from .sequence_dialog import SequenceDialog
            sd = SequenceDialog(clips, durations, self.settings, self)
            sd.plays.setText(str(p.get("base", "60")))
            sd.pos.setCurrentIndex(max(0, sd.pos.findData(p.get("content", "start"))))
            result = sd.result_clips if sd.exec() else None
            w.dispose(sd)
            if result:
                self._apply_arranged(result, infos, "Đã xếp lần lượt")
            return
        if len({os.path.normcase(c.path) for c in clips}) < 2:
            QMessageBox.information(self, "Xen kẽ clip nền", "Cần ít nhất 2 file khác nhau trong bảng: 1 clip nền "
                                    "(loop_….mp4) và các cảnh chèn (2_….mp4, 3_….mp4…).")
            return
        idlg = InterleaveDialog(clips, durations, self.settings, self, preset_name=interleave_key(p))
        result = idlg.result_clips if idlg.exec() else None
        w.dispose(idlg)
        if result:
            self._apply_arranged(result, infos, "Đã xen kẽ")

    def _open_table_preset(self) -> None:
        from .table_preset_dialog import TablePresetDialog
        clips, infos, _durations = self._table_media()
        dlg = TablePresetDialog(clips, self.settings, self)
        result = dlg.result_clips if dlg.exec() else None
        w.dispose(dlg)
        if not result:
            return
        new = [c.path for c in result if os.path.normcase(c.path) not in infos]
        for path, info in zip(new, w.probe.probe_many(new)):  # file lấy từ thư mục khác: đọc thông tin
            infos[os.path.normcase(path)] = info
        self._apply_arranged(result, infos, "Đã áp mẫu bảng")

    def _apply_arranged(self, result: list[ClipItem], infos: dict, what: str) -> None:
        """Thay bảng clip bằng bảng đã xếp (Hoàn tác được)."""
        dlg_result = result
        self._flush_pending()
        self._push_history()  # để Hoàn tác quay lại đúng bảng trước khi xen kẽ
        self.list.blockSignals(True)
        self.list.clear()
        self._thumb_waiting.clear()
        for c in dlg_result:
            self.list.addTopLevelItem(self._make_item(ClipItem(**c.__dict__), infos[os.path.normcase(c.path)]))
        self._refresh_rows()
        self.list.blockSignals(False)
        motion.slide_visible(self.suggest, False)
        self.status.setText(f"{what}: {len(dlg_result)} dòng. Bấm Hoàn tác (Ctrl+Z) để quay lại.")
        self.notify.emit(f"{what} {len(dlg_result)} dòng — Ctrl+Z để quay lại", "ok")
        self._emit(step=True)

    # ---------- cập nhật hiển thị thông minh (Progressive Disclosure) ----------
    def _update_enabled(self) -> None:
        mode = self.length_mode.currentData()
        is_target = mode == "target"
        not_manual = mode != "manual"
        stretch_on = not_manual and self.fill.currentData() == "stretch_marked"

        # Ẩn/hiện cột Tự giãn và các nút liên quan
        self.list.setColumnHidden(COL_STRETCH, not stretch_on)
        # cột Nhạc: chỉ khi video có nhạc nền (Chỉ video / chỉ tiếng gốc thì không có gì để bật tắt)
        # nhạc chạy từ clip nào: một dòng trên dòng thời gian (cột Nhạc từng clip của 1.9.6 đã bỏ)
        self.list.setColumnHidden(COL_MUSIC, True)
        self.stretch_box.setVisible(stretch_on)
        self.stretch_hint.setVisible(stretch_on)

        # Ẩn/hiện các dòng trong thẻ Độ dài theo ngữ cảnh
        self.lbl_target.setVisible(is_target)
        self.target_wrap.setVisible(is_target)
        self.target.setEnabled(is_target)

        self.lbl_fill.setVisible(not_manual)
        self.fill.setVisible(not_manual)
        self.fill.setEnabled(not_manual)

        self.reshuffle.setVisible(not_manual and self.fill.currentData() == "repeat_sequence")
        self.exact_end.setVisible(not_manual)
        self.exact_end.setEnabled(not_manual)

        # Chỉ hiện Số mầm khi chọn thứ tự ngẫu nhiên hoặc có clip đặt số lần phát ngẫu nhiên
        has_rand_plays = any(it.data(0, w.ROLE_DATA) and it.data(0, w.ROLE_DATA).plays_mode == "random"
                             for it in self.list.items())
        shuffle = self.order.currentData() == "shuffle"
        need_seed = shuffle or has_rand_plays
        # ghim khi đang Theo thứ tự trong bảng vẫn bật được; chú thích nói rõ khi nào có tác dụng
        tip = PIN_TIP + ("" if shuffle else PIN_ONLY_SHUFFLE)
        if self._pin_mark.tip != tip:
            self._pin_mark.tip = tip
        self.lbl_seed.setVisible(need_seed)
        self.seed_wrap.setVisible(need_seed)

        self.timeline.reorder_block = ("Đang phát ngẫu nhiên — chọn Thứ tự clip “Theo thứ tự trong bảng” để kéo đổi chỗ"
                                       if self.order.currentData() == "shuffle" else "")

        has_bookend = bool(self.intro.value() or self.outro.value())
        self.bookend_audio.setEnabled(has_bookend)

        src = self.source.currentData()

        if self._mode == "video_only" or src == "only":
            self.next_btn.setText("Tiếp theo: Xuất video")
        else:
            self.next_btn.setText("Tiếp theo: Chọn nhạc")

        # Chấm báo hiệu trên tiêu đề thẻ khi có tuỳ chỉnh khác mặc định
        custom = {"frame": self.fit.currentData() != "letterbox" or self.fade_out.value() != 3.0,
                  "audio": src != "mix"}
        retext = False
        for key, on in custom.items():
            i = self.TAB_KEYS.index(key)
            text = self._tab_texts[key] + (" ●" if on else "")
            if self.right_tabs.tabText(i) != text:
                self.right_tabs.setTabText(i, text)
                retext = True
        if retext:
            self._fit_tabs()  # thêm / bớt chấm: thanh thẻ đo lại cho vừa cột

    def _emit(self, *_, step: bool = False) -> None:
        """`step=True` (hoặc bảng báo một thao tác trọn vẹn: xoá, đổi thứ tự…): ghi ngay một bước Hoàn tác — trước
        đây mọi thay đổi chờ 250 ms rồi mới ghi nên dán rồi nhân bản liền tay bị gộp thành một bước. Sửa chữ / số
        thì vẫn gộp các lần gõ liên tiếp (chờ 250 ms)."""
        if self._loading:
            return
        self._update_enabled()
        if not self._restoring:
            if step or self.list.discrete:
                self._flush_pending()  # bước sửa chữ đang chờ ghi trước, rồi mới tới thao tác này
                self._push_history()
            else:
                self._pending = self._snapshot()
                self._hist_timer.start()
        self.changed.emit()

    # ---------- hoàn tác ----------
    def _snapshot(self) -> list[ClipItem]:
        return [ClipItem(**self._clip_from_item(it).__dict__) for it in self.list.items()]

    def _flush_pending(self) -> None:
        self._hist_timer.stop()
        snap, self._pending = self._pending, None
        if snap is not None:
            self._push_history(snap)

    def _push_history(self, snap: list[ClipItem] | None = None) -> None:
        snap = self._snapshot() if snap is None else snap
        if self._history and self._history[-1] == snap:
            return
        self._history.append(snap)
        del self._history[:-60]  # giữ tối đa 60 bước
        self.undo_btn.setEnabled(len(self._history) > 1)

    def _reset_history(self) -> None:
        self._hist_timer.stop()
        self._pending = None
        self._history = [self._snapshot()]
        self.undo_btn.setEnabled(False)

    def _undo_key(self) -> None:
        """Ctrl+Z cả cửa sổ: chỉ khi trang Video đang hiện, và không giành Ctrl+Z của ô đang gõ chữ / số."""
        if not self.isVisible():
            return
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit)):
            return
        self.undo()

    def undo(self) -> None:
        self._flush_pending()
        self._push_history()  # ghi lại thay đổi vừa làm (nếu chưa kịp ghi)
        if len(self._history) < 2:
            return
        self._history.pop()
        clips = self._history[-1]
        # MediaInfo của các dòng đang có dùng lại luôn — chỉ đọc file chưa có (trước đây đọc lại mọi dòng ngay trên
        # luồng giao diện, bảng dài là khựng)
        known: dict[str, MediaInfo] = {}
        for it in self.list.items():
            info = it.data(0, w.ROLE_INFO)
            if info is not None:
                known.setdefault(os.path.normcase(it.data(0, w.ROLE_DATA).path), info)
        missing = list(dict.fromkeys(c.path for c in clips if os.path.normcase(c.path) not in known))
        for path, info in zip(missing, w.probe.probe_many(missing) if missing else []):
            known[os.path.normcase(path)] = info
        self._restoring = True
        self.list.blockSignals(True)
        self.list.clear()
        self._thumb_waiting.clear()
        for c in clips:
            self.list.addTopLevelItem(self._make_item(ClipItem(**c.__dict__), known[os.path.normcase(c.path)]))
        self._refresh_rows()
        self.list.blockSignals(False)
        self.status.setText("Đã hoàn tác 1 bước.")
        self.notify.emit("Đã hoàn tác 1 bước", "info")
        self._emit()
        self._restoring = False
        self.undo_btn.setEnabled(len(self._history) > 1)


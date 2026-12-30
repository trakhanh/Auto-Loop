"""Trang "Cắt & đổi tỉ lệ": thẻ Chia đoạn (cắt video dài thành nhiều đoạn ngắn để up hàng loạt), thẻ Đổi tỉ lệ
(nhiều video → mỗi video một bản 1:1 / 9:16 / 4:5 / 16:9), thẻ Đổi tốc độ (mỗi video một bản nhanh / chậm) + thẻ
Xuất ảnh. Bốn thẻ dùng chung một danh sách video.

Xem docs/superpowers/specs/2026-11-20-chia-video-xuat-khung-design.md và
docs/superpowers/specs/2026-12-01-lam-lai-trai-nghiem-doi-ti-le-design.md. Lõi ở core/cutter.py. File ra chỉ nằm trong
thư mục lưu — không đưa vào bảng clip / playlist / dự án. Bố cục giống trang Tải video: trái = danh sách video +
nhật ký, phải = thẻ cài đặt, dưới = nút Bắt đầu / Dừng."""
from __future__ import annotations

import html
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields, replace
from pathlib import Path

from PySide6.QtCore import QObject, QPropertyAnimation, QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QButtonGroup, QCheckBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit, QProgressBar, QPushButton,
    QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import cutter, ffmpeg_tools, hwdec, probe
from ..core import speed as speed_mod
from ..core.cutter import FrameSettings, ReframeSettings, SpeedSettings, SplitSettings
from . import icons, theme
from . import widgets as w
from .aspect_hint import AspectTiles, differs
from .download_page import PROG_ROLE, ProgressDelegate, Segmented, default_folder

PATH_ROLE = Qt.ItemDataRole.UserRole
TABS = (("split", "Chia đoạn"), ("reframe", "Đổi tỉ lệ"), ("speed", "Đổi tốc độ"), ("frames", "Xuất ảnh"))
TAB_TIPS = {"split": "Cắt video dài thành nhiều đoạn ngắn", "reframe": "Mỗi video ra đúng một bản ở tỉ lệ mới",
            "speed": "Mỗi video ra đúng một bản phát nhanh hoặc chậm hơn", "frames": "Lấy ảnh từ video"}
WHOLE_TABS = ("reframe", "speed")  # một video vào → một file ra (không chia thành nhiều file)
# thẻ → (khoá QSettings thư mục lưu, thư mục con mặc định trong <Videos>\KT Loop Station)
FOLDER_KEYS = {"split": ("cut/folder", "Chia video"), "reframe": ("cut/reframe_folder", "Đổi tỉ lệ"),
               "speed": ("cut/speed_folder", "Đổi tốc độ"), "frames": ("cut/frames_folder", "Xuất ảnh")}
VERBS = {"split": "Chia", "reframe": "Đổi tỉ lệ", "speed": "Đổi tốc độ", "frames": "Xuất ảnh"}
SPEED_OTHER = 0.0  # nút "Khác…": gõ số ở ô bên dưới
SPEED_LABELS = tuple((v, speed_mod.label(v)) for v in speed_mod.STEPS if v != 1.0) + ((SPEED_OTHER, "Khác…"),)
SPEED_TIPS = {0.5: "Chậm một nửa: video 1 phút thành 2 phút", 2.0: "Nhanh gấp đôi: video 1 phút còn 30 giây",
              4.0: "Nhanh gấp 4: video 1 phút còn 15 giây", SPEED_OTHER: "Gõ số bất kỳ từ 0.5 đến 4"}
SPLIT_LABELS = {
    "parts": ("Chia thành số phần", "Chia đều video thành N đoạn bằng nhau"),
    "fixed": ("Mỗi đoạn dài", "Mỗi đoạn dài đúng bấy nhiêu; đoạn cuối dư ngắn hơn vẫn giữ (bỏ nếu dưới 1 giây)"),
    "random": ("Dài ngẫu nhiên", "Mỗi đoạn dài ngẫu nhiên trong khoảng — mỗi lần chạy ra cách chia khác"),
    "marks": ("Theo mốc thời gian", "Cắt tại các mốc, vd 00:01:15, 00:05:30 — mỗi mốc cách nhau dấu phẩy"),
    "ranges": ("Theo khoảng A-B", "Mỗi khoảng thành một đoạn, vd 00:01:10-00:01:45, 00:05:00-00:05:30"),
}
FRAME_LABELS = {
    "count": ("Tổng số ảnh", "Lấy đều đúng bấy nhiêu ảnh trên cả video"),
    "every_sec": ("Mỗi N giây", "Cứ mỗi N giây lấy một ảnh"),
    "every_n": ("Mỗi N khung hình", "Cứ mỗi N khung hình lấy một ảnh (video 30 khung/giây: 30 = mỗi giây)"),
    "scene": ("Theo chuyển động (%)", "Lấy ảnh khi hình thay đổi ít nhất bấy nhiêu % so với khung trước "
                                      "(đổi cảnh). Số nhỏ = nhiều ảnh. Ảnh đầu tiên luôn có."),
}
ASPECT_LABELS = (("keep", "Giữ nguyên"), ("9:16", "9:16"), ("16:9", "16:9"), ("1:1", "1:1"), ("4:5", "4:5"))
ASPECT_TIPS = {"keep": "Giữ nguyên khung hình gốc", "9:16": "Dọc — TikTok, Shorts, Reels", "16:9": "Ngang — YouTube",
               "1:1": "Vuông", "4:5": "Dọc 4:5 — Facebook, Instagram"}
REFRAME_SIZE_LABELS = (("1080", "1080"), ("720", "720"), ("source", "Theo video gốc"))
REFRAME_SIZE_TIPS = {"1080": "Cạnh ngắn của khung ra = 1080: 1080×1080, 1080×1920, 1080×1350, 1920×1080 — 500 file ra "
                             "đều cỡ, đúng chuẩn TikTok / Reels",
                     "720": "Cạnh ngắn = 720: 720×720, 720×1280, 720×900, 1280×720 — file nhẹ hơn",
                     "source": "Theo cạnh của video gốc (không phóng to quá video gốc) — mỗi file ra một cỡ"}
# nút chọn cách lấp khung khi chưa có video để dựng ảnh xem trước (nhãn trung tính: video ngang lẫn dọc)
FIT_FALLBACK = (("letterbox", "Viền đen"), ("blur", "Nền mờ"), ("crop", "Cắt · giữa"),
                ("crop_l", "Cắt · giữ trái/trên"), ("crop_r", "Cắt · giữ phải/dưới"))
FIT_FALLBACK_TIPS = {"letterbox": "Hình gốc nằm giữa, phần trống là viền đen",
                     "blur": "Hình gốc nằm giữa, phần trống là chính hình đó phóng to làm mờ (hợp TikTok / Shorts)",
                     "crop": "Cắt bớt để lấp đầy khung, giữ phần giữa",
                     "crop_l": "Cắt bớt, giữ bên trái (video ngang) / phía trên (video dọc)",
                     "crop_r": "Cắt bớt, giữ bên phải (video ngang) / phía dưới (video dọc)"}
FIT_NAMES = {"letterbox": "Viền đen", "blur": "Nền mờ", "crop": "Cắt · giữa", "crop_l": "Cắt · giữ trái/trên",
             "crop_r": "Cắt · giữ phải/dưới"}
EXACT_LABELS = ((True, "Chính xác"), (False, "Nhanh"))
EXACT_TIPS = {True: "Cắt đúng từng giây, xử lý lại hình (card đồ hoạ nếu có). Đổi được tỉ lệ khung.",
              False: "Chép nguyên, không xử lý lại hình — gần như tức thì, giữ nguyên chất lượng, nhưng mỗi đoạn có "
                     "thể lệch 1–2 giây (cắt ở khung khoá gần nhất). Không đổi được tỉ lệ khung."}
FMT_LABELS = (("jpg", "JPG"), ("png", "PNG"))
STATUS_TONE = {"wait": "text_muted", "run": "accent_text", "done": "success_text", "warn": "warn_text",
               "error": "danger_text", "stopped": "warn_text"}
LOG_MAX = 500
TILE_H_REFRAME = 64  # ô xem trước Lấp khung (thẻ Đổi tỉ lệ)
TILE_H_SPLIT = 56  # ô xem trước "Khi đổi tỉ lệ" (thẻ Chia đoạn)
MIN_FREE = 500 * 1024 * 1024  # dưới 500 MB trống: dừng trước video tiếp


class _Bridge(QObject):
    probed = Signal(str, object)  # (đường dẫn, MediaInfo)
    progress = Signal(str, float, str)  # (đường dẫn, 0..1, chữ)
    video_done = Signal(str, object, str, object)  # (đường dẫn, RunResult | None, lỗi / "stop", file đã tạo)
    all_done = Signal(str)  # lý do dừng sớm ("" = chạy hết)
    note = Signal(str)  # một dòng nhật ký từ luồng nền


def _load(settings: QSettings, prefix: str, obj):
    """Đọc các trường dataclass từ QSettings (`prefix/<trường>`), sai kiểu thì giữ mặc định."""
    for f in fields(obj):
        raw = settings.value(f"{prefix}/{f.name}")
        if raw is None:
            continue
        cur = getattr(obj, f.name)
        try:
            if isinstance(cur, bool):
                val = str(raw).lower() in ("true", "1")
            elif isinstance(cur, int):
                val = int(float(raw))
            elif isinstance(cur, float):
                val = float(raw)
            else:
                val = str(raw)
        except (TypeError, ValueError):
            continue
        setattr(obj, f.name, val)
    return obj


def _save(settings: QSettings, prefix: str, obj) -> None:
    for f in fields(obj):
        settings.setValue(f"{prefix}/{f.name}", getattr(obj, f.name))


def saved_entries(raw: str) -> list[tuple[str, str | None]]:
    """QSettings cut/files → [(đường dẫn, thư mục gốc | None)]. Bản mới `[[đường dẫn, gốc], …]`, bản cũ
    `[đường dẫn, …]`. File không còn thì bỏ."""
    try:
        saved = json.loads(raw or "[]")
    except ValueError:
        return []
    out: list[tuple[str, str | None]] = []
    for x in saved if isinstance(saved, list) else []:
        if isinstance(x, str):
            p, root = x, None
        elif isinstance(x, list) and x and isinstance(x[0], str):
            p, root = x[0], (x[1] if len(x) > 1 else None)
        else:
            continue
        if p and Path(p).is_file():
            out.append((p, root if isinstance(root, str) and root else None))
    return out


def card_decode_enabled(settings: QSettings) -> bool:
    """Ô Cài đặt "Dùng card đồ hoạ giải mã khi cắt video" (mặc định bật, nhớ theo từng người dùng Windows)."""
    return str(settings.value("pref/cut_hwdec", True)).lower() in ("true", "1")


def fmt_secs(sec: float) -> str:
    """Giây → "1 phút 12 giây" (nhật ký)."""
    s = int(round(sec))
    return f"{s // 60} phút {s % 60} giây" if s >= 60 else f"{s} giây"


class CutPage(QWidget):
    busyChanged = Signal(bool)
    counterChanged = Signal(str)
    notice = Signal(str, str)  # (văn bản, "ok" | "info" | "warn")

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.split = _load(settings, "cut/split", SplitSettings())
        self.frames = _load(settings, "cut/frames", FrameSettings())
        self.reframe = _load(settings, "cut/reframe", ReframeSettings())
        if self.split.mode not in cutter.SPLIT_MODES:
            self.split.mode = "fixed"
        if self.frames.mode not in cutter.FRAME_MODES:
            self.frames.mode = "count"
        self.split.fit = cutter.normalize_fit(self.split.fit)  # bản cũ lưu "black" → "letterbox"
        self.reframe.fit = cutter.normalize_fit(self.reframe.fit)
        if self.reframe.aspect not in cutter.REFRAME_ASPECTS:
            self.reframe.aspect = "1:1"
        if self.reframe.size not in cutter.REFRAME_SIZES:
            self.reframe.size = "1080"
        self.speed = _load(settings, "cut/speed", SpeedSettings())
        self.speed.speed = speed_mod.clamp(self.speed.speed)
        self.infos: dict[str, probe.MediaInfo] = {}
        self.roots: dict[str, str | None] = {}  # video → thư mục đã thêm chứa nó (None = thêm file lẻ)
        self._items: dict[str, QTreeWidgetItem] = {}  # video → dòng (tra nhanh khi danh sách 500 dòng)
        self._probing = 0  # số video đang đọc thông tin ở luồng nền
        self._refresh_timer = QTimer(self)  # gom nhiều lần làm mới khi đọc thông tin 500 video
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(120)
        self._refresh_timer.timeout.connect(self._refresh)
        self.status: dict[str, dict[str, str]] = {k: {} for k, _ in TABS}
        self.status_text: dict[str, dict[str, str]] = {k: {} for k, _ in TABS}
        self._stopped: dict[tuple[str, str], tuple[Path, str, list[Path], tuple]] = {}
        self._encoder = "libx264"
        self._busy = False
        self._runner: ffmpeg_tools.Runner | None = None
        self._loading = True
        self.b = _Bridge()
        self.b.probed.connect(self._on_probed)
        self.b.progress.connect(self._on_progress)
        self.b.video_done.connect(self._on_video_done)
        self.b.all_done.connect(self._on_all_done)
        self.b.note.connect(self._log)
        self._run: dict = {}
        self._card_decode = True
        self._last_dec: str | None = None
        self._anim = QTimer(self)  # vẽ lại thanh tiến độ trong danh sách (vệt sáng chạy) khi đang chạy
        self._anim.setInterval(40)
        self._build()
        self._anim.timeout.connect(lambda: self.tree.viewport().update())
        self._fill_widgets()
        self._loading = False
        tab = str(settings.value("cut/tab", "split") or "split")
        self.set_tab(tab if tab in dict(TABS) else "split")
        self._add_entries(saved_entries(str(settings.value("cut/files", "[]") or "[]")))
        self.setAcceptDrops(True)
        self._refresh()

    # ---------- dựng giao diện ----------
    def _build(self) -> None:
        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        self.tabs = Segmented(TABS, "split", TAB_TIPS)
        self.tabs.setMaximumWidth(theme.px(620))
        self.tabs.currentIndexChanged.connect(lambda _i: self.set_tab(self.tabs.currentData()))
        lay.addWidget(self.tabs)

        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.body.setSpacing(theme.SP['lg'])
        left_w = QWidget()
        left = QVBoxLayout(left_w)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(theme.SP['sm'])
        tools = QHBoxLayout()
        self.add_btn = QPushButton("Thêm video")
        theme.tag(self.add_btn, variant="tonal")
        self.add_btn.setIcon(icons.icon("file_plus", 15, "accent_text"))
        self.add_btn.clicked.connect(self._pick_files)
        self.add_dir_btn = QPushButton("Thêm thư mục")
        theme.tag(self.add_dir_btn, variant="ghost")
        self.add_dir_btn.setIcon(icons.icon("folder", 15))
        self.add_dir_btn.setToolTip("Thêm mọi video trong một thư mục")
        self.add_dir_btn.clicked.connect(self._pick_dir)
        self.recursive_chk = QCheckBox("Cả thư mục con")
        self.recursive_chk.setToolTip("Thêm thư mục (bấm nút hay kéo thả) thì thêm cả video trong các thư mục con. "
                                      "Thẻ Đổi tỉ lệ giữ nguyên cây thư mục con ở thư mục lưu")
        self.recursive_chk.setChecked(str(self.settings.value("cut/recursive", False)).lower() in ("true", "1"))
        self.recursive_chk.toggled.connect(lambda on: self.settings.setValue("cut/recursive", on))
        self.list_label = w.muted("")
        tools.addWidget(self.add_btn)
        tools.addWidget(self.add_dir_btn)
        tools.addWidget(self.recursive_chk)
        tools.addWidget(self.list_label, 1)
        left.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Video", "Thời lượng", "Khung hình", "Trạng thái"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.setUniformRowHeights(True)  # danh sách 500 dòng: không đo từng dòng
        self.tree.itemChanged.connect(lambda *_: self._loading or self._refresh())
        self.tree.itemSelectionChanged.connect(self._update_preview)
        self.tree.setItemDelegateForColumn(3, ProgressDelegate(self.tree))
        hd = self.tree.header()
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            hd.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        hd.resizeSection(3, theme.px(210))
        hd.setStretchLastSection(False)
        self.empty_view = self._build_empty()
        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.empty_view)
        self.list_stack.addWidget(self.tree)
        self.list_stack.setMinimumHeight(theme.px(180))
        left.addWidget(self.list_stack, 1)
        lab = QLabel("Nhật ký")
        lab.setObjectName("fieldLabel")
        left.addWidget(lab)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(LOG_MAX)
        self.log.setFixedHeight(theme.px(112))
        self.log.setPlaceholderText("Chưa có gì — bấm Bắt đầu để chạy")
        left.addWidget(self.log)
        self.body.addWidget(left_w, 1)

        self.side_stack = QStackedWidget()
        self.side_stack.addWidget(self._build_split_card())  # thứ tự = TABS
        self.side_stack.addWidget(self._build_reframe_card())
        self.side_stack.addWidget(self._build_speed_card())
        self.side_stack.addWidget(self._build_frames_card())
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidget(self.side_stack)
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setFixedWidth(theme.px(360))
        self.body.addWidget(self.side_scroll)
        lay.addLayout(self.body, 1)

        bar = QHBoxLayout()
        bar.setSpacing(theme.SP['md'])
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("h3")
        self.more_btn = QPushButton()
        theme.tag(self.more_btn, variant="ghost")
        self.more_btn.setIcon(icons.icon("more", 15))
        self.more_btn.setToolTip("Thêm")
        m = QMenu(self.more_btn)
        m.addAction("Bỏ video đã chọn khỏi danh sách", self.remove_selected)
        m.addAction("Xoá danh sách (không xoá file)", self.clear_list)
        self.more_btn.setMenu(m)
        self.open_btn = QPushButton("Mở thư mục")
        theme.tag(self.open_btn, variant="ghost")
        self.open_btn.setIcon(icons.icon("folder", 15))
        self.open_btn.clicked.connect(lambda: self._open_dir(self.folder(self.tab())))
        self.start_btn = QPushButton("Bắt đầu chia")
        theme.tag(self.start_btn, variant="primary")
        self.start_btn.setIcon(icons.icon("scissors", 16, "white"))
        self.start_btn.setMinimumHeight(theme.px(38))
        self.start_btn.setMinimumWidth(theme.px(170))
        self.start_btn.clicked.connect(lambda: self.stop() if self._busy else self.start())
        bar.addWidget(self.summary_label, 1)
        bar.addWidget(self.more_btn)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.start_btn)
        self.run_bar = QProgressBar()
        self.run_bar.setRange(0, 1000)
        self.run_bar.setTextVisible(False)
        self.run_bar.setObjectName("thinBar")
        self.run_bar.setFixedHeight(6)
        self.run_bar.hide()
        self._run_anim = QPropertyAnimation(self.run_bar, b"value", self)
        self._run_anim.setDuration(260)
        lay.addWidget(self.run_bar)
        lay.addLayout(bar)

    def _build_empty(self) -> QWidget:
        box = QGroupBox()
        v = QVBoxLayout(box)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(theme.SP['md'])
        v.addStretch(1)
        ic = QLabel()
        icons.bind(ic, "scissors", 44, "accent_text")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("Kéo thả video hoặc thư mục vào đây")
        title.setObjectName("h2")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = w.muted("Hoặc bấm Thêm video. Một video hay nhiều video đều được — app chạy lần lượt.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for x in (ic, title, hint):
            v.addWidget(x)
        v.addStretch(1)
        return box

    def _section(self, lay: QVBoxLayout, text: str) -> None:
        lab = QLabel(text)
        lab.setObjectName("fieldLabel")
        lay.addSpacing(theme.SP['md'])
        lay.addWidget(lab)

    def _time_edit(self, tip: str) -> QLineEdit:
        e = QLineEdit()
        e.setPlaceholderText("00:00:30")
        e.setToolTip(tip)
        e.setMinimumWidth(theme.px(78))  # đủ chỗ cho "00:00:30", không cắt chữ
        e.setMaximumWidth(theme.px(96))
        e.textChanged.connect(self._settings_changed)
        return e

    def _folder_row(self, v: QVBoxLayout, tab: str,
                    per_video: bool = True) -> tuple[w.ElidedLabel, QCheckBox | None, QCheckBox]:
        """Lưu vào + Đổi, "Thư mục riêng mỗi video" (trừ thẻ Đổi tỉ lệ, Đổi tốc độ: mọi file ra chung một thư mục), "Mở thư mục
        khi xong"."""
        self._section(v, "Lưu vào")
        row = QHBoxLayout()
        row.setSpacing(6)
        lab = w.ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        lab.setObjectName("pathBox")
        btn = QPushButton("Đổi")
        theme.tag(btn, variant="ghost")
        btn.clicked.connect(lambda: self.pick_folder(tab))
        row.addWidget(lab, 1)
        row.addWidget(btn)
        v.addLayout(row)
        per = None
        if per_video:
            per = QCheckBox("Thư mục riêng mỗi video")
            per.setToolTip("Mỗi video gốc ra một thư mục con mang tên video, không lẫn với nhau")
            per.toggled.connect(self._settings_changed)
            v.addWidget(per)
        after = QCheckBox("Mở thư mục khi xong")
        after.toggled.connect(self._settings_changed)
        v.addWidget(after)
        return lab, per, after

    def _build_split_card(self) -> QWidget:
        card = QGroupBox("Cài đặt chia đoạn")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])
        self._section(v, "Cách cắt")
        g = QGridLayout()
        g.setHorizontalSpacing(theme.SP['sm'])
        g.setVerticalSpacing(theme.SP['sm'])
        self.mode_group = QButtonGroup(self)
        self.mode_radio: dict[str, QRadioButton] = {}
        self.parts_spin = QSpinBox()
        self.parts_spin.setRange(2, 999)
        self.parts_spin.setMaximumWidth(theme.px(96))
        self.parts_spin.valueChanged.connect(self._settings_changed)
        self.fixed_edit = self._time_edit("Độ dài mỗi đoạn (giờ:phút:giây)")
        self.rmin_edit = self._time_edit("Ngắn nhất")
        self.rmax_edit = self._time_edit("Dài nhất")
        rnd = QHBoxLayout()
        rnd.setSpacing(4)
        rnd.addWidget(self.rmin_edit)
        rnd.addWidget(QLabel("~"))
        rnd.addWidget(self.rmax_edit)
        rnd.addStretch(1)
        self.marks_edit = QLineEdit()
        self.marks_edit.setPlaceholderText("Ví dụ: 00:01:15, 00:05:30, 00:12:00")
        self.ranges_edit = QLineEdit()
        self.ranges_edit.setPlaceholderText("Ví dụ: 00:01:10-00:01:45, 00:05:00-00:05:30")
        for e in (self.marks_edit, self.ranges_edit):
            e.textChanged.connect(self._settings_changed)
        inputs = {"parts": self.parts_spin, "fixed": self.fixed_edit, "random": rnd}
        row = 0
        for key in cutter.SPLIT_MODES:
            text, tip = SPLIT_LABELS[key]
            r = QRadioButton(text)
            r.setToolTip(tip)
            self.mode_group.addButton(r)
            self.mode_radio[key] = r
            r.toggled.connect(self._settings_changed)
            g.addWidget(r, row, 0)
            item = inputs.get(key)
            if isinstance(item, QHBoxLayout):
                g.addLayout(item, row, 1)
            elif item is not None:
                g.addWidget(item, row, 1)
            else:  # mốc / khoảng: ô dài, xuống dòng dưới
                row += 1
                g.addWidget(self.marks_edit if key == "marks" else self.ranges_edit, row, 0, 1, 2)
            row += 1
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.estimate_label = QLabel("")
        self.estimate_label.setObjectName("muted")
        self.estimate_label.setWordWrap(True)
        v.addSpacing(theme.SP['xs'])
        v.addWidget(self.estimate_label)

        self._section(v, "Chế độ xuất")
        self.exact_box = Segmented(EXACT_LABELS, True, EXACT_TIPS)
        v.addWidget(self.exact_box)
        self._section(v, "Tỉ lệ khung hình")
        self.aspect_box = Segmented(ASPECT_LABELS, "keep", ASPECT_TIPS)
        v.addWidget(self.aspect_box)
        self._section(v, "Khi đổi tỉ lệ")
        self.split_fit_label = self._rich_muted()  # tên cách lấp khung đang chọn (+ vì sao chưa có ảnh xem trước)
        v.addWidget(self.split_fit_label)
        self.split_tiles = AspectTiles(TILE_H_SPLIT, note="")
        self.split_tiles.picked.connect(lambda val: self._pick_fit("split", val))
        v.addWidget(self.split_tiles)
        self.split_fit_box = self._fit_fallback("split")
        v.addWidget(self.split_fit_box)
        for sb in (self.exact_box, self.aspect_box):
            sb.currentIndexChanged.connect(self._settings_changed)
        self.folder_label, self.per_video_chk, self.open_after_chk = self._folder_row(v, "split")
        v.addStretch(1)
        return card

    @staticmethod
    def _rich_muted() -> QLabel:
        lab = QLabel("")
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.TextFormat.RichText)
        return lab

    def _fit_fallback(self, tab: str) -> Segmented:
        """Nút chọn cách lấp khung khi chưa có video để xem trước (có video thì thay bằng ô ảnh)."""
        box = Segmented(FIT_FALLBACK, "blur", FIT_FALLBACK_TIPS, columns=2)
        box.currentIndexChanged.connect(lambda _i: self._pick_fit(tab, box.currentData() or "blur"))
        box.hide()
        return box

    def _build_reframe_card(self) -> QWidget:
        """Thẻ Đổi tỉ lệ: Tỉ lệ · Cỡ khung (+ cỡ ra của video đang chọn) · Lấp khung (ảnh xem trước) · Lưu vào."""
        card = QGroupBox("Cài đặt đổi tỉ lệ")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])
        self._section(v, "Tỉ lệ")
        self.reframe_aspect_box = Segmented([(a, a) for a in cutter.REFRAME_ASPECTS], "1:1", ASPECT_TIPS)
        v.addWidget(self.reframe_aspect_box)
        self._section(v, "Cỡ khung")
        self.reframe_size_box = Segmented(REFRAME_SIZE_LABELS, "1080", REFRAME_SIZE_TIPS)
        v.addWidget(self.reframe_size_box)
        self.reframe_hint = QLabel("")  # "a.mp4 1920×1080 → 1080×1080" (chữ thường: tên file không thành HTML)
        self.reframe_hint.setObjectName("muted")
        self.reframe_hint.setWordWrap(True)
        self.reframe_hint.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.reframe_hint)
        for sb in (self.reframe_aspect_box, self.reframe_size_box):
            sb.currentIndexChanged.connect(self._settings_changed)
        self._section(v, "Lấp khung")
        self.reframe_fit_label = self._rich_muted()
        v.addWidget(self.reframe_fit_label)
        self.reframe_tiles = AspectTiles(TILE_H_REFRAME, note="")
        self.reframe_tiles.picked.connect(lambda val: self._pick_fit("reframe", val))
        v.addWidget(self.reframe_tiles)
        self.reframe_fit_box = self._fit_fallback("reframe")
        v.addWidget(self.reframe_fit_box)
        note = QLabel("Video dọc và ngang lẫn nhau: Cắt · giữ trái/trên nghĩa là giữ trái với video ngang, giữ trên "
                      "với video dọc.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        row = self._folder_row(v, "reframe", per_video=False)  # mọi file ra chung một thư mục
        self.reframe_folder_label, self.reframe_per_video_chk, self.reframe_open_after_chk = row
        v.addStretch(1)
        return card

    def _build_speed_card(self) -> QWidget:
        """Thẻ Đổi tốc độ: Tốc độ (nút hay dùng + Khác…) · thời lượng mới của video đang chọn · Tiếng · Lưu vào."""
        card = QGroupBox("Cài đặt đổi tốc độ")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])
        self._section(v, "Tốc độ")
        self.speed_box = Segmented(SPEED_LABELS, 2.0, SPEED_TIPS, columns=4)
        self.speed_box.currentIndexChanged.connect(self._settings_changed)
        v.addWidget(self.speed_box)
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(speed_mod.MIN, speed_mod.MAX)
        self.speed_spin.setSingleStep(0.05)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setToolTip("Từ 0.5x (chậm một nửa) đến 4x (nhanh gấp 4)")
        self.speed_spin.valueChanged.connect(self._settings_changed)
        v.addWidget(self.speed_spin)
        self.speed_hint = QLabel("")  # "a.mp4 0:06 → 0:03" (chữ thường: tên file không thành HTML)
        self.speed_hint.setObjectName("muted")
        self.speed_hint.setWordWrap(True)
        self.speed_hint.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.speed_hint)
        self.speed_warn = QLabel("")
        self.speed_warn.setWordWrap(True)
        self.speed_warn.setTextFormat(Qt.TextFormat.RichText)
        self.speed_warn.setText(theme.span("warn", "Phát chậm phải lặp lại khung hình nên chuyển động có thể hơi giật. "
                                                   "Video quay 60 khung/giây trở lên thì mượt hơn."))
        v.addWidget(self.speed_warn)
        self._section(v, "Tiếng")
        self.speed_keep_chk = QCheckBox("Giữ tiếng gốc (không đổi giọng)")
        self.speed_keep_chk.setToolTip("Bật: tiếng nhanh / chậm theo hình nhưng giọng không the thé hay trầm đi.\n"
                                       "Tắt: file ra không có tiếng")
        self.speed_keep_chk.toggled.connect(self._settings_changed)
        v.addWidget(self.speed_keep_chk)
        row = self._folder_row(v, "speed", per_video=False)  # mọi file ra chung một thư mục
        self.speed_folder_label, _per, self.speed_open_after_chk = row
        v.addStretch(1)
        return card

    def _build_frames_card(self) -> QWidget:
        card = QGroupBox("Cài đặt xuất ảnh")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])
        self._section(v, "Cách lấy ảnh")
        g = QGridLayout()
        g.setHorizontalSpacing(theme.SP['sm'])
        g.setVerticalSpacing(theme.SP['sm'])
        self.frame_group = QButtonGroup(self)
        self.frame_radio: dict[str, QRadioButton] = {}
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 9999)
        self.sec_spin = QDoubleSpinBox()
        self.sec_spin.setRange(0.1, 3600)
        self.sec_spin.setDecimals(2)
        self.sec_spin.setSingleStep(0.5)
        self.n_spin = QSpinBox()
        self.n_spin.setRange(1, 100000)
        self.scene_spin = QSpinBox()
        self.scene_spin.setRange(1, 100)
        self.scene_spin.setSuffix(" %")
        spins = {"count": self.count_spin, "every_sec": self.sec_spin, "every_n": self.n_spin,
                 "scene": self.scene_spin}
        for i, key in enumerate(cutter.FRAME_MODES):
            text, tip = FRAME_LABELS[key]
            r = QRadioButton(text)
            r.setToolTip(tip)
            self.frame_group.addButton(r)
            self.frame_radio[key] = r
            r.toggled.connect(self._settings_changed)
            spins[key].setMaximumWidth(theme.px(96))
            spins[key].setToolTip(tip)
            spins[key].valueChanged.connect(self._settings_changed)
            g.addWidget(r, i, 0)
            g.addWidget(spins[key], i, 1)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.frames_estimate = QLabel("")
        self.frames_estimate.setObjectName("muted")
        self.frames_estimate.setWordWrap(True)
        v.addSpacing(theme.SP['xs'])
        v.addWidget(self.frames_estimate)
        self._section(v, "Định dạng ảnh")
        self.fmt_box = Segmented(FMT_LABELS, "jpg", {"jpg": "Nhẹ, hợp đăng mạng", "png": "Không nén mất nét, file nặng"})
        self.fmt_box.currentIndexChanged.connect(self._settings_changed)
        v.addWidget(self.fmt_box)
        self.frames_folder_label, self.frames_per_video_chk, self.frames_open_after_chk = self._folder_row(v, "frames")
        v.addStretch(1)
        return card

    def _fill_widgets(self) -> None:
        """Cài đặt đã nhớ → ô nhập (lúc mở trang)."""
        s, f = self.split, self.frames
        self.mode_radio[s.mode].setChecked(True)
        self.parts_spin.setValue(s.parts)
        self.fixed_edit.setText(cutter.fmt_time(s.fixed))
        self.rmin_edit.setText(cutter.fmt_time(s.rmin))
        self.rmax_edit.setText(cutter.fmt_time(s.rmax))
        self.marks_edit.setText(s.marks)
        self.ranges_edit.setText(s.ranges)
        self.exact_box.setCurrentIndex(self.exact_box.findData(s.exact))
        self.aspect_box.setCurrentIndex(max(0, self.aspect_box.findData(s.aspect)))
        self.per_video_chk.setChecked(s.per_video)
        self.open_after_chk.setChecked(s.open_after)
        self.frame_radio[f.mode].setChecked(True)
        self.count_spin.setValue(f.count)
        self.sec_spin.setValue(f.every_sec)
        self.n_spin.setValue(f.every_n)
        self.scene_spin.setValue(f.scene)
        self.fmt_box.setCurrentIndex(max(0, self.fmt_box.findData(f.fmt)))
        self.frames_per_video_chk.setChecked(f.per_video)
        self.frames_open_after_chk.setChecked(f.open_after)
        r = self.reframe
        self.reframe_aspect_box.setCurrentIndex(max(0, self.reframe_aspect_box.findData(r.aspect)))
        self.reframe_size_box.setCurrentIndex(max(0, self.reframe_size_box.findData(r.size)))
        self.reframe_open_after_chk.setChecked(r.open_after)
        sp = self.speed
        i = self.speed_box.findData(sp.speed)
        self.speed_box.setCurrentIndex(i if i >= 0 else self.speed_box.findData(SPEED_OTHER))
        self.speed_spin.setValue(sp.speed)
        self.speed_spin.setVisible(i < 0)
        self.speed_keep_chk.setChecked(not sp.mute)
        self.speed_open_after_chk.setChecked(sp.open_after)
        for tab in FOLDER_KEYS:
            lab = self._folder_label(tab)
            lab.setText(self.folder(tab))
            lab.setToolTip(self.folder(tab))
        self._show_fit_names()

    # ---------- thẻ, thư mục ----------
    def tab(self) -> str:
        return self.tabs.currentData() or "split"

    def set_tab(self, key: str) -> None:
        if self._busy and key != self.tab():
            self.tabs.setCurrentIndex(self.tabs.findData(self.tab()))
            return
        i = self.tabs.findData(key)
        if i < 0:
            return
        if self.tabs.currentIndex() != i:
            self.tabs.setCurrentIndex(i)  # gọi lại set_tab qua tín hiệu
            return
        self.side_stack.setCurrentIndex(i)
        self._paint_all()
        self._refresh()

    def _folder_label(self, tab: str) -> w.ElidedLabel:
        return {"split": self.folder_label, "reframe": self.reframe_folder_label, "speed": self.speed_folder_label,
                "frames": self.frames_folder_label}[tab]

    def folder(self, tab: str) -> str:
        key, sub = FOLDER_KEYS.get(tab, FOLDER_KEYS["split"])
        return str(self.settings.value(key, "") or "") or str(Path(default_folder()) / sub)

    def pick_folder(self, tab: str) -> bool:
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu", self.folder(tab))
        if not d:
            return False
        self.settings.setValue(FOLDER_KEYS[tab][0], d)
        lab = self._folder_label(tab)
        lab.setText(d)
        lab.setToolTip(d)
        return True

    def _open_dir(self, path: str) -> None:
        if Path(path).is_dir():
            w.open_with_default_app(path)
        else:
            self.notice.emit("Thư mục chưa có — chạy xong một lượt sẽ có", "info")

    # ---------- danh sách video ----------
    def _pick_files(self) -> None:
        start = str(self.settings.value("cut/last_dir", "") or "")
        files = w.pick_files(self, "Chọn video", w.VIDEO_EXTS, start)
        if files:
            self.settings.setValue("cut/last_dir", str(Path(files[0]).parent))
            self.add_files(files)

    def _pick_dir(self) -> None:
        d = w.pick_folder(self, "Chọn thư mục có video", str(self.settings.value("cut/last_dir", "") or ""))
        if d:
            self.settings.setValue("cut/last_dir", d)
            self.add_files([d])

    def _rows(self) -> list[QTreeWidgetItem]:
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _row(self, path: str) -> QTreeWidgetItem | None:
        return self._items.get(path)

    @staticmethod
    def _videos_in(folder: Path, recursive: bool) -> list[Path]:
        """Video trong thư mục (cả thư mục con nếu `recursive`), xếp theo đường dẫn không phân biệt hoa thường."""
        out: list[Path] = []
        if recursive:
            for d, subs, names in os.walk(folder):
                subs.sort(key=str.lower)
                for n in sorted(names, key=str.lower):
                    if Path(n).suffix.lower() in w.VIDEO_EXTS:
                        out.append(Path(d) / n)
        else:
            try:
                out = sorted((x for x in folder.iterdir() if x.suffix.lower() in w.VIDEO_EXTS and x.is_file()),
                             key=lambda x: x.name.lower())
            except OSError:
                out = []
        return out

    def add_files(self, paths: list[str]) -> None:
        """Thêm video. Thư mục → các video trong đó (cả thư mục con khi bật "Cả thư mục con"); gốc của chúng là thư
        mục đã thêm (`roots`, thẻ Đổi tỉ lệ giữ cây thư mục theo gốc). Trùng / không phải video thì bỏ qua."""
        if self._busy:
            return
        recursive = self.recursive_chk.isChecked()
        entries: list[tuple[str, str | None]] = []
        skipped = 0
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                found = self._videos_in(p, recursive)
                if recursive:  # kết quả lần trước ("… 1x1.mp4") nằm trong thư mục con: không thêm lại làm đầu vào
                    outs = self._output_dirs_inside(p)
                    keep = [c for c in found if not any(self._is_under(c, o) for o in outs)]
                    skipped += len(found) - len(keep)
                    found = keep
                entries += [(str(c), str(p)) for c in found]
            elif p.suffix.lower() in w.VIDEO_EXTS and p.is_file():
                entries.append((str(p), None))
        if skipped:
            self._log(f"Bỏ qua {skipped} file trong thư mục kết quả")
        self._add_entries(entries)

    @staticmethod
    def _norm(path: Path | str) -> str:
        return os.path.normcase(os.path.abspath(str(path)))

    @classmethod
    def _is_under(cls, path: Path | str, folder: str) -> bool:
        return cls._norm(path).startswith(folder.rstrip("\\/") + os.sep)

    def _output_dirs_inside(self, folder: Path) -> list[str]:
        """Thư mục lưu của 3 thẻ (Chia đoạn / Đổi tỉ lệ / Xuất ảnh) nằm BÊN TRONG thư mục vừa thêm. Thêm thẳng chính
        thư mục kết quả (muốn làm tiếp trên kết quả) thì không tính — người dùng tự chọn."""
        root = self._norm(folder)
        outs = {self._norm(self.folder(t)) for t in FOLDER_KEYS}
        return [o for o in outs if self._is_under(o, root)]

    def _add_entries(self, entries: list[tuple[str, str | None]]) -> None:
        """Thêm các dòng (đường dẫn, gốc) một lần (500 dòng không giật), rồi đọc thông tin video ở luồng nền."""
        new: list[str] = []
        for key, root in entries:
            if key not in self._items and key not in self.roots:
                self.roots[key] = root
                new.append(key)
        if not new:
            return
        self._loading = True
        self.tree.setUpdatesEnabled(False)
        try:
            items = []
            for key in new:
                r = QTreeWidgetItem([Path(key).name, "", "", ""])
                r.setData(0, PATH_ROLE, key)
                r.setToolTip(0, key)
                r.setFlags(r.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                r.setCheckState(0, Qt.CheckState.Checked)
                self._items[key] = r
                items.append(r)
            self.tree.addTopLevelItems(items)
            for key in new:
                self._paint(key)
        finally:
            self.tree.setUpdatesEnabled(True)
            self._loading = False
        self._probing += len(new)
        threading.Thread(target=self._probe_all, args=(new,), daemon=True).start()
        self._refresh()

    def _probe_all(self, paths: list[str]) -> None:
        """Đọc thông tin nhiều video song song (500 video không phải đợi lần lượt), báo về theo thứ tự danh sách."""
        with ThreadPoolExecutor(max_workers=max(1, min(6, len(paths)))) as ex:
            for p, info in zip(paths, ex.map(probe.probe, paths)):
                self.b.probed.emit(p, info)

    def _on_probed(self, path: str, info) -> None:
        self.infos[path] = info
        self._probing = max(0, self._probing - 1)
        r = self._row(path)
        if r is not None:  # dòng đã bị bỏ khỏi danh sách thì thôi
            self._loading = True
            if info.ok and info.has_video and info.duration > 0:
                r.setText(1, cutter.fmt_time(info.duration))
                r.setText(2, f"{info.width}×{info.height}")
            else:
                r.setText(1, "—")
                r.setText(2, "—")
                for tab in self.status:
                    self.status[tab][path] = "error"
                    self.status_text[tab][path] = "Không đọc được video"
            self._loading = False
            self._paint(path)
        if self._probing:  # còn video đang đọc: gom lại làm mới một lần (danh sách dài không giật)
            if not self._refresh_timer.isActive():
                self._refresh_timer.start()
        else:
            self._refresh_timer.stop()
            self._refresh()

    def files(self) -> list[str]:
        """Các video đang tick (theo thứ tự danh sách)."""
        return [r.data(0, PATH_ROLE) for r in self._rows() if r.checkState(0) == Qt.CheckState.Checked]

    def _ready_files(self) -> list[str]:
        out = []
        for p in self.files():
            info = self.infos.get(p)
            if info is not None and info.ok and info.has_video and info.duration > 0:
                out.append(p)
        return out

    def remove_selected(self) -> None:
        if self._busy:
            return
        for r in self.tree.selectedItems():
            key = r.data(0, PATH_ROLE)
            self._items.pop(key, None)
            self.roots.pop(key, None)
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(r))
        self._refresh()

    def clear_list(self) -> None:
        if self._busy:
            return
        self.tree.clear()
        self._items.clear()
        self.roots.clear()
        self._refresh()

    def _menu(self, pos) -> None:
        r = self.tree.itemAt(pos)
        if r is None:
            return
        path = r.data(0, PATH_ROLE)
        m = QMenu(self)
        m.addAction("Bỏ khỏi danh sách", self.remove_selected).setEnabled(not self._busy)
        m.addAction("Mở file gốc", lambda: w.open_with_default_app(path))
        m.addAction("Mở thư mục kết quả", lambda: self._open_dir(self.folder(self.tab())))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls() and not self._busy:
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # ---------- cài đặt ----------
    def _read_settings(self) -> str:
        """Ô nhập → self.split / self.reframe / self.speed / self.frames (cách lấp khung đổi qua ô xem trước, không đọc ở đây).
        Trả câu lỗi của thẻ Chia đoạn ("" = hợp lệ)."""
        s, f, rf = self.split, self.frames, self.reframe
        s.mode = next((k for k, r in self.mode_radio.items() if r.isChecked()), s.mode)
        s.parts = self.parts_spin.value()
        s.marks = self.marks_edit.text()
        s.ranges = self.ranges_edit.text()
        s.exact = bool(self.exact_box.currentData())
        s.aspect = self.aspect_box.currentData() or "keep"
        s.per_video = self.per_video_chk.isChecked()
        s.open_after = self.open_after_chk.isChecked()
        err = ""
        for attr, edit in (("fixed", self.fixed_edit), ("rmin", self.rmin_edit), ("rmax", self.rmax_edit)):
            try:
                setattr(s, attr, cutter.parse_time(edit.text()))
            except ValueError as e:
                if s.mode == ("fixed" if attr == "fixed" else "random"):
                    err = str(e)
        f.mode = next((k for k, r in self.frame_radio.items() if r.isChecked()), f.mode)
        f.count = self.count_spin.value()
        f.every_sec = self.sec_spin.value()
        f.every_n = self.n_spin.value()
        f.scene = self.scene_spin.value()
        f.fmt = self.fmt_box.currentData() or "jpg"
        f.per_video = self.frames_per_video_chk.isChecked()
        f.open_after = self.frames_open_after_chk.isChecked()
        rf.aspect = self.reframe_aspect_box.currentData() or "1:1"
        rf.size = self.reframe_size_box.currentData() or "1080"
        rf.open_after = self.reframe_open_after_chk.isChecked()
        sp = self.speed
        pick = self.speed_box.currentData()
        sp.speed = speed_mod.clamp(self.speed_spin.value() if pick == SPEED_OTHER else pick)
        sp.mute = not self.speed_keep_chk.isChecked()
        sp.open_after = self.speed_open_after_chk.isChecked()
        return err

    def _job(self, tab: str):
        return {"split": self.split, "reframe": self.reframe, "speed": self.speed, "frames": self.frames}[tab]

    def _tab_of(self, wd) -> str:
        """Ô nhập này nằm ở thẻ nào."""
        for i, (key, _label) in enumerate(TABS):
            if wd is not None and self.side_stack.widget(i).isAncestorOf(wd):
                return key
        return self.tab()

    def _settings_changed(self, *_a) -> None:
        if self._loading:
            return
        self._changed(self._tab_of(self.sender()))

    def _pick_fit(self, tab: str, value: str) -> None:
        """Bấm một ô xem trước cách lấp khung (thẻ Chia đoạn hoặc Đổi tỉ lệ)."""
        value = cutter.normalize_fit(value)
        job = self.split if tab == "split" else self.reframe
        if self._busy or job.fit == value:
            return
        job.fit = value
        self._show_fit_names()
        self._changed(tab)

    def _show_fit_names(self) -> None:
        self.split_tiles.set_current(self.split.fit)
        self.reframe_tiles.set_current(self.reframe.fit)
        for box, fit in ((self.split_fit_box, self.split.fit), (self.reframe_fit_box, self.reframe.fit)):
            box.setCurrentIndex(box.findData(fit))  # cùng giá trị → _pick_fit bỏ qua
        for lab, fit in ((self.split_fit_label, self.split.fit), (self.reframe_fit_label, self.reframe.fit)):
            lab.setText(f"Đang dùng: <b>{FIT_NAMES.get(fit, fit)}</b>")

    def _changed(self, tab: str) -> None:
        self._read_settings()
        # đổi cài đặt → các dòng đã chạy của thẻ này về "Chờ" (lượt sau chạy lại theo cài đặt mới)
        for p in list(self.status[tab]):
            if self.status[tab][p] != "error" or self.infos.get(p) is None or self.infos[p].ok:
                self.status[tab].pop(p, None)
                self.status_text[tab].pop(p, None)
        self._paint_all()
        self._refresh()

    def save(self) -> None:
        self._read_settings()
        _save(self.settings, "cut/split", self.split)
        _save(self.settings, "cut/frames", self.frames)
        _save(self.settings, "cut/reframe", self.reframe)
        _save(self.settings, "cut/speed", self.speed)
        self.settings.setValue("cut/recursive", self.recursive_chk.isChecked())
        self.settings.setValue("cut/tab", self.tab())
        rows = [[r.data(0, PATH_ROLE), self.roots.get(r.data(0, PATH_ROLE))] for r in self._rows()]
        self.settings.setValue("cut/files", json.dumps(rows, ensure_ascii=False))

    # ---------- dự kiến + nút ----------
    def _first_info(self):
        ready = self._ready_files()
        return self.infos[ready[0]] if ready else None

    def _estimate(self) -> str:
        """Cập nhật dòng Dự kiến của 2 thẻ; trả câu lỗi của thẻ đang mở ("" = chạy được)."""
        err = self._read_settings()
        info = self._first_info()
        s = self.split
        split_err = err
        text = ""
        if not split_err:
            try:
                if info is None:
                    cutter.plan_segments(3600, s)  # kiểm tra ô gõ dù chưa có video
                    text = theme.span("muted", "Dự kiến: thêm video để xem số đoạn")
                else:
                    segs, note = cutter.plan_segments(info.duration, s)
                    avg = sum(x.dur for x in segs) / len(segs)
                    approx = "~" if s.mode in ("random", "marks", "ranges") or len(segs) > 1 else ""
                    text = f"Dự kiến: <b>{len(segs)} đoạn</b> · mỗi đoạn {approx}{fmt_secs(avg)}"
                    if len(self._ready_files()) > 1:
                        text += theme.span("muted", " (video đầu)")
                    if note:
                        text += "<br>" + theme.span("warn", note)
            except ValueError as e:
                split_err = str(e)
        if split_err:
            text = theme.span("error", split_err)
        self.estimate_label.setText(text)
        n = cutter.frame_estimate(info, self.frames) if info is not None else None
        if self.frames.mode == "scene":
            ftext = theme.span("muted", "Số ảnh tuỳ video (mỗi lần đổi cảnh một ảnh)")
        elif info is None:
            ftext = theme.span("muted", "Dự kiến: thêm video để xem số ảnh")
        else:
            ftext = f"Dự kiến: <b>~{n} ảnh</b>" + (theme.span("muted", " (video đầu)")
                                                    if len(self._ready_files()) > 1 else "")
        self.frames_estimate.setText(ftext)
        if self.tab() == "speed" and not speed_mod.changed(self.speed.speed):
            return "1x là tốc độ gốc — chọn tốc độ khác để chạy"
        return split_err if self.tab() == "split" else ""

    # ---------- ảnh xem trước cách lấp khung + cỡ ra ----------
    def _preview_clip(self, target) -> str | None:
        """Video để xem trước: dòng đang bôi đen (đọc được); chưa bôi đen → video đầu tiên khác tỉ lệ đích
        (`target(info) -> (rộng, cao)` của khung ra), không có thì video đầu tiên."""
        ok = [p for p in (r.data(0, PATH_ROLE) for r in self.tree.selectedItems()) if self._usable(p)]
        if ok:
            return ok[0]
        ready = [p for p in (r.data(0, PATH_ROLE) for r in self._rows()) if self._usable(p)]
        for p in ready:
            i = self.infos[p]
            if differs(i.width, i.height, *target(i)):
                return p
        return ready[0] if ready else None

    def _usable(self, p: str) -> bool:
        info = self.infos.get(p)
        return info is not None and info.ok and info.has_video and info.width > 0 and info.height > 0

    def _update_preview(self) -> None:
        """Ô xem trước của thẻ đang mở theo video đang bôi đen (thẻ khác cập nhật khi mở tới)."""
        if not hasattr(self, "start_btn"):
            return
        tab = self.tab()
        if tab == "reframe":
            rf = self.reframe

            def target(i):
                return cutter.reframe_size(i.width, i.height, rf.aspect, rf.size)
            p = self._preview_clip(target)
            # chưa có video để dựng ảnh: nút chọn thay cho ô ảnh (vẫn đổi được cách lấp khung)
            self.reframe_tiles.setVisible(p is not None)
            self.reframe_fit_box.setVisible(p is None)
            if p is None:
                ex = cutter.reframe_size(1920, 1080, rf.aspect, rf.size) if rf.size != "source" else None
                self.reframe_hint.setText(f"Khung ra {ex[0]}×{ex[1]}" if ex else "Khung ra theo cạnh video gốc")
                self.reframe_fit_label.setText(f"Đang dùng: <b>{FIT_NAMES.get(rf.fit, rf.fit)}</b> · "
                                               "thêm video để xem trước ảnh")
                return
            i = self.infos[p]
            W, H = target(i)  # noqa: N806
            same = cutter.reframe_mode(i, rf) == "copy"
            self.reframe_hint.setText(f"{Path(p).name} {i.width}×{i.height} → {W}×{H}"
                                      + (" · đã đúng cỡ và là H.264, chép nguyên" if same else ""))
            self.reframe_fit_label.setText(f"Đang dùng: <b>{FIT_NAMES.get(rf.fit, rf.fit)}</b> · xem trước "
                                           f"<i>{html.escape(Path(p).name)}</i>")
            self.reframe_tiles.show_for(W, H, (p, i.width, i.height, i.duration), rf.fit)
        elif tab == "speed":
            sp = self.speed
            self.speed_spin.setVisible(self.speed_box.currentData() == SPEED_OTHER)
            self.speed_warn.setVisible(sp.speed < 1)
            p = self._preview_clip(lambda i: (i.width, i.height))
            sec = self.infos[p].duration if p else 60.0
            self.speed_hint.setText(f"{Path(p).name if p else 'Video dài'} {w.fmt_dur(sec)} → "
                                    f"{w.fmt_dur(sec / sp.speed)}")
        elif tab == "split":
            s = self.split
            on = s.exact and s.aspect != "keep"
            p = self._preview_clip(lambda i: cutter.out_size(i.width, i.height, s.aspect)) if on else None
            name = f"Đang dùng: <b>{FIT_NAMES.get(s.fit, s.fit)}</b>"
            if not on:
                self.split_fit_label.setText(name + (" · chọn tỉ lệ khác Giữ nguyên để xem trước"
                                                     if s.exact else " · cần chế độ Chính xác"))
            elif p is None:
                self.split_fit_label.setText(name + " · thêm video để xem trước ảnh")
            else:
                i = self.infos[p]
                W, H = cutter.out_size(i.width, i.height, s.aspect)  # noqa: N806
                self.split_fit_label.setText(name + f" · xem trước <i>{html.escape(Path(p).name)}</i>")
                self.split_tiles.show_for(W, H, (p, i.width, i.height, i.duration), s.fit)
            self.split_tiles.setVisible(on and p is not None)
            self.split_fit_box.setVisible(on and p is None)  # chưa có video: nút chọn thay cho ô ảnh

    def _refresh(self) -> None:
        if not hasattr(self, "start_btn"):
            return
        err = self._estimate()
        fast = not self.split.exact
        self.aspect_box.setEnabled(not fast and not self._busy)
        self.aspect_box.setToolTip("Đổi tỉ lệ cần chế độ Chính xác" if fast else "")
        self._update_preview()
        has = self.tree.topLevelItemCount() > 0
        self.list_stack.setCurrentWidget(self.tree if has else self.empty_view)
        ready = self._ready_files()
        tab = self.tab()
        if self._busy:
            self.start_btn.setText("Dừng")
            self.start_btn.setEnabled(True)
        else:
            todo = [p for p in ready if self.status[tab].get(p) != "done"]
            again = bool(ready) and not todo
            verb = VERBS[tab]
            if again:
                self.start_btn.setText("Chạy lại")
            elif tab == "split":
                self.start_btn.setText(f"Bắt đầu chia {len(todo)} video" if len(todo) > 1 else "Bắt đầu chia")
            elif tab in WHOLE_TABS:
                self.start_btn.setText(f"{verb} {len(todo)} video" if len(todo) > 1 else verb)
            else:
                self.start_btn.setText(f"Bắt đầu xuất ảnh {len(todo)} video" if len(todo) > 1
                                       else "Bắt đầu xuất ảnh")
            self.start_btn.setEnabled(bool(ready) and not err)
            self.start_btn.setToolTip(err or ("" if ready else f"Thêm video để {verb.lower()}"))
        n_all = self.tree.topLevelItemCount()
        self.list_label.setText(f"{n_all} video" + (f" · đã chọn {len(self.files())}" if n_all else ""))
        self.summary_label.setText("" if not ready else f"{len(ready)} video")

    # ---------- trạng thái từng dòng ----------
    def _paint(self, path: str, frac: float | None = None) -> None:
        r = self._row(path)
        if r is None:
            return
        tab = self.tab()
        st = self.status[tab].get(path, "wait")
        text = self.status_text[tab].get(path, "Chờ")
        self._loading = True
        r.setText(3, text)
        r.setForeground(3, theme.qcolor(STATUS_TONE.get(st, "text_muted")))
        r.setData(3, PROG_ROLE, frac if st == "run" else None)
        self._loading = False

    def _paint_all(self) -> None:
        for r in self._rows():
            self._paint(r.data(0, PATH_ROLE))

    # ---------- chạy (Task 5) ----------
    def is_busy(self) -> bool:
        return self._busy

    def set_encoders(self, available: dict) -> None:
        """Cửa sổ chính dò xong card đồ hoạ: chế độ Chính xác dùng H.264 bằng NVENC / QSV / AMF nếu có."""
        from ..core import encoders
        self._encoder = encoders.pick("h264", "auto", available)

    def _set_busy(self, on: bool) -> None:
        if on == self._busy:
            return
        self._busy = on
        theme.tag(self.start_btn, variant="stop" if on else "primary")
        self.start_btn.setIcon(icons.icon("stop" if on else "scissors", 16, "danger_text" if on else "white"))
        for wd in (self.add_btn, self.add_dir_btn, self.recursive_chk, self.side_stack, self.tabs, self.more_btn):
            wd.setEnabled(not on)
        if on:
            self.run_bar.setValue(0)
            self.run_bar.show()
            self._anim.start()
        else:
            self._anim.stop()
            self.run_bar.hide()
        self._refresh()
        self.busyChanged.emit(on)

    def start(self) -> None:
        """Chạy các video đang tick chưa xong ở thẻ này (tất cả đã xong → chạy lại tất cả, ra thư mục mới)."""
        if self._busy:
            return
        self._refresh()
        if not self.start_btn.isEnabled():
            return
        tab = self.tab()
        ready = self._ready_files()
        todo = [p for p in ready if self.status[tab].get(p) != "done"] or ready
        folder = self.folder(tab)
        if not ffmpeg_tools.usable_dir(folder):
            self.notice.emit("Thư mục lưu không ghi được — chọn thư mục khác", "warn")
            if not self.pick_folder(tab) or not ffmpeg_tools.usable_dir(self.folder(tab)):
                return
            folder = self.folder(tab)
        self._read_settings()
        job = replace(self._job(tab))  # bản sao: đổi cài đặt lúc đang chạy không ảnh hưởng lượt này
        reuse = {}
        for p in todo:
            old = self._stopped.pop((tab, p), None)
            if old is None:
                continue
            if old[3] == self._run_key(folder, job):
                reuse[p] = old
            elif old[2]:  # đã đổi thư mục / cài đặt: file của lượt trước không phải bản dở của lượt này → không xoá
                self._log(f"{Path(p).name}: đã đổi thư mục hoặc cài đặt — giữ nguyên {len(old[2])} "
                          f"{self._unit(tab)} của lượt bị dừng ở {old[0]}")
        for p in todo:
            self.status[tab][p] = "wait"
            self.status_text[tab][p] = "Chờ"
            self._paint(p)
        self._card_decode = card_decode_enabled(self.settings)
        self._last_dec = None  # nhật ký chỉ ghi cách giải mã khi đổi (đỡ dài)
        self._run = {"tab": tab, "todo": todo, "done": 0, "outputs": 0, "user_stop": False, "t0": {},
                     "folder": folder, "job": job}
        self._runner = ffmpeg_tools.Runner()
        self._set_busy(True)
        self.counterChanged.emit(f"1/{len(todo)}")
        self._log(f"Bắt đầu {VERBS[tab].lower()} {len(todo)} video → {folder}")
        args = (self._runner, tab, todo, job, Path(folder), self._encoder, {p: self.infos[p] for p in todo}, reuse,
                {p: self.roots.get(p) for p in todo})
        threading.Thread(target=self._work, args=args, daemon=True).start()

    @staticmethod
    def _run_key(folder: str, job) -> tuple:
        """Thư mục + cài đặt của một lượt: giống hệt lượt bị Dừng thì mới dọn và làm lại đúng chỗ cũ."""
        return os.path.normcase(os.path.abspath(folder)), replace(job, open_after=False)

    def _work(self, runner, tab, todo, job, folder, encoder, infos, reuse, roots=None) -> None:
        """Luồng nền: lần lượt từng video. Không đụng giao diện — chỉ phát tín hiệu. Luôn báo all_done (kể cả lỗi lạ)
        để trang không kẹt ở trạng thái đang chạy."""
        reason = ""
        try:
            for p in todo:
                if runner.cancelled:
                    break
                if 0 <= ffmpeg_tools.disk_free(folder) < MIN_FREE:
                    reason = "disk"
                    break
                if not self._work_one(runner, tab, p, job, folder, encoder, infos[p], reuse.get(p),
                                      (roots or {}).get(p)):
                    break
        finally:
            self.b.all_done.emit(reason)

    def _decode_plan(self, p: str, encoder: str) -> tuple[str, int]:
        """(giải mã bằng gì, mấy đoạn cùng lúc) cho video này: card NVIDIA → CUDA, AMD / Intel → D3D11, thử thật vài
        khung trước (hwdec.works); ô Cài đặt tắt hoặc card không đọc được video → CPU. Ghi nhật ký khi đổi."""
        cand, jobs = cutter.speed_plan(encoder)
        use = cand if self._card_decode else ""
        hw = use if use and hwdec.works(use, p) else ""
        text = f"Giải mã bằng {hwdec.label(hw)}"
        if use and not hw:
            text += f" — {hwdec.label(use)} không đọc được video này"
        elif cand and not self._card_decode:
            text += " (đã tắt giải mã bằng card trong Cài đặt)"
        if text != self._last_dec:
            self._last_dec = text
            self.b.note.emit(f"{Path(p).name}: {text}")
        return hw, jobs

    def _work_one(self, runner, tab, p, job, folder, encoder, info, old, root=None) -> bool:
        """Một video. False = bị Dừng (không làm video sau). `root`: thư mục đã thêm chứa video (thẻ Đổi tỉ lệ, Đổi tốc
        độ giữ cây thư mục con theo nó)."""
        self.b.progress.emit(p, -1.0, "")

        def prog(frac, text):
            self.b.progress.emit(p, frac, text)
        try:
            if tab == "reframe" and cutter.reframe_mode(info, job) == "copy":
                hw, jobs = "", 1  # chép nguyên: không giải mã, khỏi thử card
            else:
                hw, jobs = self._decode_plan(p, encoder)
            spot = None
            if old is not None:  # lượt trước bị Dừng: dọn file chính lượt đó tạo, chạy lại đúng chỗ cũ
                kept = 0
                for f in old[2]:
                    try:
                        Path(f).unlink(missing_ok=True)
                    except OSError:  # file đang mở (trình phát…) → để nguyên, lượt này ra tên mới
                        kept += 1
                if kept:
                    self.b.note.emit(f"{Path(p).name}: {kept} file của lượt bị dừng đang mở, không xoá được — "
                                     "lượt này ra tên mới")
                spot = (old[0], old[1])
            if tab == "split":
                segs, note = cutter.plan_segments(info.duration, job)
                if note:
                    self.b.note.emit(f"{Path(p).name}: {note}")
                res = cutter.split_video(runner, p, info, job, folder, encoder, segs, on_progress=prog, reuse=spot,
                                         hwdec=hw, jobs=jobs)
            elif tab == "reframe":
                res = cutter.reframe_video(runner, p, info, job, folder, encoder, root=root, on_progress=prog,
                                           hwdec=hw)
            elif tab == "speed":
                res = cutter.speed_video(runner, p, info, job, folder, encoder, root=root, on_progress=prog, hwdec=hw)
            else:
                res = cutter.extract_frames(runner, p, info, job, folder, on_progress=prog, reuse=spot, hwdec=hw)
            self.b.video_done.emit(p, res, "", None)
        except ffmpeg_tools.CancelledError as e:
            self.b.video_done.emit(p, None, "stop", (getattr(e, "folder", folder), getattr(e, "stem", ""),
                                                     list(getattr(e, "files", [])), getattr(e, "total", None)))
            return False
        except ValueError as e:
            self.b.video_done.emit(p, None, str(e), None)
        except Exception as e:  # noqa: BLE001 — lỗi lạ của một video không làm hỏng cả lượt
            self.b.video_done.emit(p, None, f"Lỗi: {e}", None)
        return True

    def stop(self) -> None:
        if self._busy and self._runner is not None:
            self._run["user_stop"] = True
            self._runner.cancel()

    def _log(self, text: str) -> None:
        self.log.appendPlainText(f"{time.strftime('%H:%M')}  {text}")

    @staticmethod
    def _unit(tab: str) -> str:
        return {"split": "đoạn", "reframe": "video", "speed": "video", "frames": "ảnh"}[tab]

    def _whole_done_text(self, path: str, res) -> str:
        """"✓ 1080×1080" khi xử lý lại hình, "✓ Chép nguyên (đã đúng 1:1)" khi chép nguyên; thẻ Đổi tốc độ: "✓ 2x"."""
        job = self._run.get("job")
        if self._run["tab"] == "speed":
            return f"✓ {speed_mod.label(job.speed)}"
        if res.mode == "copy":
            return f"✓ Chép nguyên (đã đúng {job.aspect})"
        info = self.infos.get(path)
        W, H = cutter.reframe_size(info.width, info.height, job.aspect, job.size)  # noqa: N806
        return f"✓ {W}×{H}"

    def _on_progress(self, path: str, frac: float, text: str) -> None:
        if not self._busy:
            return
        tab = self._run["tab"]
        if self.status[tab].get(path) != "run":
            self._run["t0"][path] = time.monotonic()
            i = self._run["todo"].index(path) + 1 if path in self._run["todo"] else 1
            self.counterChanged.emit(f"{i}/{len(self._run['todo'])}")
        self.status[tab][path] = "run"
        if frac < 0:
            self.status_text[tab][path] = "Đang bắt đầu…"
        else:
            self.status_text[tab][path] = f"{int(frac * 100)}%" + (f" · {text}" if text else "")
        if tab == self.tab():
            self._paint(path, frac)
        total = len(self._run["todo"]) or 1
        val = int(1000 * (self._run["done"] + max(0.0, frac)) / total)
        if abs(val - self.run_bar.value()) >= 3:
            self._run_anim.stop()
            self._run_anim.setStartValue(self.run_bar.value())
            self._run_anim.setEndValue(max(0, min(1000, val)))
            self._run_anim.start()

    def _on_video_done(self, path: str, res, err: str, stopped) -> None:
        if not self._run:
            return
        tab = self._run["tab"]
        name = Path(path).name
        unit = self._unit(tab)
        self._run["done"] += 1
        spent = time.monotonic() - self._run["t0"].get(path, time.monotonic())
        if res is not None:
            n = len(res.files)
            self._run["outputs"] += n
            if res.errors and (n == 0 or res.total is None):
                self.status[tab][path] = "error"
                self.status_text[tab][path] = res.errors[0][:120]
                self._log(f"{name}: lỗi — {res.errors[0]}")
            elif res.errors:
                self.status[tab][path] = "warn"
                self.status_text[tab][path] = f"✓ {n}/{res.total} {unit} · {len(res.errors)} lỗi"
                self._log(f"{name} → {n}/{res.total} {unit} ({fmt_secs(spent)}) · {len(res.errors)} lỗi")
                for e in res.errors[:5]:
                    self._log(f"   {e}")
            else:
                self.status[tab][path] = "done"
                if tab in WHOLE_TABS:
                    text = self._whole_done_text(path, res)
                    self.status_text[tab][path] = text
                    self._log(f"{name} → {text[2:]} ({fmt_secs(spent)})")
                else:
                    self.status_text[tab][path] = f"✓ {n} {unit}"
                    self._log(f"{name} → {n} {unit} ({fmt_secs(spent)})")
        elif err == "stop":
            folder, stem, files, total = stopped
            self._stopped[(tab, path)] = (Path(folder), stem, [Path(f) for f in files],
                                          self._run_key(self._run["folder"], self._run["job"]))
            self.status[tab][path] = "stopped"
            if tab in WHOLE_TABS:  # một video một file: file dở đã xoá
                self.status_text[tab][path] = "Đã dừng"
                self._log(f"{name}: Đã dừng (đã xoá file dở — chạy lại sẽ làm lại từ đầu)")
            else:
                of = f"/{total}" if total else ""
                self.status_text[tab][path] = f"Đã dừng ({len(files)}{of} {unit})"
                self._log(f"{name}: Đã dừng ({len(files)}{of} {unit} xong — chạy lại sẽ làm lại từ đầu)")
        else:
            self.status[tab][path] = "error"
            self.status_text[tab][path] = err[:120]
            self._log(f"{name}: {err}")
        if tab == self.tab():
            self._paint(path)

    def _on_all_done(self, reason: str) -> None:
        if not self._busy:
            return
        run = self._run
        tab = run["tab"]
        for p in run["todo"]:  # dòng chưa tới lượt (dừng sớm) về "Chờ"
            if self.status[tab].get(p) in ("wait", "run"):
                self.status[tab].pop(p, None)
                self.status_text[tab].pop(p, None)
        self._runner = None
        self._set_busy(False)
        self._paint_all()
        self.counterChanged.emit("")
        unit = self._unit(tab)
        if reason == "disk":
            self._log("Ổ đĩa sắp đầy (dưới 500 MB) — đã dừng")
            self.notice.emit("Ổ đĩa lưu sắp đầy — đã dừng. Dọn bớt rồi bấm Bắt đầu để chạy tiếp", "warn")
        elif run["user_stop"]:
            self.notice.emit("Đã dừng", "info")
        else:
            ok = sum(1 for p in run["todo"] if self.status[tab].get(p) == "done")
            n = len(run["todo"])
            if tab in WHOLE_TABS:
                verb = VERBS[tab].lower()
                text = f"Xong: {verb} {ok}/{n} video" if ok < n else f"Xong: {verb} {n} video"
                self._log(text)
                self.notice.emit(text, "ok" if ok == n else "warn")
            else:
                self._log(f"Xong: {ok}/{n} video → {run['outputs']} {unit}")
                self.notice.emit(f"Xong: {n} video → {run['outputs']} {unit}", "ok" if ok == n else "warn")
            after = self._job(tab).open_after
            if after:
                self._open_dir(run["folder"])

    # ---------- cửa sổ chính ----------
    def shown(self) -> None:
        self._refresh()

    def _side_need(self) -> int:
        return max(theme.px(340), self.side_stack.minimumSizeHint().width()
                   + self.side_scroll.verticalScrollBar().sizeHint().width() + 4)

    def adapt(self, width: int, height: int = 0) -> None:
        """Rộng: cài đặt là cột bên phải. Hẹp: xếp xuống dưới danh sách, ẩn cột Khung hình."""
        narrow = width < max(theme.px(900), theme.px(420) + self._side_need() + theme.SP['lg'])
        if narrow:
            self.body.setDirection(QBoxLayout.Direction.TopToBottom)
            self.side_scroll.setMinimumWidth(0)
            self.side_scroll.setMaximumWidth(16777215)
            self.side_scroll.setMinimumHeight(self.side_stack.currentWidget().sizeHint().height())
        else:
            self.body.setDirection(QBoxLayout.Direction.LeftToRight)
            self.side_scroll.setMinimumHeight(0)
            self.side_scroll.setFixedWidth(self._side_need())
        self.tree.setColumnHidden(2, width < theme.px(760))

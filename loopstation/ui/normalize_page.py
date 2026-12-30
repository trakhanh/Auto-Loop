"""Trang "Chuẩn hoá video": một thư mục video thô → một thư mục video cùng một chuẩn, sẵn sàng phát live (Web Live).

Lõi ở core/normalizer.py (theo WebLive/docs/app-xu-ly-video.md). Bố cục như trang Cắt & đổi tỉ lệ: trái = bảng tệp + nhật ký,
phải = thẻ cài đặt, dưới = tổng kết + Bắt đầu / Dừng. Tệp gốc không bao giờ bị sửa."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMenu, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import cloud, ffmpeg_tools, probe
from ..core import normalizer as nz
from . import icons, theme
from . import widgets as w
from .download_page import PROG_ROLE, ProgressDelegate, combo

NAME, WORK, WHY, RESULT = range(4)
WORK_TEXT = {"keep": "Chép nguyên", "remux": "Đổi vỏ", "audio": "Làm lại tiếng", "encode": "Làm lại hình"}
WORK_TIPS = {"keep": "Đã đúng chuẩn: chép y nguyên sang thư mục nhận",
             "remux": "Hình và tiếng đúng, chỉ đổi vỏ sang MP4. Rất nhanh, không giảm chất lượng",
             "audio": "Hình giữ nguyên, chỉ làm lại tiếng. Nhanh",
             "encode": "Nén lại cả hình và tiếng. Lâu nhất"}
# chuẩn → (nhãn trong ô chọn, khi nào dùng). Tên viết đúng như Web Live gọi
PROFILE_TEXT = {
    "AV1_4K_ECO": ("AV1_4K_ECO · 4K AV1, 8 Mbps (nên dùng)", "Hoạt hình, cảnh tĩnh, nhạc nền."),
    "AV1_4K": ("AV1_4K · 4K AV1, 12 Mbps", "Cảnh quay thật nhiều chuyển động: tuyết, lá cây, sóng nước."),
    "AV1_4K_HIGH": ("AV1_4K_HIGH · 4K AV1, 20 Mbps", "Cần nét nhất, băng thông dư."),
    "HEVC_4K_ECO": ("HEVC_4K_ECO · 4K H.265, 8 Mbps", "Máy không có card làm được AV1 mà cần làm nhanh."),
    "HEVC_4K": ("HEVC_4K · 4K H.265, 12 Mbps", "Cần làm nhanh, cảnh nhiều chuyển động."),
    "H264_4K": ("H264_4K · 4K H.264, 16 Mbps", "Nơi nhận không đọc được AV1 và H.265."),
    "AV1_1440": ("AV1_1440 · 2K AV1, 6 Mbps", "Video gốc chỉ có 2K."),
    "AV1_1080": ("AV1_1080 · 1080p AV1, 4 Mbps", "Video gốc chỉ có 1080p."),
    "H264_1080": ("H264_1080 · 1080p H.264, 8 Mbps", "Ghép với các video 1080p H.264 làm trước đây."),
}
FASTER = "HEVC_4K_ECO"
STATUS_TONE = {"wait": "text_muted", "run": "accent_text", "done": "success_text", "error": "danger_text",
               "stopped": "warn_text"}
LOG_MAX = 1000


class _Bridge(QObject):
    scanned = Signal(int, object)  # (lượt quét, danh sách tên | câu lỗi)
    lengths = Signal(int, object)  # (lượt quét, {tên: giây})
    encoders = Signal(str, object)  # (tên chuẩn, danh sách bộ mã hoá | VideoError)
    event = Signal(object)
    finished = Signal(object)  # Total | VideoError | None (bấm Dừng)


def fmt_num(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def fmt_span(lo: float, hi: float) -> str:
    """Khoảng giờ → "2,5–3,5 giờ", "5–7 phút", "1 giờ"."""
    unit, k = ("giờ", 1) if hi >= 1 else ("phút", 60)
    a, b = (max(lo, 1 / 60) * k, max(hi, 1 / 60) * k)
    if unit == "phút" or b >= 10:
        a, b = round(a), round(b)
    return f"{fmt_num(a)}–{fmt_num(b)} {unit}" if fmt_num(a) != fmt_num(b) else f"{fmt_num(b)} {unit}"


def fmt_left(sec: float) -> str:
    """Giây còn lại → "còn 2 giờ 05 phút", "còn 3 phút", "sắp xong"."""
    m = round(sec / 60)
    if m < 1:
        return "sắp xong"
    return f"còn {m // 60} giờ {m % 60:02d} phút" if m >= 60 else f"còn {m} phút"


def fmt_size(n: float) -> str:
    return f"{fmt_num(n / nz.GB)} GB" if n >= nz.GB / 10 else f"{max(1, round(n / 1024 ** 2))} MB"


class NormalizePage(QWidget):
    busyChanged = Signal(bool)
    counterChanged = Signal(str)
    notice = Signal(str, str)  # (văn bản, "ok" | "info" | "warn")

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._items: dict[str, QTreeWidgetItem] = {}
        self._seconds: dict[str, float] = {}
        self._encs: dict[tuple[str, str], object] = {}  # (ffmpeg, chuẩn) → danh sách bộ mã hoá | VideoError
        self._probing: set[tuple[str, str]] = set()
        self._scan_id = 0
        self._scan_note = ""
        self._busy = False
        self._runner: ffmpeg_tools.Runner | None = None
        self._probe_runner = ffmpeg_tools.Runner(low_priority=True)
        self._run: dict = {}
        self._loading = False
        self.b = _Bridge()
        self.b.scanned.connect(self._on_scanned)
        self.b.lengths.connect(self._on_lengths)
        self.b.encoders.connect(self._on_encoders)
        self.b.event.connect(self._on_event)
        self.b.finished.connect(self._on_finished)
        self._anim = QTimer(self)
        self._anim.setInterval(40)
        self._build()
        self._anim.timeout.connect(lambda: self.tree.viewport().update())
        self.setAcceptDrops(True)
        self._refresh()

    # ---------- dựng giao diện ----------
    def _build(self) -> None:
        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.body.setSpacing(theme.SP['lg'])
        left_w = QWidget()
        left = QVBoxLayout(left_w)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(theme.SP['sm'])
        tools = QHBoxLayout()
        self.list_label = w.muted("")
        self.rescan_btn = QPushButton("Quét lại")
        theme.tag(self.rescan_btn, variant="ghost")
        self.rescan_btn.setIcon(icons.icon("refresh", 15))
        self.rescan_btn.setToolTip("Đọc lại thư mục nguồn (vừa chép thêm hay bỏ bớt video)")
        self.rescan_btn.clicked.connect(self.rescan)
        tools.addWidget(self.list_label, 1)
        tools.addWidget(self.rescan_btn)
        left.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Tên", "Việc", "Lý do", "Kết quả"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemChanged.connect(lambda *_: self._loading or self._refresh())
        self.tree.setItemDelegateForColumn(RESULT, ProgressDelegate(self.tree))
        hd = self.tree.header()
        hd.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(WORK, QHeaderView.ResizeMode.Interactive)
        hd.resizeSection(WORK, theme.px(108))
        hd.setSectionResizeMode(WHY, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(RESULT, QHeaderView.ResizeMode.Interactive)
        hd.resizeSection(RESULT, theme.px(245))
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

        self.card = self._build_card()
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidget(self.card)
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setFixedWidth(theme.px(380))
        self.body.addWidget(self.side_scroll)
        lay.addLayout(self.body, 1)

        self.run_bar = QProgressBar()
        self.run_bar.setRange(0, 1000)
        self.run_bar.setTextVisible(False)
        self.run_bar.setObjectName("thinBar")
        self.run_bar.setFixedHeight(6)
        self.run_bar.hide()
        lay.addWidget(self.run_bar)
        bar = QHBoxLayout()
        bar.setSpacing(theme.SP['md'])
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("h3")
        self.summary_label.setWordWrap(True)
        self.estimate_label = w.muted("")
        self.estimate_label.setWordWrap(True)
        texts.addWidget(self.summary_label)
        texts.addWidget(self.estimate_label)
        self.open_btn = QPushButton("Mở thư mục nhận")
        theme.tag(self.open_btn, variant="ghost")
        self.open_btn.setIcon(icons.icon("folder", 15))
        self.open_btn.clicked.connect(lambda: w.open_with_default_app(self.target()))
        self.start_btn = QPushButton("Bắt đầu")
        theme.tag(self.start_btn, variant="primary")
        self.start_btn.setIcon(icons.icon("play", 16, "white"))
        self.start_btn.setMinimumHeight(theme.px(38))
        self.start_btn.setMinimumWidth(theme.px(170))
        self.start_btn.clicked.connect(lambda: self.stop() if self._busy else self.start())
        bar.addLayout(texts, 1)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.start_btn)
        lay.addLayout(bar)

    def _build_empty(self) -> QWidget:
        box = QGroupBox()
        v = QVBoxLayout(box)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(theme.SP['md'])
        v.addStretch(1)
        ic = QLabel()
        icons.bind(ic, "live", 44, "accent_text")
        self.empty_title = QLabel()
        self.empty_title.setObjectName("h2")
        self.empty_title.setWordWrap(True)
        self.empty_hint = w.muted("")
        self.empty_hint.setWordWrap(True)
        for x in (ic, self.empty_title, self.empty_hint):
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(x)
        v.addStretch(1)
        return box

    def _section(self, lay: QVBoxLayout, text: str) -> None:
        lab = QLabel(text)
        lab.setObjectName("fieldLabel")
        lay.addSpacing(theme.SP['md'])
        lay.addWidget(lab)

    def _path_row(self, v: QVBoxLayout, title: str, pick, tip: str) -> tuple[w.ElidedLabel, QPushButton]:
        self._section(v, title)
        row = QHBoxLayout()
        row.setSpacing(6)
        lab = w.ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        lab.setObjectName("pathBox")
        btn = QPushButton("Chọn")
        theme.tag(btn, variant="ghost")
        btn.setToolTip(tip)
        btn.clicked.connect(pick)
        row.addWidget(lab, 1)
        row.addWidget(btn)
        v.addLayout(row)
        return lab, btn

    def _note(self, v: QVBoxLayout, object_name: str = "muted") -> QLabel:
        lab = QLabel("")
        lab.setObjectName(object_name)
        lab.setWordWrap(True)
        v.addWidget(lab)
        return lab

    def _build_card(self) -> QWidget:
        card = QGroupBox("Cài đặt chuẩn hoá")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])
        self.source_label, self.source_btn = self._path_row(
            v, "Thư mục nguồn", self.pick_source, "Thư mục có video thô, lấy cả các thư mục con. Tệp gốc không bị sửa")
        self.target_label, self.target_btn = self._path_row(
            v, "Thư mục nhận", self.pick_target, "Nơi chứa video đã đúng chuẩn, giữ nguyên tên và thư mục con")
        self.folder_warn = self._note(v)
        self.drive_note = self._note(v)
        self._section(v, "Chuẩn")
        self.profile_box = combo([(k, PROFILE_TEXT[k][0]) for k in nz.PROFILES], self.profile_name())
        self.profile_box.currentIndexChanged.connect(self._profile_changed)
        v.addWidget(self.profile_box)
        self.profile_note = self._note(v)
        self._section(v, "Máy đang dùng")
        self.encoder_label = QLabel("")
        self.encoder_label.setWordWrap(True)
        v.addWidget(self.encoder_label)
        self.slow_box = QWidget()
        sv = QVBoxLayout(self.slow_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(theme.SP['sm'])
        self.slow_label = QLabel("")
        self.slow_label.setWordWrap(True)
        self.slow_label.setTextFormat(Qt.TextFormat.RichText)
        self.faster_btn = QPushButton(f"Đổi sang {FASTER}")
        theme.tag(self.faster_btn, variant="tonal")
        self.faster_btn.setToolTip("4K H.265, cùng 8 Mbps, card đồ hoạ làm được nên nhanh hơn nhiều. Đổi lại lúc nào cũng được ở "
                                   "ô Chuẩn")
        self.faster_btn.clicked.connect(lambda: self.set_profile(FASTER))
        sv.addWidget(self.slow_label)
        sv.addWidget(self.faster_btn)
        v.addWidget(self.slow_box)
        self.work_label, self.work_btn = self._path_row(
            v, "Chỗ làm tạm", self.pick_work, "Video được xử lý ở đây trước, xong và đúng chuẩn mới đưa sang thư mục nhận")
        self.work_note = self._note(v)
        v.addStretch(1)
        return card

    # ---------- cài đặt ----------
    def _saved(self, key: str) -> str:
        return str(self.settings.value(f"norm/{key}", "") or "")

    def source(self) -> str:
        return self._saved("source")

    def target(self) -> str:
        return self._saved("target")

    def profile_name(self) -> str:
        name = self._saved("profile")
        return name if name in nz.PROFILES else nz.DEFAULT_PROFILE

    def profile(self) -> nz.Profile:
        return nz.PROFILES[self.profile_name()]

    def work_root(self) -> Path:
        return nz.work_root(self._saved("work_dir"))

    def set_source(self, folder: str) -> None:
        if self._busy:
            return
        self.settings.setValue("norm/source", folder)
        self.rescan()

    def set_target(self, folder: str) -> None:
        if self._busy:
            return
        self.settings.setValue("norm/target", folder)
        self._reset_rows()

    def set_profile(self, name: str) -> None:
        self.profile_box.setCurrentIndex(self.profile_box.findData(name))

    def _profile_changed(self, *_a) -> None:
        self.settings.setValue("norm/profile", self.profile_box.currentData())
        self._reset_rows()
        self._find_encoders()

    def pick_source(self) -> None:
        if d := w.pick_folder(self, "Chọn thư mục có video thô", self.source()):
            self.set_source(d)

    def pick_target(self) -> None:
        if d := w.pick_folder(self, "Chọn thư mục nhận video đã chuẩn hoá", self.target()):
            self.set_target(d)

    def pick_work(self) -> None:
        d = w.pick_folder(self, "Chọn chỗ làm tạm (ổ còn nhiều chỗ trống)", self._saved("work_dir"))
        if d and (where := cloud.provider(d)):
            self.notice.emit(f"Chỗ làm tạm phải nằm trên ổ đĩa của máy, không đặt trên {where}", "warn")
        elif d:
            self.settings.setValue("norm/work_dir", d)
            self._refresh()

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if not self._busy and any(Path(u.toLocalFile()).is_dir() for u in e.mimeData().urls() if u.isLocalFile()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        d = next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and Path(u.toLocalFile()).is_dir()), "")
        if d:
            self.set_source(d)

    # ---------- bảng tệp ----------
    def rescan(self) -> None:
        """Đọc lại thư mục nguồn ở luồng nền (thư mục lớn, ổ mạng, Google Drive có thể chậm)."""
        if self._busy:
            return
        self._scan_id += 1
        folder, scan = self.source(), self._scan_id
        self._scan_note = "Đang đọc thư mục…" if folder else ""
        if not folder:
            self._on_scanned(scan, [])
            return
        self._refresh()

        def work() -> None:
            if not Path(folder).is_dir():
                self.b.scanned.emit(scan, "Không mở được thư mục nguồn")
                return
            try:
                names = nz.list_videos(folder)
            except OSError as e:
                self.b.scanned.emit(scan, f"Không đọc được thư mục nguồn ({e})")
                return
            self.b.scanned.emit(scan, names)
            with ThreadPoolExecutor(4) as ex:  # độ dài để ước lượng thời gian; đọc phần đầu tệp nên nhanh
                infos = ex.map(lambda n: (n, probe.probe(str(Path(folder) / n)).duration), names)
                self.b.lengths.emit(scan, dict(infos))
        threading.Thread(target=work, daemon=True).start()

    def _on_scanned(self, scan: int, found) -> None:
        if scan != self._scan_id or self._busy:
            return
        names = [] if isinstance(found, str) else found
        self._scan_note = found if isinstance(found, str) else ""
        unticked = {n for n, r in self._items.items() if r.checkState(NAME) != Qt.CheckState.Checked}
        self._loading = True
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        self._items = {}
        self._add_rows(names)
        for n in unticked & self._items.keys():
            self._items[n].setCheckState(NAME, Qt.CheckState.Unchecked)
        self.tree.setUpdatesEnabled(True)
        self._loading = False
        self.summary_label.setText("")
        self._refresh()

    def _on_lengths(self, scan: int, seconds: dict) -> None:
        if scan == self._scan_id:
            self._seconds = seconds
            self._refresh()

    def _add_rows(self, names: list[str]) -> None:
        rows = []
        for n in names:
            r = QTreeWidgetItem([n, "", "", "Chờ"])
            r.setToolTip(NAME, n)
            r.setFlags(r.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            r.setCheckState(NAME, Qt.CheckState.Checked)
            r.setForeground(RESULT, theme.qcolor("text_muted"))
            self._items[n] = r
            rows.append(r)
        self.tree.addTopLevelItems(rows)

    def _reset_rows(self) -> None:
        """Đổi chuẩn / thư mục nhận: kết quả của lượt trước không còn đúng."""
        self._loading = True
        for r in self._items.values():
            for c in (WORK, WHY):
                r.setText(c, "")
                r.setToolTip(c, "")
        self._loading = False
        for n in self._items:
            self._result(n, "wait", "Chờ")
        self.summary_label.setText("")
        self._refresh()

    def ticked(self) -> list[str]:
        return [n for n, r in self._items.items() if r.checkState(NAME) == Qt.CheckState.Checked]

    def _tick(self, want) -> None:
        self._loading = True
        for r in self._items.values():
            r.setCheckState(NAME, Qt.CheckState.Checked if want(r) else Qt.CheckState.Unchecked)
        self._loading = False
        self._refresh()

    def tick_all(self) -> None:
        self._tick(lambda r: True)

    def tick_only_selected(self) -> None:
        self._tick(lambda r: r.isSelected())

    def _menu(self, pos) -> None:
        r = self.tree.itemAt(pos)
        if r is None:
            return
        m = QMenu(self)
        if not self._busy:
            m.addAction("Chỉ làm video đang bôi đen", self.tick_only_selected)
            m.addAction("Làm tất cả video", self.tick_all)
            m.addSeparator()
        name = r.text(NAME)
        m.addAction("Mở chỗ chứa tệp gốc", lambda: w.reveal_in_explorer(str(Path(self.source()) / name)))
        made = r.data(RESULT, Qt.ItemDataRole.UserRole)
        if made:
            m.addAction("Mở chỗ chứa tệp đã chuẩn hoá", lambda: w.reveal_in_explorer(made))
        m.exec(self.tree.viewport().mapToGlobal(pos))
        m.deleteLater()

    # ---------- bộ mã hoá ----------
    def _enc_key(self) -> tuple[str, str]:
        try:
            return ffmpeg_tools.ffmpeg(), self.profile_name()
        except FileNotFoundError:
            return "", self.profile_name()

    def _find_encoders(self) -> None:
        """Dò ở luồng nền, nén thử đúng cỡ hình (vài giây), nhớ kết quả theo chuẩn."""
        key = self._enc_key()
        if key not in self._encs and key not in self._probing:
            self._probing.add(key)
            profile = self.profile()

            def work() -> None:
                try:
                    got = nz.find_encoders(profile, self._probe_runner)
                except nz.VideoError as e:
                    got = e
                except ffmpeg_tools.CancelledError:
                    return
                except Exception as e:  # noqa: BLE001
                    got = nz.VideoError("NO_ENCODER", f"Không dò được bộ mã hoá ({e}).")
                self._encs[key] = got
                self.b.encoders.emit(profile.name, got)
            threading.Thread(target=work, daemon=True).start()
        self._refresh()

    def _on_encoders(self, _name: str, _got) -> None:
        self._probing = {k for k in self._probing if k not in self._encs}
        self._refresh()

    def encoders(self) -> list[nz.Encoder] | None:
        got = self._encs.get(self._enc_key())
        return got if isinstance(got, list) else None

    # ---------- làm mới ----------
    def _folder_error(self) -> str:
        if self.source() and self.target():
            try:
                nz.check_folders(self.source(), self.target())
            except nz.VideoError as e:
                return e.message
        return ""

    def _drive_text(self) -> str:
        origin, there = cloud.provider(self.source()), cloud.provider(self.target())
        parts = []
        if origin:
            parts.append(f"Nguồn trên {origin}: app chép về máy rồi mới xử lý.")
        if there:
            parts.append(f"Nhận trên {there}: xong app chép lên, {there} tự tải lên mạng. Đừng tắt máy khi chưa tải xong.")
        return " ".join(parts)

    def _refresh_card(self) -> None:
        for lab, text in ((self.source_label, self.source()), (self.target_label, self.target())):
            lab.setText(text or "Chưa chọn")
        err = self._folder_error()
        self.folder_warn.setText(theme.span("error", err) if err else "")
        self.folder_warn.setVisible(bool(err))
        note = self._drive_text()
        self.drive_note.setText(note)
        self.drive_note.setVisible(bool(note))
        p = self.profile()
        hour = nz.output_bytes(3600, p)
        note = (f"{PROFILE_TEXT[p.name][1]} Mỗi giờ khoảng {fmt_num(hour / 1e9)} GB. Cả kho chỉ dùng một chuẩn.")
        if p.codec != "h264":
            note += " Chỉ phát được lên YouTube."
        self.profile_note.setText(note)
        got = self._encs.get(self._enc_key())
        encs = self.encoders()
        if isinstance(got, nz.VideoError):
            self.encoder_label.setText(got.message)
        else:
            self.encoder_label.setText(f"Nén {nz.CODECS[p.codec]} bằng: {encs[0].name}" if encs
                                       else "Đang dò card đồ hoạ… (vài giây)")
        slow = bool(encs) and p.codec == "av1" and nz.is_cpu(encs[0])
        self.slow_box.setVisible(slow)
        if slow:
            span = nz.encode_hours(3600, p, encs[0])
            how = f"khoảng {fmt_span(*span)} cho mỗi giờ video 4K" if span else "có thể lâu hơn thời lượng video"
            self.slow_label.setText(theme.span("warn", f"Máy này không có card nén được AV1 nên phải dùng CPU, lâu: {how}. "
                                                       f"Cần nhanh thì chọn {FASTER}."))
            self.faster_btn.setVisible(p.width >= 3840)
        root = self.work_root()
        self.work_label.setText(str(root))
        free = ffmpeg_tools.disk_free(root.anchor or root)
        self.work_note.setText(f"Ổ {root.drive} còn trống {fmt_size(free)}" if free >= 0 else "Không mở được ổ này")

    def _refresh_estimate(self, ticked: list[str]) -> None:
        sec = sum(self._seconds.get(n, 0.0) for n in ticked)
        encs = self.encoders()
        if not ticked or sec <= 0:
            self.estimate_label.setText("")
            return
        p = self.profile()
        span = nz.encode_hours(sec, p, encs[0]) if encs else None
        text = f"Tổng {w.fmt_dur(sec)} · ra khoảng {fmt_size(nz.output_bytes(sec, p))}"
        if span:
            text += f" · nếu phải làm lại hình hết: khoảng {fmt_span(*span)}"
        self.estimate_label.setText(text)

    def _why_not(self, ticked: list[str]) -> str:
        """Vì sao chưa bấm Bắt đầu được ("" = được)."""
        got = self._encs.get(self._enc_key())
        if not self.source():
            return "Chọn thư mục nguồn trước"
        if not self.target():
            return "Chọn thư mục nhận trước"
        if err := self._folder_error():
            return err
        if not self._items:
            return self._scan_note or "Thư mục nguồn chưa có video nào"
        if not ticked:
            return "Tick ít nhất một video"
        if isinstance(got, nz.VideoError):
            return got.message
        return "" if got else "Đang dò card đồ hoạ…"

    def _refresh(self) -> None:
        self._refresh_card()
        ticked = self.ticked()
        self._refresh_estimate(ticked)
        n = len(self._items)
        self.list_stack.setCurrentWidget(self.tree if n else self.empty_view)
        if not n:
            self.empty_title.setText(self._scan_note or ("Thư mục nguồn chưa có video nào" if self.source()
                                                        else "Kéo thư mục video thô vào đây"))
            self.empty_hint.setText("Hoặc bấm Chọn ở ô Thư mục nguồn. App lấy cả video trong thư mục con, đưa về cùng một chuẩn để "
                                    "phát live, tệp gốc giữ nguyên.")
        self.list_label.setText("" if not n else f"{n} video" + (f" · đã chọn {len(ticked)}" if len(ticked) != n else ""))
        self.rescan_btn.setEnabled(bool(self.source()) and not self._busy)
        self.open_btn.setEnabled(bool(self.target()) and Path(self.target()).is_dir())
        if self._busy:
            self.start_btn.setText("Dừng")
            self.start_btn.setToolTip("Bỏ video đang làm dở, các video đã xong vẫn còn")
            self.start_btn.setEnabled(not self._run.get("stopping"))
            return
        why = self._why_not(ticked)
        self.start_btn.setText(f"Bắt đầu {len(ticked)} video" if ticked else "Bắt đầu")
        self.start_btn.setEnabled(not why)
        self.start_btn.setToolTip(why)

    # ---------- chạy ----------
    def is_busy(self) -> bool:
        return self._busy

    def _set_busy(self, on: bool) -> None:
        self._busy = on
        theme.tag(self.start_btn, variant="stop" if on else "primary")
        self.start_btn.setIcon(icons.icon("stop" if on else "play", 16, "danger_text" if on else "white"))
        for wd in (self.source_btn, self.target_btn, self.work_btn, self.profile_box, self.faster_btn):
            wd.setEnabled(not on)
        self._loading = True
        for r in self._items.values():
            f = r.flags()
            r.setFlags(f & ~Qt.ItemFlag.ItemIsUserCheckable if on else f | Qt.ItemFlag.ItemIsUserCheckable)
        self._loading = False
        self.run_bar.setValue(0)
        self.run_bar.setVisible(on)
        (self._anim.start if on else self._anim.stop)()
        self._refresh()
        self.busyChanged.emit(on)

    def start(self) -> None:
        ticked = self.ticked()
        if self._busy or self._why_not(ticked):
            return
        for folder, what in ((self.target(), "Thư mục nhận"), (str(self.work_root()), "Chỗ làm tạm")):
            if not ffmpeg_tools.usable_dir(folder):
                self.notice.emit(f"{what} không ghi được, chọn chỗ khác", "warn")
                return
        source, target, profile = self.source(), self.target(), self.profile()
        encs, work, only = self.encoders(), self.work_root(), set(ticked)
        for n in ticked:
            self._result(n, "wait", "Chờ")
        self._runner = runner = ffmpeg_tools.Runner(low_priority=True)
        self._run = {"stopping": False, "now": "", "done": 0, "skipped": 0, "failed": 0}
        self._scan_id += 1  # lượt quét đang chạy dở không được thay bảng nữa
        self.summary_label.setText("")
        self._set_busy(True)
        self.counterChanged.emit(f"1/{len(ticked)}")
        self._log(f"Bắt đầu {len(ticked)} video → {target} · chuẩn {profile.name} · nén bằng {encs[0].name}")

        def run() -> None:
            end: object = None
            try:
                end = nz.process_folder(source, target, profile, encs, work_root=work, runner=runner,
                                        on_event=self.b.event.emit, only=only)
            except ffmpeg_tools.CancelledError:
                pass
            except nz.VideoError as e:
                end = e
            except Exception as e:  # noqa: BLE001 — trang không được kẹt ở trạng thái đang chạy
                end = nz.VideoError("UNKNOWN", f"Có lỗi ngoài dự kiến: {e}")
            self.b.finished.emit(end)
        threading.Thread(target=run, daemon=True).start()

    def stop(self) -> None:
        if self._busy and self._runner is not None:
            self._run["stopping"] = True
            self._runner.cancel()
            self._refresh()

    def shutdown(self) -> None:
        """Đóng app: dừng cả việc dò bộ mã hoá."""
        self._probe_runner.cancel()
        self.stop()

    def _log(self, text: str) -> None:
        self.log.appendPlainText(f"{time.strftime('%H:%M')}  {text}")

    def _result(self, name: str, state: str, text: str, frac: float | None = None, tip: str = "") -> None:
        r = self._items.get(name)
        if r is None:
            return
        self._loading = True
        r.setText(RESULT, text)
        r.setToolTip(RESULT, tip or text)
        r.setForeground(RESULT, theme.qcolor(STATUS_TONE[state]))
        r.setData(RESULT, PROG_ROLE, frac if state == "run" else None)
        self._loading = False

    def _plan(self, name: str, action: str, why: str, tip: str = "", tone: str = "text_2") -> None:
        r = self._items.get(name)
        if r is None:
            return
        self._loading = True
        r.setText(WORK, WORK_TEXT.get(action, ""))
        r.setToolTip(WORK, WORK_TIPS.get(action, ""))
        r.setText(WHY, why)
        r.setToolTip(WHY, tip or why)
        r.setForeground(WHY, theme.qcolor(tone))
        self._loading = False

    def _on_event(self, e: dict) -> None:
        if not self._busy:
            return
        name, kind, run = e["name"], e["type"], self._run
        if name not in self._items:  # video vừa được chép thêm vào thư mục nguồn
            self._loading = True
            self._add_rows([name])
            self._loading = False
        if kind == "start":
            run["now"] = name
            self.counterChanged.emit(f"{e['index']}/{e['count']}")
            self._plan(name, "", "")
            self._result(name, "run", "Đang kiểm tra", -1.0)
            self.tree.scrollToItem(self._items[name])
        elif kind == "plan":
            self._plan(name, e["action"], "; ".join(e["why"]) or "đã đúng chuẩn")
        elif kind == "progress":
            part, phase = e.get("part"), e.get("phase")
            if phase == "check":
                self._result(name, "run", "Đang kiểm tra lại", -1.0)
            elif phase == "room":
                self._result(name, "run", "Đợi Drive tải lên bớt", -1.0,
                             "Ổ đĩa sắp đầy vì các video trước chưa tải lên xong. App tự làm tiếp khi đủ chỗ")
            elif part is not None:
                left = f" · {fmt_left((1 - part) * self._seconds[name] / e['speed'])}" \
                    if e.get("speed") and self._seconds.get(name) else ""
                there = cloud.provider(self.target())
                doing = {"copy": f"chép lên {there}" if there else "chép", "fetch": "chép về máy"}.get(phase, "xử lý")
                self._result(name, "run", f"Đang {doing} {int(part * 100)}%{left}", part)
                if phase != "fetch":  # chép về chưa phải là làm; thanh tổng không chạy lùi
                    self.run_bar.setValue(max(self.run_bar.value(), int(1000 * (e["index"] - 1 + part) / e["count"])))
        elif kind in ("done", "skipped"):
            run[kind] += 1
            if kind == "done":
                by = f" bằng {e['encoder']}" if e.get("encoder") else ""
                self._result(name, "done", f"Xong · {fmt_size(e['after'])}", tip=e["target"])
                self._log(f"{name}: {WORK_TEXT[e['action']].lower()}{by}"
                          + (f" ({'; '.join(e['why'])})" if e["why"] else "")
                          + f" · {fmt_size(e['before'])} → {fmt_size(e['after'])} · {Path(e['target']).name}")
            else:
                self._result(name, "done", "Đã làm từ trước", tip=e["target"])
            self._items[name].setData(RESULT, Qt.ItemDataRole.UserRole, e["target"])
        elif kind == "failed":
            run["failed"] += 1
            tip = e["message"] + (f"\n\n{e['detail']}" if e["detail"] else "")
            r = self._items[name]
            action = next((k for k, t in WORK_TEXT.items() if t == r.text(WORK)), "")
            self._plan(name, action, e["message"], tip, "danger_text")
            self._result(name, "error", "Lỗi", tip=tip)
            self._log(f"{name}: LỖI {e['code']}. {e['message']}")
            for line in e["detail"].strip().splitlines()[-8:]:
                self._log(f"    {line}")
        if kind in ("done", "skipped", "failed"):
            run["now"] = ""
            self.run_bar.setValue(int(1000 * e["index"] / e["count"]))
            self.summary_label.setText(self._counts())

    def _counts(self) -> str:
        return f"Xong {self._run['done']} · bỏ qua {self._run['skipped']} · lỗi {self._run['failed']}"

    def _on_finished(self, end) -> None:
        if not self._busy:
            return
        text, kind = self._counts(), "ok"
        now = self._run["now"]
        if isinstance(end, nz.VideoError):
            text, kind = f"{end.message}", "warn"
            self._log(f"Đã ngừng cả lượt: {end.code}. {end.message}")
            if now:
                self._result(now, "error", "Lỗi")
        elif end is None:
            text, kind = f"Đã dừng. {text}", "info"
            self._log("Đã dừng, đã xoá tệp đang làm dở. Bấm Bắt đầu để làm tiếp")
            if now:
                self._result(now, "stopped", "Đã dừng")
        else:
            kind = "warn" if self._run["failed"] else "ok"
            self._log(text)
            if self._run["done"] and (there := cloud.provider(self.target())):
                self._log(f"{there} còn đang tải lên mạng. Xem biểu tượng {there} ở góc màn hình, báo xong mới tắt máy")
        self._runner = None
        self._set_busy(False)
        self.summary_label.setText(text)
        self.counterChanged.emit("")
        self.notice.emit(f"Chuẩn hoá video: {text}", kind)

    # ---------- cửa sổ chính ----------
    def shown(self) -> None:
        self._find_encoders()
        self.rescan()

    def _side_need(self) -> int:
        return max(theme.px(360), self.card.minimumSizeHint().width() + self.side_scroll.verticalScrollBar().sizeHint().width() + 4)

    def adapt(self, width: int, height: int = 0) -> None:
        """Rộng: cài đặt là cột bên phải. Hẹp: xếp xuống dưới bảng. Bảng hẹp thì ẩn cột Lý do (vẫn có ở nhật ký)."""
        stacked = width < max(theme.px(900), theme.px(420) + self._side_need() + theme.SP['lg'])
        if stacked:
            self.body.setDirection(QBoxLayout.Direction.TopToBottom)
            self.side_scroll.setMinimumWidth(0)
            self.side_scroll.setMaximumWidth(16777215)
            self.side_scroll.setMinimumHeight(self.card.sizeHint().height())
        else:
            self.body.setDirection(QBoxLayout.Direction.LeftToRight)
            self.side_scroll.setMinimumHeight(0)
            self.side_scroll.setFixedWidth(self._side_need())
        self.tree.setColumnHidden(WHY, width - (0 if stacked else self._side_need()) < theme.px(700))

"""Trang "Lọc hình": lọc các bản render theo cảnh — giữ bản đẹp, loại bản xấu — đúng cách ChonHinh / RenderRefine của
anh Khánh (lưới khi cảnh > 2 bản, 1-vs-1 khi còn 2, cùng phím 1–9 / Del / Space / ← → / M / Ctrl+Z, cùng thư mục rác
.chonhinh_rac), làm rõ hơn và an toàn hơn:
- nút có in sẵn phím; Del (loại cả cảnh) và "Loại tất cả" hỏi trước;
- Space phát / dừng cả hai bên cùng lúc; phím không chạy khi đang gõ chữ;
- trước khi chuyển file vào rác: dừng trình phát đang giữ file, nhả nguồn, chờ ~100 ms (Windows khoá file đang mở);
- hoàn tác lỗi thì báo tên file; nhớ tiến độ (.ktls_cull.json); danh sách cảnh có "Thiếu" / "Đã loại hết";
- file không có số cảnh: báo số lượng + "Sang Đổi tên để đánh số"; cài đặt hiện ngay trên trang (QSettings cull/*);
- thẻ "Xem lại" (cull_review.py) dùng chung thùng rác + ngăn hoàn tác, tự làm mới mỗi lần mở thẻ; "Xuất báo cáo"
  (culling_report.txt) và "Chép file đã giữ…" (chép, không chuyển) dùng chung cho hai thẻ.

Xem docs/superpowers/specs/2026-12-02-loc-hinh-doi-ten-design.md mục 3, 4, 6. Lõi ở core/scenes.py + core/culling.py; phần
media (ô lưới, cặp 1-vs-1, ảnh bìa) ở cull_media.py."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, QFile, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QProgressBar, QProgressDialog, QPushButton, QScrollArea,
    QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import culling, renamer, scenes
from . import icons, theme
from . import widgets as w
from .cull_media import SPEEDS, GridTile, KeyButton, PairView, PosterLoader, fmt_mb
from .cull_review import ReviewView
from .download_page import Segmented
from .preview_player import is_typing

TABS = (("cull", "Lọc"), ("review", "Xem lại"))  # thanh thẻ tự hiện khi có từ hai thẻ
TAB_TIPS = {"cull": "Lọc theo cảnh: lưới / 1-vs-1, giữ bản đẹp, loại bản xấu",
            "review": "Xem lại mọi file còn trong thư mục, ghi chú từng file, chuyển file xấu vào rác — hoàn tác chung "
                      "với thẻ Lọc"}
TAB_NAMES = dict(TABS)
GRID_MAX = ((0, "Tất cả"), (2, "2"), (3, "3"), (4, "4"), (6, "6"), (8, "8"), (9, "9"))
GRID_PLAY = (("hover", "Rê chuột mới phát"), ("all", "Phát tất cả"))
GRID_PLAY_TIPS = {"hover": "Video trong lưới chỉ phát khi đưa chuột vào ô (nhẹ máy)",
                  "all": "Mọi video trong lưới phát cùng lúc, tự lặp lại"}
SOUND = (("off", "Tắt"), ("on", "Bật"))
COUNT_MODES = (("auto", "Tự đoán"), ("manual", "Nhập tay"))
COUNT_TIPS = {"auto": "Số cảnh = số dòng kịch bản hoặc số cảnh lớn nhất trong tên file, lấy số lớn hơn",
              "manual": "Tự gõ tổng số cảnh — để biết cả các cảnh cuối chưa có file"}
SEEK_MS = 5000
RELEASE_MS = 100  # chờ Windows nhả file sau khi dừng trình phát
POSTER_WAIT_MS = 2000  # chờ tối đa FFmpeg đọc xong ảnh bìa của file sắp loại
SCRIPT_DEBOUNCE_MS = 250
SCENE_ROLE = Qt.ItemDataRole.UserRole
SCENE_MAX = scenes.SCENE_MAX  # số cảnh lớn hơn: vẫn là một nhóm riêng nhưng không kiểm tra Thiếu
BIG_SCENE_NOTE = f"Số cảnh trên {SCENE_MAX} không được kiểm tra Thiếu"
RENAMED_NOTE = ("Đã đổi tên trong thư mục này — các bước hoàn tác lọc trước đó đã bỏ (file đã loại vẫn ở "
                f"{culling.TRASH_DIR})")
NO_BIN_NOTE = ("Ổ này không có Thùng rác Windows nên app không dọn rác tạm ở đây (để không xoá hẳn file). Bạn mở thư "
               "mục rác và tự xử lý.")
DRIVE_FIXED, DRIVE_REMOVABLE, DRIVE_REMOTE = 3, 2, 4
STATUS_TONE = {"done": "success_text", "active": "accent_text", "pending": "text_2", "missing": "danger_text",
               "discarded": "warn_text"}


def _speed_label(v: float) -> str:
    return f"{v:g}".replace(".", ",") + "×"


def drive_type(path) -> int:
    """Loại ổ chứa `path` (GetDriveTypeW): 2 = ổ rời (USB), 3 = ổ cứng, 4 = ổ mạng… Đường dẫn mạng \\\\máy\\… luôn là ổ
    mạng. Không phải Windows thì coi như ổ cứng. Test thay hàm này để giả lập USB / ổ mạng."""
    full = os.path.abspath(str(path))
    if full.startswith(("\\\\", "//")):
        return DRIVE_REMOTE
    drive = os.path.splitdrive(full)[0]
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetDriveTypeW(drive + "\\"))
    except (AttributeError, OSError):
        return DRIVE_FIXED


def has_recycle_bin(path) -> bool:
    """Chỉ ổ cứng (cả ổ cứng gắn ngoài) mới có Thùng rác Windows. Ổ USB, ổ mạng, ổ CD, ổ RAM, ổ không rõ:
    QFile.moveToTrash có thể xoá hẳn — không dùng."""
    return drive_type(path) == DRIVE_FIXED


def _to_os_trash(p: Path) -> bool:
    """Thùng rác Windows (Qt); PySide trả bool hoặc (bool, đường dẫn trong Thùng rác) tuỳ bản."""
    r = QFile.moveToTrash(str(p))
    return bool(r[0] if isinstance(r, tuple) else r)


class ScriptEdit(QPlainTextEdit):
    """Ô dán kịch bản: dán xong hoặc bấm Esc thì thôi gõ, để phím 1–9 dùng được ngay (như ChonHinh)."""

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.clearFocus()
            return
        super().keyPressEvent(e)
        if e.matches(QKeySequence.StandardKey.Paste):
            self.clearFocus()


class CullPage(QWidget):
    notice = Signal(str, str)  # (văn bản, "ok" | "info" | "warn" | "error")
    renameRequested = Signal(list)  # [Path] file media đang có trong thư mục (không tính rác)

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.undo_stack = culling.UndoStack(50)  # Lọc và Xem lại dùng chung
        self._folder: Path | None = None
        self._groups: dict[int, list[Path]] = {}
        self._no_scene: list[Path] = []
        self._trashed: set[int] = set()
        self._trash_n, self._trash_bytes = 0, 0
        self._progress: dict[int, int | list[str]] = {}  # cảnh đã xong → tên các bản lúc đó (file cũ: số bản)
        self._scene: int | None = None
        self._offset = 0  # "Lượt tiếp theo": xoay danh sách bản của cảnh đang lọc
        self._force_pair = False
        self._view = "empty"
        self._shown: list[Path] = []  # các bản đang hiện trong lưới
        self._pair_paths: list[Path] | None = None
        self._tiles: list[GridTile] = []
        self._script: list[str] = []
        self._busy = False
        self._loading = True
        self._filtering = False
        self._stale = False
        self._review_focus: Path | None = None  # file thẻ Xem lại cần tới sau lần quét kế tiếp (vd vừa hoàn tác)
        self._pending_notice: tuple[str, str] | None = None  # báo khi quay lại trang (vd đã đổi tên ở trang Đổi tên)
        self.loader = PosterLoader(self)
        self._script_timer = QTimer(self)
        self._script_timer.setSingleShot(True)
        self._script_timer.setInterval(SCRIPT_DEBOUNCE_MS)
        self._script_timer.timeout.connect(self._apply_script)
        self._build()
        self._load_settings()
        self._loading = False
        self._apply_script(save=False)
        self._render()
        self.setAcceptDrops(True)
        theme.on_change(self, lambda pg: pg._refresh_side())

    # ================================================================ dựng giao diện
    def _build(self) -> None:
        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        lay.setSpacing(theme.SP['md'])

        top = QHBoxLayout()
        top.setSpacing(theme.SP['sm'])
        self.tabs = Segmented(TABS, TABS[0][0], TAB_TIPS)
        self.tabs.setVisible(len(TABS) > 1)
        self.tabs.currentIndexChanged.connect(self._tab_changed)
        self.open_btn = QPushButton("Mở thư mục…")
        theme.tag(self.open_btn, variant="tonal")
        self.open_btn.setIcon(icons.icon("folder", 15, "accent_text"))
        self.open_btn.setToolTip("Chọn thư mục chứa các bản render (1_TakeA.mp4, 1_TakeB.mp4…). Kéo thả thư mục vào "
                                 "trang cũng được")
        self.open_btn.clicked.connect(self._pick_folder)
        self.folder_label = w.ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.folder_label.setTextFormat(Qt.TextFormat.PlainText)
        self.folder_label.setObjectName("muted")
        self.explorer_btn = QPushButton("Mở trong Explorer")
        theme.tag(self.explorer_btn, variant="ghost")
        self.explorer_btn.setIcon(icons.icon("folder", 15))
        self.explorer_btn.setToolTip("Mở thư mục đang lọc trong Explorer")
        self.explorer_btn.clicked.connect(self._open_explorer)
        self.rename_btn = QPushButton("Sang Đổi tên")
        theme.tag(self.rename_btn, variant="ghost")
        self.rename_btn.setIcon(icons.icon("rename", 15))
        self.rename_btn.setToolTip("Mở trang Đổi tên hàng loạt với các file đang có trong thư mục (không tính rác), "
                                   "đánh số theo cảnh. Chưa đổi gì cho tới khi bấm Đổi tên ở trang đó")
        self.rename_btn.clicked.connect(self.go_rename)
        self.trash_btn = QPushButton("Dọn rác tạm")
        theme.tag(self.trash_btn, variant="ghost")
        self.trash_btn.setIcon(icons.icon("trash", 15))
        self.trash_btn.clicked.connect(self.empty_trash)
        top.addWidget(self.tabs)
        top.addWidget(self.open_btn)
        top.addWidget(self.folder_label, 1)
        self.tool_row = QHBoxLayout()  # Xuất báo cáo / Chép file đã giữ — dùng chung hai thẻ
        self.tool_row.setSpacing(theme.SP['xs'])
        self.report_btn = self._report_button("ghost")
        self.export_btn = self._export_button("ghost")
        self.tool_row.addWidget(self.report_btn)
        self.tool_row.addWidget(self.export_btn)
        top.addLayout(self.tool_row)
        top.addWidget(self.explorer_btn)
        top.addWidget(self.rename_btn)
        top.addWidget(self.trash_btn)
        lay.addLayout(top)

        self.tab_stack = QStackedWidget()
        self.tab_stack.addWidget(self._build_cull_tab())
        self.review = ReviewView(self)  # thứ tự = TABS
        self.tab_stack.addWidget(self.review)
        lay.addWidget(self.tab_stack, 1)

        foot = QHBoxLayout()
        foot.setSpacing(theme.SP['md'])
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("muted")
        self.progress_label.setTextFormat(Qt.TextFormat.PlainText)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        foot.addWidget(self.progress_label)
        foot.addWidget(self.progress_bar, 1)
        lay.addLayout(foot)

    def _report_button(self, variant: str) -> QPushButton:
        b = QPushButton("Xuất báo cáo")
        theme.tag(b, variant=variant)
        b.setIcon(icons.icon("file_text", 15, "accent_text" if variant == "tonal" else "text_2"))
        b.setToolTip(f"Ghi {culling.REPORT_FILE} vào thư mục đang lọc: file giữ lại, file đã loại, cảnh thiếu "
                     "(ghi đè bản cũ, giống ChonHinh)")
        b.clicked.connect(self.export_report)
        return b

    def _export_button(self, variant: str) -> QPushButton:
        b = QPushButton("Chép file đã giữ…")
        theme.tag(b, variant=variant)
        b.setIcon(icons.icon("copy", 15))
        b.setToolTip("Chép (không chuyển) mọi ảnh / video còn trong thư mục sang thư mục khác. File gốc ở nguyên chỗ; "
                     "trùng tên thì thêm _1, _2")
        b.clicked.connect(self._pick_export)
        return b

    def _build_cull_tab(self) -> QWidget:
        tab = QWidget()
        body = QHBoxLayout(tab)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.SP['lg'])

        center = QVBoxLayout()
        center.setSpacing(theme.SP['sm'])
        head = QHBoxLayout()
        head.setSpacing(theme.SP['md'])
        self.head_label = QLabel("Lọc hình")
        self.head_label.setObjectName("h2")
        self.head_label.setTextFormat(Qt.TextFormat.PlainText)
        self.script_line_label = w.ElidedLabel("")
        self.script_line_label.setTextFormat(Qt.TextFormat.PlainText)
        self.script_line_label.setObjectName("muted")
        self.undo_btn = QPushButton("Hoàn tác")
        theme.tag(self.undo_btn, variant="ghost")
        self.undo_btn.setIcon(icons.icon("undo", 15))
        self.undo_btn.setToolTip("Trả lại lần loại / giữ / bỏ qua vừa rồi (Ctrl+Z) — tối đa 50 bước")
        self.undo_btn.clicked.connect(self.undo)
        head.addWidget(self.head_label)
        head.addWidget(self.script_line_label, 1)
        head.addWidget(self.undo_btn)
        center.addLayout(head)

        self.view_stack = QStackedWidget()
        self.empty_view = self._build_empty()
        self.grid_view = self._build_grid()
        self.pair_view = self._build_pair()
        self.done_view = self._build_done()
        for v in (self.empty_view, self.grid_view, self.pair_view, self.done_view):
            self.view_stack.addWidget(v)
        center.addWidget(self.view_stack, 1)
        body.addLayout(center, 1)

        self.side_card = self._build_side()
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidget(self.side_card)
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setFixedWidth(theme.px(340))
        body.addWidget(self.side_scroll)
        return tab

    def _centered_box(self) -> tuple[QGroupBox, QVBoxLayout]:
        box = QGroupBox()
        v = QVBoxLayout(box)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(theme.SP['md'])
        v.addStretch(1)
        return box, v

    def _build_empty(self) -> QWidget:
        box, v = self._centered_box()
        ic = QLabel()
        icons.bind(ic, "image", 44, "accent_text")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title = QLabel("Kéo thả thư mục render vào đây")
        self.empty_title.setObjectName("h2")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title.setWordWrap(True)
        self.empty_hint = w.muted("Lọc hình nhóm file theo số đầu tên: 1_TakeA.mp4, 1_TakeB.mp4 = cảnh 1. Cảnh nhiều bản "
                                  "hiện thành lưới, còn 2 bản thì so 1-vs-1. File bị loại chỉ chuyển vào thư mục ẩn "
                                  ".chonhinh_rac trong thư mục đó — Ctrl+Z để lấy lại.")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.empty_open_btn = QPushButton("Mở thư mục…")
        theme.tag(self.empty_open_btn, variant="primary")
        self.empty_open_btn.setIcon(icons.icon("folder", 15, "white"))
        self.empty_open_btn.setToolTip("Chọn thư mục chứa các bản render")
        self.empty_open_btn.clicked.connect(self._pick_folder)
        self.empty_rename_btn = QPushButton("Sang Đổi tên để đánh số")
        theme.tag(self.empty_rename_btn, variant="tonal")
        self.empty_rename_btn.setToolTip("Mở trang Đổi tên hàng loạt với các file này, đánh số theo cảnh")
        self.empty_rename_btn.clicked.connect(self.go_rename)
        btns.addWidget(self.empty_open_btn)
        btns.addWidget(self.empty_rename_btn)
        btns.addStretch(1)
        for x in (ic, self.empty_title, self.empty_hint):
            v.addWidget(x)
        v.addLayout(btns)
        v.addStretch(1)
        return box

    def _build_grid(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.SP['sm'])
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(theme.SP['md'])
        v.addWidget(self.grid_host, 1)
        bar = QHBoxLayout()
        bar.setSpacing(theme.SP['sm'])
        self.grid_hint = w.ElidedLabel("Phím 1–9 loại ô có số đó · Del loại cả cảnh (hỏi trước) · Ctrl+Z hoàn tác · "
                                       "còn 2 bản thì tự sang so 1-vs-1")
        self.grid_hint.setObjectName("muted")  # một dòng, hẹp thì rút gọn "…" (đủ chữ trong tooltip)
        self.next_btn = QPushButton("Lượt tiếp theo")
        theme.tag(self.next_btn, variant="ghost")
        self.next_btn.setIcon(icons.icon("arrow_right", 15))
        self.next_btn.setToolTip("Lưới đang giới hạn số ô: xem các bản còn lại của cảnh này")
        self.next_btn.clicked.connect(self.next_batch)
        self.pair_btn = QPushButton("So 1-vs-1")
        theme.tag(self.pair_btn, variant="ghost")
        self.pair_btn.setToolTip("So hai bản đầu của lưới cạnh nhau, to hơn. Giữ trái / Giữ phải / Loại cả hai xong "
                                 "thì quay lại lưới nếu cảnh còn nhiều hơn 2 bản. Giữ cả hai / Bỏ qua thì cả cảnh coi "
                                 "như xong (kể cả các bản không có trong cặp)")
        self.pair_btn.clicked.connect(self.force_pair)
        self.trash_all_btn = QPushButton("Loại tất cả bản đang hiện")
        theme.tag(self.trash_all_btn, variant="danger")
        self.trash_all_btn.setIcon(icons.icon("trash", 15, "danger_text"))
        self.trash_all_btn.setToolTip("Chuyển mọi bản đang hiện trong lưới vào thư mục rác (hỏi trước, Ctrl+Z để lấy "
                                      "lại)")
        self.trash_all_btn.clicked.connect(self.grid_trash_all)
        bar.addWidget(self.grid_hint, 1)
        bar.addWidget(self.next_btn)
        bar.addWidget(self.pair_btn)
        bar.addWidget(self.trash_all_btn)
        v.addLayout(bar)
        return page

    def _build_pair(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.SP['sm'])
        self.pair = PairView()
        v.addWidget(self.pair, 1)
        row = QHBoxLayout()
        row.setSpacing(theme.SP['lg'])
        self.keep_left_btn = KeyButton("1", "Giữ trái", "Giữ bản bên trái, loại bản bên phải (phím 1)")
        self.keep_right_btn = KeyButton("2", "Giữ phải", "Giữ bản bên phải, loại bản bên trái (phím 2)")
        for b in (self.keep_left_btn, self.keep_right_btn):
            theme.tag(b, variant="tonal")
        self.keep_left_btn.clicked.connect(self.keep_left)
        self.keep_right_btn.clicked.connect(self.keep_right)
        row.addWidget(self.keep_left_btn, 1)
        row.addWidget(self.keep_right_btn, 1)
        v.addLayout(row)
        row2 = QHBoxLayout()
        row2.setSpacing(theme.SP['sm'])
        self.keep_both_btn = KeyButton("3", "Giữ cả hai", "Giữ cả hai bản, sang cảnh sau (phím 3)")
        self.skip_btn = KeyButton("4", "Bỏ qua", "Chưa chọn, sang cảnh sau — mở lại thư mục vẫn nhớ (phím 4)")
        self.trash_both_btn = KeyButton("5", "Loại cả hai", "Chuyển cả hai bản vào thư mục rác (phím 5)")
        self.trash_scene_btn = KeyButton("Del", "Loại cả cảnh", "Chuyển mọi bản của cảnh này vào thư mục rác — hỏi "
                                                                "trước (phím Del)")
        for b in (self.keep_both_btn, self.skip_btn):
            theme.tag(b, variant="ghost")
        for b in (self.trash_both_btn, self.trash_scene_btn):
            b.set_danger()
        self.keep_both_btn.clicked.connect(self.keep_both)
        self.skip_btn.clicked.connect(self.skip)
        self.trash_both_btn.clicked.connect(self.trash_both)
        self.trash_scene_btn.clicked.connect(self.trash_scene)
        row2.addStretch(1)
        for b in (self.keep_both_btn, self.skip_btn, self.trash_both_btn, self.trash_scene_btn):
            row2.addWidget(b)
        row2.addStretch(1)
        v.addLayout(row2)
        hint = w.muted("Space phát / dừng cả hai · ← → tua 5 giây · M tắt tiếng · lăn chuột trên ảnh để phóng, kéo để "
                       "di chuyển (hai bên theo nhau) · Ctrl+Z hoàn tác")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(hint)
        return page

    def _build_done(self) -> QWidget:
        box, v = self._centered_box()
        ic = QLabel()
        icons.bind(ic, "check", 44, "success_text")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_title = QLabel("Đã lọc xong")
        self.done_title.setObjectName("h2")
        self.done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_report = QLabel("")
        self.done_report.setObjectName("muted")
        self.done_report.setWordWrap(True)
        self.done_report.setTextFormat(Qt.TextFormat.PlainText)
        self.done_report.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_missing = QLabel("")
        self.done_missing.setObjectName("muted")
        self.done_missing.setWordWrap(True)
        self.done_missing.setTextFormat(Qt.TextFormat.PlainText)
        self.done_missing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_gone = QLabel("")
        self.done_gone.setObjectName("muted")
        self.done_gone.setWordWrap(True)
        self.done_gone.setTextFormat(Qt.TextFormat.PlainText)
        self.done_gone.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.tag(self.done_gone, tone="warn")
        self.done_actions = QHBoxLayout()
        self.done_actions.setSpacing(theme.SP['sm'])
        self.done_report_btn = self._report_button("tonal")
        self.done_export_btn = self._export_button("ghost")
        self.done_rename_btn = QPushButton("Sang Đổi tên")
        theme.tag(self.done_rename_btn, variant="primary")
        self.done_rename_btn.setIcon(icons.icon("rename", 15, "white"))
        self.done_rename_btn.setToolTip("Đánh số lại các file đã giữ ở trang Đổi tên hàng loạt (xem trước, chưa đổi "
                                        "gì)")
        self.done_rename_btn.clicked.connect(self.go_rename)
        self.done_restart_btn = QPushButton("Lọc lại từ đầu")
        theme.tag(self.done_restart_btn, variant="ghost")
        self.done_restart_btn.setIcon(icons.icon("refresh", 15))
        self.done_restart_btn.setToolTip("Quên các cảnh đã Giữ cả hai / Bỏ qua để lọc lại từ cảnh 1. Không đụng file")
        self.done_restart_btn.clicked.connect(self.restart_progress)
        self.done_actions.addStretch(1)
        self.done_actions.addWidget(self.done_report_btn)
        self.done_actions.addWidget(self.done_rename_btn)
        self.done_actions.addWidget(self.done_export_btn)
        self.done_actions.addWidget(self.done_restart_btn)
        self.done_actions.addStretch(1)
        for x in (ic, self.done_title, self.done_report, self.done_missing, self.done_gone):
            v.addWidget(x)
        v.addLayout(self.done_actions)
        v.addStretch(1)
        return box

    def _label(self, lay: QVBoxLayout, text: str, gap: bool = True) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("fieldLabel")
        if gap:
            lay.addSpacing(theme.SP['md'])
        lay.addWidget(lab)
        return lab

    def _build_side(self) -> QWidget:
        card = QGroupBox("Cảnh")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])

        self._label(v, "Tổng số cảnh", gap=False)
        row = QHBoxLayout()
        row.setSpacing(theme.SP['sm'])
        self.count_mode_box = Segmented(COUNT_MODES, "auto", COUNT_TIPS)
        self.count_mode_box.currentIndexChanged.connect(self._count_mode_changed)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, SCENE_MAX)
        self.count_spin.setMinimumWidth(theme.px(80))
        self.count_spin.setToolTip("Tổng số cảnh (Nhập tay) — cảnh không có file sẽ hiện Thiếu")
        self.count_spin.valueChanged.connect(self._count_changed)
        row.addWidget(self.count_mode_box, 1)
        row.addWidget(self.count_spin)
        v.addLayout(row)
        self.count_hint = w.muted("")
        self.count_hint.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.count_hint)

        self._label(v, "Kịch bản")
        self.script_edit = ScriptEdit()
        self.script_edit.setPlaceholderText("Dán kịch bản vào đây — mỗi dòng là một cảnh. Dán xong bấm phím 1, 2… được "
                                            "ngay (Esc để thôi gõ)")
        self.script_edit.setFixedHeight(theme.px(110))
        self.script_edit.textChanged.connect(lambda: self._loading or self._script_timer.start())
        v.addWidget(self.script_edit)

        lrow = QHBoxLayout()
        lrow.setSpacing(theme.SP['sm'])
        lab = QLabel("Danh sách cảnh")
        lab.setObjectName("fieldLabel")
        self.restart_btn = QPushButton("Lọc lại từ đầu")
        theme.tag(self.restart_btn, variant="ghost")
        self.restart_btn.setIcon(icons.icon("refresh", 14))
        self.restart_btn.setToolTip("Quên các cảnh đã Giữ cả hai / Bỏ qua để lọc lại từ cảnh 1. Không đụng file")
        self.restart_btn.clicked.connect(self.restart_progress)
        lrow.addWidget(lab)
        lrow.addStretch(1)
        lrow.addWidget(self.restart_btn)
        v.addSpacing(theme.SP['md'])
        v.addLayout(lrow)
        self.scene_list = QTreeWidget()
        self.scene_list.setHeaderLabels(["Cảnh", "Kịch bản", "Trạng thái"])
        self.scene_list.setRootIsDecorated(False)
        self.scene_list.setUniformRowHeights(True)
        self.scene_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.scene_list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.scene_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # phím 1–9 / ← → luôn là phím lọc
        self.scene_list.setMinimumHeight(theme.px(220))
        self.scene_list.setToolTip("")
        self.scene_list.itemClicked.connect(self._scene_clicked)
        hd = self.scene_list.header()
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hd.setStretchLastSection(False)
        v.addWidget(self.scene_list, 1)
        self.no_scene_label = w.muted("")
        self.no_scene_label.setTextFormat(Qt.TextFormat.PlainText)
        theme.tag(self.no_scene_label, tone="warn")
        self.no_scene_btn = QPushButton("Sang Đổi tên để đánh số")
        theme.tag(self.no_scene_btn, variant="tonal")
        self.no_scene_btn.setIcon(icons.icon("rename", 14, "accent_text"))
        self.no_scene_btn.setToolTip("File không có số cảnh ở đầu tên thì không lọc được. Mở trang Đổi tên hàng loạt "
                                     "với các file của thư mục để đánh số")
        self.no_scene_btn.clicked.connect(self.go_rename)
        v.addWidget(self.no_scene_label)
        v.addWidget(self.no_scene_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self._label(v, "Số ô lưới")
        self.grid_max_box = Segmented(GRID_MAX, 0, None, columns=4)
        self.grid_max_box.setToolTip("Cảnh nhiều bản: lưới hiện tối đa bấy nhiêu ô; còn lại xem bằng Lượt tiếp theo")
        self.grid_max_box.currentIndexChanged.connect(self._grid_setting)
        v.addWidget(self.grid_max_box)
        self._label(v, "Video trong lưới")
        self.grid_play_box = Segmented(GRID_PLAY, "hover", GRID_PLAY_TIPS)
        self.grid_play_box.currentIndexChanged.connect(self._grid_setting)
        v.addWidget(self.grid_play_box)
        srow = QHBoxLayout()
        srow.setSpacing(theme.SP['sm'])
        sv1, sv2 = QVBoxLayout(), QVBoxLayout()
        self._label(sv1, "Tốc độ phát", gap=False)
        self.speed_box = QComboBox()
        for sp in SPEEDS:
            self.speed_box.addItem(_speed_label(sp), sp)
        self.speed_box.setToolTip("Tốc độ phát video khi lọc (lưới, 1-vs-1 và Xem lại)")
        self.speed_box.currentIndexChanged.connect(self._speed_changed)
        sv1.addWidget(self.speed_box)
        self._label(sv2, "Âm thanh", gap=False)
        self.sound_box = Segmented(SOUND, "off", {"off": "Video lọc / xem lại không có tiếng (M để bật)",
                                                  "on": "Video lọc / xem lại có tiếng"})
        self.sound_box.currentIndexChanged.connect(self._sound_changed)
        sv2.addWidget(self.sound_box)
        srow.addLayout(sv1, 1)
        srow.addLayout(sv2, 1)
        v.addSpacing(theme.SP['md'])
        v.addLayout(srow)
        return card

    # ================================================================ cài đặt
    def _int(self, key: str, default: int) -> int:
        try:
            return int(self.settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def _load_settings(self) -> None:
        s = self.settings
        mode = str(s.value("cull/count_mode", "auto") or "auto")
        self.count_mode_box.setCurrentIndex(max(0, self.count_mode_box.findData(mode)))
        self.count_spin.setValue(max(1, self._int("cull/count", 1)))
        self.count_spin.setEnabled(self.count_mode_box.currentData() == "manual")
        self.script_edit.setPlainText(str(s.value("cull/script", "") or ""))
        gm = self._int("cull/grid_max", 0)
        self.grid_max_box.setCurrentIndex(max(0, self.grid_max_box.findData(gm)))
        gp = str(s.value("cull/grid_play", "hover") or "hover")
        self.grid_play_box.setCurrentIndex(max(0, self.grid_play_box.findData(gp)))
        try:
            sp = float(s.value("cull/speed", 1.0))
        except (TypeError, ValueError):
            sp = 1.0
        i = self.speed_box.findData(sp)
        self.speed_box.setCurrentIndex(i if i >= 0 else self.speed_box.findData(1.0))
        snd = str(s.value("cull/sound", "off") or "off")
        self.sound_box.setCurrentIndex(max(0, self.sound_box.findData(snd)))

    def save(self) -> None:
        """Cửa sổ chính gọi khi đóng app: kịch bản / ghi chú đang gõ dở cũng được nhớ."""
        self.review.save_note(quiet=True)
        if self._script_timer.isActive():
            self._script_timer.stop()
            self._apply_script()

    def speed(self) -> float:
        return float(self.speed_box.currentData() or 1.0)

    def muted(self) -> bool:
        return self.sound_box.currentData() != "on"

    def grid_max(self) -> int:
        return int(self.grid_max_box.currentData() or 0)

    def set_grid_max(self, n: int) -> None:
        i = self.grid_max_box.findData(n)
        if i >= 0:
            self.grid_max_box.setCurrentIndex(i)  # Segmented báo đổi → _grid_setting

    def set_count_mode(self, mode: str) -> None:
        i = self.count_mode_box.findData(mode)
        if i >= 0:
            self.count_mode_box.setCurrentIndex(i)  # Segmented báo đổi → _count_mode_changed

    def set_count(self, n: int) -> None:
        """Nhập tay tổng số cảnh (cũng chuyển sang Nhập tay)."""
        self.set_count_mode("manual")
        self.count_spin.setValue(n)  # → _count_changed

    def _count_mode_changed(self, *_a) -> None:
        mode = self.count_mode_box.currentData()
        self.count_spin.setEnabled(mode == "manual")
        if self._loading:
            return
        if mode == "manual" and self.settings.value("cull/count") is None:
            # lần đầu nhập tay: gợi ý số lớn nhất đang biết
            self.count_spin.blockSignals(True)
            self.count_spin.setValue(max(1, len(self._script), self._detected_max()))
            self.count_spin.blockSignals(False)
        self.settings.setValue("cull/count_mode", mode)
        if mode == "manual":
            self.settings.setValue("cull/count", self.count_spin.value())
        self._refresh_side()

    def _count_changed(self, *_a) -> None:
        if self._loading:
            return
        if self.count_mode_box.currentData() == "manual":
            self.settings.setValue("cull/count", self.count_spin.value())
        self._refresh_side()

    def _grid_setting(self, *_a) -> None:
        if self._loading:
            return
        self.settings.setValue("cull/grid_max", self.grid_max())
        self.settings.setValue("cull/grid_play", self.grid_play_box.currentData())
        self._offset = 0
        self._clear_tiles()
        self._render()

    def _speed_changed(self, *_a) -> None:
        if self._loading:
            return
        self.settings.setValue("cull/speed", self.speed())
        self.pair.set_speed(self.speed())
        for t in self._tiles:
            t.set_speed(self.speed())

    def _sound_changed(self, *_a) -> None:
        if self._loading:
            return
        self.settings.setValue("cull/sound", self.sound_box.currentData())
        self.pair.set_muted(self.muted())
        for t in self._tiles:
            t.set_muted(self.muted())

    def _apply_script(self, save: bool = True) -> None:
        text = self.script_edit.toPlainText()
        self._script = scenes.parse_script(text)
        if save and not self._loading:
            self.settings.setValue("cull/script", text)
        self._refresh_side()
        self._refresh_head()

    # ================================================================ thư mục
    def folder(self) -> Path | None:
        return self._folder

    def scenes(self) -> list[int]:
        return sorted(self._groups)

    def current_scene(self) -> int | None:
        return self._scene if self._view in ("grid", "pair") else None

    def view(self) -> str:
        return self._view

    def tab(self) -> str:
        return self.tabs.currentData() or TABS[0][0]

    def set_tab(self, key: str) -> None:
        i = self.tabs.findData(key)
        if i >= 0:
            self.tabs.setCurrentIndex(i)  # Segmented báo đổi → _tab_changed

    def _tab_changed(self, _i: int = 0) -> None:
        """Đổi thẻ: thẻ bị ẩn dừng + nhả video; thẻ mở ra quét lại thư mục (Lọc và Xem lại luôn khớp nhau)."""
        self.tab_stack.setCurrentIndex(max(0, self.tabs.currentIndex()))
        if self.tab() == "review":
            self.pair.clear()
            self._pair_paths = None
            self._clear_tiles()
            if self._folder is not None:
                self._scan()
            self._render()  # → review.refresh()
        else:
            self.review.leave()
            if self._folder is not None:
                self._after_change(self._scene)
            else:
                self._render()

    def shown_files(self) -> list[Path]:
        if self._view == "grid":
            return list(self._shown)
        if self._view == "pair":
            return list(self._pair_paths or [])
        return []

    def _pick_folder(self) -> None:
        start = str(self._folder or self.settings.value("cull/last_folder", "") or "")
        path = w.pick_folder(self, "Chọn thư mục chứa các bản render", start)
        if path:
            self.open_folder(path)

    def _open_explorer(self) -> None:
        if self._folder is None:
            self.notice.emit("Chưa mở thư mục nào", "info")
            return
        w.open_with_default_app(str(self._folder))

    def open_folder(self, path: str) -> None:
        p = Path(path)
        if not p.is_dir():
            self.notice.emit(f"Không thấy thư mục {p}", "warn")
            return
        self.review.leave()  # ghi chú đang gõ thuộc thư mục cũ
        self.review.reset()
        self._release_all()
        self._clear_tiles()
        self._folder = p
        self.undo_stack.clear()
        self._offset, self._force_pair = 0, False
        self.folder_label.set_full_text(str(p), str(p))
        fixed = renamer.recover(p)  # app tắt giữa lúc đổi tên: trả cả lượt về tên trước đó
        self.rescan()
        # nhớ thư mục sau khi quét xong: thư mục làm hỏng lần quét không bị mở lại mỗi lần vào trang
        self.settings.setValue("cull/last_folder", str(p))
        for text in fixed.notes + fixed.errors:
            self.notice.emit(text, "warn")
        self._warn_notes()
        if fixed.done and not fixed.notes:
            self.notice.emit(f"Đã khôi phục {len(fixed.done)} file bị kẹt tên tạm", "warn")
        elif self._big_scenes():
            self.notice.emit(BIG_SCENE_NOTE + " (tên kiểu ngày giờ, vd 20231105_…)", "info")

    def _warn_notes(self) -> None:
        """File ghi chú có mà không đọc được: nói ngay, không để tưởng là chưa có ghi chú nào."""
        try:
            culling.read_notes(self._folder)
        except (OSError, ValueError) as e:
            self.notice.emit(f"Không đọc được file ghi chú {culling.NOTES_FILE} ({e}) — file vẫn để nguyên. Khi bạn "
                             "lưu ghi chú mới, app cất file này sang tên khác trước", "warn")

    def rescan(self) -> None:
        """Quét lại thư mục, đọc lại tiến độ, nhảy tới cảnh còn cần lọc đầu tiên."""
        if self._folder is None:
            self._render()
            return
        self._progress = culling.load_progress(self._folder)
        self._scan()
        self._scene = None
        self._goto_open(None)
        self._render()

    def _scan(self) -> None:
        if self._folder is not None:
            back = culling.claim_trash_notes(self._folder)  # file được lấy ra khỏi rác bằng tay: ghi chú về theo
            if back:
                self.notice.emit("Đã trả lại ghi chú của " + ", ".join(back[:3])
                                 + (f" và {len(back) - 3} file khác" if len(back) > 3 else ""), "info")
        files = scenes.scan(self._folder) if self._folder is not None else []
        self._groups, self._no_scene = scenes.group_by_scene(files)
        self._trashed = culling.trashed_scenes(self._folder) if self._folder is not None else set()
        self._trash_n, self._trash_bytes = culling.trash_stats(self._folder) if self._folder is not None else (0, 0)

    def _detected_max(self) -> int:
        """Số cảnh lớn nhất trong tên file, không tính số trên SCENE_MAX (tên kiểu ngày giờ)."""
        return max((n for n in self._groups if n <= SCENE_MAX), default=0)

    def _big_scenes(self) -> list[int]:
        return [n for n in self._groups if n > SCENE_MAX]

    def _open_scenes(self) -> list[int]:
        return [n for n, fs in self._groups.items() if culling.needs_pick(fs, self._progress.get(n))]

    def _set_scene(self, n: int | None) -> None:
        if n != self._scene:
            self._offset = 0
            self._force_pair = False
        self._scene = n

    def _goto_open(self, after: int | None) -> None:
        """Cảnh còn cần lọc đầu tiên sau `after` (hết thì vòng lại từ đầu); không còn cảnh nào: màn Đã lọc xong."""
        opens = self._open_scenes()
        later = [n for n in opens if after is None or n > after]
        self._set_scene(later[0] if later else (opens[0] if opens else None))

    def _after_change(self, scene: int | None, advance: bool = False) -> None:
        """Sau mỗi thao tác: quét lại thư mục (Lọc và Xem lại luôn khớp nhau), ở lại cảnh nếu còn từ 2 bản."""
        self._force_pair = False
        self._pair_paths = None
        self._clear_tiles()
        self._scan()
        if scene is not None and not advance and len(self._groups.get(scene, [])) >= 2:
            self._set_scene(scene)
        else:
            self._goto_open(scene)
        self._render()

    def jump_to(self, scene: int) -> None:
        n = len(self._groups.get(scene, []))
        if n >= 2:
            if scene != self._scene:
                self._release_all()
                self._clear_tiles()
                self._pair_paths = None
            self._set_scene(scene)
            self._render()
        elif n == 1:
            self.notice.emit(f"Cảnh {scene} chỉ còn 1 bản — không cần lọc", "info")
        elif scene in self._trashed:
            self.notice.emit(f"Cảnh {scene} đã loại hết — file nằm trong thư mục rác (Ctrl+Z để lấy lại)", "warn")
        else:
            self.notice.emit(f"Cảnh {scene} chưa có file nào", "warn")

    def _scene_clicked(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        n = item.data(0, SCENE_ROLE)
        if n is not None:
            self.jump_to(int(n))

    def go_rename(self) -> None:
        """Sang Đổi tên với các file đang có. Trước đó nhả hết file: dừng trình phát, nhả nguồn, huỷ ảnh bìa đang xếp
        hàng và chờ ảnh bìa đang làm (FFmpeg đang mở file) — để lần đổi tên đầu tiên không gặp "file đang mở"."""
        if self._busy:
            return
        files = scenes.scan(self._folder) if self._folder is not None else []
        if not files:
            self.notice.emit("Chưa có file ảnh / video nào để đổi tên — mở thư mục trước", "info")
            return
        self.review.save_note(quiet=True)  # ghi chú đang gõ theo tên cũ: ghi trước khi tên có thể đổi
        held = self._release_all()
        if held or self._tiles or self._pair_paths:
            self._clear_tiles()
            self._pair_paths = None
            self._stale = True  # quay lại trang thì nạp lại cặp / lưới
        self.loader.cancel_pending()
        if held:
            self._settle(RELEASE_MS)
        self._wait_posters(files)
        self.renameRequested.emit(files)

    # ================================================================ hiển thị
    def _rotated(self) -> list[Path]:
        files = list(self._groups.get(self._scene, []))
        if len(files) <= 2 or not files:
            self._offset = 0
            return files
        k = self._offset % len(files)
        return files[k:] + files[:k]

    def _render(self) -> None:
        if self.tab() == "review":  # thẻ Lọc đang ẩn: không nạp lưới / cặp (đổi lại thẻ thì dựng)
            focus, self._review_focus = self._review_focus, None
            self.review.refresh(focus)
            self._refresh_side()
            return
        if self._folder is None or not self._groups:
            self._show_view("empty")
        elif self._scene is None:
            self._show_view("done")
        else:
            files = self._rotated()
            if len(files) > 2 and not self._force_pair:
                n = self.grid_max()
                shown = files[:n] if n else files
                if shown != self._shown or not self._tiles:
                    self._build_tiles(shown)
                self.next_btn.setVisible(len(shown) < len(files))
                self.trash_all_btn.setText(f"Loại {len(shown)} bản đang hiện")
                self._show_view("grid")
            else:
                pair = files[:2]
                if pair != self._pair_paths:
                    self._pair_paths = pair
                    self.pair.show_pair(pair[0], pair[1], self.speed(), self.muted(),
                                        fade=self.view_stack.currentWidget() is self.pair_view)
                self._show_view("pair")
        self._refresh_head()
        self._refresh_side()

    def _show_view(self, view: str) -> None:
        if view != "pair":
            if self.pair.left.path() is not None or self.pair.right.path() is not None:
                self.pair.clear()  # dừng + nhả file, video không phát sau lưng
            self._pair_paths = None
        if view != "grid":
            self._clear_tiles()
        self._view = view
        target = {"empty": self.empty_view, "grid": self.grid_view, "pair": self.pair_view,
                  "done": self.done_view}[view]
        first = self.view_stack.currentWidget() is not target
        self.view_stack.setCurrentWidget(target)
        if first and view == "pair" and self.pair.isVisible():
            self.pair.fade()  # đổi từ lưới sang 1-vs-1 cũng mờ dần như đổi cặp
        if view == "empty":
            has_odd = self._folder is not None and bool(self._no_scene)
            if self._folder is None:
                self.empty_title.setText("Kéo thả thư mục render vào đây")
            elif has_odd:
                self.empty_title.setText(f"{len(self._no_scene)} file chưa có số cảnh ở đầu tên")
            else:
                self.empty_title.setText("Thư mục này không có ảnh / video nào")
            self.empty_rename_btn.setVisible(has_odd)
        elif view == "done":
            self._fill_done()

    def _clear_tiles(self) -> None:
        for t in self._tiles:
            t.release()
            self.grid.removeWidget(t)
            t.hide()
            t.deleteLater()
        self._tiles = []
        self._shown = []

    def _build_tiles(self, shown: list[Path]) -> None:
        self._clear_tiles()
        self._shown = list(shown)
        n = len(shown)
        cols = 2 if n <= 4 else 3 if n <= 6 else 4
        rows = (n + cols - 1) // cols
        for r in range(20):
            self.grid.setRowStretch(r, 1 if r < rows else 0)
        for c in range(20):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        mode = self.grid_play_box.currentData() or "hover"
        for i, p in enumerate(shown):
            t = GridTile(p, i, self.loader, mode, self.speed(), self.muted())
            t.trashClicked.connect(lambda path, s=self._scene: self._trash([Path(path)], s))
            self.grid.addWidget(t, i // cols, i % cols)
            self._tiles.append(t)

    def _refresh_head(self) -> None:
        if self._view in ("grid", "pair") and self._scene is not None:
            n = len(self._groups.get(self._scene, []))
            self.head_label.setText(f"Cảnh {self._scene} · {n} bản")
            line = self._script_line(self._scene)
            if line:
                self.script_line_label.set_full_text(line, line)
                theme.tag(self.script_line_label, tone="")
            else:
                self.script_line_label.set_full_text("Chưa có dòng kịch bản cho cảnh này")
                theme.tag(self.script_line_label, tone="warn")
        else:
            self.head_label.setText({"done": "Đã lọc xong", "empty": "Lọc hình"}.get(self._view, "Lọc hình"))
            self.script_line_label.set_full_text("")
        self.undo_btn.setEnabled(len(self.undo_stack) > 0)

    def _script_line(self, n: int) -> str:
        return self._script[n - 1] if 1 <= n <= len(self._script) else ""

    def expected(self) -> int:
        manual = self.count_spin.value() if self.count_mode_box.currentData() == "manual" else None
        return scenes.expected_scenes(len(self._script), self._detected_max(), manual)

    def scene_status(self, n: int) -> str:
        files = self._groups.get(n)
        if files:
            if n == self._scene and self._view in ("grid", "pair"):
                return "active"
            return "pending" if culling.needs_pick(files, self._progress.get(n)) else "done"
        return "discarded" if n in self._trashed else "missing"

    def _status_text(self, n: int, st: str) -> str:
        if st == "done":
            return "✓ Đã xong"
        if st == "active":
            return "● Đang lọc"
        if st == "pending":
            return f"{len(self._groups.get(n, []))} bản chờ"
        if st == "discarded":
            return "Đã loại hết"
        return "Thiếu"

    def _scene_numbers(self) -> list[int]:
        """Cảnh 1 → số cảnh cần kiểm tra (tối đa SCENE_MAX), cộng mọi nhóm đang có (kể cả số trên SCENE_MAX)."""
        top = min(max(self.expected(), self._detected_max()), SCENE_MAX)
        return sorted(set(range(1, top + 1)) | set(self._groups))

    def scene_rows(self) -> list[tuple[int, str, str]]:
        out = []
        for i in range(self.scene_list.topLevelItemCount()):
            it = self.scene_list.topLevelItem(i)
            out.append((int(it.data(0, SCENE_ROLE)), it.text(1), it.text(2)))
        return out

    def _refresh_side(self) -> None:
        if not hasattr(self, "scene_list"):
            return
        sl = self.scene_list
        sl.setUpdatesEnabled(False)
        sl.clear()
        active_item = None
        items = []
        for n in self._scene_numbers():
            st = self.scene_status(n)
            line = self._script_line(n)
            it = QTreeWidgetItem([f"{n:02d}", line, self._status_text(n, st)])
            it.setData(0, SCENE_ROLE, n)
            it.setToolTip(1, line)
            it.setForeground(2, QBrush(theme.qcolor(STATUS_TONE[st])))
            if st in ("missing", "discarded"):
                it.setForeground(0, QBrush(theme.qcolor(STATUS_TONE[st])))
            if st == "active":
                active_item = it
            items.append(it)
        sl.addTopLevelItems(items)
        sl.setUpdatesEnabled(True)
        if active_item is not None:
            sl.setCurrentItem(active_item)
            QTimer.singleShot(100, lambda it=active_item: self._scroll_scene(it))
        # file không có số cảnh
        k = len(self._no_scene)
        self.no_scene_label.setText(f"{k} file không có số cảnh — không lọc (cần tên kiểu 1_TakeA.mp4)" if k else "")
        self.no_scene_label.setVisible(bool(k))
        self.no_scene_btn.setVisible(bool(k))
        # gợi ý số cảnh
        d, s = self._detected_max(), len(self._script)
        if self.count_mode_box.currentData() == "manual":
            m = self.count_spin.value()
            hint = (f"Bạn nhập {m} cảnh nhưng thư mục đã có Cảnh {d} — sẽ kiểm tra đến Cảnh {d}." if m < d
                    else f"Sẽ kiểm tra đủ Cảnh 1 → {m}.")
        elif self.expected():
            hint = f"Kiểm tra đến Cảnh {self.expected()} · kịch bản {s} dòng, file tới cảnh {d}"
        else:
            hint = "Dán kịch bản hoặc mở thư mục để biết số cảnh."
        if self._big_scenes():
            hint += f" {BIG_SCENE_NOTE}."
        self.count_hint.setText(hint)
        # tiến độ + rác
        total = len(self._groups)
        open_n = len(self._open_scenes())
        done = total - open_n
        pct = round(done * 100 / total) if total else 0
        text = f"{done}/{total} cảnh · còn {open_n} · {pct}%" if total else (
            "Chưa mở thư mục" if self._folder is None else "Chưa có cảnh nào")
        if self._trash_n:
            text += f" · Rác: {self._trash_n} file ({fmt_mb(self._trash_bytes)})"
        self.progress_label.setText(text)
        self.progress_bar.setValue(pct)
        self.trash_btn.setText(f"Dọn rác tạm ({self._trash_n} file · {fmt_mb(self._trash_bytes)})" if self._trash_n
                               else "Dọn rác tạm")
        self.trash_btn.setEnabled(self._trash_n > 0)
        self.trash_btn.setToolTip("Đưa thư mục rác (.chonhinh_rac) vào Thùng rác Windows để giải phóng dung lượng — "
                                  "hỏi trước; vẫn khôi phục được từ Thùng rác" if self._trash_n
                                  else "Thư mục rác đang trống")
        has = self._folder is not None
        self.explorer_btn.setEnabled(has)
        self.rename_btn.setEnabled(has)
        self.report_btn.setEnabled(has)
        self.export_btn.setEnabled(has)
        self.restart_btn.setEnabled(has)
        self.undo_btn.setEnabled(len(self.undo_stack) > 0)

    def _scroll_scene(self, it: QTreeWidgetItem) -> None:
        try:
            self.scene_list.scrollToItem(it)
        except RuntimeError:  # danh sách đã dựng lại
            pass

    def _fill_done(self) -> None:
        exp = self.expected()
        present = set(self._groups)
        gone = [n for n in scenes.missing_scenes(present, exp) if n in self._trashed]
        missing = [n for n in scenes.missing_scenes(present, exp) if n not in self._trashed]
        total = len(self._groups)
        self.done_title.setText("Đã lọc xong")
        lines = [f"Đã xem hết {total} cảnh."]
        if self._trash_n:
            lines.append(f"Thư mục rác có {self._trash_n} file ({fmt_mb(self._trash_bytes)}) — Dọn rác tạm để giải "
                         "phóng dung lượng.")
        self.done_report.setText(" ".join(lines))
        if missing:
            text = "Thiếu cảnh " + ", ".join(str(n) for n in missing) + " — cần quay / tạo lại."
        elif not gone and exp:
            text = f"Đã kiểm tra Cảnh 1–{exp}: cảnh nào cũng còn ít nhất 1 file."
        else:
            text = ""
        self.done_missing.setText(text)
        self.done_missing.setVisible(bool(text))
        theme.tag(self.done_missing, tone="danger" if missing else "success")
        self.done_gone.setText("Đã loại hết cảnh " + ", ".join(str(n) for n in gone)
                               + " — file nằm trong thư mục rác (Ctrl+Z hoặc mở .chonhinh_rac để lấy lại)."
                               if gone else "")
        self.done_gone.setVisible(bool(gone))

    # ================================================================ phát / nhả
    def _release_all(self) -> bool:
        """Dừng mọi trình phát của trang và nhả file. Trả True nếu có trình phát đang giữ file."""
        held = any(pn.source() for pn in self.pair.panels()) or any(t.source() for t in self._tiles)
        self.pair.release()
        for t in self._tiles:
            t.release()
        return self.review.release() or held

    def _pause_all(self) -> None:
        for pn in self.pair.panels():
            pn.set_play(False)
        for t in self._tiles:
            t.pause()

    @staticmethod
    def _settle(ms: int) -> None:
        """Chờ Windows nhả file (không nhận phím / chuột trong lúc chờ)."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    # ================================================================ thao tác
    def _ask(self, title: str, text: str) -> bool:
        """Hỏi trước việc loại / dọn: nút mặc định là Không (lỡ Enter / Space không xác nhận)."""
        sb = QMessageBox.StandardButton
        return QMessageBox.question(self, title, text, sb.Yes | sb.No, sb.No) == sb.Yes

    def _wait_posters(self, files: list[Path]) -> None:
        """Ảnh bìa đang được FFmpeg đọc từ chính file sắp loại: chờ tối đa POSTER_WAIT_MS cho xong (Windows khoá
        file đang mở). Quá hạn thì vẫn chuyển — move_to_trash còn tự thử lại 10 lần."""
        waited = 0
        while self.loader.busy(files) and waited < POSTER_WAIT_MS:
            self._settle(50)
            waited += 50

    def _trash(self, files: list[Path], scene: int | None, kind: str = "trash") -> bool:
        """Chuyển file vào thư mục rác (đường chung của thẻ Lọc và Xem lại). `kind` ghi vào bước hoàn tác: "trash" =
        loại ở thẻ Lọc, "review" = chuyển ở thẻ Xem lại; `scene` = cảnh đang lọc lúc đó."""
        if self._busy or not files or self._folder is None:
            return False
        self._busy = True
        try:
            if self.tab() == "review":
                self.review.save_note(quiet=True)  # ghi chú đang gõ đi theo file vào bước hoàn tác
            if self._release_all():  # Windows khoá file đang phát: dừng, nhả nguồn, chờ rồi mới chuyển
                self._settle(RELEASE_MS)
            self._wait_posters(files)
            try:
                pairs = culling.move_to_trash(self._folder, files)
            except OSError as e:
                self.notice.emit(f"{e} — file có thể đang mở ở phần mềm khác. Đóng phần mềm đó rồi thử lại", "error")
                self._after_change(scene)
                return False
            notes = culling.load_notes(self._folder)
            moved = {orig.name: notes.pop(orig.name) for orig, _ in pairs if orig.name in notes}
            try:
                culling.keep_trash_notes(self._folder, pairs, moved)  # còn lại sau khi đóng app
            except OSError:
                pass  # ghi chú để nguyên ở file ghi chú; bước hoàn tác vẫn giữ một bản
            else:
                if moved:
                    self._write_notes(notes)
            if not pairs:  # mọi file đã bị xoá / chuyển ở ngoài app
                self.notice.emit("File không còn trong thư mục — đã quét lại", "warn")
            else:
                self.undo_stack.push(culling.UndoStep(pairs, moved, scene, kind))
                name = pairs[0][0].name if len(pairs) == 1 else f"{len(pairs)} file"
                self.notice.emit(f"Đã loại {name} · Ctrl+Z để hoàn tác", "ok")
            self._after_change(scene)
            return bool(pairs)
        finally:
            self._busy = False

    def review_trash(self, path: Path) -> bool:
        """Thẻ Xem lại chuyển một file vào rác (đã hỏi ở thẻ đó). Bước hoàn tác ghi cảnh đang lọc ở thẻ Lọc, để
        Ctrl+Z ở thẻ Lọc quay về đúng chỗ đang lọc."""
        return self._trash([Path(path)], self._scene, kind="review")

    def _pair_files(self) -> list[Path]:
        return list(self._pair_paths or []) if self._view == "pair" else []

    def keep_left(self) -> None:
        pf = self._pair_files()
        if len(pf) == 2:
            self._trash([pf[1]], self._scene)

    def keep_right(self) -> None:
        pf = self._pair_files()
        if len(pf) == 2:
            self._trash([pf[0]], self._scene)

    def trash_both(self) -> None:
        pf = self._pair_files()
        if len(pf) == 2:
            self._trash(pf, self._scene)

    def _mark(self, kind: str) -> None:
        if self._busy or self._view != "pair" or self._scene is None or self._folder is None:
            return
        s = self._scene
        self._pause_all()
        self._progress[s] = [p.name for p in self._groups.get(s, [])]
        self._save_progress()
        self.undo_stack.push(culling.UndoStep([], {}, s, kind))
        self._after_change(s, advance=True)

    def keep_both(self) -> None:
        self._mark("keep")

    def skip(self) -> None:
        self._mark("skip")

    def _write_notes(self, notes: dict[str, str], tail: str = "") -> bool:
        """Ghi file ghi chú. Trả False (và báo, thêm `tail`) khi không ghi được."""
        try:
            backup = culling.save_notes(self._folder, notes)
        except OSError as e:
            self.notice.emit(f"Không ghi được ghi chú ({culling.NOTES_FILE}): {e}{tail}", "warn")
            return False
        if backup is not None:
            self.notice.emit(f"File ghi chú cũ không đọc được nên đã được cất thành {backup.name} trong thư mục, không "
                             "bị xoá", "warn")
        return True

    def _drop_trash_notes(self, names) -> None:
        try:
            culling.drop_trash_notes(self._folder, names)
        except OSError:
            pass  # mục thừa vô hại: chỉ dùng khi đúng file đó chưa có ghi chú

    def _save_progress(self) -> None:
        self._progress = culling.name_marks(self._progress, self._groups)
        try:
            culling.save_progress(self._folder, self._progress)
        except OSError:
            self.notice.emit("Không ghi được tiến độ vào thư mục (thư mục chỉ đọc?) — vẫn lọc tiếp được, nhưng mở lại "
                             "sẽ lọc lại các cảnh này", "warn")

    def trash_scene(self) -> None:
        """Del: loại cả cảnh (mọi bản, kể cả bản đang ẩn ở lượt sau) — hỏi trước."""
        if self._busy or self._view not in ("grid", "pair") or self._scene is None:
            return
        s = self._scene
        files = list(self._groups.get(s, []))
        if not files or not self._ask("Loại cả cảnh", f"Chuyển cả {len(files)} bản của cảnh {s} vào thư mục rác?\n"
                                                      "Vẫn lấy lại được bằng Ctrl+Z."):
            return
        self._trash(files, s)

    def grid_trash(self, i: int) -> None:
        """Loại ô thứ i của lưới (đếm từ 0; phím 1 = ô 0)."""
        if self._view == "grid" and 0 <= i < len(self._shown):
            self._trash([self._shown[i]], self._scene)

    def grid_trash_all(self) -> None:
        if self._busy or self._view != "grid" or not self._shown:
            return
        n = len(self._shown)
        if not self._ask("Loại tất cả bản đang hiện", f"Chuyển cả {n} bản đang hiện của cảnh {self._scene} vào thư mục "
                                                     "rác?\nVẫn lấy lại được bằng Ctrl+Z."):
            return
        self._trash(list(self._shown), self._scene)

    def next_batch(self) -> None:
        if self._view != "grid":
            return
        files = self._groups.get(self._scene, [])
        n = self.grid_max()
        if not n or len(files) <= n:
            return
        self._offset = (self._offset + n) % len(files)
        self._render()

    def force_pair(self) -> None:
        if self._view != "grid":
            return
        self._force_pair = True
        self._render()

    def undo(self) -> None:
        if self._busy:
            return
        step = self.undo_stack.pop()
        if step is None:
            self.notice.emit("Không còn gì để hoàn tác", "info")
            return
        self._busy = True
        try:
            if self.tab() == "review":
                self.review.save_note(quiet=True)  # đọc / ghi file ghi chú bên dưới: chữ đang gõ không bị đè
            if step.pairs and self._release_all():
                self._settle(RELEASE_MS)
            restored, errs, renamed, left, taken = [], [], {}, [], {}
            for orig, trashed in step.pairs:  # từng file: biết file nào phải về tên " (2)" (chỗ cũ đã có file)
                # thư mục không mở được (ổ rút ra): để dành, không tạo thư mục mới ở chỗ cũ
                away = self._folder is not None and not self._folder.is_dir()
                ok, err = ([], [f"{Path(trashed).name}: không mở được thư mục"]) if away \
                    else culling.restore([(orig, trashed)])
                restored += ok
                errs += err
                if not ok and (away or Path(trashed).exists()):
                    left.append((orig, trashed))  # file còn đó, chỉ đang bị giữ: còn hoàn tác lại được
                if ok:
                    taken[Path(orig).name] = Path(trashed).name
                    if ok[0].name != Path(orig).name:
                        renamed[Path(orig).name] = ok[0].name
            if left:
                stay = {Path(o).name for o, _ in left}
                self.undo_stack.push(culling.UndoStep(left, {k: v for k, v in step.notes.items() if k in stay},
                                                      step.scene, step.kind))
            back = {renamed.get(k, k): v for k, v in step.notes.items() if k in taken}  # theo tên file mới
            if back and self._folder is not None:
                notes = culling.load_notes(self._folder)
                notes.update(back)
                if self._write_notes(notes, " — ghi chú vẫn giữ trong app, mở thẻ Xem lại rồi Ctrl+S để thử lại"):
                    self._drop_trash_notes(taken.values())
                else:
                    for name, text in back.items():
                        self.review.hold_note(name, text)
            elif taken:
                self._drop_trash_notes(taken.values())
            if renamed:
                self.notice.emit("Chỗ cũ đã có file cùng tên — trả về thành: " + ", ".join(renamed.values()), "warn")
            if step.kind in ("keep", "skip") and step.scene is not None:
                self._progress.pop(step.scene, None)
                self._save_progress()
            origin = "review" if step.kind == "review" else "cull"
            other = TAB_NAMES[origin] if origin != self.tab() else ""  # bước của thẻ kia: nói rõ để khỏi bất ngờ
            what = (restored[0].name if len(restored) == 1 else f"{len(restored)} file") if restored else ""
            if errs:
                more = f" và {len(errs) - 3} file khác" if len(errs) > 3 else ""
                again = " — đóng chương trình đang mở file (hoặc nối lại ổ đĩa) rồi bấm Ctrl+Z lần nữa" if left else ""
                self.notice.emit("Không trả lại được: " + "; ".join(errs[:3]) + more + again, "warn")
            elif restored and not renamed:
                self.notice.emit(f"Đã hoàn tác ở thẻ {other}: {what}" if other else f"Đã hoàn tác: trả lại {what}",
                                 "ok")
            elif not restored:
                verb = "Giữ cả hai" if step.kind == "keep" else "Bỏ qua"
                self.notice.emit(f"Đã hoàn tác ở thẻ {other}: {verb} ở cảnh {step.scene}" if other
                                 else f"Đã hoàn tác {verb} ở cảnh {step.scene}", "ok")
            if restored and self.tab() == "review":
                self._review_focus = restored[0]  # thẻ Xem lại tới file vừa trả về
            self._after_change(step.scene)
        finally:
            self._busy = False

    def restart_progress(self) -> None:
        """Lọc lại từ đầu: chỉ quên tiến độ (Giữ cả hai / Bỏ qua), không đụng file, không đụng ngăn hoàn tác."""
        if self._folder is None or self._busy:
            return
        culling.clear_progress(self._folder)
        self._progress = {}
        self._release_all()
        self._clear_tiles()
        self._pair_paths = None
        self._scan()
        self._scene = None
        self._goto_open(None)
        self._render()
        self.notice.emit("Lọc lại từ cảnh đầu — không file nào bị đụng tới", "info")

    def empty_trash(self) -> None:
        if self._folder is None or self._busy:
            return
        n, size = culling.trash_stats(self._folder)
        if not n:
            self.notice.emit("Thư mục rác đang trống", "info")
            return
        if not has_recycle_bin(self._folder):
            # QFile.moveToTrash trên ổ USB / ổ mạng có thể xoá hẳn mà không báo: không bao giờ dọn ở đây
            self.notice.emit(NO_BIN_NOTE, "warn")
            if self._refuse_empty(NO_BIN_NOTE):
                w.open_with_default_app(str(culling.trash_dir(self._folder)))
            return
        if not self._ask("Dọn rác tạm", f"Đưa {n} file ({fmt_mb(size)}) vào Thùng rác Windows?\nSau đó không hoàn tác "
                                        "được trong app, vẫn khôi phục được từ Thùng rác."):
            return
        try:
            k = culling.empty_trash(self._folder, _to_os_trash)
        except OSError as e:
            # dọn dở: các bước hoàn tác vẫn giữ — file còn trong rác vẫn lấy lại được, file đã đi thì báo tên khi
            # hoàn tác
            self.notice.emit(str(e), "error")
        else:
            self.undo_stack.clear()
            self.notice.emit(f"Đã đưa {k} file vào Thùng rác Windows", "ok")
        self._scan()
        self._refresh_side()
        self._refresh_head()
        if self._view == "done":
            self._fill_done()

    def _refuse_empty(self, text: str) -> bool:
        """Báo không dọn rác tạm được ở ổ này. Trả True nếu người dùng bấm "Mở thư mục rác"."""
        box = QMessageBox(QMessageBox.Icon.Warning, "Dọn rác tạm", text, QMessageBox.StandardButton.NoButton, self)
        open_btn = box.addButton("Mở thư mục rác", QMessageBox.ButtonRole.ActionRole)
        close_btn = box.addButton("Đóng", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(close_btn)
        box.exec()
        clicked = box.clickedButton() is open_btn
        box.deleteLater()
        return clicked

    def renamed_here(self, folders) -> bool:
        """Trang Đổi tên vừa đổi / hoàn tác tên file trong `folders`: thư mục đang lọc nằm trong đó thì bỏ ngăn hoàn tác
        (các bước giữ tên cũ — Ctrl+Z có thể trả bản cũ vào cảnh đã đánh số lại) và báo khi quay lại trang."""
        if self._folder is None:
            return False
        mine = os.path.normcase(os.path.abspath(str(self._folder)))
        if not any(os.path.normcase(os.path.abspath(str(f))) == mine for f in folders):
            return False
        had = len(self.undo_stack) > 0
        self.undo_stack.clear()
        self.review.forget()  # thẻ Xem lại không được giữ ảnh / ghi chú theo tên cũ
        if self.isVisible() and not self._busy:
            self._progress = culling.load_progress(self._folder)
            self._after_change(self._scene)
        else:
            self._refresh_head()
            self._refresh_side()
        if had:
            self._pending_notice = (RENAMED_NOTE, "warn")
            if self.isVisible():
                self._flush_notice()
        return True

    def _flush_notice(self) -> None:
        note, self._pending_notice = self._pending_notice, None
        if note is not None:
            self.notice.emit(*note)

    # ================================================================ xuất
    def export_report(self) -> Path | None:
        """Ghi culling_report.txt (như ChonHinh): mọi file media còn trong thư mục, file trong rác, cảnh Thiếu (cảnh
        đã loại hết không tính là thiếu)."""
        if self._folder is None:
            self.notice.emit("Chưa mở thư mục nào", "info")
            return None
        self._scan()
        kept = scenes.scan(self._folder)
        gone = sorted(culling.trash_files(self._folder), key=lambda p: scenes.natural_key(p.name))
        exp = self.expected()
        missing = [n for n in scenes.missing_scenes(set(self._groups), exp) if n not in self._trashed]
        text = culling.report_text(self._folder, kept, gone, missing, exp, datetime.now())
        try:
            path = culling.write_report(self._folder, text)
        except OSError as e:
            self.notice.emit(f"Không ghi được {culling.REPORT_FILE}: {e}", "error")
            return None
        tail = f" · thiếu cảnh {', '.join(str(n) for n in missing)}" if missing else ""
        self.notice.emit(f"Đã ghi {path.name} trong thư mục: {len(kept)} file giữ lại, {len(gone)} file đã loại{tail}",
                         "warn" if missing else "ok")
        self._refresh_side()
        return path

    def _pick_export(self) -> None:
        if self._folder is None:
            self.notice.emit("Chưa mở thư mục nào", "info")
            return
        dest = w.pick_folder(self, "Chọn thư mục để chép các file đã giữ vào", str(self._folder.parent))
        if dest:
            self.export_kept(dest)

    def export_kept(self, dest: str) -> tuple[int, list[str]]:
        """Chép (copy, không chuyển) mọi ảnh / video còn trong thư mục sang `dest`. Trùng tên thêm _1, _2; thư mục
        đích trùng thư mục nguồn thì không làm. Trả (số file đã chép, lỗi)."""
        if self._folder is None or self._busy:
            return 0, []
        files = scenes.scan(self._folder)
        if not files:
            self.notice.emit("Thư mục không còn ảnh / video nào để chép", "info")
            return 0, []
        d = Path(dest)
        self._pause_all()
        if self.review.panel.is_video():
            self.review.panel.set_play(False)
        prog = QProgressDialog("Đang chép…", "Dừng", 0, len(files), self)
        prog.setWindowTitle("Chép file đã giữ")
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(400)
        prog.setAutoClose(False)
        n, errs, stopped = 0, [], False
        self._busy = True
        try:
            for i, f in enumerate(files):
                if prog.wasCanceled():
                    stopped = True
                    break
                prog.setLabelText(f"Đang chép {f.name} ({i + 1}/{len(files)})…")
                prog.setValue(i)
                k, e = culling.export_kept([f], d)  # từng file: có thanh tiến độ, bấm Dừng được giữa chừng
                n += k
                errs += e
            prog.setValue(len(files))
        except ValueError as e:
            self.notice.emit(f"{e} — chọn thư mục khác", "warn")
            return 0, [str(e)]
        except OSError as e:  # không tạo được thư mục đích
            self.notice.emit(f"Không chép được sang {d}: {e}", "error")
            return n, errs + [str(e)]
        finally:
            self._busy = False
            prog.close()
            prog.deleteLater()
        if errs:
            more = f" và {len(errs) - 3} lỗi khác" if len(errs) > 3 else ""
            self.notice.emit(f"Đã chép {n}/{len(files)} file sang {d}. Không chép được: " + "; ".join(errs[:3]) + more,
                             "warn")
        elif stopped:
            self.notice.emit(f"Đã dừng: chép {n}/{len(files)} file sang {d}", "info")
        else:
            self.notice.emit(f"Đã chép {n} file sang {d} — file gốc vẫn ở nguyên chỗ", "ok")
        return n, errs

    # ================================================================ phím
    def _key_action(self, ev, typing: bool = False):
        if self.tab() == "review":
            return self.review.key_action(ev, typing)
        if typing:
            return None
        k = ev.key()
        mods = ev.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if k == Qt.Key.Key_Z and mods == Qt.KeyboardModifier.ControlModifier:
            return self.undo
        if mods != Qt.KeyboardModifier.NoModifier:
            return None
        view = self._view
        if Qt.Key.Key_1 <= k <= Qt.Key.Key_9:
            i = int(k) - int(Qt.Key.Key_1)
            if view == "grid":
                return (lambda: self.grid_trash(i)) if i < len(self._shown) else None
            if view == "pair":
                return (self.keep_left, self.keep_right, self.keep_both, self.skip, self.trash_both, None, None, None,
                        None)[i]
            return None
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and view in ("grid", "pair"):
            return self.trash_scene
        if k == Qt.Key.Key_Space and view in ("grid", "pair"):
            return self.pair.toggle_play if view == "pair" else (lambda: None)  # lưới: nuốt phím, không bấm nút
        if view == "pair" and k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            return lambda: self.pair.seek_by(SEEK_MS if k == Qt.Key.Key_Right else -SEEK_MS)
        if view == "pair" and k == Qt.Key.Key_M:
            return self.pair.toggle_mute
        return None

    def _accepts_keys(self, obj) -> bool:
        """Phím gửi tới `obj` có thể là phím của trang (chưa xét đang gõ chữ — mỗi thẻ tự xét)."""
        if not self.isVisible() or not isinstance(obj, QWidget):
            return False
        if obj.window() is not self.window():
            return False
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return False
        o = obj
        while o is not None:  # ô số đang chọn: phím số / ← → thuộc về ô số
            if isinstance(o, QAbstractSpinBox):
                return False
            o = o.parentWidget()
        return True

    def _in_note(self, obj) -> bool:
        """`obj` là ô ghi chú của thẻ Xem lại (hoặc nằm trong nó): chỉ ô này được ← → / Esc / Ctrl+S khi đang gõ."""
        note = self.review.note_edit
        o = obj
        while o is not None:
            if o is note:
                return True
            o = o.parentWidget() if isinstance(o, QWidget) else None
        return False

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        t = ev.type()
        if t != QEvent.Type.KeyPress and t != QEvent.Type.ShortcutOverride:
            return False
        if self._filtering or not self._accepts_keys(obj):
            return False
        # ô chữ khác (không phải ô ghi chú Xem lại): phím chạy bình thường trong ô đó — kể cả phím ô đó bỏ qua và
        # Qt chuyển lên widget cha (vd Esc trong ô một dòng), nên xét cả ô đang giữ tiêu điểm
        fw = QApplication.focusWidget()
        for o in (obj, fw if fw is not None and fw.window() is self.window() else None):
            if o is not None and is_typing(o) and not self._in_note(o):
                return False
        act = self._key_action(ev, is_typing(obj))
        if act is None:
            return False
        if t == QEvent.Type.ShortcutOverride:
            ev.accept()  # giữ phím cho bước KeyPress (không để nút đang chọn / phím tắt khác giành)
            return True
        if ev.isAutoRepeat() and ev.key() not in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            return True  # giữ phím: không loại liên tiếp nhiều file
        self._filtering = True
        try:
            act()
        finally:
            self._filtering = False
        return True

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
            app.installEventFilter(self)
        if self._stale:  # đã nhả file lúc ẩn: nạp lại cặp / lưới đang lọc
            self._stale = False
            QTimer.singleShot(0, self._render)

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        # sang trang khác (vd Đổi tên) / thu nhỏ cửa sổ: dừng và NHẢ file — Windows không cho đổi tên / chuyển file
        # đang mở trong trình phát của trang này. Ghi chú đang gõ ở thẻ Xem lại được lưu (trang Đổi tên có thể đổi tên
        # file ngay sau đó)
        self.review.save_note(quiet=True)
        if self._release_all() or self._tiles:
            self._clear_tiles()
            self._pair_paths = None
            self._stale = True

    def closeEvent(self, e) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(e)

    def shutdown(self) -> None:
        self.save()
        self._release_all()
        self.loader.shutdown()

    # ================================================================ kéo thả, cửa sổ chính
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls() and not self._busy:
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        for u in e.mimeData().urls():
            if not u.isLocalFile():
                continue
            p = Path(u.toLocalFile())
            self.open_folder(str(p if p.is_dir() else p.parent))
            return

    def shown(self) -> None:
        """Mở trang: lần đầu mở lại thư mục gần nhất (nếu còn); sau đó đọc lại thư mục (có thể vừa đổi tên ở ngoài)."""
        if self._busy:
            return
        self._flush_notice()
        if self._folder is None:
            last = str(self.settings.value("cull/last_folder", "") or "")
            if last and Path(last).is_dir():
                self.open_folder(last)
            else:
                self._render()
            return
        if not self._folder.is_dir():
            self._release_all()
            self._folder = None
            self.undo_stack.clear()  # các bước cũ thuộc thư mục không còn
            self.review.reset()
            self.folder_label.set_full_text("")
            self._groups, self._no_scene, self._progress = {}, [], {}
            self._trashed, self._trash_n, self._trash_bytes = set(), 0, 0
            self._scene = None
            self._render()
            return
        self._progress = culling.load_progress(self._folder)
        self._after_change(self._scene)

    def adapt(self, width: int, height: int = 0) -> None:
        self.side_scroll.setFixedWidth(theme.px(300) if width < theme.px(1100) else theme.px(340))

"""Trang "Đổi tên hàng loạt": thêm thư mục / file ảnh, video → bảng Tên hiện tại → Tên mới cập nhật ngay khi đổi cách đặt
tên, rồi đổi tên thật (hỏi lại một lần, có danh sách cũ → mới). Hoàn tác được, kể cả sau khi tắt app.

Xem docs/superpowers/specs/2026-12-02-loc-hinh-doi-ten-design.md mục 2, 4, 6. Lõi ở core/renamer.py (tính tên mới, đổi
hai bước, không ghi đè, nhật ký hoàn tác). Bố cục giống trang Cắt & đổi tỉ lệ: trái = danh sách + nhật ký, phải = thẻ
cách đặt tên, dưới = tóm tắt + nút chạy. Không làm việc gì ngầm: mọi việc đổi tên đều hiện trước trong bảng."""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QBoxLayout, QCheckBox, QDialog, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QStyledItemDelegate, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import culling, renamer, scenes
from ..core.renamer import RenameRule, Row
from . import icons, theme
from . import widgets as w
from .download_page import Segmented

PATH_ROLE = Qt.ItemDataRole.UserRole
DEFAULT_TEMPLATE = "{số}_{đuôi cũ}"
START_MAX = 99999
MODES = (("scene", "Theo cảnh"), ("each", "Mỗi file một số"))
MODE_TIPS = {"scene": "Cùng số đầu tên = cùng số mới: 5_TakeA, 5_TakeB → 01_TakeA, 01_TakeB",
             "each": "Mỗi file một số riêng, theo thứ tự trong bảng: 5_TakeA, 5_TakeB → 01_TakeA, 02_TakeB"}
MODE_LEAD = {"scene": "Cùng số đầu tên = cùng số mới.", "each": "Mỗi file một số, theo thứ tự trong bảng."}
MODE_SAMPLE = {"scene": "5_TakeA, 5_TakeB → 01_TakeA, 01_TakeB", "each": "5_TakeA, 5_TakeB → 01_TakeA, 02_TakeB"}
DIGITS = ((1, "1"), (2, "01"), (3, "001"), (4, "0001"))
DIGIT_TIPS = {1: "1, 2 … 10", 2: "01, 02 … 10", 3: "001, 002 … 010", 4: "0001, 0002 … 0010"}
NO_SCENE = (("number", "Đánh số tiếp"), ("keep", "Giữ nguyên tên"))
NO_SCENE_TIPS = {"number": "File không có số cảnh nhận số tiếp sau cảnh cuối (cảnh 5, 7 → 01, 02; file lẻ → 03…)",
                 "keep": "File không có số cảnh giữ nguyên tên, không đổi"}
SORTS = (("scene", "Theo cảnh"), ("name", "Theo tên"))
SORT_TIPS = {"scene": "Xếp theo số cảnh rồi tên; file không có số cảnh xuống cuối",
             "name": "Xếp theo tên file (2 trước 10)"}
INSERTS = (("{số}", "[số]", "Số mới, có số 0 đứng trước theo Số chữ số (01, 02…)"),
           ("{đuôi cũ}", "[đuôi cũ]", "Phần sau số cảnh của tên cũ: 5_TakeA → TakeA. File không có số cảnh: cả tên cũ"),
           ("{tên cũ}", "[tên cũ]", "Cả tên cũ, không có đuôi file: 5_TakeA"))
VARS_HELP = "{số} = số mới · {đuôi cũ} = phần sau số cảnh (5_TakeA → TakeA) · {tên cũ} = cả tên cũ"
SCENE_WARN = "Tên mới không bắt đầu bằng số cảnh — Lọc hình và trang Video sẽ coi là file không có số cảnh"
TONE = {"rename": "success_text", "same": "text_muted", "off": "text_muted", "conflict": "warn_text",
        "invalid": "danger_text"}
EDIT_MARK = "✎ "
LOG_MAX = 500


def _stem_of(name: str, suffix: str) -> str:
    """Tên không đuôi file (giữ dấu chấm ở giữa tên: "a.b.png" → "a.b")."""
    return name[:-len(suffix)] if suffix and name.lower().endswith(suffix.lower()) else name


def _when(iso: str) -> str:
    """"2026-12-02T14:32:05" → "14:32" (hôm nay) hoặc "14:32 ngày 01/12"."""
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return t.strftime("%H:%M") if t.date() == datetime.now().date() else t.strftime("%H:%M ngày %d/%m")


def _sample_name(template: str) -> str:
    """Tên mới của "5_TakeA" theo mẫu (như lõi: gộp "__", bỏ "_- " ở hai đầu) — để biết tên có bắt đầu bằng số cảnh."""
    t = (template.replace("{số}", "01").replace("{n}", "01").replace("{đuôi cũ}", "TakeA")
         .replace("{tên cũ}", "5_TakeA"))
    return re.sub(r"_{2,}", "_", t).strip("_- ")


class ConfirmDialog(QDialog):
    """Hỏi một lần trước khi đổi: danh sách cuộn cũ → mới, số file trùng tên, và nói trước nếu tiến độ lọc của thư mục
    sẽ bị xoá (số cảnh đổi)."""

    def __init__(self, rows: list[Row], progress: list[Path], parent=None):
        super().__init__(parent)
        todo = [r for r in rows if r.status in ("rename", "conflict")]
        n = len(todo)
        conflicts = sum(1 for r in todo if r.status == "conflict")
        self.setWindowTitle("Đổi tên hàng loạt")
        self.setMinimumWidth(theme.px(560))
        v = QVBoxLayout(self)
        v.setSpacing(theme.SP['sm'])
        head = QLabel(f"Đổi tên {n} file?")
        head.setObjectName("h3")
        v.addWidget(head)
        v.addWidget(w.muted("Không ghi đè file nào. Đổi xong vẫn hoàn tác được (Ctrl+Z), kể cả sau khi tắt app."))
        if conflicts:
            lab = w.muted(f"{conflicts} file trùng tên với file khác — sẽ thêm (2) vào sau tên.")
            theme.tag(lab, tone="warn")
            v.addWidget(lab)
        for folder in progress:
            lab = w.muted("")
            lab.setTextFormat(Qt.TextFormat.PlainText)
            lab.setText(f"Thư mục “{folder.name}” đang lọc dở ở Lọc hình. Số cảnh đổi nên tiến độ lọc của thư mục "
                        "này sẽ bị xoá (file không bị đụng) — mở lại ở Lọc hình sẽ lọc từ cảnh đầu.")
            theme.tag(lab, tone="warn")
            v.addWidget(lab)
        lines: list[str] = []
        folders = {os.path.normcase(str(r.path.parent)) for r in todo}
        last = None
        for r in todo:
            if len(folders) > 1 and r.path.parent != last:
                last = r.path.parent
                lines.append(f"[{last.name or last}]")
            extra = "   (trùng tên, sẽ thêm (2))" if r.status == "conflict" else ""
            lines.append(f"{r.path.name}  →  {r.new_name}{extra}")
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        box.setPlainText("\n".join(lines))
        box.setMinimumHeight(theme.px(220))
        v.addWidget(box, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        no = QPushButton("Thôi")
        theme.tag(no, variant="ghost")
        no.clicked.connect(self.reject)
        yes = QPushButton(f"Đổi tên {n} file")
        theme.tag(yes, variant="primary")
        yes.setDefault(True)
        yes.clicked.connect(self.accept)
        bar.addWidget(no)
        bar.addWidget(yes)
        v.addLayout(bar)


def confirm_rename(parent, rows: list[Row], progress: list[Path]) -> bool:
    dlg = ConfirmDialog(rows, progress, parent)
    ok = dlg.exec() == QDialog.DialogCode.Accepted
    w.dispose(dlg)
    return ok


class _NameDelegate(QStyledItemDelegate):
    """Cột Tên mới: nháy đúp → ô gõ tên cho đúng file đó (không đuôi file), Enter ghi vào tên gõ tay của trang."""

    def __init__(self, page: RenamePage):
        super().__init__(page.table)
        self.page = page

    def createEditor(self, parent, option, index):  # noqa: N802
        ed = QLineEdit(parent)
        ed.setToolTip("Gõ tên mới cho file này (không cần đuôi file). Để trống = theo mẫu tên")
        return ed

    def setEditorData(self, editor, index) -> None:  # noqa: N802
        path = index.siblingAtColumn(0).data(PATH_ROLE)
        if path:
            editor.setText(self.page.edit_stem(Path(path)))
            editor.selectAll()

    def setModelData(self, editor, model, index) -> None:  # noqa: N802
        path = index.siblingAtColumn(0).data(PATH_ROLE)
        if path:
            self.page.set_override(Path(path), editor.text())


class _DelKey(QObject):
    """Del trong bảng = bỏ dòng khỏi danh sách (không xoá file). Đang gõ tên trong ô thì Del là xoá chữ."""

    def __init__(self, page: RenamePage):
        super().__init__(page)
        self.page = page

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Delete \
                and self.page.table.state() != QAbstractItemView.State.EditingState:
            self.page.remove_selected()
            return True
        return False


class RenamePage(QWidget):
    notice = Signal(str, str)  # (văn bản, "ok" | "info" | "warn")
    busyChanged = Signal(bool)
    renamed = Signal(object)  # set[Path] thư mục vừa có file đổi tên (đổi / hoàn tác) — Lọc hình bỏ ngăn hoàn tác

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._files: list[Path] = []
        self._keys: set[str] = set()
        self._enabled: set[Path] = set()
        self._overrides: dict[Path, str] = {}
        self._rows: list[Row] = []
        self._items: dict[Path, QTreeWidgetItem] = {}
        self._busy = False
        self._loading = True
        self._build()
        self._load_settings()
        self._loading = False
        self._replan()
        self._refresh_undo()
        self.setAcceptDrops(True)
        theme.on_change(self, lambda pg: pg._paint())
        # Ctrl+Z cả cửa sổ khi trang đang hiện (kể cả ngay sau khi bấm thanh bên, tiêu điểm còn ở nút thanh bên);
        # đang gõ chữ / số trong một ô thì vẫn là hoàn tác chữ của ô đó
        undo_key = QShortcut(QKeySequence.StandardKey.Undo, self)
        undo_key.setContext(Qt.ShortcutContext.WindowShortcut)
        undo_key.activated.connect(self._undo_key)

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
        self.add_dir_btn = QPushButton("Thêm thư mục")
        theme.tag(self.add_dir_btn, variant="tonal")
        self.add_dir_btn.setIcon(icons.icon("folder", 15, "accent_text"))
        self.add_dir_btn.setToolTip("Thêm mọi ảnh / video trong một thư mục")
        self.add_dir_btn.clicked.connect(self._pick_dir)
        self.add_btn = QPushButton("Thêm file")
        theme.tag(self.add_btn, variant="ghost")
        self.add_btn.setIcon(icons.icon("file_plus", 15))
        self.add_btn.setToolTip("Chọn từng file ảnh / video")
        self.add_btn.clicked.connect(self._pick_files)
        self.recursive_chk = QCheckBox("Cả thư mục con")
        self.recursive_chk.setToolTip("Thêm thư mục (bấm nút hay kéo thả) thì thêm cả file trong các thư mục con. "
                                      "Mỗi thư mục đánh số riêng, bắt đầu lại từ “Bắt đầu từ”")
        self.recursive_chk.toggled.connect(lambda on: self._loading or self.settings.setValue("rename/recursive", on))
        self.list_label = w.muted("")
        tools.addWidget(self.add_dir_btn)
        tools.addWidget(self.add_btn)
        tools.addWidget(self.recursive_chk)
        tools.addWidget(self.list_label, 1)
        left.addLayout(tools)

        head = QHBoxLayout()
        head.setSpacing(theme.SP['sm'])
        self.all_chk = QCheckBox("Chọn tất cả")
        self.all_chk.setTristate(True)
        self.all_chk.setToolTip("Bỏ tick một dòng = file đó giữ nguyên tên, không chiếm số")
        self.all_chk.clicked.connect(self._toggle_all)
        self.clear_override_btn = QPushButton("Bỏ tên gõ tay")
        theme.tag(self.clear_override_btn, variant="ghost")
        self.clear_override_btn.setIcon(icons.icon("undo", 14))
        self.clear_override_btn.setToolTip("Các dòng có dấu ✎ quay lại theo mẫu tên (dòng đang chọn, hoặc tất cả nếu "
                                           "không chọn dòng nào có dấu ✎)")
        self.clear_override_btn.clicked.connect(self.clear_overrides)
        self.clear_override_btn.hide()
        sort_lab = w.muted("Xếp")
        sort_lab.setWordWrap(False)
        self.sort_box = Segmented(SORTS, "scene", SORT_TIPS)
        self.sort_box.currentIndexChanged.connect(self._sort_changed)
        head.addWidget(self.all_chk)
        head.addStretch(1)
        head.addWidget(self.clear_override_btn)
        head.addWidget(sort_lab)
        head.addWidget(self.sort_box)
        left.addLayout(head)

        self.table = QTreeWidget()
        self.table.setHeaderLabels(["Tên hiện tại", "→  Tên mới", "Thư mục"])
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)  # 300+ dòng: không đo từng dòng
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)  # chỉ nháy đúp cột Tên mới
        self.table.setItemDelegateForColumn(1, _NameDelegate(self))
        self.table.itemChanged.connect(self._item_changed)
        self.table.itemDoubleClicked.connect(self._double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.installEventFilter(_DelKey(self))
        self.table.setToolTip("")
        hd = self.table.header()
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hd.resizeSection(2, theme.px(160))
        hd.setStretchLastSection(False)
        self.empty_view = self._build_empty()
        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.empty_view)
        self.list_stack.addWidget(self.table)
        self.list_stack.setMinimumHeight(theme.px(200))
        left.addWidget(self.list_stack, 1)
        hint = w.muted("Nháy đúp ô Tên mới để gõ tên riêng cho file đó · Del = bỏ dòng khỏi danh sách (không xoá file)")
        left.addWidget(hint)

        log_head = QHBoxLayout()
        lab = QLabel("Nhật ký")
        lab.setObjectName("fieldLabel")
        self.result_label = QLabel("")  # "Đã đổi tên 5 file" — dòng thông báo trên trang sau mỗi lần chạy
        self.result_label.setObjectName("muted")
        self.result_label.setTextFormat(Qt.TextFormat.PlainText)
        log_head.addWidget(lab)
        log_head.addWidget(self.result_label, 1)
        left.addLayout(log_head)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(LOG_MAX)
        self.log.setFixedHeight(theme.px(84))
        self.log.setPlaceholderText("Chưa có gì — lỗi từng file (nếu có) sẽ ghi ở đây")
        left.addWidget(self.log)
        self.body.addWidget(left_w, 1)

        self.side_card = self._build_card()
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidget(self.side_card)
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setFixedWidth(theme.px(360))
        self.body.addWidget(self.side_scroll)
        lay.addLayout(self.body, 1)

        bar = QHBoxLayout()
        bar.setSpacing(theme.SP['md'])
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("h3")
        self.run_note = w.muted("")  # vì sao nút Đổi tên đang tắt
        self.run_note.setTextFormat(Qt.TextFormat.PlainText)
        texts.addWidget(self.summary_label)
        texts.addWidget(self.run_note)
        self.more_btn = QPushButton()
        theme.tag(self.more_btn, variant="ghost")
        self.more_btn.setIcon(icons.icon("more", 15))
        self.more_btn.setToolTip("Thêm")
        m = QMenu(self.more_btn)
        m.addAction("Bỏ dòng đã chọn khỏi danh sách (Del)", self.remove_selected)
        m.addAction("Xoá danh sách (không xoá file)", self.clear_list)
        m.addAction("Bỏ mọi tên gõ tay", lambda: self.clear_overrides(everything=True))
        self.more_btn.setMenu(m)
        self.open_btn = QPushButton("Mở thư mục")
        theme.tag(self.open_btn, variant="ghost")
        self.open_btn.setIcon(icons.icon("folder", 15))
        self.open_btn.setToolTip("Mở thư mục của dòng đang chọn (hoặc dòng đầu) trong Explorer")
        self.open_btn.clicked.connect(self._open_dir)
        self.undo_btn = QPushButton("Hoàn tác")
        theme.tag(self.undo_btn, variant="ghost")
        self.undo_btn.setIcon(icons.icon("undo", 15))
        self.undo_btn.clicked.connect(self.undo)
        self.run_btn = QPushButton("Đổi tên")
        theme.tag(self.run_btn, variant="primary")
        self.run_btn.setIcon(icons.icon("rename", 16, "white"))
        self.run_btn.setMinimumHeight(theme.px(38))
        self.run_btn.setMinimumWidth(theme.px(170))
        self.run_btn.clicked.connect(self.run)
        bar.addLayout(texts, 1)
        bar.addWidget(self.more_btn)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.undo_btn)
        bar.addWidget(self.run_btn)
        lay.addLayout(bar)

    def _build_empty(self) -> QWidget:
        box = QGroupBox()
        v = QVBoxLayout(box)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(theme.SP['md'])
        v.addStretch(1)
        ic = QLabel()
        icons.bind(ic, "rename", 44, "accent_text")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("Kéo thả thư mục hoặc file ảnh / video vào đây")
        title.setObjectName("h2")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        hint = w.muted("Hoặc bấm Thêm thư mục. Bảng hiện tên mới của từng file trước khi đổi — chưa đổi gì cho tới khi "
                       "bấm Đổi tên.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for x in (ic, title, hint):
            v.addWidget(x)
        v.addStretch(1)
        return box

    def _section(self, lay: QVBoxLayout, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("fieldLabel")
        lay.addSpacing(theme.SP['md'])
        lay.addWidget(lab)
        return lab

    def _build_card(self) -> QWidget:
        card = QGroupBox("Cách đặt tên")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 30, 14, 14)
        v.setSpacing(theme.SP['xs'])

        self._section(v, "Cách đánh số")
        self.mode_box = Segmented(MODES, "scene", MODE_TIPS)
        self.mode_box.currentIndexChanged.connect(self._mode_changed)
        v.addWidget(self.mode_box)
        self.example_label = w.muted("")  # ví dụ lấy từ file thật đầu tiên
        self.example_label.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.example_label)
        self.gap_label = w.muted("")  # Theo cảnh: số cảnh có chỗ hở → các cảnh sau bị dồn số
        self.gap_label.setTextFormat(Qt.TextFormat.PlainText)
        theme.tag(self.gap_label, tone="warn")
        self.gap_label.hide()
        v.addWidget(self.gap_label)

        self._section(v, "Mẫu tên")
        self.template_edit = QLineEdit()
        self.template_edit.setPlaceholderText(DEFAULT_TEMPLATE)
        self.template_edit.setToolTip("Tên mới của mỗi file, không cần đuôi file (đuôi giữ nguyên). Bấm các nút bên "
                                      "dưới để chèn. Ví dụ Canh_{số} → Canh_01, Canh_02…")
        self.template_edit.textChanged.connect(self._template_changed)
        v.addWidget(self.template_edit)
        ins = QHBoxLayout()
        ins.setSpacing(theme.SP['xs'])
        self.insert_btns: dict[str, QPushButton] = {}
        for var, label, tip in INSERTS:
            b = QPushButton(label)
            theme.tag(b, variant="ghost")
            b.setToolTip(f"Chèn {var}: {tip}")
            b.clicked.connect(lambda _=False, x=var: self._insert(x))
            ins.addWidget(b)
            self.insert_btns[var] = b
        reset = QPushButton("Mặc định")
        theme.tag(reset, variant="ghost")
        reset.setToolTip(f"Đặt lại mẫu {DEFAULT_TEMPLATE}: 5_TakeA → 01_TakeA (vẫn giữ số cảnh ở đầu tên)")
        reset.clicked.connect(lambda: self.template_edit.setText(DEFAULT_TEMPLATE))
        ins.addStretch(1)
        ins.addWidget(reset)
        v.addLayout(ins)
        self.hint_label = w.muted("")  # lỗi mẫu (đỏ) / nhắc tên không có số cảnh (vàng) / cách dùng (mờ)
        self.hint_label.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.hint_label)

        row = QHBoxLayout()
        row.setSpacing(theme.SP['sm'])
        start_lab = QLabel("Bắt đầu từ")
        start_lab.setObjectName("fieldLabel")
        self.start_spin = QSpinBox()
        self.start_spin.setRange(1, START_MAX)
        self.start_spin.setMinimumWidth(theme.px(90))
        self.start_spin.setToolTip("Số đầu tiên. Nhiều thư mục: mỗi thư mục bắt đầu lại từ số này")
        self.start_spin.valueChanged.connect(self._setting_changed)
        row.addWidget(start_lab)
        row.addWidget(self.start_spin)
        row.addStretch(1)
        v.addSpacing(theme.SP['md'])
        v.addLayout(row)

        self._section(v, "Số chữ số")
        self.digits_box = Segmented(DIGITS, 2, DIGIT_TIPS)
        self.digits_box.currentIndexChanged.connect(self._setting_changed)
        v.addWidget(self.digits_box)

        self.no_scene_wrap = QWidget()
        nv = QVBoxLayout(self.no_scene_wrap)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.setSpacing(theme.SP['xs'])
        self.no_scene_label = self._section(nv, "File không có số cảnh")
        self.no_scene_box = Segmented(NO_SCENE, "number", NO_SCENE_TIPS)
        self.no_scene_box.currentIndexChanged.connect(self._setting_changed)
        nv.addWidget(self.no_scene_box)
        v.addWidget(self.no_scene_wrap)
        v.addStretch(1)
        return card

    # ---------- cài đặt ----------
    def _load_settings(self) -> None:
        s = self.settings
        mode = str(s.value("rename/mode", "scene") or "scene")
        self._user_mode = mode if mode in dict(MODES) else "scene"
        self.mode_box.setCurrentIndex(self.mode_box.findData(self._user_mode))
        tpl = s.value("rename/template", DEFAULT_TEMPLATE)
        self.template_edit.setText(str(tpl) if tpl is not None else DEFAULT_TEMPLATE)
        try:
            start = int(float(s.value("rename/start", 1)))
        except (TypeError, ValueError):
            start = 1
        self.start_spin.setValue(max(1, min(START_MAX, start)))
        try:
            digits = int(float(s.value("rename/digits", 2)))
        except (TypeError, ValueError):
            digits = 2
        self.digits_box.setCurrentIndex(max(0, self.digits_box.findData(digits if 1 <= digits <= 4 else 2)))
        ns = str(s.value("rename/no_scene", "number") or "number")
        self.no_scene_box.setCurrentIndex(max(0, self.no_scene_box.findData(ns)))
        self.recursive_chk.setChecked(str(s.value("rename/recursive", False)).lower() in ("true", "1"))
        sort = str(s.value("rename/sort", "scene") or "scene")
        self.sort_box.setCurrentIndex(max(0, self.sort_box.findData(sort)))

    def save(self) -> None:
        """Ghi cách đặt tên người dùng đã chọn. Chế độ do Lọc hình mở sẵn ("Sang Đổi tên") không ghi đè lựa chọn cũ."""
        s = self.settings
        s.setValue("rename/mode", self._user_mode)
        s.setValue("rename/template", self.template_edit.text())
        s.setValue("rename/start", self.start_spin.value())
        s.setValue("rename/digits", self.digits_box.currentData() or 2)
        s.setValue("rename/no_scene", self.no_scene_box.currentData() or "number")
        s.setValue("rename/recursive", self.recursive_chk.isChecked())
        s.setValue("rename/sort", self.sort_box.currentData() or "scene")

    def rule(self) -> RenameRule:
        return RenameRule(mode=self.mode_box.currentData() or "scene", template=self.template_edit.text(),
                          start=self.start_spin.value(), digits=int(self.digits_box.currentData() or 2),
                          no_scene=self.no_scene_box.currentData() or "number")

    def _mode_changed(self, _i: int = 0) -> None:
        if not self._loading:
            self._user_mode = self.mode_box.currentData() or "scene"
            self.settings.setValue("rename/mode", self._user_mode)
        self._replan()

    def _template_changed(self, text: str) -> None:
        if not self._loading:
            self.settings.setValue("rename/template", text)
        self._replan()

    def _setting_changed(self, *_a) -> None:
        if not self._loading:
            self.settings.setValue("rename/start", self.start_spin.value())
            self.settings.setValue("rename/digits", self.digits_box.currentData() or 2)
            self.settings.setValue("rename/no_scene", self.no_scene_box.currentData() or "number")
        self._replan()

    def _sort_changed(self, _i: int = 0) -> None:
        if not self._loading:
            self.settings.setValue("rename/sort", self.sort_box.currentData() or "scene")
            self._rebuild()

    def _insert(self, var: str) -> None:
        self.template_edit.insert(var)
        self.template_edit.setFocus()

    # ---------- danh sách file ----------
    @staticmethod
    def _key(p: Path) -> str:
        return os.path.normcase(os.path.abspath(str(p)))

    def _sort_key(self, p: Path):
        folder = scenes.natural_key(str(p.parent))
        if (self.sort_box.currentData() or "scene") == "scene":
            sc = scenes.scene_of(p.name)
            return folder, sc is None, sc or 0, scenes.natural_key(p.name)
        return folder, scenes.natural_key(p.name)

    def _pick_dir(self) -> None:
        d = w.pick_folder(self, "Chọn thư mục có ảnh / video", str(self.settings.value("rename/last_dir", "") or ""))
        if d:
            self.settings.setValue("rename/last_dir", d)
            self.add_paths([d])

    def _pick_files(self) -> None:
        files = w.pick_files(self, "Chọn ảnh / video", set(scenes.MEDIA_EXTS),
                             str(self.settings.value("rename/last_dir", "") or ""))
        if files:
            self.settings.setValue("rename/last_dir", str(Path(files[0]).parent))
            self.add_paths(files)

    def _recover(self, folder: Path, recursive: bool, done: set[str]) -> int:
        """Trả các file kẹt tên tạm ".ktls_tmp" (app tắt giữa hai bước đổi tên) về tên cũ, ghi nhật ký."""
        dirs = [folder]
        if recursive:
            for root, subs, _files in os.walk(folder):
                subs[:] = [s for s in subs if not s.startswith(".")]
                dirs += [Path(root) / s for s in subs]
        n = 0
        for d in dirs:
            k = self._key(d)
            if k in done:
                continue
            done.add(k)
            res = renamer.recover(d)
            for tmp, dest in res.done:
                self._log(f"Khôi phục {tmp.name} → {dest.name}")
            for text in res.notes + res.errors:
                self._log(text)
                self.notice.emit(text, "warn")
            if not res.notes:  # lượt bị ngắt giữa chừng đã có câu báo riêng
                n += len(res.done)
            if res.done or res.errors:
                self._refresh_undo()
        return n

    def add_paths(self, paths: list[str]) -> None:
        """Thêm thư mục (cả thư mục con khi bật "Cả thư mục con") hoặc file ảnh / video lẻ. Trùng thì bỏ qua."""
        if self._busy:
            return
        recursive = self.recursive_chk.isChecked()
        found: list[Path] = []
        skipped = 0
        recovered = 0
        done: set[str] = set()
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                recovered += self._recover(p, recursive, done)
                found += scenes.scan(p, recursive)
            elif p.is_file() and scenes.is_media(p):
                recovered += self._recover(p.parent, False, done)
                found.append(p)
            elif p.is_file():
                skipped += 1
        if recovered:
            msg = f"Đã khôi phục {recovered} file bị kẹt tên tạm từ lần đổi tên trước"
            self._log(msg)
            self.notice.emit(msg, "warn")
        if skipped:
            self._log(f"Bỏ qua {skipped} file không phải ảnh / video")
        added = self._add(found)
        if paths and not found:
            self.notice.emit("Không thấy file ảnh / video nào để đổi tên", "info")
        elif not added:
            self.notice.emit("Các file này đã có trong danh sách", "info")
        elif skipped:
            self.notice.emit(f"Đã thêm {added} file · bỏ qua {skipped} file không phải ảnh / video", "info")

    def set_files(self, paths: list[Path], mode: str = "scene") -> None:
        """Lọc hình gọi ("Sang Đổi tên"): thay danh sách bằng các file này, mở sẵn cách đánh số `mode`. Không đổi gì
        trên đĩa và không ghi đè cách đánh số người dùng đã nhớ."""
        if self._busy:
            return
        typed = len(self._overrides)
        self._clear()
        if typed:  # không bỏ âm thầm tên người dùng đã gõ
            msg = f"Danh sách cũ (có {typed} tên gõ tay) đã được thay bằng file từ Lọc hình"
            self._log(msg)
            self.notice.emit(msg, "warn")
        if mode in dict(MODES):
            self._loading = True
            self.mode_box.setCurrentIndex(self.mode_box.findData(mode))
            self._loading = False
        done: set[str] = set()
        recovered = sum(self._recover(folder, False, done) for folder in {Path(p).parent for p in paths})
        if recovered:
            self.notice.emit(f"Đã khôi phục {recovered} file bị kẹt tên tạm từ lần đổi tên trước", "warn")
        self._add([Path(p) for p in paths if Path(p).is_file()])
        self._replan()

    def _add(self, found: list[Path]) -> int:
        new = []
        for p in found:
            k = self._key(p)
            if k not in self._keys:
                self._keys.add(k)
                new.append(p)
        self._files += new
        self._enabled.update(new)
        if new:
            self._rebuild()
        return len(new)

    def _clear(self) -> None:
        self._files, self._keys, self._enabled, self._overrides = [], set(), set(), {}
        self._rebuild()

    def clear_list(self) -> None:
        if not self._busy:
            self._clear()

    def remove_selected(self) -> None:
        if self._busy:
            return
        gone = {Path(it.data(0, PATH_ROLE)) for it in self.table.selectedItems()}
        if not gone:
            return
        self._files = [p for p in self._files if p not in gone]
        self._keys = {self._key(p) for p in self._files}
        self._enabled -= gone
        for p in gone:
            self._overrides.pop(p, None)
        self._rebuild()

    def _rebuild(self) -> None:
        """Dựng lại các dòng (khi danh sách / cách xếp đổi), rồi tính tên mới."""
        self._files.sort(key=self._sort_key)
        self._loading = True
        self.table.setUpdatesEnabled(False)
        try:
            self.table.clear()
            self._items = {}
            items = []
            for p in self._files:
                it = QTreeWidgetItem([p.name, "", p.parent.name or str(p.parent)])
                it.setData(0, PATH_ROLE, str(p))
                it.setToolTip(0, str(p))
                it.setToolTip(2, str(p.parent))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
                it.setCheckState(0, Qt.CheckState.Checked if p in self._enabled else Qt.CheckState.Unchecked)
                self._items[p] = it
                items.append(it)
            self.table.addTopLevelItems(items)
        finally:
            self.table.setUpdatesEnabled(True)
            self._loading = False
        folders = {self._key(p.parent) for p in self._files}
        self.table.setColumnHidden(2, len(folders) <= 1)
        self.list_stack.setCurrentIndex(1 if self._files else 0)
        n_dirs = len(folders)
        self.list_label.setText(f"{len(self._files)} file" + (f" · {n_dirs} thư mục" if n_dirs > 1 else "")
                                if self._files else "")
        self._replan()

    def _item_changed(self, item: QTreeWidgetItem, col: int) -> None:
        if self._loading or col != 0:
            return
        p = Path(item.data(0, PATH_ROLE))
        if item.checkState(0) == Qt.CheckState.Checked:
            self._enabled.add(p)
        else:
            self._enabled.discard(p)
        self._replan()

    def _toggle_all(self, *_a) -> None:
        on = len(self._enabled) < len(self._files)  # chưa tick hết → tick hết; đã tick hết → bỏ hết
        self._enabled = set(self._files) if on else set()
        self._loading = True
        for p, it in self._items.items():
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._loading = False
        self._replan()

    # ---------- tên gõ tay ----------
    def _double_clicked(self, item: QTreeWidgetItem, col: int) -> None:
        if col == 1 and not self._busy:
            self.table.editItem(item, 1)

    def _row_of(self, p: Path) -> Row | None:
        return next((r for r in self._rows if r.path == p), None)

    def edit_stem(self, p: Path) -> str:
        """Chữ sẵn trong ô gõ tay: tên gõ tay cũ, không thì tên mới đang hiện (không đuôi file)."""
        if p in self._overrides:
            return self._overrides[p]
        r = self._row_of(p)
        name = r.new_name if r is not None and r.status not in ("off",) else p.name
        return _stem_of(name, p.suffix)

    def set_override(self, p: Path, text: str) -> None:
        stem = _stem_of(text.strip(), p.suffix)
        if not stem:
            self._overrides.pop(p, None)
        elif p not in self._overrides and stem == self.edit_stem(p):
            return  # mở ô rồi Enter, không sửa gì: vẫn theo mẫu
        else:
            self._overrides[p] = stem
            if p not in self._enabled:  # gõ tên cho file đang bỏ tick: tick lại
                self._enabled.add(p)
                it = self._items.get(p)
                if it is not None:
                    self._loading = True
                    it.setCheckState(0, Qt.CheckState.Checked)
                    self._loading = False
        self._replan()

    def clear_overrides(self, everything: bool = False) -> None:
        picked = {Path(it.data(0, PATH_ROLE)) for it in self.table.selectedItems()} & set(self._overrides)
        for p in (list(self._overrides) if everything or not picked else picked):
            self._overrides.pop(p, None)
        self._replan()

    # ---------- tên mới ----------
    def rows(self) -> list[Row]:
        return list(self._rows)

    def _replan(self) -> None:
        if self._loading:
            return
        self._rows = renamer.plan(self._files, self.rule(), self._enabled, self._overrides)
        self._paint()
        self._update_texts()

    def _paint(self) -> None:
        terr = renamer.template_error(self.template_edit.text())
        self._loading = True
        try:
            for r in self._rows:
                it = self._items.get(r.path)
                if it is None:
                    continue
                if r.status == "off":
                    text, tip = "giữ nguyên (không tick)", "Bỏ tick: file giữ nguyên tên, không chiếm số"
                elif r.status == "same":
                    text, tip = "giữ nguyên", "Tên mới trùng tên hiện tại: không đổi"
                elif r.status == "rename":
                    text, tip = r.new_name, r.new_name
                elif r.status == "invalid" and terr and r.reason == terr:  # mẫu lỗi: không lặp lại tên cũ
                    text, tip = f"chưa đặt được · {terr}", f"{terr} — sửa mẫu tên bên phải"
                else:
                    text, tip = f"{r.new_name} · {r.reason}", f"{r.new_name}\n{r.reason}"
                if r.path in self._overrides:
                    text, tip = EDIT_MARK + text, tip + "\n(tên gõ tay — nháy đúp để sửa, để trống = theo mẫu)"
                it.setText(1, text)
                it.setToolTip(1, tip)
                it.setForeground(1, theme.qcolor(TONE.get(r.status, "text")))
                it.setForeground(0, theme.qcolor("text_muted" if r.status == "off" else "text"))
        finally:
            self._loading = False

    def _update_texts(self) -> None:
        will, conflicts, errors = renamer.summary(self._rows)
        n = len(self._files)
        on = len(self._enabled & set(self._files))
        self._loading = True
        self.all_chk.setCheckState(Qt.CheckState.Checked if n and on == n else
                                   Qt.CheckState.Unchecked if not on else Qt.CheckState.PartiallyChecked)
        self.all_chk.setEnabled(bool(n))
        self._loading = False
        if not n:
            self.summary_label.setText("Chưa có file nào")
        else:
            parts = [f"{will} file sẽ đổi"]
            if conflicts:
                parts.append(f"{conflicts} trùng tên")
            if errors:
                parts.append(f"{errors} lỗi")
            self.summary_label.setText(" · ".join(parts))
        self.clear_override_btn.setVisible(bool(self._overrides))

        terr = renamer.template_error(self.template_edit.text())
        if not n:
            reason, tone = "Thêm thư mục hoặc file ảnh / video trước", ""
        elif terr:
            reason, tone = f"{terr} — vd {DEFAULT_TEMPLATE}", "danger"
        elif errors:
            reason, tone = (f"{errors} file có tên không dùng được (chữ đỏ trong bảng) — sửa tên hoặc bỏ tick các "
                            "dòng đó"), "danger"
        elif not will:
            reason, tone = "Tên các file đã đúng mẫu — không có gì để đổi", ""
        else:
            reason, tone = "", ""
        ok = bool(will) and not errors and not terr and not self._busy
        self.run_btn.setEnabled(ok)
        self.run_btn.setText(f"Đổi tên {will} file" if will else "Đổi tên")
        self.run_btn.setToolTip(reason if reason else f"Đổi tên {will} file theo bảng. Hỏi lại trước khi đổi; đổi "
                                                      "xong hoàn tác được (Ctrl+Z)")
        self.run_note.setText(reason)
        self.run_note.setVisible(bool(reason))
        theme.tag(self.run_note, tone=tone)

        if terr:
            self.hint_label.setText(f"{terr}. Bấm [số] để chèn số mới.")
            theme.tag(self.hint_label, tone="danger")
        elif scenes.scene_of(_sample_name(self.template_edit.text()) + ".png") is None:
            self.hint_label.setText(SCENE_WARN)
            theme.tag(self.hint_label, tone="warn")
        else:
            self.hint_label.setText(VARS_HELP)
            theme.tag(self.hint_label, tone="")

        mode = self.mode_box.currentData() or "scene"
        self.example_label.setText(f"{MODE_LEAD[mode]} Ví dụ: {self._example(mode)}")
        loose = sum(1 for p in self._files if scenes.scene_of(p.name) is None)
        self.no_scene_wrap.setVisible(mode == "scene" and loose > 0)
        self.no_scene_label.setText(f"File không có số cảnh ({loose} file)")
        gap = self._gap_text() if mode == "scene" else ""
        self.gap_label.setText(gap)
        self.gap_label.setVisible(bool(gap))

    def gap_hint(self) -> str:
        return self.gap_label.text() if self.gap_label.isVisibleTo(self) else ""

    def _gap_text(self) -> str:
        """Theo cảnh: số cảnh của các file được chọn có chỗ hở (vd 1, 2, 4) thì cảnh sau chỗ hở bị dồn số (4 → 03).
        Chỉ nói chỗ hở đầu tiên; không có chỗ hở thì "". Mỗi thư mục đánh số riêng."""
        by_dir: dict[str, set[int]] = {}
        for p in self._files:
            if p not in self._enabled:
                continue
            sc = scenes.scene_of(p.name)
            if sc is not None:
                by_dir.setdefault(self._key(p.parent), set()).add(sc)
        start, digits = self.start_spin.value(), int(self.digits_box.currentData() or 2)
        for nums in by_dir.values():
            order = sorted(nums)
            for k in range(1, len(order)):
                a, b = order[k - 1], order[k]
                if b > a + 1:
                    gap = f"Cảnh {a + 1}" if b == a + 2 else f"Cảnh {a + 1}–{b - 1}"
                    new = f"{start + k:0{digits}d}"
                    return (f"{gap} không có file được chọn — cảnh {b} sẽ thành {new} (muốn giữ đúng số cảnh: đặt "
                            "Bắt đầu từ = số cảnh đầu và đánh số tay)")
        return ""

    def _example(self, mode: str) -> str:
        """"5_TakeA, 5_TakeB → 01_TakeA, 01_TakeB" từ file thật đầu tiên (theo cảnh: hai file cùng cảnh nếu có)."""
        if renamer.template_error(self.template_edit.text()):
            return MODE_SAMPLE[mode]
        # file thật đầu tiên sẽ đổi theo mẫu (không tính tên gõ tay); chưa có thì file giữ nguyên tên
        live = [r for r in self._rows if r.status in ("rename", "conflict") and r.path not in self._overrides] \
            or [r for r in self._rows if r.status == "same" and r.path not in self._overrides]
        pick = live[:2]
        if mode == "scene":
            first = next((r for r in live if scenes.scene_of(r.path.name) is not None), None)
            if first is not None:
                sc = scenes.scene_of(first.path.name)
                pick = [r for r in live if r.path.parent == first.path.parent
                        and scenes.scene_of(r.path.name) == sc][:2]
        if not pick:
            return MODE_SAMPLE[mode]
        old = ", ".join(r.path.stem for r in pick)
        new = ", ".join(_stem_of(r.new_name, r.path.suffix) for r in pick)
        return f"{old} → {new}"

    # ---------- chạy / hoàn tác ----------
    def is_busy(self) -> bool:
        return self._busy

    def _set_busy(self, on: bool) -> None:
        self._busy = on
        for b in (self.add_btn, self.add_dir_btn, self.undo_btn, self.more_btn):
            b.setEnabled(not on)
        self.busyChanged.emit(on)
        if not on:
            self._refresh_undo()
            self._update_texts()
        else:
            self.run_btn.setEnabled(False)

    def run(self) -> None:
        """Đổi tên các dòng "đổi" / "trùng" theo bảng, sau khi hỏi lại một lần."""
        if self._busy:
            return
        self._drop_missing()
        self._replan()  # đọc lại thư mục ngay trước khi chạy (file khác có thể vừa chiếm tên)
        will, _c, errors = renamer.summary(self._rows)
        if not will or errors or renamer.template_error(self.template_edit.text()):
            self.notice.emit(self.run_note.text() or "Không có file nào cần đổi tên", "info")
            return
        todo = [r for r in self._rows if r.status in ("rename", "conflict")]
        folders: list[Path] = []
        for r in todo:
            if r.path.parent not in folders:
                folders.append(r.path.parent)
        progress = [f for f in folders if (f / culling.PROGRESS_FILE).exists()]
        if not confirm_rename(self, self._rows, progress):
            return
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = renamer.apply(self._rows, renamer.journal_path())
        finally:
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
        self._announce(res)  # trước khi dựng lại bảng: ngăn hoàn tác của Lọc hình bỏ ngay cả khi bước sau lỗi
        self._after(res, "Đã đổi tên")

    def _undo_key(self) -> None:
        """Ctrl+Z trên trang: Hoàn tác lần đổi tên trước (có hỏi lại). Đang gõ chữ / số thì là hoàn tác chữ của ô đó."""
        if not self.isVisible():
            return
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit)) and not \
                (isinstance(fw, QPlainTextEdit) and fw.isReadOnly()):
            return
        self.undo()

    def undo(self) -> None:
        if self._busy:
            return
        journal = renamer.journal_path()
        batch = renamer.last_batch(journal)
        if not batch:
            self.notice.emit("Chưa có lượt đổi tên nào để hoàn tác", "info")
            return
        n, when, where = self._batch_info(batch)
        text = f"Trả {n} file{where} về tên cũ?" + (f"\n(lần đổi tên lúc {when})" if when else "")
        lost = self._progress_dirs(batch)
        if lost:
            text += ("\n\nTiến độ lọc ở Lọc hình của thư mục " + ", ".join(f"“{d.name}”" for d in lost)
                     + " sẽ bị xoá vì số cảnh đổi (file không bị đụng).")
        if QMessageBox.question(self, "Hoàn tác đổi tên", text) != QMessageBox.StandardButton.Yes:
            return
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = renamer.undo_last(journal)
        finally:
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
        self._announce(res)  # trước khi dựng lại bảng: ngăn hoàn tác của Lọc hình bỏ ngay cả khi bước sau lỗi
        self._after(res, "Đã trả về tên cũ")

    def _announce(self, res) -> None:
        """Báo các thư mục vừa có file đổi tên (Lọc hình bỏ các bước hoàn tác mang tên cũ)."""
        folders = {Path(p).parent for pair in res.done for p in pair}
        if folders:
            self.renamed.emit(folders)

    @staticmethod
    def _batch_info(batch: dict) -> tuple[int, str, str]:
        pairs = batch.get("pairs") or []
        where = ""
        try:
            dirs = {Path(p[1]).parent.name for p in pairs}
            if len(dirs) == 1:
                where = f" ở thư mục “{next(iter(dirs))}”"
        except (TypeError, IndexError):
            pass
        return len(pairs), _when(str(batch.get("time", ""))), where

    @staticmethod
    def _progress_dirs(batch: dict) -> list[Path]:
        """Các thư mục của lượt đổi tên đang có tiến độ lọc (hoàn tác sẽ xoá)."""
        dirs: dict[Path, None] = {}
        for pair in batch.get("pairs") or []:
            try:
                dirs[Path(pair[1]).parent] = None
            except (TypeError, IndexError):
                pass
        return [d for d in dirs if (d / culling.PROGRESS_FILE).exists()]

    def _after(self, res, verb: str) -> None:
        """Sau khi đổi / hoàn tác: bảng mang tên mới (quét lại), lỗi từng file vào nhật ký, báo kết quả."""
        moved = {self._key(old): new for old, new in res.done}
        fixed: dict[str, Path] = {}  # file kẹt tên tạm → tên đã khôi phục
        swept: set[str] = set()
        files: list[Path] = []
        seen: set[str] = set()
        # tick và tên gõ tay dựng mới từ bản cũ: tên mới của file này có thể là tên cũ của file kia
        enabled: set[Path] = set()
        overrides: dict[Path, str] = {}
        for p in self._files:
            new = moved.get(self._key(p))
            was_on = p in self._enabled
            typed = self._overrides.get(p) if new is None else None  # đã đổi tên: tên gõ tay dùng xong
            if new is not None:
                if new.name.endswith(renamer.TMP_SUFFIX):  # không bao giờ hiện dòng ".ktls_tmp": khôi phục ngay
                    new = self._unstick(new, fixed, swept)
                    if new is None:
                        continue
                p = new
            k = self._key(p)
            if k not in seen:
                seen.add(k)
                files.append(p)
                if was_on:
                    enabled.add(p)
                if typed is not None:
                    overrides[p] = typed
        self._files, self._enabled, self._overrides = files, enabled, overrides
        self._keys = {self._key(p) for p in files}
        self._drop_missing(rebuild=False)
        self._rebuild()
        stamp = datetime.now().strftime("%H:%M")
        n = len(res.done)
        for e in res.errors + res.notes:
            self._log(e)
        msg = f"{verb} {n} file" + (f" · {len(res.errors)} lỗi (xem nhật ký)" if res.errors else "")
        if not n and res.errors:  # không đổi được file nào: nói thẳng lý do
            msg = res.errors[0] + (f" · và {len(res.errors) - 1} lỗi khác (xem nhật ký)" if len(res.errors) > 1 else "")
        self._log(f"{stamp}  {msg}")
        self.result_label.setText(msg)
        theme.tag(self.result_label, tone="warn" if res.errors else "success")
        self.notice.emit(msg + (" — Ctrl+Z để hoàn tác" if n and verb == "Đã đổi tên" else ""),
                         "warn" if res.errors else "ok")
        self._refresh_undo()

    def _unstick(self, tmp: Path, fixed: dict[str, Path], swept: set[str]) -> Path | None:
        """File lõi báo còn kẹt ở tên tạm: khôi phục cả thư mục (một lần), trả tên đã khôi phục. Không được thì None
        (bỏ dòng khỏi danh sách, ghi nhật ký)."""
        d = self._key(tmp.parent)
        if d not in swept:
            swept.add(d)
            for t, dest in renamer.recover_leftovers(tmp.parent):
                self._log(f"Khôi phục {t.name} → {dest.name}")
                fixed[self._key(t)] = dest
        dest = fixed.get(self._key(tmp))
        if dest is None:
            self._log(f"{tmp.name}: vẫn đang tên tạm — bỏ khỏi danh sách; mở lại thư mục sau để app tự khôi phục")
        return dest

    def _drop_missing(self, rebuild: bool = True) -> None:
        """File đã bị xoá / đổi tên ở chỗ khác: bỏ khỏi danh sách (ghi nhật ký)."""
        gone = [p for p in self._files if not p.exists()]
        if not gone:
            return
        for p in gone:
            self._log(f"{p.name} không còn — bỏ khỏi danh sách")
            self._enabled.discard(p)
            self._overrides.pop(p, None)
        gone_set = set(gone)
        self._files = [p for p in self._files if p not in gone_set]
        self._keys = {self._key(p) for p in self._files}
        if rebuild:
            self._rebuild()

    def _refresh_undo(self) -> None:
        batch = renamer.last_batch(renamer.journal_path())
        if not batch:
            self.undo_btn.setText("Hoàn tác")
            self.undo_btn.setToolTip("Chưa có lượt đổi tên nào để hoàn tác")
            self.undo_btn.setEnabled(False)
            return
        n, when, where = self._batch_info(batch)
        self.undo_btn.setText(f"Hoàn tác ({n} file" + (f" · {when})" if when else ")"))
        self.undo_btn.setToolTip(f"Hoàn tác lần đổi tên trước (Ctrl+Z): trả {n} file{where} về tên cũ"
                                 + (f" — lần đổi lúc {when}" if when else "") + ". Hỏi lại trước khi trả.")
        self.undo_btn.setEnabled(not self._busy)

    def _log(self, text: str) -> None:
        self.log.appendPlainText(text)

    # ---------- chuột phải, mở thư mục, kéo thả ----------
    def _open_dir(self) -> None:
        sel = self.table.selectedItems()
        path = Path(sel[0].data(0, PATH_ROLE)) if sel else (self._files[0] if self._files else None)
        if path is None:
            self.notice.emit("Chưa có thư mục nào — thêm thư mục trước", "info")
            return
        if path.exists():
            w.reveal_in_explorer(str(path))
        else:
            w.open_with_default_app(str(path.parent))

    def _menu(self, pos) -> None:
        it = self.table.itemAt(pos)
        if it is None:
            return
        p = Path(it.data(0, PATH_ROLE))
        m = QMenu(self)
        m.addAction("Gõ tên mới cho file này…", lambda: self.table.editItem(it, 1)).setEnabled(not self._busy)
        if p in self._overrides:
            m.addAction("Bỏ tên gõ tay", lambda: (self._overrides.pop(p, None), self._replan()))
        m.addAction("Bỏ khỏi danh sách (Del)", self.remove_selected).setEnabled(not self._busy)
        m.addSeparator()
        m.addAction("Mở file", lambda: w.open_with_default_app(str(p)))
        m.addAction("Mở thư mục chứa file", lambda: w.reveal_in_explorer(str(p)))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls() and not self._busy:
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # ---------- cửa sổ chính ----------
    def shown(self) -> None:
        """Mở lại trang: file có thể đã đổi ở ngoài → đọc lại (trùng tên, file mất), cập nhật nút Hoàn tác."""
        if self._busy:
            return
        self._drop_missing()
        self._replan()
        self._refresh_undo()

    def _side_need(self) -> int:
        return max(theme.px(340), self.side_card.minimumSizeHint().width()
                   + self.side_scroll.verticalScrollBar().sizeHint().width() + 4)

    def adapt(self, width: int, height: int = 0) -> None:
        """Rộng: cách đặt tên là cột bên phải. Hẹp: xếp xuống dưới danh sách."""
        narrow = width < max(theme.px(900), theme.px(420) + self._side_need() + theme.SP['lg'])
        if narrow:
            self.body.setDirection(QBoxLayout.Direction.TopToBottom)
            self.side_scroll.setMinimumWidth(0)
            self.side_scroll.setMaximumWidth(16777215)
            self.side_scroll.setMinimumHeight(self.side_card.sizeHint().height())
        else:
            self.body.setDirection(QBoxLayout.Direction.LeftToRight)
            self.side_scroll.setMinimumHeight(0)
            self.side_scroll.setFixedWidth(self._side_need())

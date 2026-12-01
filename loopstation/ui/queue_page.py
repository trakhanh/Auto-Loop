"""Trang Hàng đợi: các video chờ xuất lần lượt (ví dụ chạy qua đêm).

Trước đây nằm cuối trang Xuất, Sửa / Đổi tên / Chạy lại chỉ có qua chuột phải, F2, nhấp đúp. Giờ là trang riêng, mọi
việc có nút hiện sẵn trên hàng công cụ (sáng / mờ theo dòng đang chọn, nút mờ có chú thích nói lý do); chuột phải, F2,
nhấp đúp vẫn dùng được."""
from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMenu, QProgressBar, QPushButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import encoders
from ..core.render_queue import KIND_LABELS, STATUS_LABELS, QueueItem, eta_text
from . import icons, theme
from . import widgets as w

# khoá → (nhãn, biểu tượng, chú thích khi bấm được)
ACTIONS = {
    "edit": ("Sửa mục", "edit", "Mở lại mục ở trang Video để chỉnh, rồi bấm “Cập nhật …” ở trang Xuất "
                                "(nhấp đúp vào mục cũng được)"),
    "rename": ("Đổi tên", "edit", "Đổi tên mục (= tên file sẽ xuất). Phím tắt F2"),
    "requeue": ("Chạy lại", "repeat", "Đặt các mục lỗi / đã huỷ đang chọn về Đang chờ để xuất lại"),
    "open": ("Mở thư mục", "folder", "Mở thư mục lưu của mục đang chọn"),
    "up": ("Lên", "up", "Đưa mục đang chọn lên trên (xuất sớm hơn)"),
    "down": ("Xuống", "down", "Đưa mục đang chọn xuống dưới (xuất sau)"),
    "remove": ("Xoá", "trash", "Xoá các mục đang chọn khỏi hàng đợi (không xoá file đã xuất)"),
    "batch": ("Xuất hàng loạt…", "folder", "Mỗi thư mục con = một video: tự dựng theo mẫu rồi thêm cả loạt vào "
                                          "hàng đợi"),
}
NO_PICK = "Chọn một mục trong bảng trước"
AGAIN = ("error", "cancelled")  # "Chạy lại" chỉ cho mục lỗi / đã huỷ — mục đã xong không xuất đè file đã giao


def can_requeue(it: QueueItem) -> bool:
    return it.status in AGAIN


class QueuePage(QWidget):
    runRequested = Signal()  # "Chạy hàng đợi"
    edited = Signal()  # xoá / đổi thứ tự / chạy lại mục: main_window lưu hàng đợi
    pauseRequested = Signal()  # "Tạm dừng sau video này" / bỏ tạm dừng
    editRequested = Signal(int)  # "Sửa mục": mở lại mục ở trang Video để chỉnh rồi cập nhật
    renameRequested = Signal(int)  # "Đổi tên" (F2): đổi tên mục = tên file xuất
    batchRequested = Signal()  # "Xuất hàng loạt…" từ thư mục
    stopRequested = Signal()  # "Dừng ngay": cùng đường với "Huỷ xuất" ở trang Xuất
    logRequested = Signal()  # "Xem nhật ký": nhật ký nằm ở trang Xuất
    addHereRequested = Signal()  # màn hình trống: sang trang Xuất để thêm dự án đang làm
    countChanged = Signal(int)  # số mục đang chờ (thanh bên "Hàng đợi (N)", chân trang Xuất)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[QueueItem] = []
        self._editing: QueueItem | None = None
        self._running = False
        self._eta_ratio = 0.0
        self._iconly = False

        self.q_eta = QLabel("")  # "Còn 3 video · ~25 phút · xong khoảng 23:40"
        self.q_eta.setObjectName("queueDetail")
        self.q_eta.setWordWrap(True)
        self.q_eta.setVisible(False)

        # ----- hàng công cụ: việc nào cũng có nút hiện sẵn -----
        self.action_btns: dict[str, QPushButton] = {}
        bar = QHBoxLayout()
        bar.setSpacing(theme.SP['sm'])
        for key, (text, ic_name, tip) in ACTIONS.items():
            b = QPushButton(text)
            b.setObjectName("pill" if key in ("edit", "batch") else "ghost")
            b.setIcon(icons.icon(ic_name, 14))
            b.setIconSize(QSize(14, 14))
            b.setProperty("full_text", text)
            b.setToolTip(tip)
            self.action_btns[key] = b
            if key == "remove":
                bar.addStretch(1)
            if key in ("up", "batch"):
                bar.addSpacing(theme.SP['md'])
            bar.addWidget(b)
        a = self.action_btns
        a["edit"].clicked.connect(self._edit_selected)
        a["rename"].clicked.connect(self._rename_selected)
        a["requeue"].clicked.connect(lambda: self._requeue([self.items[r] for r in self._selected_rows()
                                                            if can_requeue(self.items[r])]))
        a["open"].clicked.connect(self._open_selected_folder)
        a["up"].clicked.connect(lambda: self._move(-1))
        a["down"].clicked.connect(lambda: self._move(1))
        a["remove"].clicked.connect(self._remove_selected)
        a["batch"].clicked.connect(lambda: self.batchRequested.emit())
        self.toolbar = QWidget()
        self.toolbar.setLayout(bar)
        bar.setContentsMargins(0, 0, 0, 0)

        # ----- bảng mục: mỗi dòng = một file sẽ xuất -----
        self.queue = w.PlaceholderTree("Hàng đợi đang trống")
        self.queue.setHeaderLabels(["#", "Tên file", "Nội dung", "Trạng thái"])
        self.queue.setRootIsDecorated(False)
        self.queue.setAlternatingRowColors(True)
        self.queue.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        qh = self.queue.header()
        qh.setStretchLastSection(False)
        qh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.queue.setColumnWidth(0, 30)
        self.queue.setColumnWidth(1, 220)
        qh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)  # "Đang chờ · ~5 phút" đủ chữ
        self.queue.itemSelectionChanged.connect(self._on_selection)
        self.queue.setIconSize(QSize(w.ThumbLoader.W * 3 // 4, w.ThumbLoader.H * 3 // 4))
        self._q_thumbs = w.ThumbIcons(self)  # ảnh clip đầu của mỗi video trong hàng đợi
        self.queue.itemDoubleClicked.connect(lambda *_: self._edit_selected())
        self.queue.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue.customContextMenuRequested.connect(self._queue_menu)
        self.queue.setMinimumHeight(140)
        QShortcut(QKeySequence(Qt.Key.Key_F2), self.queue, self._rename_selected,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

        # chi tiết mục đang chọn: video trong hàng đợi có gì, lưu ở đâu
        self.q_detail = QLabel()
        self.q_detail.setObjectName("queueDetail")
        self.q_detail.setWordWrap(True)
        self.q_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.q_detail_box = QFrame()
        self.q_detail_box.setObjectName("presetCard")
        db = QHBoxLayout(self.q_detail_box)
        db.setContentsMargins(10, 8, 10, 8)
        db.addWidget(self.q_detail, 1)

        # ----- chạy / tạm dừng / dọn -----
        self.queue_run_btn = QPushButton("Chạy hàng đợi")
        self.queue_run_btn.setObjectName("primary")
        self.queue_run_btn.setIcon(icons.icon("play", 14, "text_on_accent"))
        self.queue_run_btn.setIconSize(QSize(14, 14))
        self.queue_run_btn.setMinimumHeight(38)
        self.queue_run_btn.setEnabled(False)
        self.queue_run_btn.setToolTip("Xuất lần lượt các mục đang chờ, từ trên xuống")
        self.queue_run_btn.clicked.connect(lambda: self.runRequested.emit())
        self.pause_btn = QPushButton("Tạm dừng sau video này")
        self.pause_btn.setObjectName("pill")
        self.pause_btn.setIcon(icons.icon("pause", 13))
        self.pause_btn.setToolTip("Xong video đang chạy thì dừng (không bỏ dở). Bấm Chạy hàng đợi để chạy tiếp.")
        self.pause_btn.clicked.connect(lambda: self.pauseRequested.emit())
        self.pause_btn.setVisible(False)
        self.clean_btn = QPushButton("Dọn mục đã xong")
        self.clean_btn.setObjectName("ghost")
        self.clean_btn.setIcon(icons.icon("check", 13))
        self.clean_btn.setIconSize(QSize(13, 13))
        self.clean_btn.setToolTip("Bỏ các mục đã xuất xong / lỗi / đã huỷ khỏi hàng đợi")
        self.clean_btn.clicked.connect(self._remove_finished)
        run_row = QHBoxLayout()
        run_row.setSpacing(theme.SP['md'])
        run_row.addWidget(self.queue_run_btn)
        run_row.addWidget(self.pause_btn)
        run_row.addStretch(1)
        run_row.addWidget(self.clean_btn)
        self.run_bar = QWidget()
        self.run_bar.setLayout(run_row)
        run_row.setContentsMargins(0, 0, 0, 0)

        # ----- tiến trình khi chạy hàng đợi: thanh nhỏ + trạng thái + Dừng ngay; nhật ký vẫn ở trang Xuất -----
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("%p%")
        self.progress.setFixedHeight(18)
        self.status = w.ElidedLabel("")
        self.status.setObjectName("muted")
        self.stop_btn = QPushButton("Dừng ngay")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setIcon(icons.icon("stop", 13, "danger_text"))
        self.stop_btn.setIconSize(QSize(13, 13))
        self.stop_btn.setToolTip("Dừng mục đang xuất và dừng cả hàng đợi (như “Huỷ xuất” ở trang Xuất). "
                                 "Muốn dừng êm: Tạm dừng sau video này.")
        self.stop_btn.clicked.connect(lambda: self.stopRequested.emit())
        self.stop_btn.setVisible(False)
        self.log_btn = QPushButton("Xem nhật ký")
        self.log_btn.setObjectName("ghost")
        self.log_btn.setIcon(icons.icon("terminal", 13))
        self.log_btn.setIconSize(QSize(13, 13))
        self.log_btn.setToolTip("Nhật ký xử lý (FFmpeg) nằm ở trang Xuất")
        self.log_btn.clicked.connect(lambda: self.logRequested.emit())
        pr = QHBoxLayout()
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(theme.SP['md'])
        pr.addWidget(self.progress, 2)
        pr.addWidget(self.status, 3)
        pr.addWidget(self.log_btn)
        pr.addWidget(self.stop_btn)
        self.prog_row = QWidget()
        self.prog_row.setLayout(pr)
        self.prog_row.setVisible(False)
        self._queue_run = False  # đang chạy hàng đợi (không phải xuất lẻ)

        # ----- màn hình trống: lời mời + hai nút -----
        self.empty_card = QWidget()
        ev = QVBoxLayout(self.empty_card)
        ev.setContentsMargins(0, 40, 0, 32)
        ev.setSpacing(10)
        tile = QLabel()
        tile.setObjectName("homeBadge")
        tile.setProperty("tone", "accent")
        icons.bind(tile, "queue", 22, "accent_text")
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setFixedSize(48, 48)
        self.empty_title = QLabel("Hàng đợi đang trống")
        self.empty_title.setObjectName("h2")
        self.empty_text = QLabel("Thêm dự án đang làm ở trang Xuất, hoặc Xuất hàng loạt từ thư mục.")
        self.empty_text.setObjectName("muted")  # câu ngắn, một dòng (xuống dòng trong khung căn giữa bị cắt chữ)
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_export_btn = QPushButton("Sang trang Xuất")
        self.empty_export_btn.setObjectName("primary")
        self.empty_export_btn.setIcon(icons.icon("export", 15, "text_on_accent"))
        self.empty_export_btn.setIconSize(QSize(15, 15))
        self.empty_export_btn.setToolTip("Ở trang Xuất bấm “Thêm vào hàng đợi” để xếp dự án đang làm")
        self.empty_export_btn.clicked.connect(lambda: self.addHereRequested.emit())
        self.empty_batch_btn = QPushButton("Xuất hàng loạt…")
        self.empty_batch_btn.setIcon(icons.icon("folder", 15))
        self.empty_batch_btn.setIconSize(QSize(15, 15))
        self.empty_batch_btn.setToolTip(ACTIONS["batch"][2])
        self.empty_batch_btn.clicked.connect(lambda: self.batchRequested.emit())
        btns = QHBoxLayout()
        btns.setSpacing(theme.SP['md'])
        btns.addStretch(1)
        btns.addWidget(self.empty_export_btn)
        btns.addWidget(self.empty_batch_btn)
        btns.addStretch(1)
        for wd in (tile, self.empty_title, self.empty_text):
            ev.addWidget(wd, 0, Qt.AlignmentFlag.AlignHCenter)
        ev.addSpacing(6)
        ev.addLayout(btns)
        ev.addStretch(1)

        g_queue = QGroupBox("Hàng đợi xuất (Chạy nhiều dự án liên tiếp)")
        qv = QVBoxLayout(g_queue)
        qv.setContentsMargins(12, 8, 12, 10)
        qv.setSpacing(theme.SP['md'])
        qv.addWidget(self.q_eta)
        qv.addWidget(self.toolbar)
        qv.addWidget(self.queue, 1)
        qv.addWidget(self.q_detail_box)
        qv.addWidget(self.empty_card, 1)
        qv.addWidget(self.prog_row)
        qv.addWidget(self.run_bar)
        self.group = g_queue

        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        lay.addWidget(g_queue, 1)
        self.set_queue([])

    # ---------- dữ liệu ----------
    def set_queue(self, items: list[QueueItem]) -> None:
        self.items = items
        status_colors = {
            "done": "success_text",
            "running": "info_text",
            "error": "danger_text",
            "cancelled": "warn_text",
            "pending": "text_2",
        }
        keep = {self.queue.indexOfTopLevelItem(r) for r in self.queue.selectedItems()}
        self.queue.blockSignals(True)
        self.queue.clear()
        self._q_thumbs.forget_waiting()
        for k, it in enumerate(items, 1):
            content = it.summary or f"{KIND_LABELS.get(it.kind, it.kind)} · {it.project.name}"
            status = STATUS_LABELS.get(it.status, it.status)
            if it.status == "pending" and it.seconds > 0 and self._eta_ratio > 0:
                status += f" · {eta_text(it.seconds * self._eta_ratio)}"
            row = QTreeWidgetItem([str(k), Path(it.output).stem, content, status])
            row.setToolTip(1, it.output)
            row.setToolTip(2, content)
            row.setToolTip(3, it.message)
            col = status_colors.get(it.status)
            if col:
                row.setForeground(3, theme.qcolor(col))
            if it is self._editing:
                row.setForeground(1, theme.qcolor("accent_text"))
                row.setText(3, "Đang sửa")
            self.queue.addTopLevelItem(row)
            first = next((c.path for c in it.project.video.clips if c.enabled), "") if it.kind == "video" else ""
            self._q_thumbs.want(first, lambda icon, r=row: row_icon(r, icon))
        for r in keep:
            if 0 <= r < self.queue.topLevelItemCount():
                self.queue.topLevelItem(r).setSelected(True)
        self.queue.blockSignals(False)
        has = bool(items)
        for wd in (self.toolbar, self.queue, self.q_detail_box, self.run_bar):
            wd.setVisible(has)
        self.empty_card.setVisible(not has)
        self.q_eta.setVisible(has and bool(self.q_eta.text()))
        if not has and not self._queue_run:  # dọn hết hàng đợi: bỏ dòng trạng thái lần chạy trước
            self.prog_row.setVisible(False)
        self._on_selection()
        pending = sum(1 for i in items if i.status == "pending")
        self.queue_run_btn.setText(f"Chạy hàng đợi ({pending})" if pending else "Chạy hàng đợi")
        self.queue_run_btn.setEnabled(not self._running and pending > 0)
        self.clean_btn.setEnabled(any(i.finished for i in items))
        self.countChanged.emit(pending)

    def set_running(self, running: bool, queue: bool = False) -> None:
        """Đang xuất. `queue`: việc đang chạy là hàng đợi → hiện thanh tiến trình, Dừng ngay, Tạm dừng sau video này.
        Xuất lẻ (không phải hàng đợi) chỉ tắt nút Chạy hàng đợi."""
        self._running = running
        self._queue_run = running and queue
        self.pause_btn.setVisible(self._queue_run)
        self.stop_btn.setVisible(self._queue_run)
        if self._queue_run:
            self.prog_row.setVisible(True)
        pending = sum(1 for i in self.items if i.status == "pending")
        self.queue_run_btn.setEnabled(not running and pending > 0)

    def on_progress(self, frac: float, status: str) -> None:
        """Tiến trình + dòng trạng thái của hàng đợi (cùng giá trị trang Xuất nhận). Dòng giữ lại sau khi dừng / xong."""
        self.progress.setValue(max(0, min(1000, int(frac * 1000))))
        self.status.setText(status)
        self.prog_row.setVisible(True)

    def set_editing(self, item: QueueItem | None) -> None:
        """Mục đang mở lại để sửa: tô màu dòng đó, cột trạng thái ghi "Đang sửa"."""
        self._editing = item
        self.set_queue(self.items)

    def set_queue_eta(self, html_text: str) -> None:
        self.q_eta.setText(html_text)
        self.q_eta.setVisible(bool(html_text) and bool(self.items))

    def set_eta_ratio(self, ratio: float) -> None:
        if abs(ratio - self._eta_ratio) > 1e-9:
            self._eta_ratio = ratio
            self.set_queue(self.items)

    def set_paused(self, pending: bool) -> None:
        self.pause_btn.setText("Bỏ tạm dừng" if pending else "Tạm dừng sau video này")

    def set_queue_status(self, index: int, text: str) -> None:
        row = self.queue.topLevelItem(index)
        if row:
            row.setText(3, text)
            row.setForeground(3, theme.qcolor("info_text"))

    def shutdown(self) -> None:
        self._q_thumbs.shutdown()

    # ---------- chọn dòng → nút sáng / mờ ----------
    def _selected_rows(self) -> list[int]:
        return sorted(r for r in {self.queue.indexOfTopLevelItem(x) for x in self.queue.selectedItems()}
                      if 0 <= r < len(self.items))

    def _on_selection(self) -> None:
        self._show_detail()
        self.update_actions()

    def update_actions(self) -> None:
        """Bật / tắt nút theo dòng đang chọn; nút tắt có chú thích nói vì sao."""
        rows = self._selected_rows()
        sel = [self.items[r] for r in rows]
        one = sel[0] if len(sel) == 1 else None
        many = "Chỉ làm được với từng mục một — chọn một dòng"

        def need_one() -> str:
            return NO_PICK if not sel else many

        if one is None:
            why_edit = why_rename = why_open = why_move = need_one()
        else:
            why_open = ""
            why_edit = ("Mục nhạc không mở lại để sửa được — xoá rồi thêm lại" if one.kind != "video" else
                        "Mục đang xuất — chờ xong rồi mới sửa được" if one.status == "running" else "")
            why_rename = "" if one.status == "pending" else "Chỉ đổi tên được mục đang chờ (chưa xuất)"
            why_move = ""
        why_up = why_move or ("Mục đã ở trên cùng" if rows[0] == 0 else "")
        why_down = why_move or ("Mục đã ở dưới cùng" if rows[0] == len(self.items) - 1 else "")
        if not sel:
            why_requeue = why_remove = NO_PICK
        else:
            if any(can_requeue(i) for i in sel):
                why_requeue = ""
            elif all(i.status == "running" for i in sel):
                why_requeue = "Mục đang chạy"
            else:
                why_requeue = "Chỉ chạy lại được mục lỗi hoặc đã huỷ"
            why_remove = "" if any(i.status != "running" for i in sel) else "Mục đang xuất — không xoá được"
        for key, why in (("edit", why_edit), ("rename", why_rename), ("requeue", why_requeue), ("open", why_open),
                         ("up", why_up), ("down", why_down), ("remove", why_remove), ("batch", "")):
            b = self.action_btns[key]
            b.setEnabled(not why)
            tip = why or ACTIONS[key][2]
            b.setToolTip(f"{ACTIONS[key][0]}\n{tip}" if self._iconly else tip)

    def _show_detail(self) -> None:
        rows = self._selected_rows()
        if len(rows) != 1:
            self.q_detail.setText("Bấm vào một mục để xem bên trong có gì và lưu ở đâu." if self.items else
                                  "Cách dùng: làm xong 1 video → <b>Thêm vào hàng đợi</b> (đặt tên) → <b>Trộn bản "
                                  "mới</b> (cùng bộ clip) hoặc <b>Video mới, bảng trống</b>"
                                  " → … → <b>Chạy hàng đợi</b>.")
            return
        self.q_detail.setText(queue_detail_html(self.items[rows[0]]))

    # ---------- việc trên mục ----------
    def _edit_selected(self) -> None:
        rows = self._selected_rows()
        if len(rows) == 1 and self.items[rows[0]].status != "running" and self.items[rows[0]].kind == "video":
            self.editRequested.emit(rows[0])

    def _rename_selected(self) -> None:
        rows = self._selected_rows()
        if len(rows) == 1 and self.items[rows[0]].status == "pending":
            self.renameRequested.emit(rows[0])

    def _open_selected_folder(self) -> None:
        rows = self._selected_rows()
        if len(rows) != 1:
            return
        d = Path(self.items[rows[0]].output).parent
        while not d.exists() and d.parent != d:  # chưa xuất (thư mục riêng chưa có): mở thư mục lưu gần nhất
            d = d.parent
        if d.exists():
            os.startfile(str(d))  # type: ignore[attr-defined]

    def _remove_selected(self) -> None:
        for r in reversed(self._selected_rows()):
            if self.items[r].status != "running":
                del self.items[r]
        self.queue.clearSelection()
        self.set_queue(self.items)
        self.edited.emit()

    def _queue_menu(self, pos) -> None:
        rows = self._selected_rows()
        if not rows:
            return
        again = [self.items[r] for r in rows if can_requeue(self.items[r])]
        menu = QMenu(self)
        if len(rows) == 1:
            ed = menu.addAction(icons.icon("edit", 14), "Sửa mục này…", self._edit_selected)
            ed.setEnabled(self.action_btns["edit"].isEnabled())
            rn = menu.addAction(icons.icon("edit", 14), "Đổi tên… (F2)", self._rename_selected)
            rn.setEnabled(self.action_btns["rename"].isEnabled())
            menu.addAction(icons.icon("folder", 14), "Mở thư mục", self._open_selected_folder)
            menu.addSeparator()
        act = menu.addAction(icons.icon("repeat", 14), f"Chạy lại ({len(again)} mục) — đặt về Đang chờ")
        act.setEnabled(bool(again))
        act.triggered.connect(lambda: self._requeue(again))
        menu.addAction(icons.icon("trash", 14), "Xoá mục chọn", self._remove_selected)
        menu.exec(self.queue.viewport().mapToGlobal(pos))

    def _requeue(self, items: list[QueueItem]) -> None:
        if not items:
            return
        for it in items:
            it.status, it.message = "pending", ""
        self.set_queue(self.items)
        self.edited.emit()

    def _remove_finished(self) -> None:
        self.items[:] = [i for i in self.items if not i.finished]
        self.set_queue(self.items)
        self.edited.emit()

    def _move(self, delta: int) -> None:
        rows = self._selected_rows()
        if len(rows) != 1:
            return
        r = rows[0]
        j = r + delta
        if 0 <= j < len(self.items):
            self.items[r], self.items[j] = self.items[j], self.items[r]
            self.queue.clearSelection()
            self.set_queue(self.items)
            self.queue.topLevelItem(j).setSelected(True)
            self.edited.emit()

    # ---------- co giãn ----------
    def adapt(self, width: int, height: int = 0) -> None:
        """Hẹp quá thì nút trên hàng công cụ chỉ còn biểu tượng (chú thích vẫn ghi tên)."""
        fm = self.fontMetrics()
        need = sum(fm.horizontalAdvance(ACTIONS[k][0]) + 52 for k in self.action_btns) + 3 * theme.SP['md'] + 80
        icon_only = width < need
        if icon_only == self._iconly:
            return
        self._iconly = icon_only
        for key, b in self.action_btns.items():
            b.setText("" if icon_only else ACTIONS[key][0])
        self.update_actions()


def row_icon(row: QTreeWidgetItem, icon) -> None:
    import shiboken6
    if shiboken6.isValid(row):
        row.setIcon(1, icon)


def queue_detail_html(it: QueueItem) -> str:
    """Chi tiết một mục hàng đợi, từng dòng có nhãn đậm: nội dung, bảng clip, hình, intro / outro, nhạc, nơi lưu."""
    p, ex = it.project, it.project.export
    esc = html.escape
    label = theme.css_color("text")
    rows: list[tuple[str, str]] = [("Nội dung", esc(it.summary or p.name))]
    if it.kind == "video":
        clips = [c for c in p.video.clips if c.enabled]
        if p.video.order == "shuffle":  # trộn: hiện thứ tự phát thật của bản này (lượt đầu), không phải thứ tự dòng
            from ..core.render_queue import play_order
            order = play_order(p)
            parts = [f"{Path(p.video.clips[k].path).stem} ×{n}" for k, n in order[:6]]
            more = f" → … (+{len(order) - 6})" if len(order) > 6 else ""
            rows.append(("Thứ tự phát", esc(" → ".join(parts)) + more))
            pins = sum(1 for c in clips if c.pinned)
            rows.append(("Trộn", f"ngẫu nhiên · số mầm {p.video.seed}" + (f" · {pins} clip ghim" if pins else "")))
        else:
            parts = [f"{Path(c.path).stem} ×{c.count}" if c.plays_mode == "fixed" else Path(c.path).stem
                     for c in clips[:5]]
            more = f" → … (+{len(clips) - 5} dòng)" if len(clips) > 5 else ""
            rows.append(("Bảng clip", esc(" → ".join(parts)) + more + " <i>(theo thứ tự trong bảng)</i>"))
        fps = {"source": "fps cao nhất của các clip", "main": "fps theo clip chính"}.get(ex.fps, f"{ex.fps} fps")
        cap = {"mbps": f" · tối đa {ex.cap_mbps:g} Mbps", "size": f" · tối đa {ex.cap_gb:g} GB",
               "youtube": " · bitrate mức YouTube"}.get(ex.bitrate_cap, "")
        try:
            frame = encoders.frame_label(ex.resolution)
        except (KeyError, ValueError):  # khoá lạ (dự án cũ hỏng): hiện nguyên văn còn hơn không hiện
            frame = ex.resolution
        rows.append(("Hình", f"{esc(frame)} · {fps}{cap}"))
        ends = " · ".join(x for x in (f"Intro {esc(Path(p.video.intro).name)}" if p.video.intro else "",
                                      f"Outro {esc(Path(p.video.outro).name)}" if p.video.outro else "") if x)
        rows.append(("Intro / Outro", ends or "không có"))
        n_music = sum(1 for t in p.music.tracks if t.enabled) if p.output_kind == "video_music" else 0
        rows.append(("Nhạc", f"{n_music} bài" if n_music else "không nhạc"))
    rows.append(("Lưu tại", esc(it.output)))
    if it.message and it.status == "error":
        rows.append(("Lỗi", f"<span style='color:{theme.css_color('danger_text')}'>{esc(it.message[-300:])}</span>"))
    body = "".join(f"<tr><td style='color:{label}; font-weight:600; padding:1px 12px 1px 0; white-space:nowrap'>{k}</td>"
                   f"<td style='padding:1px 0'>{v}</td></tr>" for k, v in rows)
    return (f"<div style='color:{label}; font-size:large; font-weight:700; margin-bottom:4px'>"
            f"{esc(Path(it.output).stem)}</div><table cellspacing='0'>{body}</table>")

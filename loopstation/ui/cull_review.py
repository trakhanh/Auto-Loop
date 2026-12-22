"""Thẻ "Xem lại" của trang Lọc hình: xem lại mọi ảnh / video còn trong thư mục, ghi chú từng file, chuyển file xấu vào
rác — theo cách ChonHinh (D:\\ChonHinh ui_review.py), làm rõ và an toàn hơn:
- lưới 10 file một trang (2 / 3 / 5 cột), ← → đổi trang, "N file · A ảnh · V video";
- bấm ô → xem lớn (ảnh phóng / kéo, video phát), Trước / Sau, nút có in sẵn phím;
- ghi chú ghi vào .renderrefine_notes.json ({tên file: chữ}) như ChonHinh — tự lưu khi chuyển file, Ctrl+S lưu ngay;
- Del hỏi rồi chuyển vào .chonhinh_rac qua đúng đường của thẻ Lọc (dừng trình phát, nhả file, chờ ảnh bìa) và dùng
  chung một ngăn hoàn tác — ghi chú đi kèm bước hoàn tác;
- tự làm mới mỗi lần mở thẻ / sau mỗi thao tác (ChonHinh bị cũ khi cùng thư mục);
- đang gõ ghi chú: ← → / Esc / Ctrl+S vẫn chạy, Del / Space / phím số là chữ.

Trang chủ (CullPage) giữ thư mục, ngăn hoàn tác, thùng rác, bộ tạo ảnh bìa; thẻ này chỉ hiện và gọi lại."""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from ..core import culling, scenes
from . import icons, theme
from . import widgets as w
from .cull_media import KeyButton, MediaPanel, PosterLoader

PAGE_SIZE = 10


def columns_for(n: int) -> int:
    """Số cột lưới như ChonHinh: ≤ 4 ô → 2 cột, ≤ 6 → 3, còn lại 5."""
    return 2 if n <= 4 else 3 if n <= 6 else 5


def _look(p: Path) -> tuple:
    """(đường dẫn, cỡ, giờ sửa): khác đi thì hình đang hiện là của file cũ, phải nạp lại."""
    return (p, *(culling.stamp(p) or ())[:2])


class ReviewTile(QFrame):
    """Một file trong lưới Xem lại: ảnh bìa, biểu tượng ảnh / video, tên, dấu có ghi chú. Bấm để xem lớn."""
    clicked = Signal(int)

    def __init__(self, path: Path, index: int, loader: PosterLoader, note: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("playerPanel")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.path = Path(path)
        self.index = index
        self._loader = loader
        self._poster: QPixmap | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        self.poster = QLabel("…")
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setObjectName("muted")
        self.poster.setMinimumSize(theme.px(100), theme.px(70))
        self.poster.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        v.addWidget(self.poster, 1)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.kind = QLabel()
        icons.bind(self.kind, "video" if scenes.is_video(self.path) else "image", 14, "text_2")
        self.name_label = w.ElidedLabel(self.path.name, Qt.TextElideMode.ElideMiddle)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.note_mark = QLabel()
        icons.bind(self.note_mark, "edit", 14, "accent_text")
        foot.addWidget(self.kind)
        foot.addWidget(self.name_label, 1)
        foot.addWidget(self.note_mark)
        v.addLayout(foot)
        self.set_note(note)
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

    def set_note(self, note: str) -> None:
        self._note = note
        self.note_mark.setVisible(bool(note))
        tip = f"{self.path.name}\nGhi chú: {note}" if note else self.path.name
        self.setToolTip(tip + "\nBấm để xem lớn")

    def has_note(self) -> bool:
        return bool(self._note)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(theme.px(220), theme.px(170))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(theme.px(120), theme.px(110))

    def _poster_ready(self, path: str, img: QImage) -> None:
        if path != str(self.path):
            return
        self._unlisten()
        if img.isNull():
            self.poster.setText("Video" if scenes.is_video(self.path) else "Không đọc được ảnh")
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

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.index)
            e.accept()
            return
        super().mousePressEvent(e)

    def release(self) -> None:
        self._unlisten()

    def _unlisten(self) -> None:
        if self._listening:
            self._listening = False
            try:
                self._loader.ready.disconnect(self._poster_ready)
            except (RuntimeError, TypeError):
                pass


class NoteEdit(QPlainTextEdit):
    """Ô ghi chú: chỉ nhận tiêu điểm khi bấm vào (Tab không nhảy vào), để phím Del / Space luôn là phím xem lại."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("noteBox")  # chữ thường như ô dán link (không phải chữ máy)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setTabChangesFocus(True)


class ReviewView(QWidget):
    """Thẻ Xem lại. `host` là CullPage: folder(), loader, notice, speed(), muted(), undo(), review_trash(),
    _ask(), _write_notes()."""
    page_size = PAGE_SIZE

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self._files: list[Path] = []
        self._page = 0
        self._index = -1
        self._mode = "grid"  # "grid" | "preview"
        self._tiles: list[ReviewTile] = []
        self._tile_paths: list[tuple] = []  # _look() của từng ô
        self._shown: tuple | None = None  # _look() của file đang nạp trong khung xem lớn
        self._cur_mark: tuple | None = None  # dấu của file đang xem, để tìm lại khi file đổi tên
        self._note_name = ""  # tên file mà chữ trong ô ghi chú thuộc về
        self._note_mark: tuple | None = None  # dấu của file đó lúc nạp ghi chú
        self._note_loaded = ""
        self._drafts: dict[Path, tuple[str, tuple | None]] = {}  # chữ chưa ghi được xuống đĩa: file → (chữ, dấu file)
        self._build()
        self._show_empty()

    # ================================================================ dựng giao diện
    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        self.empty_page = self._build_empty()
        self.grid_page = self._build_grid()
        self.preview_page = self._build_preview()
        for pg in (self.empty_page, self.grid_page, self.preview_page):
            self.stack.addWidget(pg)
        lay.addWidget(self.stack, 1)

    def _build_empty(self) -> QWidget:
        box = QFrame()
        box.setObjectName("playerPanel")
        v = QVBoxLayout(box)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(theme.SP['md'])
        v.addStretch(1)
        ic = QLabel()
        icons.bind(ic, "eye", 44, "accent_text")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title = QLabel("")
        self.empty_title.setObjectName("h2")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title.setWordWrap(True)
        self.empty_title.setTextFormat(Qt.TextFormat.PlainText)
        self.empty_hint = w.muted("Xem lại mọi ảnh / video còn trong thư mục, ghi chú từng file, chuyển file xấu vào "
                                  "thư mục rác (Ctrl+Z để lấy lại). Ghi chú dùng chung file với ChonHinh.")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for x in (ic, self.empty_title, self.empty_hint):
            v.addWidget(x)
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
        self.stats_label = w.ElidedLabel("")
        self.stats_label.setObjectName("muted")
        self.stats_label.setTextFormat(Qt.TextFormat.PlainText)
        self.prev_page_btn = KeyButton("←", "Trang trước", "Trang trước (phím ←)")
        self.next_page_btn = KeyButton("→", "Trang sau", "Trang sau (phím →)")
        for b in (self.prev_page_btn, self.next_page_btn):
            theme.tag(b, variant="ghost")
        self.prev_page_btn.clicked.connect(lambda: self.change_page(-1))
        self.next_page_btn.clicked.connect(lambda: self.change_page(1))
        self.page_label = QLabel("")
        self.page_label.setObjectName("chip")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setTextFormat(Qt.TextFormat.PlainText)
        bar.addWidget(self.stats_label, 1)
        bar.addWidget(self.prev_page_btn)
        bar.addWidget(self.page_label)
        bar.addWidget(self.next_page_btn)
        v.addLayout(bar)
        return page

    def _build_preview(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.SP['sm'])
        head = QHBoxLayout()
        head.setSpacing(theme.SP['sm'])
        self.back_btn = KeyButton("Esc", "Về lưới", "Quay lại lưới (phím Esc) — ghi chú tự lưu")
        theme.tag(self.back_btn, variant="ghost")
        self.back_btn.clicked.connect(self.back_to_grid)
        self.counter_label = QLabel("")
        self.counter_label.setObjectName("chip")
        self.counter_label.setTextFormat(Qt.TextFormat.PlainText)
        head.addWidget(self.back_btn)
        head.addStretch(1)
        head.addWidget(self.counter_label)
        v.addLayout(head)

        self.panel = MediaPanel("")
        self.panel.side_label.hide()
        self.panel.play_btn.setToolTip("Phát / Dừng (phím Space)")
        self.panel.mute_btn.setToolTip("Tắt / bật tiếng (phím M)")
        self.panel.fit_btn.setToolTip("Ảnh vừa khung")
        self.panel.one_btn.setToolTip("Xem đúng 100% điểm ảnh. Lăn chuột để phóng, kéo để di chuyển")
        self.panel.slider.setToolTip("Kéo để tua")
        self.panel.play_btn.clicked.connect(self.toggle_play)
        self.panel.mute_btn.clicked.connect(self.toggle_mute)
        self.panel.finished.connect(self.panel.restart)  # hết thì phát lại (như ô lưới thẻ Lọc)
        v.addWidget(self.panel, 1)

        nrow = QHBoxLayout()
        nrow.setSpacing(theme.SP['sm'])
        nlab = QLabel("Ghi chú")
        nlab.setObjectName("fieldLabel")
        self.note_edit = NoteEdit()
        self.note_edit.setPlaceholderText("Ghi chú cho file này — tự lưu khi chuyển file, Ctrl+S để lưu ngay. Đang gõ "
                                          "vẫn dùng được ← → và Esc")
        self.note_edit.setFixedHeight(theme.px(58))
        self.save_btn = KeyButton("Ctrl+S", "Lưu", "Lưu ghi chú ngay (Ctrl+S). Chuyển file cũng tự lưu")
        theme.tag(self.save_btn, variant="ghost")
        self.save_btn.clicked.connect(lambda: self.save_note())
        nrow.addWidget(nlab, 0, Qt.AlignmentFlag.AlignTop)
        nrow.addWidget(self.note_edit, 1)
        nrow.addWidget(self.save_btn, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(nrow)

        row = QHBoxLayout()
        row.setSpacing(theme.SP['sm'])
        self.prev_btn = KeyButton("←", "Trước", "File trước (phím ←)")
        self.next_btn = KeyButton("→", "Sau", "File sau (phím →)")
        for b in (self.prev_btn, self.next_btn):
            theme.tag(b, variant="tonal")
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.delete_btn = KeyButton("Del", "Chuyển vào rác", "Chuyển file này vào thư mục rác — hỏi trước, Ctrl+Z để "
                                                           "lấy lại (phím Del)")
        self.delete_btn.set_danger()
        self.delete_btn.clicked.connect(self.delete_current)
        row.addWidget(self.prev_btn)
        row.addStretch(1)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        row.addWidget(self.next_btn)
        v.addLayout(row)
        hint = w.muted("← → file trước / sau · Space phát / dừng · M tắt tiếng · Del chuyển vào rác (hỏi trước) · "
                       "Ctrl+S lưu ghi chú · Esc về lưới · Ctrl+Z hoàn tác (chung với thẻ Lọc)")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(hint)
        return page

    # ================================================================ trạng thái
    def files(self) -> list[Path]:
        return list(self._files)

    def mode(self) -> str:
        return self._mode

    def index(self) -> int:
        return self._index

    def page(self) -> int:
        return self._page

    def page_count(self) -> int:
        return max(1, math.ceil(len(self._files) / PAGE_SIZE))

    def tiles(self) -> list[ReviewTile]:
        return list(self._tiles)

    def columns(self) -> int:
        return columns_for(len(self._tiles)) if self._tiles else 0

    def current(self) -> Path | None:
        if self._mode == "preview" and 0 <= self._index < len(self._files):
            return self._files[self._index]
        return None

    def _folder(self) -> Path | None:
        return self.host.folder()

    # ================================================================ làm mới
    def refresh(self, focus: Path | None = None) -> None:
        """Quét lại thư mục. Đang xem lớn: giữ file đang xem (file vừa mất thì sang file ở cùng vị trí). `focus`: tới
        file đó (xem lớn thì mở nó, ở lưới thì sang trang có nó)."""
        folder = self._folder()
        old = self.current()
        self._files = scenes.scan(folder) if folder is not None and folder.is_dir() else []
        if not self._files:
            self._close_preview()
            self._show_empty()
            return
        n = len(self._files)
        if focus is not None and focus in self._files:
            i = self._files.index(focus)
            if self._mode == "preview":
                self._index = i
            else:
                self._page = i // PAGE_SIZE
        elif self._mode == "preview":
            if old not in self._files or not culling.same_file(self._cur_mark, culling.stamp(old)):
                old = culling.find_file(self._cur_mark, self._files) or old  # file đang xem vừa đổi tên: đi theo nó
            self._index = self._files.index(old) if old in self._files else min(max(self._index, 0), n - 1)
        if self._mode == "preview":
            self._show_preview()
        else:
            self._show_grid()

    def _show_empty(self) -> None:
        self._mode = "grid"
        self._clear_tiles()
        folder = self._folder()
        self.empty_title.setText("Mở thư mục render để xem lại" if folder is None
                                 else "Thư mục này không có ảnh / video nào")
        self.stack.setCurrentWidget(self.empty_page)

    def _notes(self) -> dict[str, str]:
        folder = self._folder()
        return culling.load_notes(folder) if folder is not None else {}

    # ================================================================ lưới
    def _clear_tiles(self) -> None:
        for t in self._tiles:
            t.release()
            self.grid.removeWidget(t)
            t.hide()
            t.deleteLater()
        self._tiles = []
        self._tile_paths = []

    def _show_grid(self) -> None:
        self._mode = "grid"
        total = len(self._files)
        pages = self.page_count()
        self._page = min(max(self._page, 0), pages - 1)
        start = self._page * PAGE_SIZE
        chunk = self._files[start:start + PAGE_SIZE]
        notes = self._notes()
        marks = [_look(p) for p in chunk]  # cùng tên mà file khác thì dựng lại ô
        if marks != self._tile_paths or not self._tiles:
            self._clear_tiles()
            self._tile_paths = marks
            cols = columns_for(len(chunk))
            rows = math.ceil(len(chunk) / cols)
            for r in range(20):
                self.grid.setRowStretch(r, 1 if r < max(rows, 2) else 0)  # 1 hàng vẫn giữ ô vừa phải
            for c in range(20):
                self.grid.setColumnStretch(c, 1 if c < cols else 0)
            for i, p in enumerate(chunk):
                t = ReviewTile(p, start + i, self.host.loader, notes.get(p.name, ""))
                t.clicked.connect(self.open_index)
                self.grid.addWidget(t, i // cols, i % cols)
                self._tiles.append(t)
        else:
            for t in self._tiles:
                t.set_note(notes.get(t.path.name, ""))
        imgs = sum(1 for p in self._files if not scenes.is_video(p))
        vids = total - imgs
        end = start + len(chunk)
        self.stats_label.set_full_text(f"{total} file · {imgs} ảnh · {vids} video · đang xem {start + 1}–{end} · "
                                       "bấm một ô để xem lớn, ghi chú")
        self.page_label.setText(f"Trang {self._page + 1} / {pages}")
        self.prev_page_btn.setEnabled(self._page > 0)
        self.next_page_btn.setEnabled(self._page < pages - 1)
        self.stack.setCurrentWidget(self.grid_page)
        for p in self._files[end:end + PAGE_SIZE]:  # trang sau: làm sẵn ảnh bìa để lật trang không phải chờ
            if self.host.loader.cached(str(p)) is None:
                self.host.loader.request(str(p))

    def change_page(self, delta: int) -> None:
        if self._mode != "grid" or not self._files:
            return
        new = self._page + delta
        if 0 <= new < self.page_count():
            self._page = new
            self._show_grid()

    # ================================================================ xem lớn
    def open_index(self, i: int) -> None:
        if not 0 <= i < len(self._files):
            return
        if self._mode == "preview":
            self.save_note(quiet=True)
        self._mode = "preview"
        self._index = i
        self._show_preview()

    def _show_preview(self) -> None:
        p = self._files[self._index]
        mark = culling.stamp(p)
        if self._note_dirty() and not (p.name == self._note_name and culling.same_file(self._note_mark, mark)):
            self.save_note(quiet=True)  # khung sắp sang file khác: cất chữ đang gõ trước
        if p.name != self._note_name or not self._note_dirty() or not culling.same_file(self._note_mark, mark):
            self._load_note(p)  # cùng file, chưa gõ gì: đọc lại (Ctrl+Z có thể vừa trả ghi chú về)
        self._cur_mark = mark
        if self._shown != _look(p):
            self.panel.load(p, self.host.speed(), self.host.muted())
            self._shown = _look(p)
        n = len(self._files)
        self.counter_label.setText(f"{self._index + 1} / {n}")
        self.prev_btn.setEnabled(self._index > 0)
        self.next_btn.setEnabled(self._index < n - 1)
        if self.stack.currentWidget() is not self.preview_page:
            self._clear_tiles()  # lưới không chạy sau lưng
            self.stack.setCurrentWidget(self.preview_page)

    def step(self, delta: int) -> None:
        if self._mode != "preview":
            return
        j = self._index + delta
        if not 0 <= j < len(self._files):
            return
        self.save_note(quiet=True)
        self.note_edit.clearFocus()  # thôi gõ: Del / Space dùng được ngay cho file mới
        self._index = j
        self._show_preview()

    def back_to_grid(self) -> None:
        if self._mode != "preview":
            return
        self.save_note(quiet=True)
        self.note_edit.clearFocus()
        self._close_preview()
        self._mode = "grid"
        if self._files:
            self._page = self._index // PAGE_SIZE
            self._show_grid()
        else:
            self._show_empty()

    def _close_preview(self) -> None:
        self.panel.clear()
        self._shown = None
        self._cur_mark = None
        self._note_name = ""
        self._note_mark = None
        self._note_loaded = ""
        self.note_edit.clear()

    def forget(self) -> None:
        """Tên file trong thư mục vừa đổi (trang Đổi tên): bỏ hết ảnh, ghi chú, ô đang nạp theo tên cũ. refresh() sau đó
        nạp lại từ đĩa và tới đúng file đang xem dưới tên mới."""
        mark = self._cur_mark
        self._close_preview()
        self._clear_tiles()
        self._files = []
        self._cur_mark = mark

    def toggle_play(self) -> None:
        if self._mode == "preview" and self.panel.is_video():
            self.panel.set_play(not self.panel.wants_play())

    def toggle_mute(self) -> None:
        self.panel.set_muted(not self.panel.muted())

    # ================================================================ ghi chú
    def _load_note(self, p: Path) -> None:
        text = self._notes().get(p.name, "")
        self.note_edit.setPlainText(self._drafts_here().get(p.name, text))  # chữ chưa ghi được thì hiện lại chữ đó
        self._note_name, self._note_mark, self._note_loaded = p.name, culling.stamp(p), text

    def _note_dirty(self) -> bool:
        return self.note_edit.toPlainText().strip() != self._note_loaded.strip()

    def hold_note(self, name: str, text: str) -> None:
        """Chữ chưa ghi được xuống đĩa: giữ trong app, lần lưu sau ghi tiếp."""
        folder = self._folder()
        if folder is not None:
            self._drafts[folder / name] = (text, culling.stamp(folder / name))

    def _drafts_here(self) -> dict[str, str]:
        """{tên file: chữ chưa ghi được} của thư mục đang mở; file đã đổi tên thì theo tên mới."""
        folder = self._folder()
        out = {}
        for p, (text, mark) in list(self._drafts.items()):
            if p.parent != folder:
                continue
            if not culling.same_file(mark, culling.stamp(p)):
                q = culling.find_file(mark, scenes.scan(folder))
                if q is None:
                    continue
                self._drafts[q] = self._drafts.pop(p)
                p = q
            out[p.name] = text
        return out

    def save_note(self, quiet: bool = False) -> None:
        """Ghi chữ trong ô ghi chú vào .renderrefine_notes.json (đọc lại file trước để không đè ghi chú thẻ Lọc vừa
        đổi). Chữ trống thì bỏ khoá. Chỉ ghi khi người dùng có sửa chữ. `quiet`: tự lưu khi chuyển file — không báo khi
        xong. Ghi không được thì báo và giữ chữ lại để lần sau ghi tiếp."""
        folder = self._folder()
        if self._mode != "preview" or not self._note_name or folder is None:
            return
        name = self._note_name
        mark = culling.stamp(folder / name)
        if mark is None:
            return  # file vừa bị chuyển / xoá ở chỗ khác: không để lại ghi chú mồ côi
        text = self.note_edit.toPlainText().strip()
        dirty = self._note_dirty()
        if not culling.same_file(self._note_mark, mark):
            if dirty and text:
                self._park_note(folder, name, text)
            self._note_name = ""  # ô chữ không thuộc về file này nữa
            if not quiet:
                self.refresh()
            return
        todo = self._drafts_here()
        if dirty:
            todo[name] = text
        else:
            todo.pop(name, None)  # đã sửa về đúng chữ trên đĩa
            self._drafts.pop(folder / name, None)
        notes = culling.load_notes(folder)
        if any(notes.get(n, "").strip() != t for n, t in todo.items()):
            for n, t in todo.items():
                if t:
                    notes[n] = t
                else:
                    notes.pop(n, None)
            if not self.host._write_notes(notes, " — chữ vừa gõ vẫn giữ trong app, thử lại bằng Ctrl+S"):
                for n, t in todo.items():
                    self.hold_note(n, t)
                return
        for n in todo:
            self._drafts.pop(folder / n, None)
        self._note_loaded = text
        if quiet:
            return
        if not dirty:
            self.host.notice.emit(f"Ghi chú của {name} đã được lưu", "info")
        else:
            self.host.notice.emit(f"Đã lưu ghi chú · {name}" if text else f"Đã xoá ghi chú · {name}", "ok")

    def _park_note(self, folder: Path, name: str, text: str) -> None:
        """File đang ghi chú đã bị thay bằng file khác cùng tên ở ngoài app: không gắn chữ vào file mới, giữ dưới tên
        riêng (file cũ chỉ đổi tên thì ghi chú theo tên mới của nó)."""
        notes = culling.load_notes(folder)
        q = culling.find_file(self._note_mark, scenes.scan(folder))
        key = q.name if q is not None and not notes.get(q.name) else culling.orphan_key(name, notes)
        notes[key] = text
        if self.host._write_notes(notes):
            self.host.notice.emit(f"{name} vừa bị thay bằng file khác ở ngoài app — ghi chú đang gõ được giữ dưới tên "
                                  f"“{key}”", "warn")
        else:
            self._drafts[folder / name] = (text, self._note_mark)

    # ================================================================ xoá
    def delete_current(self) -> None:
        p = self.current()
        if p is None:
            return
        if p.exists() and self._shown is not None and self._shown != _look(p):
            self.refresh()  # tên này nay là file khác: phải thấy file rồi mới xoá
            self.host.notice.emit(f"{p.name} vừa thay đổi ở ngoài app — đã nạp lại, xem lại rồi hãy xoá", "warn")
            return
        if not self.host._ask("Chuyển vào thư mục rác", f"Chuyển {p.name} vào thư mục rác?\n"
                                                       "Vẫn lấy lại được bằng Ctrl+Z."):
            return
        self.save_note(quiet=True)  # ghi chú đang gõ dở đi theo file vào bước hoàn tác
        if not self.host.review_trash(p):  # chuyển được: trang đã quét lại và gọi refresh() (sang file cùng vị trí)
            self.refresh()

    # ================================================================ nhả / rời thẻ
    def release(self) -> bool:
        """Dừng và nhả video đang xem (Windows khoá file đang phát). Trả True nếu đang giữ file."""
        held = bool(self.panel.source())
        self.panel.release()
        if held:
            self._shown = None  # lần hiện sau nạp lại
        return held

    def leave(self) -> None:
        """Rời thẻ / đổi thư mục / đóng app: lưu ghi chú đang gõ, nhả video."""
        self.save_note(quiet=True)
        self.release()

    def reset(self) -> None:
        """Mở thư mục khác: về lưới trang 1."""
        self._close_preview()
        self._mode, self._page, self._index = "grid", 0, -1
        self._files = []
        self._clear_tiles()

    # ================================================================ phím
    def key_action(self, ev, typing: bool):
        """Việc cần làm cho phím `ev` (None = không phải phím của thẻ). `typing`: đang gõ trong ô ghi chú."""
        k = ev.key()
        mods = ev.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        ctrl = Qt.KeyboardModifier.ControlModifier
        preview = self._mode == "preview"
        if k == Qt.Key.Key_S and mods == ctrl:
            return self.save_note if preview else None
        if k == Qt.Key.Key_Z and mods == ctrl:
            return None if typing else self.host.undo  # đang gõ: Ctrl+Z hoàn tác chữ
        if mods != Qt.KeyboardModifier.NoModifier:
            return None  # Shift / Ctrl + ← → trong ô ghi chú vẫn là chọn / nhảy chữ
        if preview:
            if k == Qt.Key.Key_Left:
                return lambda: self.step(-1)
            if k == Qt.Key.Key_Right:
                return lambda: self.step(1)
            if k == Qt.Key.Key_Escape:
                return self.note_edit.clearFocus if typing else self.back_to_grid
            if typing:
                return None
            if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                return self.delete_current
            if k == Qt.Key.Key_Space:
                return self.toggle_play
            if k == Qt.Key.Key_M:
                return self.toggle_mute
            return None
        if typing or not self._files:
            return None
        if k == Qt.Key.Key_Left:
            return lambda: self.change_page(-1)
        if k == Qt.Key.Key_Right:
            return lambda: self.change_page(1)
        if k == Qt.Key.Key_Space:
            return lambda: None  # lưới: nuốt phím, không bấm nút đang chọn
        return None

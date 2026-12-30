"""Thanh bên nhóm lại + trang Hàng đợi riêng (spec 2026-12-01 mục 2).

Mỗi chức năng một chỗ: hàng đợi không còn nằm cuối trang Xuất; Sửa / Đổi tên / Chạy lại / Mở thư mục thành nút hiện
sẵn. Chạy offscreen, dữ liệu + cài đặt vào thư mục tạm."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="module")
def win():
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_queue_page_")
    mp.setenv("QT_QPA_PLATFORM", "offscreen")
    mp.setenv("KTLS_DATA_DIR", os.path.join(scratch, "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, 10)
    mp.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    mp.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    import loopstation.ui.main_window as mw
    ini = os.path.join(scratch, "s.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    QSettings(ini, QSettings.Format.IniFormat).setValue("ui/welcome_done", "1")
    w = mw.MainWindow()
    w.resize(1440, 900)
    w.show()
    w._test_scratch = scratch
    pump(1.0)
    yield w
    w._closing = True
    w.close()
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec: float = 0.2) -> None:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def side_widgets(win):
    sv = win.side.layout()
    return [sv.itemAt(i).widget() for i in range(sv.count()) if sv.itemAt(i).widget() is not None]


def clean(text: str) -> str:
    return text.strip().replace("&&", "&")


def fake_items(win, n: int = 2, status: str = "pending"):
    from loopstation.core import render_queue as rq
    from loopstation.core.project import ClipItem, Project
    out = Path(win._test_scratch) / "out"
    items = []
    for k in range(n):
        p = Project(name=f"Thử {k + 1}")
        p.video.clips = [ClipItem(str(out / f"clip{k}.mp4"), count=2)]
        p.export.resolution = "4:5@1080"
        items.append(rq.QueueItem(project=p, output=str(out / f"Video {k + 1}.mp4"), kind="video",
                                  status=status, summary=f"Tập {k + 1} · thử"))
    return items


def set_items(win, items):
    win.queue[:] = items
    win.queue_page.set_queue(win.queue)
    pump(0.1)


def select(win, row: int) -> None:
    q = win.queue_page.queue
    q.clearSelection()
    q.topLevelItem(row).setSelected(True)
    pump(0.05)


# ---------- thanh bên ----------
def test_sidebar_groups(win):
    from PySide6.QtWidgets import QLabel, QPushButton
    order = side_widgets(win)
    labels = [x.text() for x in order if isinstance(x, QLabel) and x.objectName() == "sectionLabel"]
    assert labels == ["Làm video dài", "Công cụ nhanh", "Hệ thống"]
    texts = [clean(x.text()) for x in order if isinstance(x, QPushButton) and x.objectName() == "nav"]
    assert texts == ["Bắt đầu", "Video", "Nhạc & Nền", "Xuất file", "Hàng đợi", "Tải video", "Cắt & đổi tỉ lệ",
                     "Lọc hình", "Đổi tên hàng loạt", "Chuẩn hoá video", "Lọc tạp âm file…", "Xuất hàng loạt…", "Cài đặt",
                     "Hướng dẫn (F1)"]
    # nhãn nhóm đứng đúng chỗ: Làm video dài trước Video, Công cụ nhanh trước Tải video, Hệ thống trước Cài đặt
    assert order.index(win.steps_label) < order.index(win.nav.button(0))
    assert order.index(win.tools_label) < order.index(win.download_btn)
    assert order.index(win.util_label) < order.index(win.nav.button(3))
    import loopstation.ui.main_window as mw
    assert mw.QUEUE_PAGE == 8 and win.nav.button(mw.QUEUE_PAGE) is win.queue_btn
    assert win.nav.button(mw.DOWNLOAD_PAGE) is win.download_btn and win.nav.button(mw.CUT_PAGE) is win.cut_btn


def test_compact_sidebar_hides_group_labels(win):
    win._set_compact(True)
    try:
        assert not win.steps_label.isVisibleTo(win) and not win.tools_label.isVisibleTo(win)
        assert not win.util_label.isVisibleTo(win)
        assert win.queue_btn.text() == "" and not win.queue_btn.icon().isNull()
    finally:
        win._set_compact(False)
    assert win.tools_label.isVisibleTo(win) and clean(win.queue_btn.text()).startswith("Hàng đợi")


# ---------- trang Hàng đợi ----------
def test_queue_page_is_full_width(win):
    import loopstation.ui.main_window as mw
    win.go_to(mw.QUEUE_PAGE)
    pump(0.2)
    assert win.stack.currentIndex() == mw.QUEUE_PAGE
    assert win.queue_btn.isChecked()
    assert not win.viewer.isVisible() and not win.guide.isVisible()
    win.go_to(2)
    pump(0.2)


def test_empty_queue_invites(win):
    import loopstation.ui.main_window as mw
    set_items(win, [])
    qp = win.queue_page
    assert qp.empty_card.isVisibleTo(qp) and not qp.queue.isVisibleTo(qp)
    assert "Thêm dự án đang làm ở trang Xuất" in qp.empty_text.text()
    win.go_to(mw.QUEUE_PAGE)
    qp.empty_export_btn.click()
    pump(0.1)
    assert win.stack.currentIndex() == 2
    assert qp.empty_batch_btn.text() == "Xuất hàng loạt…"


def test_queue_page_buttons(win):
    qp = win.queue_page
    assert set(qp.action_btns) == {"edit", "rename", "requeue", "open", "up", "down", "remove", "batch"}
    labels = {k: b.property("full_text") for k, b in qp.action_btns.items()}
    assert labels == {"edit": "Sửa mục", "rename": "Đổi tên", "requeue": "Chạy lại", "open": "Mở thư mục",
                      "up": "Lên", "down": "Xuống", "remove": "Xoá", "batch": "Xuất hàng loạt…"}
    set_items(win, fake_items(win, 2))
    assert qp.queue.isVisibleTo(qp) and not qp.empty_card.isVisibleTo(qp)
    qp.queue.clearSelection()
    pump(0.05)
    for k in ("edit", "rename", "requeue", "open", "up", "down", "remove"):
        assert not qp.action_btns[k].isEnabled(), k
        assert qp.action_btns[k].toolTip(), k  # nút tắt vẫn nói lý do
    assert qp.action_btns["batch"].isEnabled()
    select(win, 0)
    for k in ("edit", "rename", "open", "remove", "down"):
        assert qp.action_btns[k].isEnabled(), k
    assert not qp.action_btns["up"].isEnabled()  # đã ở trên cùng
    req = qp.action_btns["requeue"]
    assert not req.isEnabled() and req.toolTip().endswith("Chỉ chạy lại được mục lỗi hoặc đã huỷ")
    # mục đã xong: KHÔNG chạy lại (sẽ xuất đè file đã giao mà không hỏi)
    win.queue[0].status = "done"
    qp.set_queue(win.queue)
    pump(0.05)
    assert not req.isEnabled() and req.toolTip().endswith("Chỉ chạy lại được mục lỗi hoặc đã huỷ")
    assert not qp.action_btns["rename"].isEnabled() and "chờ" in qp.action_btns["rename"].toolTip()
    win.queue[0].status = "running"
    qp.set_queue(win.queue)
    pump(0.05)
    assert not req.isEnabled() and req.toolTip().endswith("Mục đang chạy")
    for st in ("error", "cancelled"):
        win.queue[0].status = st
        qp.set_queue(win.queue)
        pump(0.05)
        assert req.isEnabled(), st


def test_requeue_button(win):
    qp = win.queue_page
    items = fake_items(win, 2)
    items[1].status, items[1].message = "error", "hỏng"
    set_items(win, items)
    got = []
    qp.edited.connect(lambda: got.append(1))
    select(win, 1)
    qp.action_btns["requeue"].click()
    pump(0.05)
    assert win.queue[1].status == "pending" and win.queue[1].message == ""
    assert got


def test_toolbar_actions_emit(win):
    """Nút trên hàng công cụ phát đúng tín hiệu; nhấp đúp vẫn sửa mục (trang đứng riêng, không mở mục thật)."""
    from loopstation.ui.queue_page import QueuePage
    qp = QueuePage()
    items = fake_items(win, 2)
    qp.set_queue(items)
    edits, renames, edited = [], [], []
    qp.editRequested.connect(edits.append)
    qp.renameRequested.connect(renames.append)
    qp.edited.connect(lambda: edited.append(1))
    qp.queue.topLevelItem(1).setSelected(True)
    qp.action_btns["edit"].click()
    qp.action_btns["rename"].click()
    assert edits == [1] and renames == [1]
    qp.queue.itemDoubleClicked.emit(qp.queue.topLevelItem(1), 1)
    assert edits == [1, 1]
    first = items[0]
    qp.action_btns["up"].click()
    assert items[1] is first and edited
    assert qp.queue.topLevelItem(0).isSelected()  # mục vừa đưa lên vẫn đang chọn
    qp.action_btns["remove"].click()
    assert len(items) == 1 and items[0] is first
    qp.deleteLater()


def test_detail_shows_frame_label(win):
    qp = win.queue_page
    set_items(win, fake_items(win, 1))
    select(win, 0)
    text = qp.q_detail.text()
    assert "1080×1350 (4:5)" in text and "4:5@1080" not in text


def test_sidebar_count(win):
    set_items(win, fake_items(win, 2))
    assert clean(win.queue_btn.text()) == "Hàng đợi (2)"
    assert clean(win.nav.button(2).text()) == "Xuất file"
    set_items(win, [])
    assert clean(win.queue_btn.text()) == "Hàng đợi"


# ---------- trang Xuất ----------
def test_export_has_no_queue_tree(win):
    import loopstation.ui.main_window as mw
    et = win.export_tab
    assert not hasattr(et, "queue")
    for name in ("queueRunRequested", "queueEdited", "batchRequested", "queuePauseRequested",
                 "queueEditRequested", "queueRenameRequested"):
        assert not hasattr(et, name), name
    set_items(win, fake_items(win, 1))
    win.go_to(2)
    pump(0.1)
    assert "1 chờ" in et.queue_link.text() and "Xem" in et.queue_link.text()
    et.queue_link.click()
    pump(0.1)
    assert win.stack.currentIndex() == mw.QUEUE_PAGE
    set_items(win, [])
    assert not et.queue_link.isVisibleTo(et)


def test_queue_added_dialog_has_view_button(win):
    from PySide6.QtWidgets import QPushButton
    from loopstation.ui.queue_dialogs import QueueAddedDialog
    dlg = QueueAddedDialog(str(Path(win._test_scratch) / "x.mp4"), "Tập 1 · 1 giờ", 1, True, win, remix=True)
    btns = {b.text(): b for b in dlg.findChildren(QPushButton)}
    assert "Ở lại trang Xuất" in btns and "Xem hàng đợi" in btns
    btns["Xem hàng đợi"].click()
    assert dlg.choice == "view"
    dlg.deleteLater()


def test_recolor_icons_with_queue_page(win):
    """Bảng nút tên `action_btns`, không che QWidget.actions() — đổi giao diện (vẽ lại icon) không lỗi."""
    from loopstation.ui import icons
    assert isinstance(win.queue_page.actions(), list)
    assert not isinstance(win.queue_page.action_btns, type(lambda: 0)) and type(win.queue_page.action_btns) is dict
    icons.recolor_all()


def test_requeue_skips_done_items(win):
    """Chọn cả mục đã xong lẫn mục lỗi rồi bấm Chạy lại: chỉ mục lỗi về Đang chờ, mục đã xong giữ nguyên."""
    qp = win.queue_page
    items = fake_items(win, 2)
    items[0].status, items[0].message = "done", "E:/out/Video 1.mp4"
    items[1].status, items[1].message = "cancelled", "cancel"
    set_items(win, items)
    qp.queue.clearSelection()
    for r in (0, 1):
        qp.queue.topLevelItem(r).setSelected(True)
    pump(0.05)
    qp.action_btns["requeue"].click()
    pump(0.05)
    assert [i.status for i in win.queue] == ["done", "pending"]


# ---------- đang chạy hàng đợi: tiến trình + Dừng ngay ngay trên trang Hàng đợi ----------
def test_running_queue_shows_progress_and_stop(win):
    qp = win.queue_page
    set_items(win, fake_items(win, 2))
    qp.set_running(True, queue=True)
    qp.on_progress(0.42, "Đang ghép khối 3/7")
    pump(0.05)
    assert qp.prog_row.isVisibleTo(qp) and qp.stop_btn.isVisibleTo(qp) and qp.pause_btn.isVisibleTo(qp)
    assert qp.progress.value() == 420 and qp.status.full_text() == "Đang ghép khối 3/7"
    assert qp.stop_btn.text() == "Dừng ngay" and qp.log_btn.text() == "Xem nhật ký"
    qp.set_running(False)
    pump(0.05)
    assert not qp.stop_btn.isVisibleTo(qp) and not qp.pause_btn.isVisibleTo(qp)
    # xuất lẻ (không phải hàng đợi): trang Hàng đợi không hiện Dừng ngay
    qp.set_running(True, queue=False)
    assert not qp.stop_btn.isVisibleTo(qp)
    qp.set_running(False)


def test_stop_button_uses_cancel_path(win, monkeypatch):
    """Dừng ngay = đúng đường Huỷ xuất: hỏi lại rồi job.cancel()."""
    from PySide6.QtWidgets import QMessageBox
    import loopstation.ui.main_window as mw
    calls = []

    class FakeJob:
        def cancel(self):
            calls.append("cancel")

    monkeypatch.setattr(mw.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    old_job = win.job
    win.job = FakeJob()
    try:
        win.queue_page.set_running(True, queue=True)
        win.queue_page.stop_btn.click()
        pump(0.05)
    finally:
        win.job = old_job
        win.queue_page.set_running(False)
    assert calls == ["cancel"]


def test_stop_between_queue_items(win, monkeypatch):
    """Bấm Dừng ngay đúng lúc nghỉ ~300 ms giữa hai mục (chưa có job, hàng đợi vẫn chạy): vẫn hỏi lại, dừng hàng
    đợi, và _run_next đang hẹn giờ không chạy mục tiếp."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    import loopstation.ui.main_window as mw
    asked, started = [], []

    def question(*a, **k):
        asked.append(a[2] if len(a) > 2 else "")
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(mw.QMessageBox, "question", staticmethod(question))
    monkeypatch.setattr(win, "_start_job", lambda *a, **k: started.append(a))
    set_items(win, fake_items(win, 2))
    assert win.job is None
    win._queue_running = True
    win._queue_only = None
    win._queue_results = ["done"]
    win.queue_page.set_running(True, queue=True)
    win.export_tab.set_running(True)
    QTimer.singleShot(300, win._run_next)  # đúng như _on_finished hẹn giờ mục tiếp
    win.queue_page.stop_btn.click()
    pump(0.6)
    assert asked == ["Dừng mục đang xuất và dừng cả hàng đợi?"]
    assert win._queue_running is False and started == []
    assert win.settings.value("queue/was_running") in ("", None)
    assert [i.status for i in win.queue] == ["pending", "pending"]
    assert not win.queue_page.stop_btn.isVisibleTo(win.queue_page)
    assert "Đã dừng hàng đợi." in win.queue_page.status.full_text()


def test_stop_between_items_answer_no_keeps_running(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import loopstation.ui.main_window as mw
    monkeypatch.setattr(mw.QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    win._queue_running = True
    try:
        win.cancel_render()
        assert win._queue_running is True
    finally:
        win._queue_running = False
        win.queue_page.set_running(False)
        win.export_tab.set_running(False)


def test_log_button_goes_to_export(win):
    import loopstation.ui.main_window as mw
    win.go_to(mw.QUEUE_PAGE)
    win.queue_page.log_btn.click()
    pump(0.05)
    assert win.stack.currentIndex() == 2


def test_queue_item_start_does_not_yank_page(win, monkeypatch):
    """Đang xem trang Xuất (hay trang nào khác) khi hàng đợi sang mục mới: không bị kéo sang trang khác."""
    from loopstation.core.ffmpeg_tools import CancelledError
    import loopstation.ui.main_window as mw

    class FakeJob:
        def run(self):
            raise CancelledError()

        def cancel(self):
            pass

    win.go_to(2)
    pump(0.05)
    seen = []
    monkeypatch.setattr(win, "_on_progress", lambda *a: None)
    win._start_job(FakeJob(), "queue", clear_log=False)
    seen.append(win.stack.currentIndex())
    assert win.queue_page.stop_btn.isVisibleTo(win.queue_page)
    t = __import__("time").time()
    while win.job is not None and __import__("time").time() - t < 5:
        pump(0.05)
    assert win.job is None
    assert seen == [2] and win.stack.currentIndex() == 2
    assert "Đã dừng hàng đợi." in win.queue_page.status.full_text()
    win.go_to(mw.QUEUE_PAGE)
    pump(0.05)
    win._start_job(FakeJob(), "queue", clear_log=False)  # đang ở trang Hàng đợi: cũng ở yên
    assert win.stack.currentIndex() == mw.QUEUE_PAGE
    t = __import__("time").time()
    while win.job is not None and __import__("time").time() - t < 5:
        pump(0.05)

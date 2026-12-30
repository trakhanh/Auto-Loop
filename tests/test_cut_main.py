"""Trang Cắt video trong cửa sổ chính: nút thanh bên dưới Tải video, 2 thẻ trang Bắt đầu mở đúng thẻ, nhãn MỚI,
chữ đếm trên nút, giữ máy thức, encoder, hỏi khi thoát. Offscreen, dữ liệu + cài đặt vào thư mục tạm."""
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
    scratch = tempfile.mkdtemp(prefix="ktls_cutmain_")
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
    w._test_mp = mp
    yield w
    w.close()
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec=0.2):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def test_sidebar_button_under_download(win):
    import loopstation.ui.main_window as mw
    assert mw.CUT_PAGE == 7
    sv = win.side.layout()
    order = [sv.itemAt(i).widget() for i in range(sv.count()) if sv.itemAt(i).widget() is not None]
    assert order.index(win.download_btn) + 1 == order.index(win.cut_btn)
    assert order.index(win.tools_label) < order.index(win.download_btn)  # nhóm Công cụ nhanh
    assert order.index(win.cut_btn) < order.index(win.util_label)
    pump(2.5)  # đợi mở dự án ban đầu xong
    assert win.cut_tool_new is not None and not win.cut_tool_new.isHidden()
    win.cut_btn.click()
    pump()
    assert win.stack.currentIndex() == mw.CUT_PAGE
    assert not win.timeline_wrap.isVisible() and not win.guide.isVisible()
    assert win.page_title.isVisible() and "Cắt &amp; đổi tỉ lệ" in win.page_title.text()
    assert win.cut_btn.text().strip() == "Cắt && đổi tỉ lệ"
    assert not win.name_edit.isVisible()
    assert win.settings.value("new/cut_seen") == "1" and win.cut_tool_new.isHidden()
    win.go_to(6)
    pump()
    assert "Tải video" in win.page_title.text()
    win.go_to(0)


def test_reframe_new_tag_own_key(win):
    """MỚI của thẻ Đổi tỉ lệ hàng loạt có khoá riêng new/reframe_seen: mở trang Cắt (thẻ Chia đoạn) chưa tắt;
    mở thẻ Đổi tỉ lệ (bấm thẻ trên trang hoặc thẻ trang chủ) mới tắt."""
    import loopstation.ui.main_window as mw
    pump(2.5)  # dự án trống mở xong thì app tự về trang Bắt đầu — đợi xong rồi mới thử
    win.go_to(0)
    win.cut_page.set_tab("split")
    assert win.settings.value("new/reframe_seen") in (None, "")
    assert not win.home.cards["reframe"].new_tag.isHidden()
    win.go_to(mw.CUT_PAGE)  # mở trang Cắt ở thẻ Chia đoạn
    pump()
    assert win.settings.value("new/cut_seen") == "1"
    assert win.home.cards["cut"].new_tag.isHidden() and win.home.cards["frames"].new_tag.isHidden()
    assert not win.home.cards["reframe"].new_tag.isHidden()  # vẫn ở thẻ Chia đoạn
    win.cut_page.set_tab("reframe")  # như bấm thẻ Đổi tỉ lệ trên trang
    pump()
    assert win.settings.value("new/reframe_seen") == "1"
    assert win.home.cards["reframe"].new_tag.isHidden()
    win.cut_page.set_tab("split")
    win.go_to(0)


def test_reframe_new_tag_from_home_card(win):
    win.settings.setValue("new/reframe_seen", "")
    win.home.cards["reframe"].new_tag.setVisible(True)
    win._home_choice("reframe")
    pump()
    assert win.settings.value("new/reframe_seen") == "1"
    assert win.home.cards["reframe"].new_tag.isHidden()
    win.cut_page.set_tab("split")
    win.go_to(0)


def test_home_cards_open_right_tab(win):
    import loopstation.ui.main_window as mw
    assert not win.home.cards["cut"].property("compact") and not win.home.cards["frames"].property("compact")
    win._home_choice("frames")
    pump()
    assert win.stack.currentIndex() == mw.CUT_PAGE and win.cut_page.tab() == "frames"
    win._home_choice("cut")
    pump()
    assert win.cut_page.tab() == "split"
    assert not win.home.cards["reframe"].property("compact")
    from PySide6.QtWidgets import QLabel
    heads = [lab.text() for lab in win.home.findChildren(QLabel) if lab.text().startswith("Tải video ·")]
    assert heads == ["Tải video · Cắt & đổi tỉ lệ"]  # QLabel vẽ "&&" nguyên văn
    win._home_choice("reframe")
    pump()
    assert win.stack.currentIndex() == mw.CUT_PAGE and win.cut_page.tab() == "reframe"
    win.cut_page.set_tab("split")
    win.go_to(0)


def test_counter_label(win):
    win.cut_page.counterChanged.emit("2/3")
    assert "Cắt && đổi tỉ lệ (2/3)" in win.cut_btn.text()
    assert win.cut_btn.toolTip() == "Cắt & đổi tỉ lệ (2/3)"
    win.cut_page.counterChanged.emit("")
    assert win.cut_btn.text().strip() == "Cắt && đổi tỉ lệ"
    assert ("  Cắt && đổi tỉ lệ" in [f"  {t}" for b, _i, t in win._side_buttons if b is win.cut_btn])


def test_busy_holds_power(win, monkeypatch):
    import loopstation.ui.main_window as mw
    calls = []
    monkeypatch.setattr(mw.power, "hold", lambda key, on: calls.append((key, on)))
    win.cut_page.busyChanged.emit(True)
    win.cut_page.busyChanged.emit(False)
    assert calls == [("cut", True), ("cut", False)]


def test_encoders_reach_cut_page(win):
    win._on_encoders({"h264": ["nvidia", "cpu"], "hevc": ["cpu"], "audio": []})
    assert win.cut_page._encoder == "h264_nvenc"


def test_help_action_opens_cut(win):
    import loopstation.ui.main_window as mw
    pump(2.5)  # dự án trống mở xong thì app tự về trang Bắt đầu — đợi xong rồi mới thử
    win._help_action("cut")
    pump()
    assert win.stack.currentIndex() == mw.CUT_PAGE
    win.go_to(0)


def test_close_asks_when_cutting(win, monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(win.cut_page, "is_busy", lambda: True)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No))
    e = QCloseEvent()
    win.closeEvent(e)
    assert not e.isAccepted() and asked and "cắt video" in asked[0].lower()


def test_shutdown_waits_for_cutting(win, monkeypatch):
    monkeypatch.setattr(win.cut_page, "is_busy", lambda: True)
    monkeypatch.setattr(win.download_page, "is_busy", lambda: False)
    ran = []
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: ran.append(a))
    win._shutdown_countdown(1, 0)
    assert not ran and getattr(win, "_shutdown_waiting", False)


def test_speed_home_card(win):
    """Thẻ trang chủ "Đổi tốc độ hàng loạt" mở đúng thẻ, chữ MỚI tắt sau lần mở đầu; nút trong Hướng dẫn cũng vậy."""
    import loopstation.ui.main_window as mw
    win.settings.setValue("new/speed_seen", "")
    win.home.cards["speed"].new_tag.setVisible(True)
    win._home_choice("speed")
    pump()
    assert win.stack.currentIndex() == mw.CUT_PAGE and win.cut_page.tab() == "speed"
    assert win.settings.value("new/speed_seen") == "1" and win.home.cards["speed"].new_tag.isHidden()
    win.cut_page.set_tab("split")
    win.go_to(0)
    win._help_action("speed")
    assert win.stack.currentIndex() == mw.CUT_PAGE and win.cut_page.tab() == "speed"
    win.cut_page.set_tab("split")
    win.go_to(0)

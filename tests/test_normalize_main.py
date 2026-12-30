"""Trang Chuẩn hoá video trong cửa sổ chính: thanh bên, trang Bắt đầu, nhãn MỚI, nút ở Hướng dẫn, đóng app khi đang chạy."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="module")
def win():
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_normmain_")
    mp.setenv("QT_QPA_PLATFORM", "offscreen")
    mp.setenv("KTLS_DATA_DIR", os.path.join(scratch, "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, 10)
    for k in ("information", "warning"):
        mp.setattr(QMessageBox, k, staticmethod(lambda *a, **k: None))
    from loopstation.core import normalizer as nz
    mp.setattr(nz, "find_encoders", lambda profile, runner: [nz.ENCODERS[0]])
    import loopstation.ui.main_window as mw
    ini = os.path.join(scratch, "s.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    QSettings(ini, QSettings.Format.IniFormat).setValue("ui/welcome_done", "1")
    w = mw.MainWindow()
    w.resize(1440, 900)
    w.show()
    pump(1.0)  # mở xong app tự về trang Bắt đầu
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


def test_page_from_sidebar_home_and_help(win):
    import loopstation.ui.main_window as mw
    assert mw.NORMALIZE_PAGE == 11 and win.nav.button(mw.NORMALIZE_PAGE) is win.normalize_btn
    assert win.normalize_tool_new.isVisibleTo(win) and win.home.cards["normalize"].new_tag.isVisibleTo(win.home)
    win.home.cards["normalize"].click()
    pump()
    assert win.stack.currentIndex() == mw.NORMALIZE_PAGE and win.normalize_btn.isChecked()
    assert win.stack.currentWidget().widget() is win.normalize_page
    assert not win.normalize_tool_new.isVisibleTo(win) and win.home.cards["normalize"].new_tag.isHidden()
    assert "Chuẩn hoá video" in win.page_title.text()
    win.go_to(mw.HOME_PAGE)
    win._help_action("normalize")
    assert win.stack.currentIndex() == mw.NORMALIZE_PAGE


def test_counter_and_keep_awake(win):
    from loopstation.core import power
    win.normalize_page.counterChanged.emit("2/9")
    assert "(2/9)" in win.normalize_btn.text()
    win.normalize_page.counterChanged.emit("")
    assert "(" not in win.normalize_btn.text()
    win.normalize_page.busyChanged.emit(True)
    assert "normalize" in power.holders()
    win.normalize_page.busyChanged.emit(False)
    assert "normalize" not in power.holders()


def test_close_while_running_asks_first(win, monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(win.normalize_page, "is_busy", lambda: True)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: asked.append(a[1]) or QMessageBox.StandardButton.No))
    e = QCloseEvent()
    win.closeEvent(e)
    assert not e.isAccepted() and asked == ["Đang chuẩn hoá video"]

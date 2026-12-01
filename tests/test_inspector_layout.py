"""Trang Video: các thẻ cài đặt nằm dưới trình phát (khung "inspector", như Premiere / CapCut), chia 4 thẻ
Độ dài / Khung hình / Tiếng / Màu & Logo (spec 2026-12-01 mục 3 "Bố cục").

Ở 1440×900 (laptop của nhân viên) thanh thẻ và phần đầu mỗi thẻ phải thấy ngay, không phải cuộn cả trang. Chạy offscreen,
dữ liệu + cài đặt vào thư mục tạm, chữ 10 và 12."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "Mau-Test" / "Du-an-mau - 3 tieng.lsproj"
# Đo bề ngang cần font thật: offscreen không có thư mục font thì Qt dùng font thay thế rộng gấp đôi (cửa sổ không thể
# 1440). Đặt QT_QPA_FONTDIR cho cả lượt pytest lại làm đổi số đo của các test khác → các test dưới đây chạy trong một
# tiến trình con riêng (có font thật), mỗi cỡ chữ một lượt; lượt chính chỉ gọi tiến trình con và báo kết quả.
CHILD_FONT = os.environ.get("KTLS_INSPECTOR_FONT", "")
child = pytest.mark.skipif(not CHILD_FONT, reason="chạy trong tiến trình con có font thật (test_real_fonts)")


@pytest.mark.skipif(bool(CHILD_FONT), reason="đang là tiến trình con")
@pytest.mark.parametrize("font_pt", [10, 12], ids=["chu10", "chu12"])
def test_real_fonts(font_pt, tmp_path):
    import subprocess
    env = dict(os.environ, KTLS_INSPECTOR_FONT=str(font_pt), QT_QPA_PLATFORM="offscreen",
               QT_QPA_FONTDIR=os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    r = subprocess.run([sys.executable, "-m", "pytest", str(Path(__file__)), "-q", "-p", "no:cacheprovider",
                        f"--basetemp={tmp_path / 'bt'}"], cwd=str(ROOT), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    assert r.returncode == 0 and " passed" in r.stdout, r.stdout[-6000:] + r.stderr[-2000:]


def pump(sec: float = 0.2) -> None:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


@pytest.fixture(scope="module")
def win():
    font_pt = int(CHILD_FONT)
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_inspector_")
    mp.setenv("QT_QPA_PLATFORM", "offscreen")
    mp.setenv("KTLS_DATA_DIR", os.path.join(scratch, "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, font_pt)
    for name in ("information", "warning"):
        mp.setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    mp.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    import loopstation.ui.main_window as mw
    ini = os.path.join(scratch, "s.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    seed = QSettings(ini, QSettings.Format.IniFormat)
    seed.setValue("ui/welcome_done", "1")
    seed.setValue("pref/font_pt", font_pt)
    seed.sync()
    w = mw.MainWindow()
    w.resize(1440, 900)
    w.show()
    pump(0.5)
    w.open_project_path(str(SAMPLE))
    w.go_to(0)
    pump(1.5)
    w._test_ini = ini
    yield w
    w._closing = True
    w.close()
    pump(0.1)
    theme.apply(app, 10)
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def _content_need(win) -> int:
    h = win.right_split.height()
    return 300 if h >= 600 else h // 2


def _player_ok(win) -> None:
    """Trình phát vẫn xem được: khung hình ≥ 120 px, không đòi đủ 16:9 theo bề rộng (hình có viền hai bên), hàng nút
    nằm trọn trong trình phát (không bị khung cài đặt che)."""
    pp = win.viewer
    assert pp.view.height() >= 120
    assert pp.view.height() <= int(pp.view.width() * 9 / 16) + 2
    play = pp.play_btn
    bottom = play.mapTo(pp, play.rect().bottomLeft()).y()
    assert play.isVisible() and bottom <= pp.height(), (bottom, pp.height())


def _plain(text: str) -> str:
    return text.replace("&&", "&").replace("●", "").strip()


@child
def test_settings_visible_1440(win):
    from PySide6.QtCore import QRect
    vt = win.video_tab
    assert win.width() == 1440 and win.height() == 900
    assert vt.right_tabs.isVisible()
    bar = vt.right_tabs.tabBar()
    assert bar.isVisible() and not bar.visibleRegion().isEmpty()
    for i in range(vt.right_tabs.count()):
        r = bar.tabRect(i)
        assert bar.rect().contains(r), f"thẻ {i} thò ra ngoài thanh thẻ"
        tl = bar.mapTo(win, r.topLeft())
        assert win.rect().contains(QRect(tl, r.size())), f"thẻ {_plain(vt.right_tabs.tabText(i))} ra ngoài cửa sổ"
    # khung cài đặt dùng được không phải cuộn cả trang: phần nội dung thẻ ≥ 300 px (cột thấp thì ≥ nửa cột)
    assert vt.right_tabs.currentWidget().height() >= _content_need(win)
    for k in vt.TAB_KEYS:
        vt.show_tab(k)
        pump(0.05)
        sa = vt.right_tabs.currentWidget()
        assert sa.isVisible() and sa.verticalScrollBar().value() == 0 and sa.viewport().height() >= 100, k
    vt.show_tab("length")
    # bảng clip chiếm trọn trang, không còn xếp cài đặt xuống dưới phải cuộn cả trang
    area = vt.parentWidget().parentWidget()
    assert vt.height() <= area.viewport().height() + 2


@child
def test_inspector_under_player(win):
    vt = win.video_tab
    rs = win.right_split
    from PySide6.QtCore import Qt
    assert rs.orientation() == Qt.Orientation.Vertical
    assert rs.widget(0) is win.viewer
    assert rs.widget(1) is win.inspector_stack
    assert rs.widget(1).isAncestorOf(vt.right_tabs)
    assert vt.inspector() is vt.inspector()  # luôn cùng một khung
    assert win.inspector_stack.widget(0) is vt.inspector()
    assert win.work.indexOf(rs) == 1  # cột phải của cửa sổ là vạch chia dọc
    assert not hasattr(vt, "settings_btn")  # bỏ nút cuộn "Cài đặt video"
    _player_ok(win)


@child
def test_inspector_hidden_on_music_export(win):
    for idx in (1, 2):
        win.go_to(idx)
        pump(0.2)
        assert win.viewer.isVisible()
        assert not win.inspector_stack.isVisible()
    win.go_to(0)
    pump(0.2)
    assert win.inspector_stack.isVisible() and win.viewer.isVisible()
    import loopstation.ui.main_window as mw
    win.go_to(mw.QUEUE_PAGE)  # trang không có trình phát: cả cột phải ẩn
    pump(0.2)
    assert not win.right_split.isVisible()
    win.go_to(0)
    pump(0.2)


@child
def test_tab_keys_labels_and_show_tab(win):
    vt = win.video_tab
    assert vt.TAB_KEYS == ("length", "frame", "audio", "look")
    assert [_plain(vt.right_tabs.tabText(i)) for i in range(4)] == ["Độ dài", "Khung hình", "Tiếng", "Màu & Logo"]
    for k in reversed(vt.TAB_KEYS):
        vt.show_tab(k)
        assert vt.right_tabs.currentIndex() == vt.TAB_KEYS.index(k)
    vt.show_tab("length")


@child
def test_tab_contents(win):
    vt = win.video_tab

    def page(key):
        return vt.right_tabs.widget(vt.TAB_KEYS.index(key))

    for wd in (vt.fit, vt.image_dur, vt.fade_out, vt.fit_tiles):
        assert page("frame").isAncestorOf(wd)
    for wd in (vt.source, vt.denoise):
        assert page("audio").isAncestorOf(wd)
        assert not page("frame").isAncestorOf(wd)
    for wd in (vt.target, vt.order, vt.intro):
        assert page("length").isAncestorOf(wd)
    assert page("look").isAncestorOf(vt.look)


@child
def test_custom_dots_per_tab(win):
    vt = win.video_tab
    fi, ai = vt.TAB_KEYS.index("frame"), vt.TAB_KEYS.index("audio")
    saved = (vt.fit.currentIndex(), vt.fade_out.value(), vt.source.currentIndex())
    from loopstation.ui.video_tab import set_combo
    set_combo(vt.fit, "letterbox")
    vt.fade_out.setValue(3.0)
    set_combo(vt.source, "mix")
    vt._update_enabled()
    assert "●" not in vt.right_tabs.tabText(fi) and "●" not in vt.right_tabs.tabText(ai)
    set_combo(vt.source, "off")
    vt._update_enabled()
    assert "●" not in vt.right_tabs.tabText(fi) and "●" in vt.right_tabs.tabText(ai)
    set_combo(vt.source, "mix")
    vt.fade_out.setValue(5.0)
    vt._update_enabled()
    assert "●" in vt.right_tabs.tabText(fi) and "●" not in vt.right_tabs.tabText(ai)
    vt.fit.setCurrentIndex(saved[0])
    vt.fade_out.setValue(saved[1])
    vt.source.setCurrentIndex(saved[2])
    vt._update_enabled()


@child
def test_split_state_remembered(win):
    from PySide6.QtCore import QSettings
    win.go_to(0)
    pump(0.2)
    rs = win.right_split
    st = QSettings(win._test_ini, QSettings.Format.IniFormat)
    win._save_viewer_split()
    st.sync()
    assert st.value("ui/viewer_split") is None  # chưa tự kéo: không lưu, lần sau vẫn tự đặt theo cột
    total = sum(rs.sizes())
    rs.setSizes([total // 2, total - total // 2])
    rs.splitterMoved.emit(total // 2, 1)  # = người dùng kéo vạch chia
    pump(0.1)
    win._save_viewer_split()
    st.sync()
    assert st.value("ui/viewer_split") is not None
    win._vsplit_user = False  # trả lại như lúc chưa kéo cho các test sau
    win._vsplit_state = None


@child
def test_wide_viewer_still_widens_column(win):
    win.go_to(0)
    pump(0.2)
    before = win.right_split.width()
    win.viewer.wide_btn.click()
    pump(0.6)
    assert win.right_split.width() > before + 40
    assert win.inspector_stack.isVisible()  # khung cài đặt vẫn ở dưới, chỉ cột rộng ra
    win.viewer.wide_btn.click()
    pump(0.6)
    assert abs(win.right_split.width() - before) <= 6


@child
def test_restore_banner_keeps_settings_usable(win):
    """Dải "Lần trước app bị tắt đột ngột…" chiếm thêm một hàng: khung cài đặt vẫn đủ dùng, trình phát vẫn xem được."""
    win.go_to(0)
    win.restore_text.setText("Lần trước app bị tắt đột ngột (mất điện, máy khởi động lại…). Đã khôi phục dự án.")
    win.restore_banner.setVisible(True)
    pump(0.4)
    try:
        content = win.video_tab.right_tabs.currentWidget().height()
        assert content >= (220 if CHILD_FONT == "10" else 200), content
        _player_ok(win)
    finally:
        win.restore_banner.setVisible(False)
        pump(0.3)


@child
def test_double_click_handle_resets_auto_split(win):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    win.go_to(0)
    pump(0.2)
    rs = win.right_split
    auto = rs.sizes()
    total = sum(auto)
    rs.setSizes([total - 150, 150])
    rs.splitterMoved.emit(total - 150, 1)  # = người dùng kéo
    pump(0.1)
    win._save_viewer_split()
    st = QSettings(win._test_ini, QSettings.Format.IniFormat)
    assert st.value("ui/viewer_split") is not None and rs.sizes() != auto
    handle = rs.handle(1)
    QTest.mouseDClick(handle, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, handle.rect().center())
    pump(0.2)
    assert not win._vsplit_user and win._vsplit_state is None
    st.sync()
    assert st.value("ui/viewer_split") is None
    assert all(abs(a - b) <= 3 for a, b in zip(rs.sizes(), auto)), (rs.sizes(), auto)
    assert win.video_tab.right_tabs.currentWidget().height() >= _content_need(win)


def test_no_source_points_to_old_tab_name():
    """Thẻ "Khung & Tiếng" đã tách thành "Khung hình" và "Tiếng": không chữ nào trong giao diện còn chỉ tới thẻ cũ."""
    bad = []
    for f in (ROOT / "loopstation" / "ui").rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        for old in ("Khung & Tiếng", "Khung && Tiếng", "Khung &amp; Tiếng"):
            if old in text:
                bad.append(f"{f.name}: {old}")
    assert not bad, bad

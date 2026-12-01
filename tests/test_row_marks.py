"""Bảng clip: ghim / clip mở đầu bấm được ngay trên dòng, thanh "Dòng đã chọn" luôn hiện, dòng trạng thái một dòng.

Xem docs/superpowers/specs/2026-12-01-lam-lai-trai-nghiem-doi-ti-le-design.md (mục 3). Chạy offscreen, cài đặt vào
thư mục tạm — không đụng dữ liệu thật của app."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VIDEO = sorted((ROOT / "Mau-Test" / "Video").glob("*.mp4"))
MUSIC = sorted((ROOT / "Mau-Test" / "Nhac").glob("*.mp3"))
need_media = pytest.mark.skipif(len(VIDEO) < 3 or len(MUSIC) < 2, reason="thiếu Mau-Test/")
_KEEP: list = []  # giữ sống các trang thử tới hết module (theme.apply ở bài sau duyệt mọi widget)


@pytest.fixture(scope="module")
def env():
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_rowmarks_")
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
    settings = QSettings(os.path.join(scratch, "s.ini"), QSettings.Format.IniFormat)
    yield app, settings
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec: float = 0.15) -> None:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def video_tab(env):
    from loopstation.core.project import ClipItem, VideoSettings
    from loopstation.ui import video_tab as vt
    _app, settings = env
    tab = vt.VideoTab(settings)
    _KEEP.append(tab)
    tab.load(VideoSettings(clips=[ClipItem(str(p), count=3) for p in VIDEO[:3]]))
    tab.resize(1000, 800)
    tab.show()
    tab.activateWindow()
    pump(0.3)
    return tab


def click_mark(lst, row: int, col: int, half: str) -> None:
    """Bấm vào nửa trái / nửa phải của ô cột biểu tượng ở dòng `row`."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    rect = lst.visualRect(lst.indexFromItem(lst.topLevelItem(row), col))
    assert rect.width() > 0, "cột biểu tượng phải hiện"
    x = rect.left() + rect.width() // 4 if half == "left" else rect.right() - rect.width() // 4
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(x, rect.center().y()))
    pump(0.05)


@need_media
def test_pin_click_toggles_and_undo(env):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from loopstation.ui import video_tab as vt
    tab = video_tab(env)
    assert not tab.collect().clips[0].pinned
    click_mark(tab.list, 0, vt.COL_MARK, "left")
    assert tab.collect().clips[0].pinned
    assert not tab.collect().clips[1].pinned
    tab.list.setFocus()
    QTest.keyClick(tab.list, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    pump(0.05)
    assert not tab.collect().clips[0].pinned, "Ctrl+Z bỏ đúng một lần bấm ghim"


@need_media
def test_mark_click_keeps_selection(env):
    from loopstation.ui import video_tab as vt
    tab = video_tab(env)
    tab.list.clearSelection()
    tab.list.topLevelItem(1).setSelected(True)
    click_mark(tab.list, 0, vt.COL_MARK, "left")
    clips = tab.collect().clips
    assert clips[0].pinned and not clips[1].pinned  # dòng bấm, không phải dòng đang bôi đen
    assert [it for it in tab.list.selectedItems()] == [tab.list.topLevelItem(1)]  # bấm biểu tượng không đổi dòng chọn


@need_media
def test_opener_click(env):
    from loopstation.ui import video_tab as vt
    tab = video_tab(env)
    click_mark(tab.list, 0, vt.COL_MARK, "right")
    clips = tab.collect().clips
    assert clips[0].opener > 0 and not clips[0].pinned
    click_mark(tab.list, 0, vt.COL_MARK, "right")
    assert tab.collect().clips[0].opener == 0


@need_media
def test_mark_column_position(env):
    from loopstation.ui import video_tab as vt
    tab = video_tab(env)
    assert vt.COL_MARK == 9
    assert tab.list.header().visualIndex(vt.COL_MARK) == 1
    assert [m.key for m in tab.list.marks()] == ["pin", "opener"]


@need_media
def test_pin_tip_mentions_shuffle(env):
    from loopstation.ui import video_tab as vt
    tab = video_tab(env)
    vt.set_combo(tab.order, "list")
    pump(0.05)
    pin = next(m for m in tab.list.marks() if m.key == "pin")
    assert "chỉ có tác dụng khi Thứ tự clip là Ngẫu nhiên" in pin.tip
    vt.set_combo(tab.order, "shuffle")
    pump(0.05)
    assert "chỉ có tác dụng khi" not in pin.tip


@need_media
def test_sel_bar_states(env):
    tab = video_tab(env)
    tab.list.clearSelection()
    pump(0.05)
    assert tab.sel_bar.isVisibleTo(tab)
    assert "Bôi đen" in tab.sel_label.text()
    assert not tab.bulk_apply.isEnabled()
    assert "chưa chọn" in tab.bulk_apply.toolTip().lower()
    for k in (0, 1):
        tab.list.topLevelItem(k).setSelected(True)
    pump(0.05)
    assert "2 dòng đã chọn" in tab.sel_label.text()
    assert tab.bulk_apply.isEnabled()
    tab.bulk.setText("5")
    tab.bulk_apply.click()
    clips = tab.collect().clips
    assert (clips[0].count, clips[1].count, clips[2].count) == (5, 5, 3)
    assert tab.bulk_drop.isVisibleTo(tab)  # menu ×1 / ×10 / ×70 / 10p / 1h: nút ▾ riêng, nhìn thấy rõ


@need_media
def test_no_collapsed_tools(env):
    tab = video_tab(env)
    assert not hasattr(tab, "more_tools")
    for wd in (tab.bulk_cut_start, tab.bulk_cut_end, tab.bulk_loop, tab.bulk_next, tab.undo_btn):
        assert wd.isVisibleTo(tab)


@need_media
def test_status_line_single_line(env):
    tab = video_tab(env)
    tab.set_ready("<b>Sẵn sàng:</b> 6 dòng · dài 3:00:00 · không intro / outro · nhạc 10 bài · giữ tiếng gốc "
                  "(3 file có tiếng) → <b>tên tự đặt.mp4</b>")
    pump(0.1)
    line = tab.status_line
    assert line.isVisibleTo(tab)
    assert line.height() <= 2 * line.fontMetrics().height() + 16, line.height()
    assert "Sẵn sàng" in tab.status_text.full_text()
    assert tab.ready_add.isVisibleTo(tab) and tab.ready_add.text() == "Thêm vào hàng đợi"
    assert tab.preview_toggle.text() == "Xem thứ tự"
    assert not hasattr(tab, "shuffle_bar") or not tab.shuffle_bar.isVisibleTo(tab)
    # lỗi: chuyển tông cảnh báo, nói việc cần làm
    tab.set_problem("Chưa bật clip nào — tick ít nhất một dòng")
    pump(0.05)
    assert line.property("tone") == "warn"
    assert "tick" in tab.status_text.full_text()
    tab.set_ready("<b>Sẵn sàng:</b> 6 dòng")
    assert line.property("tone") != "warn"


@need_media
def test_shuffle_buttons_in_detail(env):
    tab = video_tab(env)
    tab.set_ready("<b>Sẵn sàng:</b> 3 dòng · số mầm 1")
    tab.set_shuffle("<b>Thứ tự sẽ xuất</b>: 1. A → 2. B", [1, 0], "Xem đủ thứ tự (3 dòng)…")
    pump(0.05)
    assert tab.reshuffle_btn.isVisibleTo(tab)  # Trộn lại trên dòng trạng thái
    assert not tab.order_detail.isVisibleTo(tab)  # chi tiết gập tới khi bấm Xem thứ tự
    tab.preview_toggle.click()
    pump(0.3)
    assert tab.order_detail.isVisibleTo(tab)
    assert tab.shuffle_more.isVisibleTo(tab) and tab.shuffle_keep.isVisibleTo(tab) and tab.template_btn.isVisibleTo(tab)
    tab.preview_toggle.click()
    pump(0.3)


@need_media
def test_music_pin_icon(env):
    from loopstation.core.project import MusicSettings, MusicTrack
    from loopstation.ui import music_tab as mt
    _app, settings = env
    tab = mt.MusicTab(settings)
    _KEEP.append(tab)
    tab.load(MusicSettings(tracks=[MusicTrack(path=str(m)) for m in MUSIC[:3]]))
    tab.resize(1200, 800)
    tab.show()
    pump(0.3)
    assert [m.key for m in tab.list.marks()] == ["pin"]
    assert tab.list.header().visualIndex(mt.COL_MARK) == 1
    click_mark(tab.list, 1, mt.COL_MARK, "left")
    tracks = tab.collect().tracks
    assert tracks[1].pinned and not tracks[0].pinned
    click_mark(tab.list, 1, mt.COL_MARK, "left")
    assert not tab.collect().tracks[1].pinned

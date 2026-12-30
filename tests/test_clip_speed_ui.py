"""Bảng clip ở Ghép video: cột Tốc độ, nút Tốc độ cho các dòng đang chọn, Hoàn tác, thời lượng đổi theo ngay."""
import os
import subprocess

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QStyleOptionViewItem  # noqa: E402

from loopstation.core import ffmpeg_tools as ft  # noqa: E402
from loopstation.core.project import ClipItem, VideoSettings  # noqa: E402

_KEEP: list = []


@pytest.fixture()
def media(tmp_path):
    v, img = tmp_path / "loop.mp4", tmp_path / "anh.png"
    subprocess.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=6",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True)
    subprocess.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=320x180", "-frames:v", "1",
                    str(img)], check=True)
    return str(v), str(img)


def _tab(tmp_path, clips):
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme, video_tab as vt
    theme.apply(app, 10)
    tab = vt.VideoTab(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    _KEEP.append(tab)
    tab.resize(1500, 800)
    tab.show()
    tab.load(VideoSettings(clips=clips))
    app.processEvents()
    return tab, vt


def _clips(tab):
    return [tab._clip_from_item(it) for it in tab.list.items()]


def test_speed_column_shows_and_length_follows(media, tmp_path):
    tab, vt = _tab(tmp_path, [ClipItem(media[0], count=10), ClipItem(media[0], count=10, speed=2.0)])
    a, b = tab.list.items()
    assert (a.text(vt.COL_SPEED), b.text(vt.COL_SPEED)) == ("1x", "2x")
    assert (a.text(vt.COL_DUR), b.text(vt.COL_DUR)) == ("1:00", "0:30")
    assert "2x" in b.data(vt.COL_NAME, vt.w.ROLE_SUB) and "1x" not in a.data(vt.COL_NAME, vt.w.ROLE_SUB)


def test_speed_menu_applies_to_selected_rows_and_undo(media, tmp_path):
    tab, vt = _tab(tmp_path, [ClipItem(media[0]) for _ in range(3)])
    rows = tab.list.items()
    assert not tab.speed_btn.isEnabled()  # chưa chọn dòng nào
    rows[0].setSelected(True)
    rows[2].setSelected(True)
    assert tab.speed_btn.isEnabled()
    act = next(a for a in tab.speed_menu.actions() if a.data() == 1.5)
    act.trigger()
    assert [c.speed for c in _clips(tab)] == [1.5, 1.0, 1.5]
    tab.undo()
    assert [c.speed for c in _clips(tab)] == [1.0, 1.0, 1.0]


def test_keep_sound_choice(media, tmp_path):
    tab, _vt = _tab(tmp_path, [ClipItem(media[0], speed=2.0), ClipItem(media[0], speed=2.0)])
    tab.list.items()[0].setSelected(True)
    tab.speed_menu.aboutToShow.emit()
    assert tab.speed_sound.isChecked()  # mặc định giữ tiếng
    tab.speed_sound.trigger()
    assert [c.speed_mute for c in _clips(tab)] == [True, False]
    tab.speed_menu.aboutToShow.emit()
    assert not tab.speed_sound.isChecked()


def test_type_any_speed_in_the_cell(media, tmp_path):
    tab, vt = _tab(tmp_path, [ClipItem(media[0])])
    it = tab.list.items()[0]
    index = tab.list.indexFromItem(it, vt.COL_SPEED)
    dele = tab.list.itemDelegateForColumn(vt.COL_SPEED)
    ed = dele.createEditor(tab.list.viewport(), QStyleOptionViewItem(), index)
    assert isinstance(ed, QDoubleSpinBox) and (ed.minimum(), ed.maximum()) == (0.5, 4.0)
    ed.setValue(1.35)
    dele.setModelData(ed, tab.list.model(), index)
    assert it.text(vt.COL_SPEED) == "1.35x" and _clips(tab)[0].speed == 1.35


def test_photo_has_no_speed(media, tmp_path):
    tab, vt = _tab(tmp_path, [ClipItem(media[1]), ClipItem(media[0])])
    img, vid = tab.list.items()
    assert img.text(vt.COL_SPEED) == "—"
    index = tab.list.indexFromItem(img, vt.COL_SPEED)
    assert tab.list.itemDelegateForColumn(vt.COL_SPEED).createEditor(None, QStyleOptionViewItem(), index) is None
    img.setSelected(True)
    vid.setSelected(True)
    tab._set_speed(2.0)
    assert [c.speed for c in _clips(tab)] == [1.0, 2.0]


def test_duplicate_copy_and_loop_estimate_keep_speed(media, tmp_path):
    tab, vt = _tab(tmp_path, [ClipItem(media[0], speed=2.0, speed_mute=True, plays_mode="duration", play_seconds=30)])
    it = tab.list.items()[0]
    assert "10 lần" in it.text(vt.COL_DUR)  # 6 s phát 2x = 3 s mỗi lần → 10 lần đủ 30 s
    it.setSelected(True)
    tab._duplicate_selected()
    tab._copy_rows()
    tab._paste_rows()
    assert [(c.speed, c.speed_mute) for c in _clips(tab)] == [(2.0, True)] * 3


def test_narrow_table_hides_speed_before_existing_columns(media, tmp_path):
    """Bảng hẹp dần: cột Tốc độ (đã ghi dưới tên clip, có nút riêng) nhường chỗ trước Sang clip, Đoạn lấy, Nối loop."""
    tab, vt = _tab(tmp_path, [ClipItem(media[0], speed=2.0)])
    assert not tab.list.isColumnHidden(vt.COL_SPEED)
    hidden = False
    for width in range(1500, 500, -20):
        tab.resize(width, 800)
        QApplication.processEvents()
        tab._fit_cols()
        if tab.list.isColumnHidden(vt.COL_SPEED):
            hidden = True
        else:
            assert not tab.list.isColumnHidden(vt.COL_NEXTXF)
    assert hidden


def test_other_speed_from_menu(media, tmp_path, monkeypatch):
    tab, vt = _tab(tmp_path, [ClipItem(media[0], speed=2.0), ClipItem(media[0])])
    tab.list.items()[0].setSelected(True)
    asked = []

    def ask(_parent, _title, _label, value, low, high, decimals, *a, **k):
        asked.append((value, low, high, decimals))
        return 1.35, True
    monkeypatch.setattr(vt.QInputDialog, "getDouble", staticmethod(ask))
    tab.speed_other.trigger()
    assert asked == [(2.0, 0.5, 4.0, 2)] and [c.speed for c in _clips(tab)] == [1.35, 1.0]

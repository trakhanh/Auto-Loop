"""Khung xuất gộp ở thẻ Khung hình (spec 2026-12-01 mục 4): tỉ lệ + cỡ + cách lấp khung một chỗ, trang Xuất chỉ còn
dòng tóm tắt "Khung 1080×1080 (1:1) · Nền mờ — Đổi", hộp Xuất hàng loạt hiện dòng khung xuất (chỉ đọc).

Chạy offscreen, dữ liệu + cài đặt vào thư mục tạm."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WIDE = [p for p in sorted((ROOT / "Mau-Test" / "Video").glob("*.mp4")) if "9x16" not in p.name]
_KEEP: list = []


def pump(sec: float = 0.2) -> None:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def wait_for(cond, sec: float = 20.0) -> bool:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(a, 10)
    return a


@pytest.fixture
def panel(app):
    from loopstation.ui.frame_panel import FramePanel
    p = FramePanel()
    _KEEP.append(p)
    p.resize(420, 200)
    p.show()
    return p


# ---------- FramePanel ----------
def test_roundtrip_old_keys(panel):
    for key in ("1080p", "vertical", "square", "source", "4k", "4:5@1080", "720p", "1440p", "9:16@720"):
        panel.set_key(key)
        assert panel.key() == key, key


def test_set_key_is_quiet_and_corrupt_falls_back(panel):
    got = []
    panel.changed.connect(lambda: got.append(1))
    panel.set_key("square")
    assert got == []  # nạp dự án không phải thao tác của người dùng
    panel.set_key(["rác"])  # dự án hỏng: không văng lỗi, về mặc định
    assert panel.key() == "1080p"


def test_size_hidden_for_source(panel):
    panel.set_key("1080p")
    panel.ratio.setCurrentIndex(panel.ratio.findData("source"))
    assert panel.key() == "source"
    assert panel.size.isHidden()
    panel.ratio.setCurrentIndex(panel.ratio.findData("1:1"))
    assert not panel.size.isHidden() and panel.key() == "square"


def test_pick_emits_changed_and_new_key(panel):
    panel.set_key("1080p")
    got = []
    panel.changed.connect(lambda: got.append(panel.key()))
    panel.ratio.button(panel.ratio.findData("4:5")).click()
    panel.size.button(panel.size.findData("1080")).click()  # đã là 1080: bấm lại không tính là đổi
    assert got == ["4:5@1080"]
    assert panel.key() == "4:5@1080"
    assert "1080×1350" in panel.dims.text()


def test_source_hint_and_match(panel):
    panel.set_key("4k")
    panel.set_source((1920, 1080, 30.0), 30.0, (3840, 2160))
    assert "không nét hơn" in panel.hint.text() and not panel.match_btn.isHidden()
    fps = []
    panel.fpsMatchRequested.connect(lambda: fps.append(1))
    panel.match_btn.click()
    assert panel.key() == "1080p" and fps == [1]
    panel.set_source((1920, 1080, 30.0), 30.0, (1920, 1080))
    assert panel.match_btn.isHidden() and "Bằng clip gốc" in panel.hint.text()
    panel.set_source(None, 30.0)
    assert panel.hint.isHidden() and panel.match_btn.isHidden()


def test_fit_choices_six():
    from loopstation.ui import frame_panel as fp
    assert [k for k, _ in fp.FIT_CHOICES] == ["letterbox", "blur", "crop", "crop_l", "crop_r", "stretch"]
    assert fp.fit_name("stretch").startswith("Kéo giãn") and fp.fit_name("blur") == "Nền mờ"
    assert fp.frame_summary("square", "blur") == "Khung 1080×1080 (1:1) · Nền mờ"
    assert fp.frame_summary("source", "letterbox", (1280, 720)) == "Khung 1280×720 (theo clip đầu) · Viền đen"


def test_profile_describe_uses_frame_label():
    from loopstation.core import profiles
    text = profiles.describe({"export": {"resolution": "4:5@1080"}})
    assert "1080×1350" in text and "4:5@1080" not in text


# ---------- cửa sổ chính ----------
@pytest.fixture(scope="module")
def win(app):
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_frame_panel_")
    mp.setenv("KTLS_DATA_DIR", os.path.join(scratch, "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    for name in ("information", "warning"):
        mp.setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    mp.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    import loopstation.ui.main_window as mw
    ini = os.path.join(scratch, "s.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    QSettings(ini, QSettings.Format.IniFormat).setValue("ui/welcome_done", "1")
    w = mw.MainWindow()
    w.resize(1440, 900)
    w.show()
    pump(0.8)
    yield w
    w._closing = True
    w.close()
    pump(0.1)
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def _project(resolution: str, fit: str):
    from loopstation.core.project import ClipItem, Project
    p = Project(name="Khung thử", output_kind="video_only")
    p.video.clips = [ClipItem(str(WIDE[0]), count=2)]
    p.video.length_mode = "manual"
    p.video.fit = fit
    p.export.resolution = resolution
    return p


needs_video = pytest.mark.skipif(not WIDE, reason="thiếu Mau-Test/Video")


@needs_video
def test_project_roundtrip(win):
    win.load_project(_project("vertical", "stretch"))
    pump(0.3)
    proj = win.collect_project()
    assert proj.export.resolution == "vertical" and proj.video.fit == "stretch"
    assert "Kéo giãn" in win.video_tab.fit.currentText()
    assert win.video_tab.frame.key() == "vertical"
    win.load_project(_project("4:5@1080", "crop_l"))
    pump(0.3)
    proj = win.collect_project()
    assert proj.export.resolution == "4:5@1080" and proj.video.fit == "crop_l"
    # đổi khung ở thẻ Khung hình → dự án lưu khoá mới
    fr = win.video_tab.frame
    fr.ratio.button(fr.ratio.findData("1:1")).click()
    assert win.collect_project().export.resolution == "square"


@needs_video
def test_export_summary_and_jump(win):
    win.load_project(_project("vertical", "blur"))
    assert wait_for(lambda: "1080×1920" in win.export_tab.frame_summary.text())
    assert "Nền mờ" in win.export_tab.frame_summary.text()
    assert not hasattr(win.export_tab, "resolution") and not hasattr(win.export_tab, "match_btn")
    win.go_to(2)
    pump(0.1)
    win.video_tab.show_tab("length")
    win.export_tab.frameEditRequested.emit()
    pump(0.1)
    assert win.stack.currentIndex() == 0
    assert win.video_tab.right_tabs.currentIndex() == 1
    # đổi khung → tóm tắt trang Xuất đổi theo
    fr = win.video_tab.frame
    fr.ratio.button(fr.ratio.findData("1:1")).click()
    assert wait_for(lambda: "1080×1080" in win.export_tab.frame_summary.text())


@needs_video
def test_fit_note_when_all_match(win):
    win.load_project(_project("1080p", "letterbox"))
    vt = win.video_tab
    assert wait_for(lambda: "Mọi clip đúng tỉ lệ" in vt.fit_note.text())
    assert vt._f_img.isRowVisible(vt.fit_note) and not vt._f_img.isRowVisible(vt.fit_tiles)
    vt.frame.ratio.button(vt.frame.ratio.findData("1:1")).click()
    assert wait_for(lambda: vt._f_img.isRowVisible(vt.fit_tiles))
    assert "Mọi clip" not in vt.fit_note.text()
    assert vt.fit.itemText(vt.fit.findData("crop_l")) == "Cắt · giữ trái"  # clip ngang trong khung vuông
    # ảnh xem trước dựng xong rồi mới sang test sau (luồng dựng ảnh không chạy dở lúc tắt)
    assert wait_for(lambda: vt.fit_tiles.loaded() and vt.aspect_bar.tiles.loaded(), 30)


def test_batch_dialog_shows_frame(app, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QLabel
    from loopstation.core import encoders
    from loopstation.core.project import Project
    from loopstation.ui.batch_dialog import BatchDialog
    t = Project(name="Mẫu", output_kind="video_music")
    t.export.resolution = "square"
    t.export.quality = "high"
    t.video.fit = "blur"
    dlg = BatchDialog(t, QSettings(str(tmp_path / "b.ini"), QSettings.Format.IniFormat))
    _KEEP.append(dlg)
    texts = [lb.text() for lb in dlg.findChildren(QLabel)]
    line = next((x for x in texts if encoders.frame_label("square") in x), "")
    assert line and "Nền mờ" in line and "Cao" in line and "Video › Khung hình" in line
    assert dlg.form.isRowVisible(dlg.frame_line)
    dlg._switch_kind("music_only")
    assert not dlg.form.isRowVisible(dlg.frame_line)

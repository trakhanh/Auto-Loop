"""Trang Cắt video (giao diện, offscreen): 2 thẻ, thêm video, cài đặt nhớ, Dự kiến, chạy / Dừng / chạy lại.
Video mẫu tạo bằng FFmpeg; dữ liệu + cài đặt vào thư mục tạm."""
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
def env():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_cutpage_"))
    mp.setenv("QT_QPA_PLATFORM", "offscreen")
    mp.setenv("KTLS_DATA_DIR", str(scratch / "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, 10)
    mp.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    mp.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    from loopstation.core import ffmpeg_tools
    src = scratch / "src"
    src.mkdir()
    ff = ffmpeg_tools.ffmpeg()
    for name, secs in (("mua.mp4", 6), ("lua.mp4", 4)):
        r = ffmpeg_tools.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                              f"testsrc=size=320x180:rate=25:duration={secs}", "-f", "lavfi", "-i",
                              f"sine=frequency=440:duration={secs}", "-c:v", "libx264", "-g", "25", "-pix_fmt",
                              "yuv420p", "-c:a", "aac", "-shortest", str(src / name)])
        assert r.returncode == 0, r.stderr
    (src / "ghi-chu.txt").write_text("không phải video", encoding="utf-8")
    (src / "con").mkdir()  # thư mục con: video dọc 180×320 (thẻ Đổi tỉ lệ, ô "Cả thư mục con")
    r = ffmpeg_tools.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=25:duration=3",
                          "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", str(src / "con" / "doc.mp4")])
    assert r.returncode == 0, r.stderr
    yield src
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec=0.1):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def wait(cond, limit=20.0):
    t = time.time()
    while time.time() - t < limit:
        pump(0.05)
        if cond():
            return True
    return False


@pytest.fixture
def settings(env, tmp_path):
    from PySide6.QtCore import QSettings
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    s.setValue("cut/folder", str(tmp_path / "out"))
    s.setValue("cut/frames_folder", str(tmp_path / "anh"))
    s.setValue("cut/reframe_folder", str(tmp_path / "rf"))
    return s


@pytest.fixture
def page(settings):
    from loopstation.ui.cut_page import CutPage
    p = CutPage(settings)
    p.resize(1200, 800)
    p.show()
    yield p
    if p.is_busy():
        p.stop()
        wait(lambda: not p.is_busy())
    dispose(p)


def dispose(*widgets):
    """Xoá hẳn widget (không chỉ đóng): widget còn sống làm các test đổi bộ màu sau chạy rất chậm."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for wd in widgets:
        wd.close()
        wd.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    pump(0.05)


def add_ready(page, *paths):
    page.add_files([str(x) for x in paths])
    assert wait(lambda: all(page.tree.topLevelItem(i).text(1) for i in range(page.tree.topLevelItemCount())))


# ---------- Task 4: giao diện, cài đặt, Dự kiến ----------
def test_tabs_switch_and_remember(page, settings):
    page.set_tab("frames")
    assert page.tabs.currentData() == "frames" and page.side_stack.currentIndex() == 3
    assert "ảnh" in page.start_btn.text().lower()
    page.set_tab("split")
    assert "chia" in page.start_btn.text().lower()
    page.set_tab("frames")
    page.save()
    assert settings.value("cut/tab") == "frames"


def test_add_files_and_folder(page, env):
    page.add_files([str(env)])  # thư mục → các video cấp đầu (bỏ file .txt)
    page.add_files([str(env / "mua.mp4")])  # trùng → bỏ qua
    assert sorted(Path(p).name for p in page.files()) == ["lua.mp4", "mua.mp4"]
    assert wait(lambda: page.tree.topLevelItem(0).text(1) and page.tree.topLevelItem(1).text(1))
    texts = {page.tree.topLevelItem(i).text(0): page.tree.topLevelItem(i) for i in range(2)}
    assert texts["mua.mp4"].text(1) == "00:00:06" and texts["mua.mp4"].text(2) == "320×180"


def test_untick_excludes(page, env):
    from PySide6.QtCore import Qt
    add_ready(page, env / "mua.mp4", env / "lua.mp4")
    page.tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
    assert len(page.files()) == 1


def test_files_remembered(settings, env):
    from loopstation.ui.cut_page import CutPage
    a = CutPage(settings)
    a.add_files([str(env / "mua.mp4")])
    a.save()
    b = CutPage(settings)
    assert [Path(p).name for p in b.files()] == ["mua.mp4"]
    dispose(a, b)


def test_estimate_and_invalid_blocks_start(page, env):
    add_ready(page, env / "mua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(3)
    assert "3 đoạn" in page.estimate_label.text() and page.start_btn.isEnabled()
    page.mode_radio["marks"].setChecked(True)
    page.marks_edit.setText("00:75:00")
    assert "00:75:00" in page.estimate_label.text() and not page.start_btn.isEnabled()
    page.marks_edit.setText("00:00:02")
    assert "2 đoạn" in page.estimate_label.text() and page.start_btn.isEnabled()


def test_frames_estimate(page, env):
    add_ready(page, env / "mua.mp4")
    page.set_tab("frames")
    page.frame_radio["every_sec"].setChecked(True)
    page.sec_spin.setValue(2.0)
    assert "3 ảnh" in page.frames_estimate.text()


def test_fast_locks_aspect(page, env):
    add_ready(page, env / "mua.mp4")
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("9:16"))
    assert not page.split_tiles.isHidden()
    page.exact_box.setCurrentIndex(page.exact_box.findData(False))
    assert not page.aspect_box.isEnabled() and page.split_tiles.isHidden()
    page.exact_box.setCurrentIndex(page.exact_box.findData(True))
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("keep"))
    assert page.aspect_box.isEnabled() and page.split_tiles.isHidden()


def test_settings_persist(settings):
    from loopstation.ui.cut_page import CutPage
    a = CutPage(settings)
    a.mode_radio["random"].setChecked(True)
    a.rmin_edit.setText("00:00:15")
    a.rmax_edit.setText("00:01:00")
    a.aspect_box.setCurrentIndex(a.aspect_box.findData("1:1"))
    a.split_tiles.picked.emit("crop")  # bấm ô "Cắt · giữa" ở "Khi đổi tỉ lệ"
    a.frame_radio["scene"].setChecked(True)
    a.scene_spin.setValue(25)
    a.save()
    b = CutPage(settings)
    assert b.split.mode == "random" and b.split.rmin == 15 and b.split.rmax == 60
    assert b.split.aspect == "1:1" and b.split.fit == "crop" and b.mode_radio["random"].isChecked()
    assert "Cắt · giữa" in b.split_fit_label.text()
    assert b.frames.mode == "scene" and b.frames.scene == 25 and b.rmin_edit.text() == "00:00:15"
    dispose(a, b)


def test_empty_list_cannot_start(page):
    assert not page.start_btn.isEnabled()


# ---------- Task 5: chạy, Dừng, chạy lại ----------
def outs(tmp_path, sub, ext):
    return sorted((tmp_path / sub).rglob(f"*.{ext}"))


def test_run_split_end_to_end(page, env, tmp_path):
    add_ready(page, env / "mua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(2)
    busy = []
    page.busyChanged.connect(busy.append)
    page.start()
    assert page.is_busy() and page.start_btn.text() == "Dừng"
    assert wait(lambda: not page.is_busy(), 60)
    assert busy == [True, False]
    assert len(outs(tmp_path, "out", "mp4")) == 2
    key = str(env / "mua.mp4")
    assert page.status["split"][key] == "done" and "2 đoạn" in page.tree.topLevelItem(0).text(3)
    assert "2 đoạn" in page.log.toPlainText()
    assert page.start_btn.text() == "Chạy lại"


def test_settings_change_resets_done(page, env):
    add_ready(page, env / "lua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    assert page.status["split"][str(env / "lua.mp4")] == "done"
    page.parts_spin.setValue(3)
    assert str(env / "lua.mp4") not in page.status["split"] and page.start_btn.text() != "Chạy lại"


def test_rerun_all_done_goes_to_new_folder(page, env, tmp_path):
    add_ready(page, env / "lua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(2)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    page.start()  # "Chạy lại"
    assert wait(lambda: not page.is_busy(), 60)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["lua", "lua (2)"]


def test_run_frames(page, env, tmp_path):
    add_ready(page, env / "mua.mp4", env / "lua.mp4")
    page.set_tab("frames")
    page.frame_radio["count"].setChecked(True)
    page.count_spin.setValue(3)
    counters = []
    page.counterChanged.connect(counters.append)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    assert len(outs(tmp_path, "anh", "jpg")) == 6
    assert "1/2" in counters and counters[-1] == ""
    assert all(page.status["frames"][p] == "done" for p in page.files())
    assert page.status["split"] == {}  # thẻ Chia đoạn không bị đụng


def test_busy_locks_controls(page, env):
    add_ready(page, env / "mua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(3)
    page.start()
    assert not page.add_btn.isEnabled() and not page.side_stack.isEnabled()
    page.set_tab("frames")
    assert page.tab() == "split"
    page.add_files([str(env / "lua.mp4")])
    assert page.tree.topLevelItemCount() == 1
    assert wait(lambda: not page.is_busy(), 60)
    assert page.add_btn.isEnabled() and page.side_stack.isEnabled()


def test_stop_then_rerun_cleans(page, env, tmp_path):
    from loopstation.core import probe
    add_ready(page, env / "mua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(3)
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("9:16"))  # chậm hơn, kịp bấm Dừng
    page.start()
    assert wait(lambda: page.tree.topLevelItem(0).data(3, 257) not in (None, 0.0) or not page.is_busy(), 30)
    page.stop()
    assert wait(lambda: not page.is_busy(), 30)
    key = str(env / "mua.mp4")
    assert page.status["split"][key] == "stopped" and "Đã dừng" in page.tree.topLevelItem(0).text(3)
    assert "Đã dừng" in page.log.toPlainText()
    assert all(probe.probe(str(p)).ok for p in outs(tmp_path, "out", "mp4"))  # không còn file dở
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["mua"]  # chạy lại đúng chỗ cũ, không (2)
    assert len(outs(tmp_path, "out", "mp4")) == 3


def test_unwritable_folder_warns(page, env, tmp_path, settings):
    bad = tmp_path / "file-not-dir"
    bad.write_text("x")
    settings.setValue("cut/folder", str(bad))
    add_ready(page, env / "lua.mp4")
    notes = []
    page.notice.connect(lambda t, k: notes.append(k))
    from PySide6.QtWidgets import QFileDialog
    orig = QFileDialog.getExistingDirectory
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    try:
        page.start()
    finally:
        QFileDialog.getExistingDirectory = orig
    assert not page.is_busy() and "warn" in notes


def test_locked_file_on_rerun_does_not_hang(page, env, tmp_path, monkeypatch):
    """Đoạn của lượt bị Dừng đang mở trong trình phát (Windows khoá file): chạy lại vẫn xong, không kẹt "Dừng"."""
    import pathlib
    add_ready(page, env / "mua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.parts_spin.setValue(3)
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("9:16"))
    page.start()
    assert wait(lambda: len(outs(tmp_path, "out", "mp4")) >= 1 or not page.is_busy(), 60)
    page.stop()
    assert wait(lambda: not page.is_busy(), 30)
    stopped = page._stopped[("split", str(env / "mua.mp4"))]
    held = Path(stopped[0]) / f"{stopped[1]}_99.mp4"  # một đoạn của lượt dừng, đang mở trong trình phát
    held.write_bytes(b"x")
    stopped[2].append(held)
    real = pathlib.Path.unlink

    def locked(self, missing_ok=False):
        if self.suffix == ".mp4" and "out" in self.parts:
            raise PermissionError(32, "file đang mở")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(pathlib.Path, "unlink", locked)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)


def test_run_uses_speed_plan(page, env, monkeypatch):
    """Trang chạy chia đoạn / xuất ảnh với giải mã + số đoạn cùng lúc theo card đồ hoạ (cutter.speed_plan)."""
    from loopstation.core import cutter
    from loopstation.ui import cut_page
    seen = {}
    real_split, real_frames = cutter.split_video, cutter.extract_frames
    monkeypatch.setattr(cut_page.cutter, "speed_plan", lambda enc: ("", 2))

    def spy_split(*a, **k):
        seen["split"] = (k.get("hwdec"), k.get("jobs"))
        return real_split(*a, **k)

    def spy_frames(*a, **k):
        seen["frames"] = k.get("hwdec")
        return real_frames(*a, **k)
    monkeypatch.setattr(cut_page.cutter, "split_video", spy_split)
    monkeypatch.setattr(cut_page.cutter, "extract_frames", spy_frames)
    add_ready(page, env / "lua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    page.set_tab("frames")
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    assert seen == {"split": ("", 2), "frames": ""}


@pytest.mark.parametrize("enabled,card_ok,expect,log_part", [
    (True, True, "d3d11va", "D3D11"),
    (True, False, "", "không đọc được"),
    (False, True, "", "CPU"),
])
def test_card_decode_choice_and_log(page, env, settings, monkeypatch, enabled, card_ok, expect, log_part):
    """Card AMD / Intel: thử giải mã D3D11 trên chính video; ô Cài đặt tắt hoặc card không đọc được → CPU. Nhật ký ghi
    rõ đang giải mã bằng gì."""
    from loopstation.core import cutter
    from loopstation.ui import cut_page
    settings.setValue("pref/cut_hwdec", enabled)
    monkeypatch.setattr(cut_page.cutter, "speed_plan", lambda enc: ("d3d11va", 2))
    monkeypatch.setattr(cut_page.hwdec, "works", lambda hw, src: card_ok)
    seen = {}
    real = cutter.split_video

    def spy(*a, **k):
        seen["hw"] = k.get("hwdec")
        k["hwdec"] = ""  # chạy thật bằng CPU (kết quả giải mã thật đã có test riêng)
        return real(*a, **k)
    monkeypatch.setattr(cut_page.cutter, "split_video", spy)
    add_ready(page, env / "lua.mp4")
    page.mode_radio["parts"].setChecked(True)
    page.start()
    assert wait(lambda: not page.is_busy(), 60)
    assert seen["hw"] == expect
    assert "Giải mã" in page.log.toPlainText() and log_part in page.log.toPlainText()


def test_card_decode_setting_default_on(settings):
    from loopstation.ui.cut_page import card_decode_enabled
    settings.remove("pref/cut_hwdec")
    assert card_decode_enabled(settings)
    settings.setValue("pref/cut_hwdec", False)
    assert not card_decode_enabled(settings)


# ---------- thẻ Đổi tỉ lệ, "Cả thư mục con" ----------
def test_tabs(page):
    assert [page.tabs.itemData(i) for i in range(4)] == ["split", "reframe", "speed", "frames"]
    page.set_tab("reframe")
    assert page.tab() == "reframe" and page.side_stack.currentIndex() == 1
    assert page.tabs.button(1).toolTip() == "Mỗi video ra đúng một bản ở tỉ lệ mới"


def test_recursive_checkbox(page, env, settings):
    assert not page.recursive_chk.isChecked()
    page.add_files([str(env)])
    assert len(page.files()) == 2
    page.clear_list()
    page.recursive_chk.setChecked(True)
    page.add_files([str(env)])
    assert len(page.files()) == 3
    doc = str(env / "con" / "doc.mp4")
    assert page.roots[doc] == str(env) and page.roots[str(env / "mua.mp4")] == str(env)
    page.add_files([str(env / "lua.mp4")])  # trùng: giữ gốc là thư mục đã thêm
    assert page.roots[str(env / "lua.mp4")] == str(env)
    assert str(settings.value("cut/recursive")).lower() == "true"


def test_recursive_skips_result_folders(page, env, settings, tmp_path):
    """Cả thư mục con: file trong thư mục kết quả của trang (vd "… 1x1.mp4" lần trước) không bị thêm lại làm đầu vào;
    Nhật ký ghi một dòng. Thêm thẳng chính thư mục kết quả thì vẫn thêm (người dùng muốn làm tiếp trên kết quả)."""
    src = tmp_path / "nguon"
    (src / "Đổi tỉ lệ").mkdir(parents=True)
    (src / "Chia").mkdir()
    (src / "con").mkdir()
    shutil.copy(env / "mua.mp4", src / "mua.mp4")
    shutil.copy(env / "lua.mp4", src / "con" / "lua.mp4")
    shutil.copy(env / "mua.mp4", src / "Đổi tỉ lệ" / "mua 1x1.mp4")
    shutil.copy(env / "mua.mp4", src / "Chia" / "mua_01.mp4")
    settings.setValue("cut/reframe_folder", str(src / "Đổi tỉ lệ"))
    settings.setValue("cut/folder", str(src / "chia").upper())  # khác hoa / thường vẫn nhận ra (Windows)
    page.recursive_chk.setChecked(True)
    page.add_files([str(src)])
    assert sorted(Path(p).name for p in page.files()) == ["lua.mp4", "mua.mp4"]
    log = page.log.toPlainText()
    assert log.count("Bỏ qua 2 file trong thư mục kết quả") == 1, log
    page.clear_list()
    page.log.clear()
    page.add_files([str(src / "Đổi tỉ lệ")])  # chọn thẳng thư mục kết quả
    assert [Path(p).name for p in page.files()] == ["mua 1x1.mp4"]
    assert "Bỏ qua" not in page.log.toPlainText()
    page.clear_list()
    page.recursive_chk.setChecked(False)
    page.add_files([str(src)])  # không bật Cả thư mục con: chỉ cấp đầu, không có gì để bỏ qua
    assert [Path(p).name for p in page.files()] == ["mua.mp4"] and "Bỏ qua" not in page.log.toPlainText()


def test_single_file_has_no_root(page, env):
    page.add_files([str(env / "mua.mp4")])
    assert page.roots[str(env / "mua.mp4")] is None


def test_files_and_roots_remembered(settings, env):
    import json
    from loopstation.ui.cut_page import CutPage
    a = CutPage(settings)
    a.recursive_chk.setChecked(True)
    a.add_files([str(env)])
    a.save()
    saved = json.loads(settings.value("cut/files"))
    assert [str(env / "con" / "doc.mp4"), str(env)] in saved
    b = CutPage(settings)
    assert b.roots[str(env / "con" / "doc.mp4")] == str(env) and len(b.files()) == 3
    settings.setValue("cut/files", json.dumps([str(env / "mua.mp4")]))  # bản cũ: danh sách chuỗi
    c = CutPage(settings)
    assert [Path(p).name for p in c.files()] == ["mua.mp4"] and c.roots[str(env / "mua.mp4")] is None
    dispose(a, b, c)


def test_reframe_defaults_and_button(page, env):
    page.recursive_chk.setChecked(True)
    add_ready(page, env)
    page.set_tab("reframe")
    assert page.reframe_aspect_box.currentData() == "1:1"
    assert page.reframe_size_box.currentData() == "1080"
    assert page.reframe.fit == "blur" and page.reframe_tiles._current == "blur"
    assert page.start_btn.text() == "Đổi tỉ lệ 3 video" and page.start_btn.isEnabled()
    assert page.reframe_per_video_chk is None  # không có "Thư mục riêng mỗi video"


def test_reframe_tiles_follow_selection(page, env):
    import os
    doc = env / "con" / "doc.mp4"
    add_ready(page, env / "mua.mp4", doc)
    page.set_tab("reframe")
    assert wait(lambda: page.reframe_tiles._sig is not None, 10)
    assert os.path.normcase(str(env / "mua.mp4")) in page.reframe_tiles._sig  # chưa bôi đen: video đầu khác tỉ lệ
    page.tree.clearSelection()
    page._items[str(doc)].setSelected(True)
    assert wait(lambda: os.path.normcase(str(doc)) in page.reframe_tiles._sig, 10)
    assert wait(page.reframe_tiles.loaded, 10)
    page.reframe_tiles.picked.emit("crop_l")
    assert page.reframe.fit == "crop_l" and page.reframe_tiles._current == "crop_l"


def test_reframe_size_hint(page, env):
    add_ready(page, env / "mua.mp4")
    page.set_tab("reframe")
    assert "→ 1080×1080" in page.reframe_hint.text() and "320×180" in page.reframe_hint.text()
    page.reframe_aspect_box.setCurrentIndex(page.reframe_aspect_box.findData("9:16"))
    page.reframe_size_box.setCurrentIndex(page.reframe_size_box.findData("720"))
    assert "→ 720×1280" in page.reframe_hint.text()


def test_old_fit_black_reads_letterbox(settings):
    from loopstation.ui.cut_page import CutPage
    settings.setValue("cut/split/fit", "black")
    settings.setValue("cut/reframe/aspect", "3:2")
    settings.setValue("cut/reframe/size", "4k")
    settings.setValue("cut/reframe/fit", "lạ")
    settings.setValue("cut/tab", "lạ")
    page = CutPage(settings)
    assert page.split.fit == "letterbox" and "Viền đen" in page.split_fit_label.text()
    assert (page.reframe.aspect, page.reframe.size, page.reframe.fit) == ("1:1", "1080", "blur")
    assert page.tab() == "split"
    dispose(page)


def test_reframe_settings_persist_and_reset_done(settings):
    from loopstation.ui.cut_page import CutPage
    a = CutPage(settings)
    a.set_tab("reframe")
    a.reframe_aspect_box.setCurrentIndex(a.reframe_aspect_box.findData("4:5"))
    a.reframe_size_box.setCurrentIndex(a.reframe_size_box.findData("source"))
    a.reframe_open_after_chk.setChecked(True)
    a.status["reframe"]["x"] = "done"
    a.reframe_tiles.picked.emit("letterbox")
    assert "x" not in a.status["reframe"]  # đổi cài đặt → dòng Xong của thẻ này về Chờ
    a.save()
    assert settings.value("cut/tab") == "reframe"
    b = CutPage(settings)
    assert b.tab() == "reframe"
    assert (b.reframe.aspect, b.reframe.size, b.reframe.fit, b.reframe.open_after) == \
        ("4:5", "source", "letterbox", True)
    assert b.reframe_aspect_box.currentData() == "4:5" and b.reframe_open_after_chk.isChecked()
    dispose(a, b)


def test_reframe_folder_default(settings):
    from pathlib import Path as P
    from loopstation.ui.cut_page import CutPage
    from loopstation.ui.download_page import default_folder
    settings.remove("cut/reframe_folder")
    page = CutPage(settings)
    assert page.folder("reframe") == str(P(default_folder()) / "Đổi tỉ lệ")
    dispose(page)


def test_run_reframe_end_to_end(page, env, tmp_path):
    from loopstation.core import probe
    page.recursive_chk.setChecked(True)
    add_ready(page, env)
    page.set_tab("reframe")
    page.reframe_size_box.setCurrentIndex(page.reframe_size_box.findData("720"))
    page.start()
    assert page.is_busy()
    assert wait(lambda: not page.is_busy(), 120)
    texts = [page.tree.topLevelItem(i).text(3) for i in range(3)]
    assert all(t == "✓ 720×720" or t.startswith("✓ Chép nguyên") for t in texts), texts
    out = tmp_path / "rf" / env.name
    doc = out / "con" / "doc 1x1.mp4"
    assert doc.is_file() and (out / "mua 1x1.mp4").is_file() and (out / "lua 1x1.mp4").is_file()
    info = probe.probe(str(doc))
    assert (info.width, info.height) == (720, 720)
    assert all(page.status["reframe"][p] == "done" for p in page.files())
    assert page.status["split"] == {} and page.start_btn.text() == "Chạy lại"
    assert "video" in page.log.toPlainText()


def test_add_300_files_fast(page, tmp_path):
    d = tmp_path / "nhieu"
    d.mkdir()
    for i in range(300):
        (d / f"v{i:03d}.mp4").write_bytes(b"")
    t = time.perf_counter()
    page.add_files([str(d)])
    spent = time.perf_counter() - t
    assert page.tree.topLevelItemCount() == 300
    assert spent < 2.0, spent
    assert wait(lambda: all(page.tree.topLevelItem(i).text(1) for i in range(300)), 90)


def test_fit_fallback_without_video(page):
    """Danh sách trống: chưa có ảnh xem trước nhưng vẫn chọn được cách lấp khung (nút thay cho ô ảnh)."""
    page.set_tab("reframe")
    assert page.reframe_tiles.isHidden() and not page.reframe_fit_box.isHidden()
    page.reframe_fit_box.setCurrentIndex(page.reframe_fit_box.findData("letterbox"))
    assert page.reframe.fit == "letterbox" and page.reframe_tiles._current == "letterbox"
    page.set_tab("split")
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("9:16"))
    assert page.split_tiles.isHidden() and not page.split_fit_box.isHidden()
    page.split_fit_box.setCurrentIndex(page.split_fit_box.findData("letterbox"))
    assert page.split.fit == "letterbox" and "Viền đen" in page.split_fit_label.text()
    page.aspect_box.setCurrentIndex(page.aspect_box.findData("keep"))
    assert page.split_fit_box.isHidden() and page.split_tiles.isHidden()


def test_fit_fallback_swaps_for_tiles(page, env):
    page.set_tab("reframe")
    add_ready(page, env / "mua.mp4")
    assert not page.reframe_tiles.isHidden() and page.reframe_fit_box.isHidden()
    page.reframe_tiles.picked.emit("crop_r")
    assert page.reframe_fit_box.currentData() == "crop_r"  # hai cách chọn luôn khớp nhau


def test_file_names_escaped_in_rich_labels(page, tmp_path, env):
    import shutil as sh
    odd = tmp_path / "x&lt;y.mp4"  # Windows cấm "<" trong tên file; tên này chưa thoát sẽ hiện thành "x<y"
    sh.copy(env / "mua.mp4", odd)
    page.set_tab("reframe")
    add_ready(page, odd)
    assert "x&amp;lt;y.mp4" in page.reframe_fit_label.text()
    assert "x&lt;y.mp4" in page.reframe_hint.text()  # dòng cỡ ra là chữ thường, không phải HTML
    from PySide6.QtCore import Qt
    assert page.reframe_hint.textFormat() == Qt.TextFormat.PlainText


# ---------- thẻ Đổi tốc độ ----------
def test_speed_tab_defaults(page, env):
    page.recursive_chk.setChecked(True)
    add_ready(page, env)
    page.set_tab("speed")
    assert page.side_stack.currentIndex() == 2
    assert page.speed_box.currentData() == 2.0 and page.speed_keep_chk.isChecked()
    assert page.speed_spin.isHidden()  # chỉ hiện khi chọn "Khác"
    assert page.start_btn.text() == "Đổi tốc độ 3 video" and page.start_btn.isEnabled()
    assert page.speed_hint.text() == "lua.mp4 0:04 → 0:02"  # video đầu danh sách


def test_speed_custom_value_and_original(page, env):
    add_ready(page, env / "mua.mp4")
    page.set_tab("speed")
    page.speed_box.setCurrentIndex(page.speed_box.findData(0.0))  # "Khác"
    assert not page.speed_spin.isHidden()
    page.speed_spin.setValue(1.35)
    assert page.speed.speed == 1.35 and page.start_btn.isEnabled()
    page.speed_spin.setValue(1.0)
    assert not page.start_btn.isEnabled() and "1x" in page.start_btn.toolTip()  # tốc độ gốc: không có gì để làm


def test_speed_slow_warns_about_missing_frames(page, env):
    add_ready(page, env / "mua.mp4")
    page.set_tab("speed")
    page.speed_box.setCurrentIndex(page.speed_box.findData(0.5))
    assert "giật" in page.speed_warn.text() and not page.speed_warn.isHidden()
    page.speed_box.setCurrentIndex(page.speed_box.findData(3.0))
    assert page.speed_warn.isHidden()


def test_speed_settings_persist(settings):
    from loopstation.ui.cut_page import CutPage
    a = CutPage(settings)
    a.set_tab("speed")
    a.speed_box.setCurrentIndex(a.speed_box.findData(0.0))
    a.speed_spin.setValue(1.35)
    a.speed_keep_chk.setChecked(False)
    a.save()
    b = CutPage(settings)
    assert b.tab() == "speed" and (b.speed.speed, b.speed.mute) == (1.35, True)
    assert b.speed_box.currentData() == 0.0 and b.speed_spin.value() == 1.35 and not b.speed_keep_chk.isChecked()
    settings.setValue("cut/speed/speed", "hỏng")
    c = CutPage(settings)
    assert c.speed.speed == 2.0
    dispose(a, b, c)


def test_run_speed_end_to_end(page, env, settings, tmp_path):
    from loopstation.core import probe
    settings.setValue("cut/speed_folder", str(tmp_path / "td"))
    page.recursive_chk.setChecked(True)
    add_ready(page, env)
    page.set_tab("speed")
    page.start()
    assert page.is_busy()
    assert wait(lambda: not page.is_busy(), 120)
    assert [page.tree.topLevelItem(i).text(3) for i in range(3)].count("✓ 2x") == 3
    out = tmp_path / "td" / env.name
    assert (out / "con" / "doc 2x.mp4").is_file() and abs(probe.probe(str(out / "mua 2x.mp4")).duration - 3) < 0.2
    assert "Xong: đổi tốc độ 3 video" in page.log.toPlainText() and page.start_btn.text() == "Chạy lại"

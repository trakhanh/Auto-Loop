"""Task 8 (spec 2026-12-01 mục 5): nhãn rõ hơn + gom chỗ rải rác.

Lọc tạp âm file / Lọc tiếng gốc clip, khoảng nhạc ở trang Nhạc, nút Chỉ tải đoạn, nút Âm lượng riêng, dòng trạng thái
trang Video (không rò listener, khoá Thêm vào hàng đợi khi có vấn đề, thứ tự chữ). Offscreen, dữ liệu vào thư mục tạm."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FAKE = [sys.executable, str(ROOT / "tests" / "fake_ytdlp.py")]
BATCH = ROOT / "Mau-Test" / "Hang-loat"
need_batch = pytest.mark.skipif(not BATCH.is_dir(), reason="thiếu Mau-Test/Hang-loat")


def pump(sec: float = 0.2) -> None:
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def wait(cond, limit=10.0):
    t = time.time()
    while time.time() - t < limit:
        pump(0.05)
        if cond():
            return True
    return False


@pytest.fixture(scope="module")
def win():
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_labels_")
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
    pump(1.0)
    yield w
    w._closing = True
    w.close()
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def all_text(root) -> list[str]:
    from PySide6.QtWidgets import QAbstractButton, QLabel
    out = []
    for wd in root.findChildren(QLabel):
        out.append(wd.text())
    for wd in root.findChildren(QAbstractButton):
        out.append(wd.text())
    return out


def test_denoise_names(win):
    from PySide6.QtWidgets import QAbstractButton
    side = [b.text() for b in win.side.findChildren(QAbstractButton)]
    assert any("Lọc tạp âm file…" in t for t in side), side
    assert any("Lọc tiếng gốc clip" == t.strip() for t in all_text(win.video_tab.denoise_card)), \
        all_text(win.video_tab.denoise_card)
    assert any("Lọc tiếng gốc clip" in t for t in all_text(win.music_tab.mixer))
    from loopstation.ui import home_page
    assert "Lọc tạp âm file" in [row[3] for row in home_page.CARDS]


def test_denoise_dialog_title(win, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.ui.denoise_dialog import DenoiseDialog
    d = DenoiseDialog(QSettings(str(tmp_path / "d.ini"), QSettings.Format.IniFormat))
    assert "Lọc tạp âm file" in d.windowTitle()
    from PySide6.QtWidgets import QLabel
    assert any("cạnh file gốc" in l.text() and "Lọc tạp âm file" in l.text() for l in d.findChildren(QLabel))
    d.close()


def test_range_bar_on_music_page(win):
    mt = win.music_tab
    assert mt.isAncestorOf(mt.range_bar)
    assert not win.tl_body.isAncestorOf(mt.range_bar)
    assert mt.range_bar.parent() is not None and mt.range_bar.parent() is not win.tl_body


def test_no_stale_music_tooltip(win):
    head = win.video_tab.list.headerItem()
    for c in range(win.video_tab.list.columnCount()):
        assert "Bấm ô để chọn nhạc" not in (head.toolTip(c) or "")


@pytest.fixture
def dl_page(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from loopstation.core import download_queue, ffmpeg_tools
    from loopstation.ui.download_page import DownloadPage
    (ffmpeg_tools.data_dir() / download_queue.QUEUE_FILE).unlink(missing_ok=True)
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    s.setValue("download/folder", str(tmp_path / "out"))
    monkeypatch.setenv("FAKE_YTDLP_MODE", "ok")
    p = DownloadPage(s, exe_override=FAKE)
    p.resize(1100, 700)
    p.show()
    pump()
    yield p
    p.stop()
    p.close()


def test_section_button(win, dl_page):
    p = dl_page
    p.links_edit.setPlainText("https://y/a1")
    p.read_btn.click()
    assert wait(lambda: p.read_btn.isEnabled() and not p._reading and p.queue.entries)
    e = p.queue.entries[0]
    assert e.status == "pending"
    p.tree.clearSelection()
    pump(0.05)
    assert not p.section_btn.isEnabled()
    row = p._row(e)
    row.setSelected(True)
    pump(0.05)
    assert p.section_btn.isEnabled()
    got = []
    p._ask_section = lambda en: got.append(en)
    p.section_btn.click()
    assert got == [e]
    e.status = "done"
    p._paint(e)
    pump(0.05)
    assert not p.section_btn.isEnabled()  # đã tải xong: không còn gì để cắt đoạn


@need_batch
def test_batch_volume_button(win, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.core.project import Project
    from loopstation.ui.batch_dialog import BatchDialog
    parent = tmp_path / "Hang-loat"
    shutil.copytree(BATCH, parent)
    st = QSettings(str(tmp_path / "b.ini"), QSettings.Format.IniFormat)
    st.setValue("batch/folder", str(parent))
    dlg = BatchDialog(Project(name="khuôn"), st)
    dlg.resize(1180, 760)
    dlg.show()
    assert wait(lambda: len(dlg.jobs) >= 1 and len(dlg._projects) >= 1, 15)
    dlg.tree.setCurrentItem(None)
    pump(0.05)
    assert not dlg.volume_btn.isEnabled()
    dlg.tree.setCurrentItem(dlg.tree.topLevelItem(0))
    pump(0.05)
    assert dlg.volume_btn.isEnabled()
    got = []
    dlg._edit_volume = lambda r: got.append(r)
    dlg.volume_btn.click()
    assert got == [0]
    dlg.done(0)


# ---------------- dòng trạng thái trang Video ----------------
def test_status_icon_does_not_leak_listeners(win):
    from loopstation.ui import theme
    vt = win.video_tab
    vt.set_problem("x")
    vt.set_ready("<b>Sẵn sàng:</b> 1")
    before = len(theme._LISTENERS)
    for _ in range(20):
        vt.set_problem("lỗi")
        vt.set_ready("<b>Sẵn sàng:</b> 1")
    assert len(theme._LISTENERS) == before


def test_add_button_disabled_on_problem(win):
    vt = win.video_tab
    vt.set_ready("<b>Sẵn sàng:</b> 2")
    assert vt.ready_add.isEnabled()
    tip_ok = vt.ready_add.toolTip()
    vt.set_problem("Chưa bật clip nào — tick ít nhất một dòng")
    assert not vt.ready_add.isEnabled()
    assert "tick ít nhất" in vt.ready_add.toolTip()
    vt.set_ready("<b>Sẵn sàng:</b> 2")
    assert vt.ready_add.isEnabled() and vt.ready_add.toolTip() == tip_ok


def test_ready_line_order(win):
    from loopstation.core.project import ClipItem, Project
    from loopstation.core import timeline
    vt = win.video_tab
    proj = Project()
    proj.video.clips = [ClipItem("a_1_x.mp4", count=2)]
    proj.video.order, proj.video.seed = "shuffle", 7
    proj.export.output_dir = ""

    class TL:  # chỉ cần các trường _update_ready đọc
        total = 3600.0
        audible = {}
        clip_infos = {}
    win._editing_item = None
    win._update_ready(proj, TL)
    t = vt.status_text.full_text()
    parts = t.split(" · ")
    assert parts[0] == "Sẵn sàng" and parts[1] == "1:00:00"
    assert parts[2].startswith("chưa chọn thư mục lưu"), t
    assert "Ngẫu nhiên (mầm 7)" in t and parts.index("Ngẫu nhiên (mầm 7)") == 3, t
    assert vt.status_line.property("tone") == "warn"
    proj.export.output_dir = "E:/x"
    proj.video.order = "list"
    win._update_ready(proj, TL)
    t = vt.status_text.full_text()
    assert t.split(" · ")[:3] == ["Sẵn sàng", "1:00:00", "Theo thứ tự"], t
    assert vt.status_line.property("tone") == "ok"


def test_status_waits_while_probing(win, monkeypatch):
    """Đang đọc clip mới: dòng trạng thái trang Video không giữ "✓ Sẵn sàng · <độ dài cũ>", nút thêm khoá;
    đọc xong thì dòng cũ "Đang đọc file…" tự bỏ."""
    vt = win.video_tab
    vt.set_ready("<b>Sẵn sàng:</b> 1:00", line="Sẵn sàng · 1:00")
    assert vt.ready_add.isEnabled()
    monkeypatch.setattr(win, "_cold_media", lambda: {("fake", 1, 1): "x.mp4"})
    monkeypatch.setattr(win._prober, "warm", lambda cold: None)
    win._probe_inflight.clear()
    win.recompute()
    try:
        assert vt.status_text.full_text() == "Đang đọc file…"
        assert "Sẵn sàng" not in vt.status_text.full_text()
        assert not vt.ready_add.isEnabled()
        assert vt.status_line.property("tone") == ""  # chờ, không phải lỗi
        vt.set_ready("")  # _recompute_core bắt đầu tính lại sau khi đọc xong
        assert vt.status_text.full_text() == ""
        assert vt.ready_add.isEnabled()
        vt.set_problem("Lỗi thật")
        vt.set_ready("")  # lỗi thật (không phải chờ) thì vẫn giữ tới khi có kết quả mới
        assert vt.status_text.full_text() == "Lỗi thật" and not vt.ready_add.isEnabled()
    finally:
        win._probe_inflight.clear()
        win._probe_watchdog.stop()
        vt.set_ready("<b>Sẵn sàng:</b> 1:00")


def test_ready_empty_keeps_editing_label(win):
    """set_ready("") (tính lại) không trả chữ nút về "Thêm vào hàng đợi" khi đang sửa một mục hàng đợi."""
    from loopstation.core import render_queue as rq
    from loopstation.core.project import Project
    vt = win.video_tab
    item = rq.QueueItem(project=Project(name="Thử"), output="E:/x/Tập 5.mp4", kind="video", status="pending")
    win._set_editing(item)
    try:
        assert vt.ready_add.text() == "Cập nhật “Tập 5”"
        vt.set_ready("")
        assert vt.ready_add.text() == "Cập nhật “Tập 5”"
        win._recompute_core()
        assert vt.ready_add.text() == "Cập nhật “Tập 5”"
    finally:
        win._set_editing(None)
    assert vt.ready_add.text() == "Thêm vào hàng đợi"


def test_whats_new_is_released_list():
    """"Có gì mới" là của bản đang chạy (APP_VERSION 2.0.4): tính năng chưa phát hành của nhánh này nằm riêng ở
    WHATS_NEW_NEXT, chỉ đổi vào khi tăng APP_VERSION. Chỗ đã dời trên giao diện thì chữ trỏ đúng chỗ mới."""
    from loopstation.ui import help_hub, theme
    if theme.APP_VERSION != "2.0.4":
        pytest.skip("đã tăng APP_VERSION — WHATS_NEW phải là danh sách của bản mới")
    text = " ".join(t + " " + d for _ic, t, d in help_hub.WHATS_NEW)
    for new in ("Đổi tỉ lệ hàng loạt", "Hàng đợi thành trang riêng", "Thanh bên → Hàng đợi", "Khung xuất ở một chỗ",
                "Trang Video gọn hơn", "Chỉ tải đoạn", "Âm lượng riêng", "thẻ Khung hình"):
        assert new not in text, new
    titles = [t for _ic, t, _d in help_hub.WHATS_NEW]
    assert titles[:2] == ["Nhạc chạy từ clip nào: một dòng", "Dòng thời gian kiểu Premiere"]
    assert "Lưu thẳng vào Google Drive an toàn" in titles and "Mất điện cũng không mất việc" in titles
    assert "Đầu trang Nhạc" in text and "Ngay trên dòng thời gian" not in text
    assert "Video › Tiếng → Lọc tiếng gốc clip" in text and "Trang Video → Lọc tạp âm" not in text
    assert "thanh bên → Lọc tạp âm file…" in text
    nxt = help_hub.WHATS_NEW_NEXT
    assert nxt and all(len(e) == 3 for e in nxt)
    assert any(t == "Đổi tỉ lệ hàng loạt" for _ic, t, _d in nxt)


def test_no_stale_tab_and_rename_hints():
    """Thẻ "Tuỳ chọn" đã thành "Độ dài"; Đổi tên mục hàng đợi là nút hiện sẵn trên trang Hàng đợi (F2 vẫn được)."""
    src = {p: p.read_text(encoding="utf-8") for p in (ROOT / "loopstation").rglob("*.py")}
    assert not [p.name for p, t in src.items() if "thẻ Tuỳ chọn" in t]
    mw_src = src[ROOT / "loopstation" / "ui" / "main_window.py"]
    assert "chuột phải mục" not in mw_src and "Đổi tên… (F2)" not in mw_src
    assert mw_src.count("nút <b>Đổi tên</b> (hoặc F2)") == 1 and mw_src.count("nút Đổi tên (hoặc F2)") == 1

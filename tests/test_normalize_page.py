"""Trang Chuẩn hoá video (offscreen): chọn hai thư mục, chuẩn, báo trước AV1 bằng CPU là lâu, bảng tệp, chạy / Dừng, tổng
kết. Lõi thật với khung nhỏ; việc dò bộ mã hoá được thay bằng danh sách có sẵn để khỏi nén thử 4K."""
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
    scratch = Path(tempfile.mkdtemp(prefix="ktls_norm_"))
    mp.setenv("QT_QPA_PLATFORM", "offscreen")
    mp.setenv("KTLS_DATA_DIR", str(scratch / "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, 10)
    for k in ("information", "warning", "critical"):
        mp.setattr(QMessageBox, k, staticmethod(lambda *a, **k: None))
    from loopstation.core import ffmpeg_tools as ft
    from loopstation.core import normalizer as nz
    small = nz.Profile("AV1_4K_ECO", "h264", 640, 360, 30, 1500, nz.SOUND)  # tên chuẩn mặc định, khung nhỏ cho nhanh
    mp.setitem(nz.PROFILES, "AV1_4K_ECO", small)
    mp.setattr(nz, "BUSY_WAIT", 0.1)
    raw = scratch / "mau"
    raw.mkdir()

    def make(name, size, secs, rate=30):
        r = ft.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={secs}", "-f", "lavfi",
                    "-i", f"sine=440:r=44100:d={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", "900k", "-g", "60",
                    "-c:a", "aac", "-ar", "44100", "-ac", "2", str(raw / name)])
        assert r.returncode == 0, r.stderr
        os.utime(raw / name, (time.time() - 60,) * 2)
    make("dung.mp4", "640x360", 3)
    make("60.mp4", "640x360", 3, 60)
    make("dai.mp4", "640x360", 60, 60)
    make("nho.mp4", "320x180", 3)
    yield raw
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec=0.1):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def wait(cond, limit=30.0):
    t = time.time()
    while time.time() - t < limit:
        pump(0.03)
        if cond():
            return True
    return False


def encoder(eid):
    from loopstation.core import normalizer as nz
    return next(e for e in nz.ENCODERS if e.id == eid)


@pytest.fixture
def make_page(env, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from loopstation.core import normalizer as nz
    found = {"av1": [encoder("libx264")], "hevc": [encoder("hevc_nvenc")], "h264": [encoder("libx264")]}
    monkeypatch.setattr(nz, "find_encoders", lambda profile, runner: found[profile.codec])
    pages = []

    def make(**saved):
        from loopstation.ui.normalize_page import NormalizePage
        s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        s.setValue("norm/work_dir", str(tmp_path / "tam"))
        for k, v in saved.items():
            s.setValue(f"norm/{k}", v)
        p = NormalizePage(s)
        p.resize(1200, 760)
        p.show()
        p.shown()
        pages.append(p)
        return p
    make.found = found
    make.tmp = tmp_path
    yield make
    for p in pages:
        p.stop()
        wait(lambda: not p.is_busy(), 10)
        p.close()
        p.deleteLater()
    pump(0.05)


def folders(env, tmp, *names):
    src, dst = tmp / "goc", tmp / "kho"
    src.mkdir(exist_ok=True)
    for n in names:
        a, _, b = n.partition(">")
        (src / (b or a)).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(env / a, src / (b or a))
    return str(src), str(dst)


def rows(p):
    return {p.tree.topLevelItem(i).text(0): [p.tree.topLevelItem(i).text(c) for c in (1, 2, 3)]
            for i in range(p.tree.topLevelItemCount())}


def ready(p):
    return wait(lambda: p.start_btn.isEnabled())


def test_empty_page_asks_for_folders(make_page):
    p = make_page()
    pump(0.2)
    assert p.profile_name() == "AV1_4K_ECO"
    assert not p.start_btn.isEnabled() and p.list_stack.currentWidget() is p.empty_view
    assert "thư mục nguồn" in p.start_btn.toolTip().lower()


def test_folders_and_profile_are_remembered(env, make_page):
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page()
    p.set_source(src)
    p.set_target(dst)
    p.set_profile("H264_4K")
    q = make_page()
    assert (q.source(), q.target(), q.profile_name()) == (src, dst, "H264_4K")
    assert wait(lambda: rows(q).keys() == {"dung.mp4"})


def test_folder_inside_the_other_is_refused(env, make_page):
    src, _ = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=src + "\\kho")
    assert wait(lambda: rows(p))
    pump(0.2)
    assert not p.start_btn.isEnabled() and "nằm ngoài thư mục nguồn" in p.folder_warn.text()
    assert p.folder_warn.isVisibleTo(p)


def test_slow_cpu_av1_is_told_before_start(env, make_page, monkeypatch):
    from loopstation.core import normalizer as nz
    real = nz.Profile("AV1_4K_ECO", "av1", 3840, 2160, 30, 8000, nz.SOUND)
    monkeypatch.setitem(nz.PROFILES, "AV1_4K_ECO", real)
    make_page.found["av1"] = [encoder("libsvtav1")]
    src, dst = folders(env, make_page.tmp, "dai.mp4>1.mp4", "dai.mp4>2.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)
    assert p.encoder_label.text().endswith("CPU")
    assert p.slow_box.isVisibleTo(p) and "2,5–3,5 giờ" in p.slow_label.text()
    assert wait(lambda: "phút" in p.estimate_label.text())  # 2 phút video: 5–7 phút
    assert "5–7 phút" in p.estimate_label.text()
    p.faster_btn.click()  # gợi ý, người dùng bấm mới đổi
    assert p.profile_name() == "HEVC_4K_ECO"
    assert wait(lambda: p.encoder_label.text().endswith("Card NVIDIA")) and not p.slow_box.isVisibleTo(p)
    p.set_profile("AV1_4K_ECO")  # đổi lại được
    assert wait(lambda: p.slow_box.isVisibleTo(p))


def test_no_encoder_is_explained(env, make_page, monkeypatch):
    from loopstation.core import normalizer as nz

    def none(profile, runner):
        raise nz.VideoError("NO_ENCODER", "FFmpeg trên máy này không nén được AV1.")
    monkeypatch.setattr(nz, "find_encoders", none)
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=dst)
    assert wait(lambda: "không nén được" in p.encoder_label.text())
    assert not p.start_btn.isEnabled()


def test_run_shows_work_reason_result_and_summary(env, make_page):
    src, dst = folders(env, make_page.tmp, "dung.mp4", "60.mp4>con/60.mp4", "nho.mp4")
    p = make_page(source=src, target=dst)
    busy, notes = [], []
    p.busyChanged.connect(busy.append)
    p.notice.connect(lambda t, k: notes.append((t, k)))
    assert ready(p) and p.start_btn.text() == "Bắt đầu 3 video"
    p.start()
    assert p.is_busy() and p.start_btn.text() == "Dừng" and not p.profile_box.isEnabled()
    assert wait(lambda: not p.is_busy())
    r = rows(p)
    assert r["dung.mp4"][0] == "Chép nguyên" and r["dung.mp4"][2].startswith("Xong")
    assert r["con/60.mp4"][0] == "Làm lại hình" and "60 hình" in r["con/60.mp4"][1]
    assert r["nho.mp4"][2].startswith("Lỗi") and "nhỏ hơn chuẩn" in r["nho.mp4"][1]
    assert p.summary_label.text() == "Xong 2 · bỏ qua 0 · lỗi 1"
    assert busy == [True, False] and notes[-1][1] == "warn"
    assert "TOO_SMALL" in p.log.toPlainText()
    assert (Path(dst) / "con" / "60.mp4").is_file()
    assert p.open_btn.isEnabled()
    p.start()
    assert wait(lambda: not p.is_busy())
    assert p.summary_label.text() == "Xong 0 · bỏ qua 2 · lỗi 1" and rows(p)["dung.mp4"][2] == "Đã làm từ trước"


def test_stop(env, make_page):
    src, dst = folders(env, make_page.tmp, "dung.mp4>1.mp4", "dai.mp4>2.mp4", "60.mp4>3.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)
    p.start()
    assert wait(lambda: "%" in rows(p)["2.mp4"][2]), rows(p)
    assert rows(p)["2.mp4"][2].startswith("Đang xử lý")
    p.start_btn.click()
    assert wait(lambda: not p.is_busy())
    r = rows(p)
    assert r["1.mp4"][2].startswith("Xong") and r["2.mp4"][2] == "Đã dừng" and r["3.mp4"][2] == "Chờ"
    assert sorted(x.name for x in Path(dst).iterdir()) == ["1.mp4"]
    assert "đã dừng" in p.summary_label.text().lower()


def test_only_ticked_rows_run(env, make_page):
    from PySide6.QtCore import Qt
    src, dst = folders(env, make_page.tmp, "dung.mp4>1.mp4", "dung.mp4>2.mp4", "dung.mp4>3.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)
    p.tree.topLevelItem(1).setSelected(True)
    p.tick_only_selected()  # thử một tệp trước khi làm cả kho
    assert p.start_btn.text() == "Bắt đầu 1 video"
    p.start()
    assert wait(lambda: not p.is_busy())
    assert [x.name for x in Path(dst).iterdir()] == ["2.mp4"]
    p.tick_all()
    assert all(p.tree.topLevelItem(i).checkState(0) == Qt.CheckState.Checked for i in range(3))


def test_whole_run_error_is_shown(env, make_page, monkeypatch):
    from loopstation.core import normalizer as nz
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)

    def gone(*a, **k):
        raise nz.VideoError("NO_FFMPEG", "Không tìm thấy FFmpeg.")
    monkeypatch.setattr(nz, "process_folder", gone)
    p.start()
    assert wait(lambda: not p.is_busy())
    assert "Không tìm thấy FFmpeg" in p.summary_label.text() and "NO_FFMPEG" in p.log.toPlainText()


def test_narrow_and_large_text_fit(env, make_page):
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=dst)
    for width in (620, 900, 1500):
        p.resize(width, 700)
        p.adapt(width, 700)
        pump(0.05)
        assert p.minimumSizeHint().width() <= max(width, 620)


def test_google_drive_is_explained_and_runs(env, make_page):
    top = make_page.tmp / "My Drive"
    top.mkdir()
    src, dst = folders(env, top, "60.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)
    note = p.drive_note.text()
    assert p.drive_note.isVisible() and "Google Drive" in note and "chép" in note and "tải lên" in note
    seen = set()
    p.b.event.connect(lambda e: seen.add(rows(p)["60.mp4"][2].split(" ·")[0].rstrip(" %0123456789")))
    p.start()
    assert wait(lambda: not p.is_busy())
    assert {"Đang chép về máy", "Đang xử lý", "Đang chép lên Google Drive"} <= seen, seen
    assert rows(p)["60.mp4"][2].startswith("Xong") and (Path(dst) / "60.mp4").is_file()
    assert "Google Drive" in p.log.toPlainText()  # nhắc chờ Drive tải lên xong
    p.set_target(str(make_page.tmp / "kho"))
    assert p.drive_note.isVisible() and "chép về máy" in p.drive_note.text() and "tải lên" not in p.drive_note.text()
    p.set_source(str(make_page.tmp))
    assert not p.drive_note.isVisible()


def test_waiting_for_drive_is_shown(env, make_page):
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=dst)
    assert ready(p)
    p._busy, p._run = True, {"now": "", "done": 0, "skipped": 0, "failed": 0}
    p._on_event({"type": "progress", "name": "dung.mp4", "index": 1, "count": 1, "phase": "room"})
    assert rows(p)["dung.mp4"][2] == "Đợi Drive tải lên bớt"
    p._busy = False


def test_work_folder_on_drive_is_refused(env, make_page, monkeypatch):
    from loopstation.ui import widgets as w
    src, dst = folders(env, make_page.tmp, "dung.mp4")
    p = make_page(source=src, target=dst)
    before, notes = p.work_label.text(), []
    p.notice.connect(lambda t, k: notes.append(t))
    monkeypatch.setattr(w, "pick_folder", lambda *a, **k: str(make_page.tmp / "My Drive" / "tam"))
    p.pick_work()
    assert p.work_label.text() == before and "Google Drive" in notes[-1]

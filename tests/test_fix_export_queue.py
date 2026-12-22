"""Rà soát 22/12/2026 — xuất file, hàng đợi, cắt video: không mất / không ghi đè file của người dùng (A3–A10), hàng
loạt không lấy video đã xuất làm clip (C4), Dừng ngay lúc đổi tên file cuối (C6), queue.json bị khoá (C7), clip điểm
ảnh không vuông (C8). Offscreen, dữ liệu + cài đặt vào thư mục tạm."""
import copy
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from loopstation.core import batch, cloud, cutter, ffmpeg_tools as ft, probe, render, render_queue as rq  # noqa: E402
from loopstation.core import video_build as vb  # noqa: E402
from loopstation.core.project import ClipItem, MusicTrack, Project  # noqa: E402

BODY = b"video da xuat xong"


def ff(*args) -> None:
    subprocess.run([ft.ffmpeg(), "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def media():
    d = Path(tempfile.mkdtemp(prefix="ktls_fix_media_"))
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "a.mp4"))
    # HDV / DV: 288×216 điểm ảnh 4:3 = hình 384×216 (16:9) — hình thu nhỏ của 1440×1080
    ff("-f", "lavfi", "-i", "color=white:s=288x216:r=24:d=1", "-vf", "setsar=4/3", "-c:v", "libx264", "-pix_fmt",
       "yuv420p", str(d / "hdv.mp4"))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def project(media, out_dir, name="Tap 1", **export) -> Project:
    p = Project(name="t", output_kind="video_only")
    p.video.clips = [ClipItem(str(media / "a.mp4"), count=2)]
    p.video.source_audio, p.video.length_mode, p.video.fade_out = "off", "manual", 0.0
    p.export.encoder, p.export.output_dir, p.export.filename = "cpu", str(out_dir), name
    p.export.own_folder = p.export.save_project_copy = p.export.markers = p.export.tracklist = False
    for k, v in export.items():
        setattr(p.export, k, v)
    return p


def job_of(proj, out, log=None, audio=False):
    return render.RenderJob(proj, {"h264": ["cpu"]}, str(out), on_log=log.append if log is not None else None,
                            audio_only=audio)


# ==================== cửa sổ chính ====================
class FakeJob:
    """Thay RenderJob: ghi vài byte vào file đích (đúng như _finalize: thay file cũ)."""
    made: list = []
    on_run = None

    def __init__(self, project, available, output_path, on_progress=None, on_log=None, audio_only=False):
        self.project, self.output, self.audio_only, self.runner = project, Path(output_path), audio_only, ft.Runner()
        FakeJob.made.append(self)

    def cancel(self):
        self.runner.cancel()

    def run(self):
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.output.write_bytes(b"moi " + self.project.name.encode())
        if FakeJob.on_run:
            FakeJob.on_run(self)
        return self.output


def pump(sec=0.1):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def wait(cond, limit=15.0):
    t = time.time()
    while time.time() - t < limit:
        pump(0.05)
        if cond():
            return True
    return False


@pytest.fixture(scope="module")
def gui():
    """(cửa sổ, danh sách hộp thoại đã hiện [(kiểu, tiêu đề, chữ)])."""
    mp = pytest.MonkeyPatch()
    scratch = tempfile.mkdtemp(prefix="ktls_fix_queue_")
    mp.setenv("KTLS_DATA_DIR", os.path.join(scratch, "data"))
    mp.setenv("KTLS_SETTINGS_ORG", "KTLoopStation-Test")
    mp.setenv("KTLS_NO_UPDATE", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from loopstation.ui import theme
    theme.apply(app, 10)
    boxes = []

    def box(kind, ret=None):
        return staticmethod(lambda *a, **k: (boxes.append((kind, a[1], a[2])), ret)[1])
    for n in ("information", "warning", "critical"):
        mp.setattr(QMessageBox, n, box(n))
    mp.setattr(QMessageBox, "question", box("question", QMessageBox.StandardButton.Yes))
    import loopstation.ui.main_window as mw
    ini = os.path.join(scratch, "s.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    s = QSettings(ini, QSettings.Format.IniFormat)
    for k, v in (("ui/welcome_done", "1"), ("pref/open_folder", "false"), ("pref/beep", "false")):
        s.setValue(k, v)
    s.sync()
    mp.setattr(mw, "RenderJob", FakeJob)
    win = mw.MainWindow()
    win._resume_asked = True
    win.show()
    pump(1.0)
    wait(lambda: win.export_tab.available is not None)
    win.export_tab.set_available({"h264": ["cpu"]})
    yield win, boxes
    win._closing = True
    win.close()
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


@pytest.fixture
def win(gui):
    w, boxes = gui
    w.queue.clear()
    w.project_path = None
    FakeJob.made, FakeJob.on_run = [], None
    boxes.clear()
    yield w
    assert wait(lambda: w.job is None and not w._queue_running)


def add(win, proj, out, kind="video", status="pending"):
    win.queue.append(rq.QueueItem(project=proj, output=str(out), kind=kind, status=status))
    win.queue_page.set_queue(win.queue)
    return win.queue[-1]


def run_all(win):
    win.run_queue()
    assert wait(lambda: win.job is None and not win._queue_running)


# ---------- A3 + A4: mục hàng đợi không thay video đã xuất ----------
@pytest.mark.parametrize("own, kind", [(False, "video"), (True, "video"), (False, "audio")])
def test_queue_item_keeps_finished_file(win, gui, media, tmp_path, own, kind):
    ext = ".mp4" if kind == "video" else ".mp3"
    old = tmp_path / "Tap 1" / f"Tap 1{ext}" if own else tmp_path / f"Tap 1{ext}"
    old.parent.mkdir(exist_ok=True)
    old.write_bytes(BODY)
    item = add(win, project(media, tmp_path, own_folder=own), old, kind)
    run_all(win)
    assert old.read_bytes() == BODY  # video đã xuất xong còn nguyên
    want = tmp_path / "Tap 1_2" / f"Tap 1_2{ext}" if own else tmp_path / f"Tap 1_2{ext}"
    assert Path(item.output) == want and want.is_file() and item.status == "done"
    assert win.queue_page.queue.topLevelItem(0).text(1) == "Tap 1_2"
    assert "Tap 1_2" in win.export_tab.log.toPlainText()
    assert any(t == "Hàng đợi xong" and "Tap 1_2" in msg for _k, t, msg in gui[1])  # câu tổng kết có nói


def test_free_name_avoids_other_queue_items(win, media, tmp_path):
    (tmp_path / "Tap 1.mp4").write_bytes(BODY)
    a = add(win, project(media, tmp_path), tmp_path / "Tap 1.mp4")
    b = add(win, project(media, tmp_path, "Tap 1_2"), tmp_path / "Tap 1_2.mp4", status="error")
    run_all(win)
    assert Path(a.output).name == "Tap 1_3.mp4" and Path(b.output).name == "Tap 1_2.mp4"


def test_new_name_counts_failed_items(win, media, tmp_path):
    add(win, project(media, tmp_path), tmp_path / "Tap 1.mp4", status="error")
    add(win, project(media, tmp_path), tmp_path / "Tap 2.mp4", status="cancelled")
    add(win, project(media, tmp_path), tmp_path / "Tap 3.mp4", status="done")  # đã xong + file đã dời: tên trống
    names = [Path(win._output_path(project(media, tmp_path, f"Tap {k}"), "x", ".mp4", for_queue=True)).name
             for k in (1, 2, 3)]
    assert names == ["Tap 1_2.mp4", "Tap 2_2.mp4", "Tap 3.mp4"]


def test_direct_export_warns_about_waiting_item(win, gui, media, tmp_path):
    add(win, project(media, tmp_path), tmp_path / "Tap 1.mp4")
    assert win._output_path(project(media, tmp_path), "x", ".mp4")
    asked = [m for k, _t, m in gui[1] if k == "question"]
    assert len(asked) == 1 and "hàng đợi" in asked[0] and "Tap 1" in asked[0]
    gui[1].clear()
    assert win._output_path(project(media, tmp_path, "Tap 9"), "x", ".mp4") and not gui[1]  # tên khác: không hỏi


# ---------- A5: Ctrl+S không ghi nội dung khác lên dự án A ----------
class Dlg:
    choice, episode = "all", 0

    def __init__(self, *a, **k):
        pass

    def exec(self):
        pass


@pytest.mark.parametrize("way", ["backup", "next", "edit", "season"])
def test_other_content_drops_project_path(win, gui, media, tmp_path, monkeypatch, way):
    import loopstation.ui.main_window as mw
    from loopstation.core import table_preset as tp
    from loopstation.ui import interleave_dialog, queue_dialogs
    from PySide6.QtWidgets import QFileDialog
    a, b = tmp_path / "A.lsproj", tmp_path / "tu-luu_B.lsproj"
    for f in (a, b):
        p = project(media, tmp_path)
        p.name = f.stem
        p.save(str(f))
    before = a.read_bytes()
    win.open_project_path(str(a))
    assert win.project_path == str(a)
    saves = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *x, **k: (saves.append(1), ("", ""))[1]))
    if way == "backup":
        monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *x, **k: (str(b), "")))
        win._open_backup()
    elif way == "next":
        win.next_video()
    elif way == "edit":
        add(win, project(media, tmp_path, "Tap 5"), tmp_path / "Tap 5.mp4")
        win._edit_queue_item(0)
    else:
        class Stay(Dlg):
            choice = "stay"
        monkeypatch.setattr(queue_dialogs, "SeasonDialog", Dlg)
        monkeypatch.setattr(queue_dialogs, "QueueAddedDialog", Stay)
        monkeypatch.setattr(mw.w, "dispose", lambda d: None)
        monkeypatch.setattr(interleave_dialog, "all_table_presets", lambda s: [{"name": "M", "rows": []}])
        monkeypatch.setattr(tp, "by_episode", lambda paths: {1: list(paths)})
        monkeypatch.setattr(tp, "build", lambda rows, files, ep=None: ([ClipItem(f) for f in files], []))
        win.export_tab.out_dir.setText(str(tmp_path))
        win._season_dropped([str(media / "a.mp4")], "M")
        assert len(win.queue) == 1
    assert win.project_path is None and str(a) not in win.windowTitle()
    win.save_project()  # Ctrl+S
    assert saves == [1]  # hỏi chỗ lưu mới
    assert a.read_bytes() == before


def test_remix_and_failed_save_as_keep_path(win, media, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    a = tmp_path / "A.lsproj"
    project(media, tmp_path).save(str(a))
    win.open_project_path(str(a))
    bad = tmp_path / "khong-co" / "B.lsproj"  # ghi không được
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *x, **k: (str(bad), "")))
    win.save_project_as()
    assert win.project_path == str(a)
    good = tmp_path / "C.lsproj"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *x, **k: (str(good), "")))
    win.save_project_as()
    assert win.project_path == str(good) and good.is_file() and str(good) in win.windowTitle()


# ---------- A8: file kèm ----------
def test_direct_export_asks_about_side_files(win, gui, media, tmp_path):
    (tmp_path / "Tap 1_project.lsproj").write_text("đã sửa tay", encoding="utf-8")
    (tmp_path / "Tap 1_moc-thoi-gian.csv").write_text("đã sửa tay", encoding="utf-8")
    p = project(media, tmp_path)
    assert win._output_path(p, "x", ".mp4") and not gui[1]  # tắt file kèm: không ghi gì đè, không hỏi
    p.export.save_project_copy = p.export.markers = True
    assert win._output_path(p, "x", ".mp4")
    (kind, title, text), = gui[1]
    assert (kind, title) == ("question", "Ghi đè?")
    assert "Tap 1_project.lsproj" in text and "Tap 1_moc-thoi-gian.csv" in text


def test_queue_item_keeps_side_files(win, media, tmp_path):
    side = tmp_path / "Tap 1_project.lsproj"
    side.write_text("đã sửa tay", encoding="utf-8")
    item = add(win, project(media, tmp_path, save_project_copy=True), tmp_path / "Tap 1.mp4")
    run_all(win)
    assert Path(item.output).name == "Tap 1_2.mp4" and not (tmp_path / "Tap 1.mp4").exists()


# ---------- A10: không ghi lên file nguồn ----------
def test_direct_export_refuses_source_file(win, gui, media, tmp_path):
    src = tmp_path / "Clip.mp4"
    shutil.copy(media / "a.mp4", src)
    p = project(media, tmp_path, "clip")  # khác chữ hoa / thường vẫn là một file
    p.video.clips = [ClipItem(str(tmp_path / "x" / ".." / "Clip.mp4"))]
    (tmp_path / "x").mkdir()
    assert win._output_path(p, "x", ".mp4") is None
    assert [k for k, *_ in gui[1]] == ["warning"]  # nói rõ, không hỏi "Ghi đè?"


@pytest.mark.parametrize("where", ["clip", "intro", "outro", "logo", "music", "ambient"])
def test_render_refuses_source_file(media, tmp_path, where):
    from loopstation.core.project import AmbientLayer
    src = tmp_path / "nguon.mp4"
    shutil.copy(media / "a.mp4", src)
    data = src.read_bytes()
    p = project(media, tmp_path)
    if where == "clip":
        p.video.clips.append(ClipItem(str(src), enabled=False))  # kể cả clip đang bỏ tick
    elif where in ("intro", "outro", "logo"):
        setattr(p.video, where, str(src))
    elif where == "music":
        p.music.tracks = [MusicTrack(str(src))]
    else:
        p.music.ambient = [AmbientLayer("builtin:rain"), AmbientLayer(str(src))]
    with pytest.raises(render.RenderError, match="nguon.mp4"):
        job_of(p, tmp_path / "NGUON.mp4").run()
    assert src.read_bytes() == data


# ---------- A6 + A7: chép lên Drive ----------
@pytest.fixture()
def drive(tmp_path, monkeypatch):
    d = tmp_path / "G" / "Shared drives"
    d.mkdir(parents=True)
    monkeypatch.setattr(cloud, "provider", lambda p: "Google Drive" if str(d) in str(p) else "")
    monkeypatch.setattr(render.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(render.time, "sleep", lambda s: None)
    return d


def delivery(tmp_path, drive, log, body=b"ban moi", name="ra.mp4"):
    done = tmp_path / "ra.dang-xuat.mp4"
    done.write_bytes(body)
    job = job_of(Project(name="t"), drive / name, log)
    job._cloud = "Google Drive"
    return job, done


def test_drive_overwrite_keeps_old_on_cancel(tmp_path, drive):
    (drive / "ra.mp4").write_bytes(BODY)
    job, done = delivery(tmp_path, drive, [])
    job._on_progress = lambda f, s: job.cancel()
    monkey = 8 * 1024 * 1024 + 1  # hai lượt chép: huỷ giữa chừng
    done.write_bytes(b"x" * monkey)
    with pytest.raises(ft.CancelledError):
        job._deliver(done)
    assert [f.name for f in drive.iterdir()] == ["ra.mp4"] and (drive / "ra.mp4").read_bytes() == BODY


def test_drive_overwrite_keeps_old_on_error(tmp_path, drive, monkeypatch):
    (drive / "ra.mp4").write_bytes(BODY)
    real = open

    class Broken:
        def __init__(self, f):
            self.f = f

        def write(self, b):
            raise OSError(5, "Drive mất kết nối")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

    monkeypatch.setattr(render, "open", lambda p, m="r", *a, **k: Broken(real(p, m, *a, **k))
                        if "w" in m and str(drive) in str(p) else real(p, m, *a, **k), raising=False)
    log = []
    kept = []
    for body in (b"video mot", b"video hai"):  # hai video cùng tên đều lỗi: hai bản cứu (A7)
        job, done = delivery(tmp_path, drive, log, body)
        kept.append(job._deliver(done))
    assert [f.name for f in drive.iterdir()] == ["ra.mp4"] and (drive / "ra.mp4").read_bytes() == BODY
    assert [k.read_bytes() for k in kept] == [b"video mot", b"video hai"] and kept[0] != kept[1]
    assert str(kept[1]) in "\n".join(log)


def test_drive_overwrite_replaces_when_done(tmp_path, drive):
    (drive / "ra.mp4").write_bytes(BODY)
    job, done = delivery(tmp_path, drive, [])
    assert job._deliver(done) == drive / "ra.mp4"
    assert [f.name for f in drive.iterdir()] == ["ra.mp4"] and (drive / "ra.mp4").read_bytes() == b"ban moi"
    assert not done.exists()


def test_drive_target_open_uses_moi(tmp_path, drive):
    (drive / "ra.mp4").write_bytes(BODY)
    h = lock(drive / "ra.mp4")
    try:
        job, done = delivery(tmp_path, drive, [])
        assert job._deliver(done).name == "ra_moi.mp4"
    finally:
        unlock(h)
    assert (drive / "ra.mp4").read_bytes() == BODY
    assert sorted(f.name for f in drive.iterdir()) == ["ra.mp4", "ra_moi.mp4"]


# ---------- A9: Dừng rồi đổi thư mục / cài đặt ----------
@pytest.mark.parametrize("change", ["folder", "setting", "none"])
def test_cut_rerun_after_stop(gui, media, tmp_path, monkeypatch, change):
    from PySide6.QtCore import QSettings
    from loopstation.ui.cut_page import CutPage
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    s.setValue("cut/folder", str(tmp_path / "CU"))
    page = CutPage(s)
    page.add_files([str(media / "a.mp4")])
    assert wait(lambda: page.infos and page.start_btn.isEnabled())
    calls = []

    def fake(runner, src, info, job, folder, encoder, segs, on_progress=None, reuse=None, **k):
        calls.append((folder, reuse))
        if len(calls) == 1:
            d = Path(folder) / "a"
            d.mkdir(parents=True)
            (d / "a_01.mp4").write_bytes(BODY)
            e = ft.CancelledError()
            e.files, e.folder, e.stem, e.total = [d / "a_01.mp4"], d, "a", 3
            raise e
        return cutter.RunResult([], [], Path(folder), 0)
    monkeypatch.setattr(cutter, "split_video", fake)
    try:
        page.start()
        assert wait(lambda: not page.is_busy())
        if change == "folder":
            s.setValue("cut/folder", str(tmp_path / "MOI"))
        elif change == "setting":
            page.mode_radio["parts"].setChecked(True)
            page.parts_spin.setValue(page.parts_spin.value() + 1)
        page.start()
        assert wait(lambda: not page.is_busy() and len(calls) == 2)
        folder, reuse = calls[1]
        old = tmp_path / "CU" / "a" / "a_01.mp4"
        if change == "none":  # như cũ: dọn file của lượt dừng, làm lại đúng chỗ
            assert reuse == (old.parent, "a") and not old.exists()
        else:
            assert reuse is None and old.read_bytes() == BODY
            assert folder == tmp_path / ("MOI" if change == "folder" else "CU")
            assert "giữ nguyên" in page.log.toPlainText()  # nói rõ file cũ vẫn còn, ở đâu
    finally:
        page.close()
        page.deleteLater()
        pump(0.05)


# ---------- C4: hàng loạt không lấy video đã xuất làm clip ----------
def test_batch_flat_folder_exports_to_subfolder(gui, media, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.ui.batch_dialog import BatchDialog
    par = tmp_path / "mua"
    par.mkdir()
    for n in ("loop_a", "canh_1"):
        shutil.copy(media / "a.mp4", par / f"{n}.mp4")
    t = project(media, par)
    d = BatchDialog(t, QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    try:
        d.folder.setText(str(par))
        d._rescan()
        assert Path(d._out_dir()) == par / "_Xuat" and "_Xuat" in d.summary.text()
        assert Path(d._projects[0].export.output_dir) == par / "_Xuat"
        (par / "_Xuat").mkdir()
        shutil.copy(media / "a.mp4", par / "_Xuat" / "mua.mp4")
        d._scanned = None
        d._rescan()
        assert sorted(Path(c).stem for c in d.jobs[0].clips) == ["canh_1", "loop_a"]
        # thư mục cha có thư mục con: file nằm thẳng ở thư mục cha không bị quét → giữ chỗ người dùng chọn
        (par / "Video 1").mkdir()
        shutil.copy(media / "a.mp4", par / "Video 1" / "c.mp4")
        d._scanned = None
        d._rescan()
        assert Path(d._out_dir()) == par
    finally:
        d.done(0)
        d.deleteLater()
        pump(0.05)


def test_batch_scan_flags_old_exports_but_keeps_them(tmp_path):
    for n in ("loop_a.mp4", "canh.mp4", "Mua.mp4", "Mua_project.lsproj"):
        (tmp_path / n).write_bytes(b"x")
    job, = batch.scan(str(tmp_path))
    assert len(job.clips) == 3  # không tự giấu clip nào
    assert any("Mua.mp4" in n for n in job.notes) and not any("canh.mp4" in n for n in job.notes)


# ---------- C6: Dừng ngay lúc đang đổi tên file cuối ----------
def test_stop_during_final_rename_stops_queue(win, media, tmp_path):
    a = add(win, project(media, tmp_path, "S1"), tmp_path / "S1.mp4")
    b = add(win, project(media, tmp_path, "S2"), tmp_path / "S2.mp4")
    FakeJob.on_run = lambda job: job.cancel()  # bấm Dừng ngay khi file vừa đổi tên xong
    win.run_queue()
    assert wait(lambda: win.job is None)
    pump(0.6)
    assert (a.status, b.status) == ("done", "pending") and len(FakeJob.made) == 1
    assert not win._queue_running and "dừng" in win.queue_page.status.full_text().lower()


# ---------- C7: queue.json bị khoá ----------
def lock(path):
    create = ctypes.windll.kernel32.CreateFileW
    create.restype = ctypes.c_void_p
    h = create(str(path), 0x80000000, 0, None, 3, 0, None)  # đọc, không chia sẻ
    assert h != ctypes.c_void_p(-1).value
    return ctypes.c_void_p(h)


def unlock(h) -> None:
    ctypes.windll.kernel32.CloseHandle(h)


def test_locked_queue_is_not_an_empty_queue(media, tmp_path):
    f = tmp_path / "queue.json"
    rq.save([rq.QueueItem(project=project(media, tmp_path), output=str(tmp_path / "Tap 1.mp4"))], f)
    h = lock(f)
    try:
        with pytest.raises(OSError):
            rq.load(f)
    finally:
        unlock(h)
    assert len(rq.load(f)) == 1 and rq.load(tmp_path / "chua-co.json") == []


def test_brief_lock_is_retried(media, tmp_path):
    import threading
    f = tmp_path / "queue.json"
    rq.save([rq.QueueItem(project=project(media, tmp_path), output=str(tmp_path / "Tap 1.mp4"))], f)
    h = lock(f)
    threading.Timer(0.25, unlock, (h,)).start()
    assert len(rq.load(f)) == 1


def test_corrupt_backups_do_not_overwrite_each_other(tmp_path):
    f = tmp_path / "queue.json"
    for text in ("{hỏng 1", "{hỏng 2", "{hỏng 2"):
        f.write_text(text, encoding="utf-8")
        assert rq.load(f) == []
    assert sorted(x.read_text(encoding="utf-8") for x in tmp_path.glob("queue.hong*.json")) == ["{hỏng 1", "{hỏng 2"]


def test_window_does_not_save_over_unread_queue(gui, media, tmp_path, monkeypatch):
    import loopstation.ui.main_window as mw
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data2"))
    f = ft.data_dir() / mw.QUEUE_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    rq.save([rq.QueueItem(project=project(media, tmp_path), output=str(tmp_path / "Tap 1.mp4"))], f)
    old = f.read_bytes()
    h = lock(f)
    try:
        w2 = mw.MainWindow()
        w2._resume_asked = True
    finally:
        unlock(h)
    try:
        real = rq.load
        monkeypatch.setattr(rq, "load", lambda *a: (_ for _ in ()).throw(PermissionError(13, "khoá")))
        w2._save_queue()
        assert f.read_bytes() == old  # vẫn chưa đọc được: không ghi
        monkeypatch.setattr(rq, "load", real)
        w2.queue.append(rq.QueueItem(project=project(media, tmp_path, "Tap 2"), output=str(tmp_path / "Tap 2.mp4")))
        w2._save_queue()
        names = [Path(d["output"]).stem for d in json.loads(f.read_text(encoding="utf-8"))]
        assert names == ["Tap 1", "Tap 2"] == [Path(i.output).stem for i in w2.queue]
    finally:
        w2._closing = True
        w2.close()
        w2.deleteLater()
        pump(0.1)


# ---------- C8: điểm ảnh không vuông ----------
def test_normal_clip_filter_unchanged(media):
    """Clip thường: chuỗi lọc và khoá bộ nhớ đệm giữ nguyên từng chữ (khối đã có vẫn dùng lại được)."""
    from fractions import Fraction
    a = str(media / "a.mp4")
    i = probe.probe(a)
    assert (i.width, i.height) == (320, 180) and vb.color_key(a) == []
    assert vb._norm("letterbox", 640, 360, Fraction(24), "", a) == (
        "setpts=PTS-STARTPTS,scale=640:360:force_original_aspect_ratio=decrease:flags=lanczos,"
        "pad=640:360:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=24/1,tpad=stop_mode=clone:stop_duration=5")
    s = cutter.ReframeSettings(aspect="1:1", size="1080", fit="crop")
    args = cutter.reframe_args(a, i, s, Path("o.mp4"), "libx264")
    assert args[args.index("-vf") + 1] == vb.fit_chain("crop", 1080, 1080)


def white_part(path: str, vf: str = "null") -> tuple[int, int, float]:
    """(rộng, cao, phần khung có hình trắng) của khung đầu."""
    r = subprocess.run([ft.ffmpeg(), "-v", "error", "-i", str(path), "-vf", f"{vf},scale=96:96:flags=area",
                        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True)
    i = probe.probe(str(path))
    return i.width, i.height, sum(b > 200 for b in r.stdout) / len(r.stdout)


def test_wide_pixels_fill_frame_when_exported(media, tmp_path):
    p = project(media, tmp_path)
    p.video.clips = [ClipItem(str(media / "hdv.mp4"))]
    p.export.resolution = "720p"
    out = job_of(p, tmp_path / "ra.mp4").run()
    w, h, white = white_part(out)
    assert (w, h) == (1280, 720) and white > 0.98  # 16:9 đầy khung, không viền đen
    p.export.resolution = "source"  # theo clip: khung ra đúng hình (384×216), không phải số điểm ảnh 288×216
    out = job_of(p, tmp_path / "ra2.mp4").run()
    assert white_part(out)[:2] == (384, 216)


def test_wide_pixels_reframe_and_split(media, tmp_path):
    src = str(media / "hdv.mp4")
    info = probe.probe(src)
    assert (info.width, info.height) == (384, 216)
    same = cutter.ReframeSettings(aspect="16:9", size="source")
    assert cutter.reframe_size(info.width, info.height, "16:9", "source") == (384, 216)
    assert cutter.reframe_mode(info, same) == "encode"  # điểm ảnh chưa vuông: không chép nguyên
    res = cutter.reframe_video(ft.Runner(), src, info, same, tmp_path / "rf", "libx264")
    assert white_part(res.files[0])[0:2] == (384, 216) and white_part(res.files[0])[2] > 0.98
    args = cutter.split_args(src, cutter.Segment(0, 1), tmp_path / "o.mp4", info,
                             cutter.SplitSettings(exact=True, aspect="1:1", fit="letterbox"), "libx264")
    ft.Runner().ffmpeg(args)
    w, h, white = white_part(tmp_path / "o.mp4")
    assert (w, h) == (216, 216) and abs(white - 216 / 384) < 0.04  # hình 16:9 trong khung vuông


def test_rotated_wide_pixels(media, tmp_path):
    """Clip xoay 90° (điện thoại): ffmpeg xoay cả khung lẫn tỉ lệ điểm ảnh."""
    rot = tmp_path / "xoay.mp4"
    ff("-display_rotation", "90", "-i", str(media / "hdv.mp4"), "-c", "copy", str(rot))
    i = probe.probe(str(rot))
    assert (i.width, i.height) == (216, 384)
    assert cutter.reframe_size(i.width, i.height, "9:16", "source") == (216, 384)
    res = cutter.reframe_video(ft.Runner(), str(rot), i, cutter.ReframeSettings(aspect="9:16", size="source"),
                               tmp_path / "rf", "libx264")
    assert white_part(res.files[0])[2] > 0.98


def test_tiny_pixel_ratio_error_counts_as_square(media, tmp_path):
    """Nhiều clip ghi tỉ lệ điểm ảnh lệch vài phần nghìn do làm tròn: coi như vuông, không mã hoá lại."""
    f = tmp_path / "lech.mp4"
    ff("-i", str(media / "a.mp4"), "-vf", "setsar=400/401", "-c:v", "libx264", str(f))
    i = probe.probe(str(f))
    assert (i.width, i.height) == (320, 180) and vb.color_key(str(f)) == []

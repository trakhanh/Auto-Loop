"""Trang Tải video: không làm mất file đã tải (đoạn, MP3 / M4A), đăng nhập trong app được ghi nhận, Dừng luôn dừng;
ảnh xem trước cách lấp khung không báo lỗi khi đóng app."""
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from loopstation.core import douyin, ffmpeg_tools  # noqa: E402
from loopstation.core import downloader as dl  # noqa: E402
from loopstation.core.downloader import CancelledError, Options  # noqa: E402
from test_download_page import DY, _fake_grabber, env, page, pump, read, wait  # noqa: E402,F401


# ---------- Douyin: đoạn / đổi định dạng không đụng file đã có ----------
def _video(out, sec=6):
    ffmpeg_tools.run([ffmpeg_tools.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                      f"testsrc=size=160x120:rate=25:duration={sec}", "-f", "lavfi", "-i", f"sine=duration={sec}",
                      "-c:v", "libx264", "-g", "25", "-c:a", "aac", "-shortest", "-f", "mp4", str(out)])


@pytest.fixture
def dy(tmp_path, monkeypatch):
    state = {"calls": 0, "fail": None}

    def fake(url, out, ua, on_progress, cancel, **k):
        state["calls"] += 1
        if state["fail"]:
            raise state["fail"]
        _video(out)
        return Path(out)
    monkeypatch.setattr(douyin, "download", fake)
    from loopstation.ui.download_page import dy_download

    def run(section="", fmt="mp4", **kw):
        e = SimpleNamespace(title="Bài", vid="744", section=section, index=0)
        return dy_download(e, {"srcs": ["https://v/a"]}, Options(fmt=fmt, **kw), tmp_path, threading.Event(), "libx264",
                           {"title": "Bài"}, lambda p: None, lambda s: None)
    run.state, run.dir = state, tmp_path
    return run


def _dur(p):
    from loopstation.core import probe
    return probe.probe(str(p)).duration


def test_douyin_section_keeps_full_video(dy):
    full = Path(dy().path)
    a, b = Path(dy(section="1-3").path), Path(dy(section="2-5").path)
    assert len({full, a, b}) == 3 and _dur(full) > 5
    assert a.name == "Douyin - Bài [744] 0m01-0m03.mp4" and _dur(a) < 4
    assert sorted(p.name for p in dy.dir.iterdir()) == sorted(p.name for p in (full, a, b))  # không để lại file tạm


@pytest.mark.parametrize("fmt", ["mp3", "m4a", "mkv"])
def test_douyin_other_format_keeps_mp4(dy, fmt):
    full = Path(dy().path)
    before = full.read_bytes()
    other = Path(dy(fmt=fmt).path)
    assert other.suffix == "." + fmt and other.is_file()
    assert full.is_file() and full.read_bytes() == before


def test_douyin_failed_section_keeps_files_and_cleans(dy):
    full = Path(dy().path)
    dy.state["fail"] = OSError("mất mạng")
    with pytest.raises(OSError):
        dy(section="1-3")
    dy.state["fail"] = None
    with pytest.raises(RuntimeError):  # cắt hỏng giữa chừng cũng không để lại file tạm
        dy(section="3-3")
    assert [p.name for p in dy.dir.iterdir()] == [full.name]


def test_douyin_long_title_section_name_fits():
    n = douyin.out_name("dài " * 80, "7445552550692031763", Options(), 0, "D:/o", section="60-150")
    assert len(n) <= 150 and n.endswith(" [7445552550692031763] 1m00-2m30.mp4")


# ---------- đã có đoạn / đã có cả video ----------
def test_find_existing_tells_section_from_full(tmp_path):
    (tmp_path / "TikTok - a [7] 1m00-2m30.mp4").write_bytes(b"x")
    assert dl.find_existing(str(tmp_path), "7") is None
    assert dl.find_existing(str(tmp_path), "7", section="60-150") is not None
    assert dl.find_existing(str(tmp_path), "7", section="60-151") is None


def test_find_existing_skips_work_folder(tmp_path):
    d = tmp_path / ".ktls-abc"
    d.mkdir()
    (d / "TikTok - a [7].mp4").write_bytes(b"x")
    assert dl.find_existing(str(tmp_path), "7") is None


# ---------- yt-dlp: tách tiếng ở trang chỉ có file gộp ----------
YT_X = r'''
import sys
from pathlib import Path
a = sys.argv[1:]
d = Path(a[a.index("-P") + 1]) / "Kenh"
d.mkdir(parents=True, exist_ok=True)
src = d / "Demo [v1].mp4"          # như yt-dlp -x: dùng lại file cùng tên nếu có, tách tiếng xong thì xoá
if not src.exists():
    src.write_bytes(b"goc")
if "hong" in a[-1]:
    sys.stderr.write("ERROR: hong\n"); sys.exit(1)
if "treo" in a[-1]:
    import time; print("KTLS|1|100|1|1", flush=True); time.sleep(60)
(d / "Demo [v1].vi.srt").write_text("phu de moi")
mp3 = d / "Demo [v1].mp3"
mp3.write_bytes(b"tieng")
src.unlink()
print(f"KTLS_FILE|{mp3}|none", flush=True)
'''


@pytest.fixture
def ytx(tmp_path):
    f = tmp_path / "ytx.py"
    f.write_text(YT_X, encoding="utf-8")
    home = tmp_path / "out"
    (home / "Kenh").mkdir(parents=True)
    (home / "Kenh" / "Demo [v1].mp4").write_bytes(b"video cu")
    (home / "Kenh" / "Demo [v1].vi.srt").write_text("da sua tay")
    o = Options(fmt="mp3", subdir="uploader")

    def run(url="https://y/v1", cancel=None):
        work = dl.work_dir(str(home), "v1", "")
        args = dl.download_args(url, work, o, "", "", "ffmpeg", "deno")
        return dl.run_download([sys.executable, str(f)], args, lambda p: None, lambda s: None,
                               cancel or threading.Event(), "", "v1", home=str(home))
    return run, home


def _names(home):
    return sorted(str(p.relative_to(home)).replace("\\", "/") for p in home.rglob("*"))


def test_audio_keeps_existing_mp4(ytx):
    run, home = ytx
    res = run()
    assert Path(res.path) == home / "Kenh" / "Demo [v1].mp3" and Path(res.path).read_bytes() == b"tieng"
    assert (home / "Kenh" / "Demo [v1].mp4").read_bytes() == b"video cu"
    assert (home / "Kenh" / "Demo [v1].vi.srt").read_text() == "da sua tay"
    assert _names(home) == ["Kenh", "Kenh/Demo [v1].mp3", "Kenh/Demo [v1].mp4", "Kenh/Demo [v1].vi.srt"]


def test_audio_never_replaces_existing_mp3(ytx):
    run, home = ytx
    (home / "Kenh" / "Demo [v1].mp3").write_bytes(b"cu")
    res = run()
    assert (home / "Kenh" / "Demo [v1].mp3").read_bytes() == b"cu"
    assert Path(res.path).name == "Demo [v1] (2).mp3" and Path(res.path).read_bytes() == b"tieng"


def test_audio_error_or_stop_leaves_nothing(ytx):
    run, home = ytx
    before = _names(home)
    with pytest.raises(dl.DownloadError):
        run("https://y/hong")
    assert _names(home) == before
    ev = threading.Event()
    threading.Timer(1.5, ev.set).start()
    with pytest.raises(CancelledError):
        run("https://y/treo", ev)
    assert _names(home) == before


def test_makes_audio():
    assert dl.makes_audio(Options(fmt="mp3")) and dl.makes_audio(Options(fmt="m4a"))
    assert not dl.makes_audio(Options()) and dl.makes_audio(Options(extra="-x"))


def test_page_audio_uses_work_folder(page, tmp_path, monkeypatch):  # noqa: F811
    mark = tmp_path / "mark.txt"
    monkeypatch.setenv("FAKE_YTDLP_MARK", str(mark))
    page.fmt_box.setCurrentIndex(page.fmt_box.findData("mp3"))
    read(page, "https://y/au1")
    page.start()
    assert wait(lambda: not page.is_busy())
    line = [x for x in mark.read_text(encoding="utf-8").splitlines() if "-x" in x.split()][-1]
    assert ".ktls-" in line
    e = page.queue.entries[0]
    assert e.status == "done" and Path(e.path).parent == tmp_path / "out" and Path(e.path).is_file()
    assert not list((tmp_path / "out").glob(".ktls-*"))


def test_page_section_already_downloaded(page, tmp_path):  # noqa: F811
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / "YouTube - Demo [s1] 0m01-0m03.mp4").write_bytes(b"x")
    read(page, "https://y/s1")
    page.set_section(page.queue.entries[0], "0:01", "0:03")
    page.start()
    assert wait(lambda: not page.is_busy())
    assert page.queue.entries[0].status == "exists"


# ---------- Dừng ----------
def test_stop_while_douyin_link_expires(page, monkeypatch):  # noqa: F811
    """Bấm Dừng đúng lúc link lưu sẵn hết hạn (403): trang phải thoát khỏi trạng thái đang tải."""
    page.grabber_factory = _fake_grabber()
    hit, go = threading.Event(), threading.Event()

    def flaky(url, out, ua, prog, cancel, **k):
        hit.set()
        go.wait(10)
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
    monkeypatch.setattr(douyin, "download", flaky)
    read(page, DY)
    page.start()
    assert wait(hit.is_set)
    page.stop()
    go.set()
    assert wait(lambda: not page.is_busy(), 5)
    assert page.queue.entries[0].status == "pending"


@pytest.mark.parametrize("where", ["open", "read"])
def test_douyin_stop_on_hung_server(tmp_path, monkeypatch, where):
    release = threading.Event()

    class Hung:
        status, headers = 200, {"Content-Length": "100"}

        def read(self, n=-1):
            release.wait(20)
            return b""

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def fake(req, timeout=None):
        if where == "open":
            release.wait(20)
        return Hung()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    t = time.monotonic()
    try:
        with pytest.raises(CancelledError):
            douyin.download("https://v/a", tmp_path / "v.mp4", "UA", None, cancel)
        assert time.monotonic() - t < 2
        assert not list(tmp_path.iterdir())
    finally:
        release.set()


# ---------- Đăng nhập trong app ----------
@pytest.mark.parametrize("how", ["accept", "reject"])
def test_login_dialog_reports_before_it_closes(env, tmp_path, monkeypatch, how):  # noqa: F811
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog
    from loopstation.ui import web_grab
    monkeypatch.setattr(web_grab.webcookies, "logged_in", lambda items: ["Bilibili"])
    monkeypatch.setattr(web_grab, "collect_cookies",
                        lambda prof, fn, wait_ms=700: QTimer.singleShot(150, lambda: fn(
                            [{"domain": ".bilibili.com", "name": "SESSDATA", "value": "v"}])))
    dlg = web_grab.LoginDialog.__new__(web_grab.LoginDialog)
    QDialog.__init__(dlg)
    dlg._profile, dlg._out, dlg._closing = None, tmp_path / "cookies.txt", False
    dlg.status = web_grab.QLabel(dlg)
    got = []
    dlg.done.connect(lambda sites: got.append((sites, dlg.isVisible())))
    QTimer.singleShot(50, getattr(dlg, how))
    QTimer.singleShot(90, dlg.accept)  # bấm thêm lần nữa trong lúc chờ
    dlg.exec()
    assert got == [(["Bilibili"], True)]
    dlg.deleteLater()


def test_login_read_nothing_keeps_old_login(env, tmp_path, monkeypatch):  # noqa: F811
    """Đọc không kịp (rỗng) trong khi đã có đăng nhập cũ: không báo "chưa đăng nhập"."""
    from PySide6.QtWidgets import QDialog
    from loopstation.ui import web_grab
    monkeypatch.setattr(web_grab, "collect_cookies", lambda prof, fn, wait_ms=700: fn([]))
    dlg = web_grab.LoginDialog.__new__(web_grab.LoginDialog)
    QDialog.__init__(dlg)
    dlg._profile, dlg._out, dlg._closing = None, tmp_path / "cookies.txt", False
    got = []
    dlg.done.connect(got.append)
    dlg.done_export()
    assert got == [[]]  # chưa có file: đúng là chưa đăng nhập
    dlg._out.write_text("x")
    dlg.done_export()
    assert got == [[]]
    dlg.deleteLater()


# ---------- ảnh xem trước cách lấp khung ----------
def test_aspect_preview_quiet_at_exit(env, monkeypatch):  # noqa: F811
    from loopstation.ui import aspect_hint
    calls, errs = [], []

    def boom(*a):
        calls.append(a)
        raise RuntimeError("can't create new thread at interpreter shutdown")
    monkeypatch.setattr(aspect_hint, "preview_png", boom)
    monkeypatch.setattr(threading, "excepthook", lambda a: errs.append(a.exc_value))
    t = aspect_hint.AspectTiles()
    t.show_for(1080, 1080, ("a.mp4", 1920, 1080, 5.0), "letterbox")
    assert wait(lambda: bool(calls), 5)
    pump(0.2)
    assert not errs and len(calls) == 1
    t.deleteLater()


def test_aspect_preview_stops_when_replaced(env, monkeypatch):  # noqa: F811
    """Đổi clip khác lúc đang dựng: lượt cũ dừng, không dựng tiếp cho đủ."""
    from loopstation.ui import aspect_hint
    calls, gate = [], threading.Event()

    def slow(path, *a):
        calls.append(path)
        gate.wait(5)
        return b""
    monkeypatch.setattr(aspect_hint, "preview_png", slow)
    t = aspect_hint.AspectTiles()
    t.show_for(1080, 1080, ("a.mp4", 1920, 1080, 5.0), "letterbox")
    assert wait(lambda: calls == ["a.mp4"], 5)
    t.show_for(1080, 1080, ("b.mp4", 1920, 1080, 5.0), "letterbox")
    gate.set()
    assert wait(lambda: calls.count("b.mp4") == 5, 5)
    pump(0.1)
    assert calls.count("a.mp4") == 1
    t.deleteLater()


def test_login_write_error_still_closes(env, tmp_path, monkeypatch):  # noqa: F811
    from PySide6.QtWidgets import QDialog
    from loopstation.ui import web_grab
    monkeypatch.setattr(web_grab, "collect_cookies", lambda prof, fn, wait_ms=700: fn([{"name": "SESSDATA"}]))
    monkeypatch.setattr(web_grab.webcookies, "logged_in", lambda items: ["Bilibili"])

    def full(*a):
        raise OSError("ổ đầy")
    monkeypatch.setattr(web_grab.webcookies, "write", full)
    dlg = web_grab.LoginDialog.__new__(web_grab.LoginDialog)
    QDialog.__init__(dlg)
    dlg._profile, dlg._out, dlg._closing = None, tmp_path / "cookies.txt", False
    dlg.status = web_grab.QLabel(dlg)
    got = []
    dlg.done.connect(got.append)
    dlg.show()
    dlg.accept()
    assert got == [[]] and not dlg.isVisible()
    dlg.deleteLater()

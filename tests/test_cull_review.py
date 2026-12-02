"""Thẻ "Xem lại" của trang Lọc hình (offscreen): lưới 10 file / trang, xem lớn Trước / Sau, ghi chú tự lưu tương thích
ChonHinh (.renderrefine_notes.json, khoá = tên file), Del hỏi rồi chuyển vào rác dùng chung ngăn hoàn tác với thẻ Lọc,
tự làm mới khi mở thẻ, phím khi đang gõ ghi chú, Xuất báo cáo / Chép file đã giữ.

Dữ liệu + cài đặt vào thư mục tạm."""
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCRIPT = "Mở đầu: cô bé đi học\nCảnh hai: trời mưa\nCảnh ba: về nhà\nCảnh bốn: đi ngủ"
IMAGES = {"1_a.png": (200, 40, 40), "1_b.png": (40, 200, 40), "1_c.png": (40, 40, 200),
          "2_a.png": (200, 200, 40), "2_b.png": (200, 40, 200), "x.png": (90, 90, 90)}
VIDEOS = ("3_a.mp4", "3_b.mp4")
VIDS: Path | None = None


@pytest.fixture(scope="module")
def env():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_cullreview_"))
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
    from loopstation.core import ffmpeg_tools as ft
    vids = scratch / "vids"
    vids.mkdir()
    for i, name in enumerate(VIDEOS):
        subprocess.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"testsrc=size=320x180:rate=25:duration=2,hue=h={i * 120}", "-pix_fmt", "yuv420p",
                        str(vids / name)], check=True, timeout=60, creationflags=ft.CREATE_NO_WINDOW)
    global VIDS
    VIDS = vids
    yield scratch
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


def pump(sec=0.1):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def png(path: Path, rgb) -> None:
    from PySide6.QtGui import QColor, QImage
    img = QImage(64, 36, QImage.Format.Format_RGB32)
    img.fill(QColor(*rgb))
    assert img.save(str(path))


def make_folder(root: Path, notes: dict | None = None, name: str = "render") -> Path:
    d = root / name
    d.mkdir()
    for n, rgb in IMAGES.items():
        png(d / n, rgb)
    for n in VIDEOS:
        shutil.copy2(VIDS / n, d / n)
    if notes:
        (d / ".renderrefine_notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    return d


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))


def trashed(folder: Path) -> list[str]:
    t = folder / ".chonhinh_rac"
    return sorted(p.name for p in t.iterdir()) if t.is_dir() else []


def notes_of(folder: Path) -> dict:
    p = folder / ".renderrefine_notes.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def settings(tmp_path: Path, **extra):
    from PySide6.QtCore import QSettings
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    s.setValue("cull/script", SCRIPT)
    for k, v in extra.items():
        s.setValue(f"cull/{k}", v)
    return s


def new_page(s):
    from loopstation.ui.cull_page import CullPage
    p = CullPage(s)
    p.resize(1300, 820)
    p.show()
    pump(0.05)
    return p


def close_page(p) -> None:
    p.close()
    p.deleteLater()
    pump(0.1)


def key(target, k, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(target, k, mods or Qt.KeyboardModifier.NoModifier)
    pump(0.15)


def answer(monkeypatch, yes: bool, asked: list | None = None):
    from PySide6.QtWidgets import QMessageBox
    reply = QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: (asked.append(a[2]) if asked is not None else None) or reply))


@pytest.fixture
def folder(env, tmp_path):
    return make_folder(tmp_path, notes={"1_a.png": "Bản đẹp nhất"})


@pytest.fixture
def page(env, folder, tmp_path):
    p = new_page(settings(tmp_path))
    p.open_folder(str(folder))
    pump(0.2)
    yield p
    close_page(p)


def open_review(p):
    p.set_tab("review")
    pump(0.15)
    return p.review


# ---------- lưới ----------
def test_paging_and_stats(env, tmp_path):
    d = tmp_path / "many"
    d.mkdir()
    for i in range(1, 24):
        png(d / f"{i}_a.png", (i * 10, 60, 90))
    p = new_page(settings(tmp_path))
    try:
        p.open_folder(str(d))
        pump(0.1)
        assert p.tabs.isVisibleTo(p) and [p.tabs.itemData(i) for i in range(2)] == ["cull", "review"]
        rv = open_review(p)
        assert p.tab() == "review" and rv.mode() == "grid"
        assert rv.page_size == 10 and rv.page_count() == 3
        assert "23 file · 23 ảnh · 0 video" in rv.stats_label.text()
        assert len(rv.tiles()) == 10 and rv.columns() == 5
        assert [t.path.name for t in rv.tiles()][:3] == ["1_a.png", "2_a.png", "3_a.png"]  # xếp tự nhiên
        assert "1 / 3" in rv.page_label.text() and not rv.prev_page_btn.isEnabled()
        from PySide6.QtCore import Qt
        key(p, Qt.Key.Key_Right)  # ← → đổi trang ở lưới
        key(p, Qt.Key.Key_Right)
        assert rv.page() == 2 and len(rv.tiles()) == 3 and rv.columns() == 2
        assert not rv.next_page_btn.isEnabled()
        key(p, Qt.Key.Key_Left)
        assert rv.page() == 1
        rv.tiles()[4].clicked.emit(rv.tiles()[4].index)  # bấm ô → xem lớn đúng file
        pump(0.1)
        assert rv.mode() == "preview" and rv.current().name == "15_a.png" and "15 / 23" in rv.counter_label.text()
        key(p, Qt.Key.Key_Escape)
        assert rv.mode() == "grid" and rv.page() == 1
    finally:
        close_page(p)


# ---------- ghi chú ----------
def test_note_autosave_and_compat(page, folder):
    from PySide6.QtCore import Qt
    rv = open_review(page)
    rv.open_index(0)
    pump(0.1)
    assert rv.current().name == "1_a.png" and rv.note_edit.toPlainText() == "Bản đẹp nhất"  # ghi chú ChonHinh có sẵn
    rv.note_edit.setPlainText("Đẹp, giữ & dùng")
    key(page, Qt.Key.Key_Right)  # chuyển file → tự lưu
    assert rv.current().name == "1_b.png" and rv.note_edit.toPlainText() == ""
    raw = (folder / ".renderrefine_notes.json").read_text(encoding="utf-8")
    assert "Đẹp, giữ & dùng" in raw  # ensure_ascii=False
    assert json.loads(raw) == {"1_a.png": "Đẹp, giữ & dùng"}
    rv.note_edit.setPlainText("Hơi mờ")
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    key(page, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)  # Ctrl+S lưu ngay
    assert notes_of(folder) == {"1_a.png": "Đẹp, giữ & dùng", "1_b.png": "Hơi mờ"}
    assert any("ghi chú" in t for t in notices)
    rv.note_edit.setPlainText("")  # xoá chữ rồi về lưới → bỏ khoá
    key(page, Qt.Key.Key_Escape)
    assert rv.mode() == "grid" and notes_of(folder) == {"1_a.png": "Đẹp, giữ & dùng"}
    tile = next(t for t in rv.tiles() if t.path.name == "1_a.png")
    assert tile.has_note()


# ---------- xoá + hoàn tác chung ----------
def test_delete_and_shared_undo(page, folder, monkeypatch):
    from PySide6.QtCore import Qt
    rv = open_review(page)
    rv.open_index(0)
    pump(0.1)
    rv.note_edit.setPlainText("Bản đẹp nhất, sửa")  # đang gõ dở: đi theo file vào bước hoàn tác
    asked = []
    answer(monkeypatch, False, asked)
    key(page, Qt.Key.Key_Delete)
    assert asked and "1_a.png" in asked[0] and trashed(folder) == []
    answer(monkeypatch, True)
    key(page, Qt.Key.Key_Delete)
    assert trashed(folder) == ["1_a.png"] and "1_a.png" not in names(folder)
    assert notes_of(folder) == {}
    assert rv.mode() == "preview" and rv.current().name == "1_b.png"  # sang file kế, cùng vị trí
    assert len(page.undo_stack) == 1
    page.rescan()
    assert all(f.name != "1_a.png" for fs in page._groups.values() for f in fs)
    page.set_tab("cull")
    pump(0.15)
    assert page.current_scene() == 1 and page.view() == "pair"  # cảnh 1 còn 2 bản
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert "1_a.png" in names(folder) and trashed(folder) == []
    assert notes_of(folder) == {"1_a.png": "Bản đẹp nhất, sửa"}
    assert page.view() == "grid" and len(page.shown_files()) == 3


def test_delete_playing_video(page, folder, monkeypatch):
    rv = open_review(page)
    i = [f.name for f in rv.files()].index("3_a.mp4")
    rv.open_index(i)
    pump(0.4)
    assert rv.panel.source()  # đang phát, Windows khoá file
    answer(monkeypatch, True)
    rv.delete_current()
    pump(0.1)
    assert trashed(folder) == ["3_a.mp4"] and rv.current().name == "3_b.mp4"


def test_undo_cull_step_from_review(page, folder):
    from PySide6.QtCore import Qt
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    page.grid_trash(2)  # thẻ Lọc: loại 1_c.png
    pump(0.1)
    rv = open_review(page)
    assert "1_c.png" not in [f.name for f in rv.files()]
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert "1_c.png" in names(folder)
    assert any(t.startswith("Đã hoàn tác ở thẻ Lọc: ") and "1_c.png" in t for t in notices)
    assert "1_c.png" in [f.name for f in rv.files()] and page.tab() == "review"


def test_refresh_after_cull(page, folder):
    rv = open_review(page)
    n = len(rv.files())
    assert n == 8 and "8 file · 6 ảnh · 2 video" in rv.stats_label.text()
    page.set_tab("cull")
    pump(0.1)
    page.grid_trash(0)
    pump(0.1)
    open_review(page)
    assert len(rv.files()) == n - 1 and "7 file" in rv.stats_label.text()
    (folder / "x.png").unlink()  # xoá ở ngoài app: mở lại thẻ cũng thấy
    page.set_tab("cull")
    open_review(page)
    assert len(rv.files()) == n - 2


# ---------- phím khi đang gõ ----------
def test_keys_in_note(page, folder, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    asked = []
    answer(monkeypatch, True, asked)
    rv = open_review(page)
    rv.open_index(1)
    pump(0.1)
    rv.note_edit.setFocus()
    pump(0.05)
    QTest.keyClicks(rv.note_edit, "ok 1")  # dấu cách / số là chữ
    key(rv.note_edit, Qt.Key.Key_Delete)
    key(rv.note_edit, Qt.Key.Key_Backspace)
    assert not asked and trashed(folder) == [] and rv.note_edit.toPlainText() == "ok "
    key(rv.note_edit, Qt.Key.Key_3)  # phím Lọc không chạy ở thẻ Xem lại
    assert trashed(folder) == []
    key(rv.note_edit, Qt.Key.Key_Right)  # → sang file sau, ghi chú tự lưu
    assert rv.current().name == "1_c.png" and notes_of(folder)["1_b.png"] == "ok 3"
    rv.note_edit.setFocus()
    key(rv.note_edit, Qt.Key.Key_Left)
    assert rv.current().name == "1_b.png" and rv.note_edit.toPlainText() == "ok 3"
    rv.note_edit.setFocus()
    key(rv.note_edit, Qt.Key.Key_Escape)  # Esc: thôi gõ, lần nữa về lưới
    assert rv.mode() == "preview" and not rv.note_edit.hasFocus()
    key(page, Qt.Key.Key_Escape)
    assert rv.mode() == "grid"


def test_other_text_field_keeps_its_keys(page, folder):
    """Ô chữ khác ô ghi chú (vd ô tìm của cửa sổ): ← → / Esc / Ctrl+S là phím của ô đó, không đổi file / về lưới."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit
    rv = open_review(page)
    rv.open_index(1)
    pump(0.1)
    field = QLineEdit(page)
    field.setGeometry(0, 0, 160, 24)
    field.show()
    field.setFocus()
    pump(0.05)
    QTest.keyClicks(field, "abc")
    rv.note_edit.setPlainText("chưa lưu")
    for k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Escape):
        key(field, k)
    key(field, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert rv.mode() == "preview" and rv.current().name == "1_b.png"
    assert field.cursorPosition() == 3 and field.text() == "abc"  # ← → đã chạy trong ô (← rồi →)
    assert "1_b.png" not in notes_of(folder)  # Ctrl+S trong ô khác không lưu ghi chú
    field.deleteLater()


def test_delete_refreshes_once(page, folder, monkeypatch):
    rv = open_review(page)
    rv.open_index(0)
    pump(0.1)
    answer(monkeypatch, True)
    calls = []
    orig = rv.refresh
    monkeypatch.setattr(rv, "refresh", lambda *a, **k: (calls.append(1), orig(*a, **k)))
    rv.delete_current()
    pump(0.1)
    assert trashed(folder) == ["1_a.png"] and rv.current().name == "1_b.png"
    assert len(calls) == 1  # trang quét lại một lần, Xem lại không làm mới lần hai
    calls.clear()
    monkeypatch.setattr(page, "review_trash", lambda p: False)  # chuyển không được: Xem lại tự làm mới
    rv.delete_current()
    assert len(calls) == 1 and trashed(folder) == ["1_a.png"]


# ---------- xuất ----------
def test_export_report_and_kept(page, folder, tmp_path, monkeypatch):
    page.grid_trash(2)  # loại 1_c.png
    pump(0.1)
    path = page.export_report()
    assert path == folder / "culling_report.txt"
    text = path.read_text(encoding="utf-8")
    assert "FILE GIỮ LẠI (7 file)" in text and "1_a.png" in text and "x.png" in text
    assert "FILE ĐÃ LOẠI (1 file)" in text and "1_c.png" in text
    assert "THIẾU CẢNH" in text and "Cảnh số 4" in text  # kịch bản 4 dòng, thư mục chỉ tới cảnh 3
    dest = tmp_path / "giu lai"
    n, errs = page.export_kept(str(dest))
    assert (n, errs) == (7, [])
    kept = [n for n in names(folder) if n != "culling_report.txt"]
    assert names(dest) == kept and len(kept) == 7 and "1_c.png" not in kept  # chép, không chuyển
    n2, errs2 = page.export_kept(str(dest))  # chép lần nữa: không ghi đè, thêm _1
    assert n2 == 7 and (dest / "1_a_1.png").exists()
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))
    n3, errs3 = page.export_kept(str(folder))
    assert n3 == 0 and errs3 and any(k == "warn" for _t, k in notices)
    assert page.report_btn.isEnabled() and page.export_btn.isEnabled()
    assert page.done_report_btn.text() and page.done_export_btn.text()


def test_undo_in_review_returns_to_file(page, folder, monkeypatch):
    from PySide6.QtCore import Qt
    rv = open_review(page)
    rv.open_index(0)
    pump(0.1)
    answer(monkeypatch, True)
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    rv.delete_current()
    pump(0.1)
    assert rv.current().name == "1_b.png" and rv.note_edit.toPlainText() == ""
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert rv.mode() == "preview" and rv.current().name == "1_a.png"  # tới đúng file vừa trả về
    assert rv.note_edit.toPlainText() == "Bản đẹp nhất" and notes_of(folder) == {"1_a.png": "Bản đẹp nhất"}
    assert any(t == "Đã hoàn tác: trả lại 1_a.png" for t in notices)
    # ở lưới: Ctrl+Z sang trang có file vừa trả về
    rv.back_to_grid()
    rv.open_index(7)  # x.png
    pump(0.1)
    rv.delete_current()
    rv.back_to_grid()
    assert rv.page() == 0
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert "x.png" in [t.path.name for t in rv.tiles()]
    page.set_tab("cull")
    pump(0.1)
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # không còn gì: báo, không đổ
    assert notices[-1] == "Không còn gì để hoàn tác"


def test_review_step_undone_from_cull_says_so(page, folder, monkeypatch):
    from PySide6.QtCore import Qt
    rv = open_review(page)
    rv.open_index(7)
    pump(0.1)
    answer(monkeypatch, True)
    rv.delete_current()
    page.set_tab("cull")
    pump(0.1)
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert "x.png" in names(folder) and notices[-1] == "Đã hoàn tác ở thẻ Xem lại: x.png"


def test_tab_switch_releases_players(page, folder):
    from PySide6.QtCore import Qt
    page.jump_to(3)  # cặp video thẻ Lọc đang phát
    pump(0.3)
    assert page.pair.left.source()
    rv = open_review(page)
    assert page.pair.left.source() == "" and page.pair.right.source() == ""
    key(page, Qt.Key.Key_1)  # phím Lọc không chạy ở thẻ Xem lại
    assert trashed(folder) == []
    rv.open_index([f.name for f in rv.files()].index("3_b.mp4"))
    pump(0.3)
    assert rv.panel.source() and rv.panel.wants_play()
    key(page, Qt.Key.Key_Space)  # Space: phát / dừng video đang xem
    assert not rv.panel.wants_play()
    rv.note_edit.setFocus()
    key(rv.note_edit, Qt.Key.Key_Space)  # đang gõ: Space là dấu cách
    assert not rv.panel.wants_play() and rv.note_edit.toPlainText() == " "
    page.set_tab("cull")
    pump(0.2)
    assert rv.panel.source() == ""  # rời thẻ: nhả video
    assert notes_of(folder).get("3_b.mp4") is None  # chỉ dấu cách: không ghi
    open_review(page)
    assert rv.mode() == "preview" and rv.current().name == "3_b.mp4" and rv.panel.source()
    page.hide()  # sang trang khác: nhả file
    pump(0.1)
    assert rv.panel.source() == ""
    page.show()
    pump(0.2)
    assert rv.panel.source()

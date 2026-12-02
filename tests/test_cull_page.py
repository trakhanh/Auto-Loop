"""Trang Lọc hình (giao diện, offscreen): lưới khi cảnh > 2 bản, 1-vs-1 với phím 1–5 / Del, Ctrl+Z, danh sách cảnh có
"Thiếu" / "Đã loại hết", tiến độ còn sau khi mở lại, phím không chạy khi đang gõ, Space không điều khiển trình phát chính,
dọn rác tạm vào Thùng rác Windows, "Sang Đổi tên", thanh bên + trang Bắt đầu.

Thư mục mẫu: ảnh PNG tô màu + 2 video lavfi 2 giây; thêm một thư mục kiểu ChonHinh có sẵn .chonhinh_rac/4_old.png và
.renderrefine_notes.json. Dữ liệu + cài đặt vào thư mục tạm."""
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

SCRIPT = "Mở đầu: cô bé đi học\nCảnh hai: trời mưa\nCảnh ba: về nhà\nCảnh bốn: đi ngủ"
IMAGES = {"1_a.png": (200, 40, 40), "1_b.png": (40, 200, 40), "1_c.png": (40, 40, 200),
          "2_a.png": (200, 200, 40), "2_b.png": (200, 40, 200), "x.png": (90, 90, 90)}
VIDEOS = ("3_a.mp4", "3_b.mp4")
VIDS: Path | None = None  # 2 video lavfi dựng một lần cho cả module


@pytest.fixture(scope="module")
def env():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_cullpage_"))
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


def make_folder(root: Path, chonhinh: bool = False, name: str = "render") -> Path:
    d = root / name
    d.mkdir()
    for n, rgb in IMAGES.items():
        png(d / n, rgb)
    for n in VIDEOS:
        shutil.copy2(VIDS / n, d / n)
    if chonhinh:  # thư mục đã lọc dở ở ChonHinh: rác có cảnh 4, ghi chú cho 1_a
        (d / ".chonhinh_rac").mkdir()
        png(d / ".chonhinh_rac" / "4_old.png", (10, 10, 10))
        (d / ".renderrefine_notes.json").write_text(
            json.dumps({"1_a.png": "Bản đẹp nhất"}, ensure_ascii=False, indent=2), encoding="utf-8")
    return d


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))


def trashed(folder: Path) -> list[str]:
    t = folder / ".chonhinh_rac"
    return sorted(p.name for p in t.iterdir()) if t.is_dir() else []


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


@pytest.fixture
def folder(env, tmp_path):
    return make_folder(tmp_path, chonhinh=True)


@pytest.fixture
def page(env, folder, tmp_path):
    p = new_page(settings(tmp_path))
    p.open_folder(str(folder))
    pump(0.2)
    yield p
    close_page(p)


def key(p, k, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(p, k, mods or Qt.KeyboardModifier.NoModifier)
    pump(0.15)


def answer(monkeypatch, yes: bool, asked: list | None = None):
    from PySide6.QtWidgets import QMessageBox
    reply = QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: (asked.append(a[2]) if asked is not None else None) or reply))


# ---------- lưới ----------
def test_open_shows_grid_for_3(page, folder):
    assert page.folder() == folder
    assert page.scenes() == [1, 2, 3]
    assert page.current_scene() == 1 and page.view() == "grid"
    assert [p.name for p in page.shown_files()] == ["1_a.png", "1_b.png", "1_c.png"]
    assert "Cảnh 1" in page.head_label.text() and "3 bản" in page.head_label.text()
    assert "cô bé đi học" in page.script_line_label.full_text()
    # thư mục ChonHinh có sẵn: rác 1 file được đếm
    assert "Rác: 1 file" in page.progress_label.text()


def test_grid_key_3_trashes_third(page, folder):
    from PySide6.QtCore import Qt
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    key(page, Qt.Key.Key_3)
    assert trashed(folder) == ["1_c.png", "4_old.png"]
    assert "1_c.png" not in names(folder)
    assert page.current_scene() == 1 and page.view() == "pair"
    assert any("1_c.png" in t and "Ctrl+Z" in t for t in notices)


def test_grid_buttons(env, folder, tmp_path, monkeypatch):
    p = new_page(settings(tmp_path, grid_max=2))
    try:
        p.open_folder(str(folder))
        pump(0.2)
        assert p.view() == "grid" and [f.name for f in p.shown_files()] == ["1_a.png", "1_b.png"]
        assert p.next_btn.isVisibleTo(p)
        p.next_batch()
        pump(0.1)
        assert [f.name for f in p.shown_files()] == ["1_c.png", "1_a.png"]
        asked = []
        answer(monkeypatch, False, asked)
        p.grid_trash_all()
        assert asked and "2" in asked[0] and trashed(folder) == ["4_old.png"]
        p.force_pair()
        pump(0.1)
        assert p.view() == "pair" and [f.name for f in p.shown_files()] == ["1_c.png", "1_a.png"]
        p.keep_left()  # loại 1_a → cảnh 1 còn 2 bản: 1-vs-1
        pump(0.1)
        assert "1_a.png" in trashed(folder) and p.current_scene() == 1 and p.view() == "pair"
        p.grid_trash(5)  # không có ô 6: không làm gì
        assert len(trashed(folder)) == 2
    finally:
        close_page(p)


def test_grid_trash_all_moves_shown(env, folder, tmp_path, monkeypatch):
    p = new_page(settings(tmp_path))
    try:
        p.open_folder(str(folder))
        pump(0.2)
        answer(monkeypatch, True)
        p.grid_trash_all()
        pump(0.1)
        assert trashed(folder) == ["1_a.png", "1_b.png", "1_c.png", "4_old.png"]
        assert p.current_scene() == 2 and p.view() == "pair"
        assert p.scene_status(1) == "discarded"
        p.undo()  # một bước hoàn tác cho cả ba
        pump(0.1)
        assert trashed(folder) == ["4_old.png"] and p.current_scene() == 1 and p.view() == "grid"
    finally:
        close_page(p)


# ---------- 1-vs-1 ----------
def test_pair_keys(page, folder):
    from PySide6.QtCore import Qt
    key(page, Qt.Key.Key_3)  # lưới: loại ô 3
    assert page.view() == "pair" and [p.name for p in page.shown_files()] == ["1_a.png", "1_b.png"]
    key(page, Qt.Key.Key_1)  # giữ trái: 1_b vào rác, cảnh 1 xong
    assert "1_b.png" in trashed(folder) and "1_a.png" in names(folder)
    assert page.current_scene() == 2 and page.view() == "pair"
    before = names(folder)
    key(page, Qt.Key.Key_3)  # giữ cả hai: không chuyển gì, cảnh 2 ghi vào tiến độ
    assert names(folder) == before
    prog = json.loads((folder / ".ktls_cull.json").read_text(encoding="utf-8"))
    assert prog["done"] == {"2": 2}
    assert page.current_scene() == 3 and page.view() == "pair"
    assert [p.name for p in page.shown_files()] == ["3_a.mp4", "3_b.mp4"]
    key(page, Qt.Key.Key_4)  # bỏ qua
    assert names(folder) == before
    prog = json.loads((folder / ".ktls_cull.json").read_text(encoding="utf-8"))
    assert prog["done"] == {"2": 2, "3": 2}
    assert page.view() == "done" and page.current_scene() is None
    assert page.done_view.isVisibleTo(page)


def test_pair_keep_right_and_trash_both(page, folder):
    from PySide6.QtCore import Qt
    key(page, Qt.Key.Key_3)
    key(page, Qt.Key.Key_2)  # giữ phải: 1_a vào rác
    assert "1_a.png" in trashed(folder) and "1_b.png" in names(folder)
    assert page.current_scene() == 2
    key(page, Qt.Key.Key_5)  # loại cả hai
    assert "2_a.png" in trashed(folder) and "2_b.png" in trashed(folder)
    assert page.current_scene() == 3
    assert page.scene_status(2) == "discarded"


def test_del_asks_first(page, folder, monkeypatch):
    from PySide6.QtCore import Qt
    page.jump_to(2)
    pump(0.1)
    assert page.view() == "pair" and page.current_scene() == 2
    asked = []
    answer(monkeypatch, False, asked)
    key(page, Qt.Key.Key_Delete)
    assert asked and "2" in asked[0]
    assert trashed(folder) == ["4_old.png"]
    answer(monkeypatch, True)
    key(page, Qt.Key.Key_Delete)
    assert trashed(folder) == ["2_a.png", "2_b.png", "4_old.png"]
    assert page.current_scene() == 3


def test_trash_releases_players_first(page, folder, monkeypatch):
    """Review Focus 3: trước khi chuyển file đang phát vào rác, trang dừng trình phát và nhả nguồn."""
    from loopstation.ui import cull_page
    page.jump_to(3)
    pump(0.3)
    seen = []
    real = cull_page.culling.move_to_trash

    def spy(folder_, files, *a, **k):
        seen.append([page.pair.left.source(), page.pair.right.source()])
        return real(folder_, files, *a, **k)

    monkeypatch.setattr(cull_page.culling, "move_to_trash", spy)
    page.keep_left()
    pump(0.1)
    assert seen == [["", ""]]
    assert "3_b.mp4" in trashed(folder)


# ---------- hoàn tác ----------
def test_undo_restores_and_jumps(page, folder):
    from PySide6.QtCore import Qt
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))
    page.jump_to(2)
    pump(0.1)
    key(page, Qt.Key.Key_1)  # giữ trái: 2_b vào rác
    assert "2_b.png" in trashed(folder) and page.current_scene() == 3
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert "2_b.png" in names(folder) and "2_b.png" not in trashed(folder)
    assert page.current_scene() == 2 and page.view() == "pair"
    # hoàn tác lỗi: file đã bị xoá khỏi rác → báo tên file
    key(page, Qt.Key.Key_1)
    (folder / ".chonhinh_rac" / "2_b.png").unlink()
    notices.clear()
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert any("2_b.png" in t and k in ("warn", "error") for t, k in notices)
    key(page, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # ngăn rỗng: báo, không lỗi
    assert any("Không còn gì để hoàn tác" in t for t, _ in notices)


def test_undo_keep_both_clears_progress(page, folder):
    page.jump_to(2)
    pump(0.1)
    page.keep_both()
    pump(0.1)
    assert page.scene_status(2) == "done"
    page.undo()
    pump(0.1)
    assert page.current_scene() == 2 and page.scene_status(2) == "active"
    prog = json.loads((folder / ".ktls_cull.json").read_text(encoding="utf-8"))
    assert prog["done"] == {}


def test_notes_follow_trash_and_undo(page, folder):
    """Ghi chú kiểu ChonHinh: loại file có ghi chú thì ghi chú theo vào bước hoàn tác, hoàn tác thì trả lại."""
    from loopstation.core import culling
    assert culling.load_notes(folder) == {"1_a.png": "Bản đẹp nhất"}
    page.grid_trash(0)  # 1_a
    pump(0.1)
    assert "1_a.png" in trashed(folder) and culling.load_notes(folder) == {}
    page.undo()
    pump(0.1)
    assert culling.load_notes(folder) == {"1_a.png": "Bản đẹp nhất"}


# ---------- danh sách cảnh ----------
def test_scene_list_statuses(env, tmp_path):
    s = settings(tmp_path)
    plain = make_folder(tmp_path, chonhinh=False, name="plain")
    old = make_folder(tmp_path, chonhinh=True, name="old")
    p = new_page(s)
    renames = []
    p.renameRequested.connect(lambda paths: renames.append(paths))
    try:
        p.open_folder(str(old))
        pump(0.2)
        assert p.scene_status(1) == "active" and p.scene_status(2) == "pending"
        assert p.scene_status(4) == "discarded"
        rows = p.scene_rows()
        assert [r[0] for r in rows] == [1, 2, 3, 4]
        assert "Đã loại hết" in rows[3][2] and "đi ngủ" in rows[3][1]
        assert "●" in rows[0][2] and "2 bản chờ" in rows[1][2]
        assert "1 file không có số cảnh" in p.no_scene_label.text()
        assert p.no_scene_btn.isVisibleTo(p)
        p.no_scene_btn.click()
        pump(0.05)
        assert renames and sorted(x.name for x in renames[0]) == names(old)
        p.open_folder(str(plain))
        pump(0.2)
        assert p.scene_status(4) == "missing"
        assert "Thiếu" in p.scene_rows()[3][2]
        p.jump_to(2)
        p.keep_both()
        pump(0.1)
        assert p.scene_status(2) == "done" and "✓" in p.scene_rows()[1][2]
        # bấm một dòng → nhảy tới cảnh đó
        p.scene_list.itemClicked.emit(p.scene_list.topLevelItem(0), 0)
        pump(0.1)
        assert p.current_scene() == 1
        # nhập tay 6 cảnh: cảnh 5, 6 thiếu
        p.set_count(6)
        pump(0.1)
        assert [r[0] for r in p.scene_rows()] == [1, 2, 3, 4, 5, 6] and p.scene_status(6) == "missing"
        assert s.value("cull/count_mode") == "manual" and int(s.value("cull/count")) == 6
    finally:
        close_page(p)


def test_odd_names_show_plainly(env, tmp_path):
    """Review Focus 2: tên có dấu, "&", "%", hai dấu cách liền nhau hiện nguyên văn, không vỡ."""
    d = tmp_path / "odd"
    d.mkdir()
    odd = "5_Tên & %có  dấu &amp;.png"
    png(d / odd, (1, 2, 3))
    png(d / "5_x.png", (4, 5, 6))
    p = new_page(settings(tmp_path))
    try:
        p.open_folder(str(d))
        pump(0.3)
        assert p.view() == "pair" and p.shown_files()[0].name == odd
        assert p.pair.left.name_label.full_text() == odd
        p.keep_right()
        pump(0.1)
        assert odd in trashed(d)
    finally:
        close_page(p)


# ---------- tiến độ ----------
def test_progress_persists(env, folder, tmp_path):
    from PySide6.QtCore import Qt
    s = settings(tmp_path)
    p = new_page(s)
    p.open_folder(str(folder))
    pump(0.2)
    key(p, Qt.Key.Key_3)  # loại 1_c → 1-vs-1 cảnh 1
    key(p, Qt.Key.Key_3)  # giữ cả hai → cảnh 1 xong (2 bản)
    assert p.current_scene() == 2
    close_page(p)
    p2 = new_page(s)  # mở lại trang: tự mở thư mục gần nhất, bắt đầu ở cảnh chưa xong
    try:
        p2.shown()
        pump(0.2)
        assert p2.folder() == folder and p2.current_scene() == 2
        before, before_trash = names(folder), trashed(folder)
        p2.restart_progress()
        pump(0.1)
        assert p2.current_scene() == 1 and p2.view() == "pair"
        assert names(folder) == before and trashed(folder) == before_trash
        assert not (folder / ".ktls_cull.json").exists()
    finally:
        close_page(p2)


def test_progress_write_error_is_reported(page, monkeypatch):
    from loopstation.ui import cull_page
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))

    def boom(*_a, **_k):
        raise OSError("read-only")

    monkeypatch.setattr(cull_page.culling, "save_progress", boom)
    page.jump_to(2)
    page.keep_both()
    pump(0.1)
    assert page.current_scene() == 3  # vẫn sang cảnh sau, không đổ app
    assert any("tiến độ" in t and k == "warn" for t, k in notices)


# ---------- phím ----------
def test_keys_ignored_while_typing(page, folder):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    page.script_edit.setFocus()
    pump(0.05)
    QTest.keyClick(page.script_edit, Qt.Key.Key_3)
    QTest.keyClick(page.script_edit, Qt.Key.Key_Delete)
    pump(0.1)
    assert trashed(folder) == ["4_old.png"]
    page.set_count_mode("manual")
    page.count_spin.setFocus()
    QTest.keyClick(page.count_spin, Qt.Key.Key_2)
    pump(0.1)
    assert trashed(folder) == ["4_old.png"]
    # Esc trong ô kịch bản: thôi gõ → phím 1–9 dùng được ngay
    page.script_edit.setFocus()
    QTest.keyClick(page.script_edit, Qt.Key.Key_Escape)
    pump(0.05)
    assert not page.script_edit.hasFocus()


def test_esc_in_script_then_keys_work(page, folder):
    """Hướng dẫn hứa: Esc trong ô kịch bản là thôi gõ, phím 1–5 dùng được ngay (kể cả sau khi lọc phím chỉ coi ô ghi
    chú Xem lại là "đang gõ")."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    page.jump_to(2)
    pump(0.3)
    assert page.view() == "pair"
    page.script_edit.setFocus()
    pump(0.05)
    QTest.keyClick(page.script_edit, Qt.Key.Key_1)  # đang gõ: là chữ, không loại
    pump(0.1)
    assert trashed(folder) == ["4_old.png"]
    QTest.keyClick(page.script_edit, Qt.Key.Key_Escape)
    pump(0.05)
    assert not page.script_edit.hasFocus()
    target = QApplication.focusWidget() or page
    key(target, Qt.Key.Key_1)  # 1 = Giữ trái → bản phải vào rác
    assert sorted(trashed(folder)) == ["2_b.png", "4_old.png"]


def test_space_plays_both_videos(page):
    from PySide6.QtCore import Qt
    page.jump_to(3)
    pump(0.3)
    assert page.view() == "pair" and page.pair.left.is_video() and page.pair.right.is_video()
    first = page.pair.playing()
    key(page, Qt.Key.Key_Space)
    assert page.pair.playing() is (not first)
    assert page.pair.left.wants_play() == page.pair.right.wants_play() == page.pair.playing()
    key(page, Qt.Key.Key_Space)
    assert page.pair.playing() is first


def test_settings_live(page, tmp_path):
    page.set_grid_max(2)
    pump(0.1)
    assert len(page.shown_files()) == 2 and page.settings.value("cull/grid_max") in (2, "2")
    page.set_grid_max(0)
    pump(0.1)
    assert len(page.shown_files()) == 3


# ---------- dọn rác ----------
def test_empty_trash_confirms_and_uses_os_trash(page, folder, tmp_path, monkeypatch):
    from PySide6.QtCore import QFile
    page.grid_trash(2)
    pump(0.1)
    assert len(page.undo_stack) == 1
    asked = []
    answer(monkeypatch, False, asked)
    page.empty_trash()
    assert asked and "2 file" in asked[0] and len(trashed(folder)) == 2 and len(page.undo_stack) == 1
    bin_ = tmp_path / "recycle"
    bin_.mkdir()
    sent = []

    def fake(path, *a):
        sent.append(Path(path).name)
        shutil.move(str(path), str(bin_ / Path(path).name))
        return True

    monkeypatch.setattr(QFile, "moveToTrash", staticmethod(fake))
    answer(monkeypatch, True)
    page.empty_trash()
    pump(0.1)
    assert sorted(sent) == ["1_c.png", "4_old.png"]
    assert (folder / ".chonhinh_rac").is_dir() and trashed(folder) == []
    assert len(page.undo_stack) == 0
    assert "Rác" not in page.progress_label.text() or "Rác: 0" in page.progress_label.text()


# ---------- cửa sổ chính ----------
@pytest.fixture(scope="module")
def win(env):
    from PySide6.QtCore import QSettings
    import loopstation.ui.main_window as mw
    mp = pytest.MonkeyPatch()
    ini = str(env / "w.ini")
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    QSettings(ini, QSettings.Format.IniFormat).setValue("ui/welcome_done", "1")
    w = mw.MainWindow()
    w.resize(1440, 900)
    w.show()
    pump(0.5)
    yield w
    w._closing = True
    w.close()
    mp.undo()
    pump(0.1)


def test_sidebar_home(win):
    import loopstation.ui.main_window as mw
    from loopstation.ui import home_page
    assert mw.CULL_PAGE == 9 and mw.RENAME_PAGE == 10
    assert mw.CULL_PAGE in mw.NO_PLAYER_PAGES and mw.CULL_PAGE in mw.TOOL_PAGES
    assert win.nav.button(mw.CULL_PAGE) is win.cull_btn
    sv = win.side.layout()
    order = [sv.itemAt(i).widget() for i in range(sv.count()) if sv.itemAt(i).widget() is not None]
    assert order.index(win.cut_btn) < order.index(win.cull_btn) < order.index(win.rename_btn)
    assert win.cull_tool_new is not None and win.cull_tool_new.isVisibleTo(win)
    assert win.home.cards["cull"].new_tag.isVisibleTo(win.home)
    keys = [c[0] for c in home_page.CARDS]
    assert keys.index("cull") == keys.index("rename") - 1
    titles = {c[3] for c in home_page.CARDS}
    assert win.home.file_label.text() not in titles  # tiêu đề hàng không trùng tiêu đề một thẻ
    win.cull_btn.click()
    pump(0.2)
    assert win.stack.currentIndex() == mw.CULL_PAGE and win.stack.currentWidget().widget() is win.cull_page
    assert win.settings.value("new/cull_seen") == "1"
    assert not win.cull_tool_new.isVisibleTo(win) and win.home.cards["cull"].new_tag.isHidden()
    assert not win.viewer.isVisible()
    win.go_to(mw.HOME_PAGE)
    pump(0.1)
    win.home.cards["cull"].click()
    pump(0.2)
    assert win.stack.currentIndex() == mw.CULL_PAGE and win.cull_btn.isChecked()


def test_space_not_main_player(win, tmp_path, monkeypatch):
    import loopstation.ui.main_window as mw
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    calls = []
    monkeypatch.setattr(win.viewer.player, "toggle", lambda *a: calls.append(1))
    folder = make_folder(tmp_path)
    win.go_to(mw.CULL_PAGE)
    win.cull_page.open_folder(str(folder))
    pump(0.2)
    win.activateWindow()
    win.cull_btn.setFocus()
    pump(0.05)
    QTest.keyClick(win.cull_btn, Qt.Key.Key_Space)
    QTest.keyClick(win.cull_page, Qt.Key.Key_Space)
    pump(0.1)
    assert calls == []
    assert win._space._target(win.cull_page) is None
    # trang khác vẫn như cũ: Space điều khiển trình phát chính
    win.go_to(0)
    pump(0.2)
    win.activateWindow()
    QTest.keyClick(win.nav.button(0), Qt.Key.Key_Space)
    pump(0.1)
    assert calls == [1]


def test_rename_handoff(win, tmp_path):
    import loopstation.ui.main_window as mw
    from PySide6.QtCore import Qt
    folder = make_folder(tmp_path)
    win.go_to(mw.CULL_PAGE)
    win.cull_page.open_folder(str(folder))
    pump(0.2)
    win.cull_page.grid_trash(2)
    pump(0.1)
    assert "1_c.png" in trashed(folder)
    win.cull_page.jump_to(3)  # cặp video đang phát
    pump(0.3)
    assert win.cull_page.pair.left.source()
    win.cull_page.go_rename()
    pump(0.2)
    assert win.stack.currentIndex() == mw.RENAME_PAGE
    # trang Lọc hình ẩn đi: trình phát nhả file (Windows không cho đổi tên file đang mở)
    assert win.cull_page.pair.left.source() == "" and win.cull_page.pair.right.source() == ""
    assert sorted(r.path.name for r in win.rename_page.rows()) == names(folder)
    assert win.rename_page.mode_box.currentData() == "scene"
    win.go_to(mw.CULL_PAGE)
    pump(0.3)
    assert win.cull_page.current_scene() == 3 and win.cull_page.pair.left.source()  # quay lại: nạp lại cặp
    # sang trang khác: phím số không lọt sang trang Lọc hình đang ẩn
    win.go_to(mw.RENAME_PAGE)
    pump(0.1)
    from PySide6.QtTest import QTest
    QTest.keyClick(win.rename_page, Qt.Key.Key_1)
    pump(0.1)
    assert trashed(folder) == ["1_c.png"]
    win.go_to(mw.HOME_PAGE)
    pump(0.1)


# ---------- vòng sửa 1 ----------
def test_image_zoom_syncs_relative_to_own_fit(env, tmp_path):
    """Ảnh khác độ phân giải: cả hai vừa khung của mình; lăn ×1,25 bên này → bên kia ×1,25 so với vừa khung của nó;
    Vừa khung → cả hai về vừa khung; đổi cỡ khung vẫn vừa khung."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from loopstation.ui.cull_media import PairView
    from PySide6.QtGui import QColor, QImage
    small, big = tmp_path / "1_small.png", tmp_path / "1_big.png"
    for p, (w_, h_) in ((small, (400, 300)), (big, (1600, 1200))):
        im = QImage(w_, h_, QImage.Format.Format_RGB32)
        im.fill(QColor(30, 60, 90))
        im.save(str(p))
    pv = PairView()
    pv.resize(1000, 520)
    pv.show()
    pv.show_pair(small, big, 1.0, True)
    t = time.time()
    while time.time() - t < 3 and not (pv.left.image.has_image() and pv.right.image.has_image()):
        pump(0.05)
    pump(0.1)
    L, R = pv.left.image, pv.right.image
    try:
        assert L.is_fit() and R.is_fit()
        assert abs(L.zoom() - 1) < 1e-6 and abs(R.zoom() - 1) < 1e-6
        assert abs(L.scale_now / R.scale_now - 4) < 0.05  # mỗi bên vừa khung của mình
        c = QPointF(L.viewport().rect().center())
        ev = QWheelEvent(c, L.viewport().mapToGlobal(c), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        L.wheelEvent(ev)
        pump(0.05)
        assert abs(L.zoom() - 1.25) < 1e-3 and abs(R.zoom() - 1.25) < 1e-3
        assert abs(R.scale_now - R.fit_scale * 1.25) < 1e-6 and not R.is_fit()
        pv.left.fit_btn.click()
        pump(0.05)
        assert L.is_fit() and R.is_fit() and abs(L.zoom() - 1) < 1e-6 and abs(R.zoom() - 1) < 1e-6
        pv.resize(700, 400)
        pump(0.1)
        assert L.is_fit() and R.is_fit() and abs(L.scale_now - L._calc_fit()) < 1e-6
    finally:
        pv.release()
        pv.deleteLater()
        pump(0.05)


def test_play_after_short_clip_waits_keeps_sync(env):
    """Bên ngắn đã hết đứng chờ, dừng rồi phát lại: bên ngắn vẫn chờ (không chạy lại từ 0 lệch bên dài)."""
    from loopstation.ui.cull_media import PairView

    class Fake:
        def __init__(self, ended):
            self.ended, self.intent, self.calls = ended, True, []

        def wants_play(self):
            return self.intent

        def at_end(self):
            return self.ended

        def set_play(self, on, wait_at_end=False):
            self.intent = on
            self.calls.append((on, wait_at_end))

    pv = PairView()
    short, long_ = Fake(True), Fake(False)
    pv.videos = lambda: [short, long_]
    pv.toggle_play()  # dừng cả hai
    assert short.calls[-1] == (False, False) and long_.calls[-1] == (False, False)
    pv.toggle_play()  # phát: bên ngắn vẫn chờ ở cuối, bên dài chạy tiếp
    assert short.calls[-1] == (True, True) and long_.calls[-1] == (True, False)
    long_.ended = True  # cả hai đã hết: cùng phát lại từ đầu
    pv.toggle_play()
    pv.toggle_play()
    assert short.calls[-1] == (True, False) and long_.calls[-1] == (True, False)
    pv.deleteLater()


def test_trash_waits_for_poster_job(page, folder):
    from PySide6.QtCore import QTimer
    loader = page.loader
    key = loader._norm(folder / "1_c.png")
    with loader._lock:
        loader._inflight[key] = 1  # FFmpeg / bộ giải mã đang đọc file này

    def done():
        with loader._lock:
            loader._inflight.pop(key, None)

    QTimer.singleShot(300, done)
    t = time.time()
    page.grid_trash(2)
    assert time.time() - t >= 0.25
    assert "1_c.png" in trashed(folder)


def test_confirms_default_to_no(page, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    seen = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: seen.append(a) or QMessageBox.StandardButton.No))
    page.grid_trash_all()
    page.trash_scene()
    page.empty_trash()
    assert len(seen) == 3 and all(a[4] == QMessageBox.StandardButton.No for a in seen)


def test_empty_trash_failure_keeps_undo(page, folder, monkeypatch):
    from PySide6.QtCore import QFile
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))
    page.grid_trash(2)
    pump(0.1)
    answer(monkeypatch, True)
    monkeypatch.setattr(QFile, "moveToTrash", staticmethod(lambda *a: False))
    page.empty_trash()
    assert len(page.undo_stack) == 1 and any(k == "error" for _, k in notices)


def test_notes_save_error_and_undo_rename(page, folder, monkeypatch):
    from loopstation.core import culling
    from loopstation.ui import cull_page
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))
    page.grid_trash(0)  # 1_a có ghi chú
    pump(0.1)
    png(folder / "1_a.png", (1, 1, 1))  # chỗ cũ có file khác cùng tên
    page.undo()
    pump(0.1)
    assert (folder / "1_a (2).png").exists()
    assert culling.load_notes(folder) == {"1_a (2).png": "Bản đẹp nhất"}
    assert any("1_a (2).png" in t for t, _ in notices)

    def boom(*_a, **_k):
        raise OSError("read-only")

    monkeypatch.setattr(cull_page.culling, "save_notes", boom)
    notices.clear()
    page.jump_to(1)
    page.grid_trash([f.name for f in page.shown_files()].index("1_a (2).png"))  # file có ghi chú
    pump(0.1)
    assert any("ghi chú" in t and k == "warn" for t, k in notices)


def test_vanished_file_notice(page, folder):
    notices = []
    page.notice.connect(lambda t, k: notices.append(t))
    (folder / "1_c.png").unlink()  # xoá ở ngoài app
    page.grid_trash(2)
    pump(0.1)
    assert any("File không còn trong thư mục" in t for t in notices)
    assert page.view() == "pair"


def test_grid_tiles_follow_speed_and_sound(page):
    page.speed_box.setCurrentIndex(page.speed_box.findData(2.0))
    page.sound_box.setCurrentIndex(page.sound_box.findData("on"))
    pump(0.05)
    assert page._tiles and all(t._speed == 2.0 and t._muted is False for t in page._tiles)


# ---------- vòng sửa 2 ----------
def _two_images(tmp_path):
    from PySide6.QtGui import QColor, QImage
    small, big = tmp_path / "1_small.png", tmp_path / "1_big.png"
    for p, (w_, h_) in ((small, (400, 300)), (big, (1600, 1200))):
        im = QImage(w_, h_, QImage.Format.Format_RGB32)
        im.fill(QColor(30, 60, 90))
        im.save(str(p))
    return small, big


def test_resize_while_zoomed_keeps_sides_equal(env, tmp_path):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from loopstation.ui.cull_media import PairView
    small, big = _two_images(tmp_path)
    pv = PairView()
    pv.resize(1000, 520)
    pv.show()
    pv.show_pair(small, big, 1.0, True)
    t = time.time()
    while time.time() - t < 3 and not (pv.left.image.has_image() and pv.right.image.has_image()):
        pump(0.05)
    pump(0.1)
    L, R = pv.left.image, pv.right.image
    try:
        c = QPointF(L.viewport().rect().center())
        for _ in range(6):  # 1,25^6 ≈ 3,8
            L.wheelEvent(QWheelEvent(c, L.viewport().mapToGlobal(c), QPoint(0, 0), QPoint(0, 120),
                                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                     Qt.ScrollPhase.NoScrollPhase, False))
        pump(0.05)
        assert abs(L.zoom() - 1.25 ** 6) < 1e-3 and abs(R.zoom() - 1.25 ** 6) < 1e-3
        for size in ((760, 420), (1200, 640)):
            pv.resize(*size)
            pump(0.15)
            assert abs(L.zoom() - R.zoom()) < 1e-3 and abs(L.zoom() - 1.25 ** 6) < 1e-2
            assert abs(L.fit_scale - L._calc_fit()) < 1e-6 and abs(R.fit_scale - R._calc_fit()) < 1e-6
    finally:
        pv.release()
        pv.deleteLater()
        pump(0.05)


def test_short_clip_waits_with_real_players(env, tmp_path):
    """Trình phát thật (bản FFmpeg của Qt): clip 1 giây hết trước, dừng rồi phát lại → clip ngắn vẫn đứng chờ ở cuối,
    không chạy lại từ 0 khi clip 3 giây đang chạy; clip dài hết thì cả hai cùng phát lại từ đầu."""
    from loopstation.core import ffmpeg_tools as ft
    from loopstation.ui.cull_media import HAS_PLAYER, PairView
    if not HAS_PLAYER:
        pytest.skip("không có Qt Multimedia")
    clips = []
    for name, dur in (("1_short.mp4", 1), ("1_long.mp4", 3)):
        p = tmp_path / name
        subprocess.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"testsrc=size=160x90:rate=25:duration={dur}", "-pix_fmt", "yuv420p", str(p)],
                       check=True, timeout=60, creationflags=ft.CREATE_NO_WINDOW)
        clips.append(p)
    pv = PairView()
    pv.resize(800, 360)
    pv.show()
    pv.show_pair(clips[0], clips[1], 1.0, True)
    S, L = pv.left, pv.right
    try:
        t = time.time()
        while time.time() - t < 8 and not S.at_end():
            pump(0.05)
        assert S.at_end() and L.is_playing(), "clip ngắn phải hết trước khi clip dài còn chạy"
        pv.toggle_play()  # dừng cả hai
        pump(0.3)
        assert not pv.playing() and not L.is_playing()
        assert S.at_end()  # không bị tua về 0
        pv.toggle_play()  # phát lại
        t = time.time()
        while time.time() - t < 8 and not L.at_end() and not (L.position() < 300 and S.is_playing()):
            # trong lúc clip dài còn chạy tiếp, clip ngắn không được chạy lại từ đầu
            assert not S.is_playing(), f"clip ngắn chạy lại từ 0 khi clip dài ở {L.position()} ms"
            pump(0.03)
        # clip dài hết → cả hai cùng phát lại từ đầu
        t = time.time()
        while time.time() - t < 3 and not (S.is_playing() and L.is_playing()):
            pump(0.03)
        assert S.is_playing() and L.is_playing() and L.position() < 1200
    finally:
        pv.release()
        pv.deleteLater()
        pump(0.05)


# ---------- vòng sửa cuối (trước phát hành) ----------
def test_date_named_files_open_fast_and_capped(env, tmp_path):
    """Tên kiểu ngày giờ (20231105_a.png) không được dựng hàng chục triệu dòng "Thiếu" (treo / hết bộ nhớ). Thư mục
    nhớ sau khi quét xong; mở lại trang vẫn mở được."""
    from loopstation.ui import cull_page
    d = tmp_path / "dates"
    d.mkdir()
    for n in ("20231105_a.png", "20231105_b.png", "1_x.png"):
        png(d / n, (120, 60, 30))
    s = settings(tmp_path)
    p = new_page(s)
    notices = []
    p.notice.connect(lambda t, k: notices.append(t))
    try:
        t = time.time()
        p.open_folder(str(d))
        pump(0.1)
        assert time.time() - t < 2.0
        rows = p.scene_rows()
        assert len(rows) <= cull_page.SCENE_MAX + len(p.scenes())
        nums = [r[0] for r in rows]
        assert 20231105 in nums and nums == sorted(nums) and max(n for n in nums if n != 20231105) <= 4
        assert p.expected() <= cull_page.SCENE_MAX and p.count_spin.maximum() == cull_page.SCENE_MAX
        assert cull_page.BIG_SCENE_NOTE in p.count_hint.text()
        assert any(cull_page.BIG_SCENE_NOTE in n for n in notices)
        assert p.current_scene() == 20231105  # nhóm số lớn vẫn lọc được như một cảnh
        assert s.value("cull/last_folder") == str(d)
        path = p.export_report()
        assert path is not None and "20231105_a.png" in path.read_text(encoding="utf-8")
        p.set_count(cull_page.SCENE_MAX + 50)  # ô số không cho vượt SCENE_MAX
        assert p.count_spin.value() == cull_page.SCENE_MAX and p.expected() == cull_page.SCENE_MAX
        p.set_count_mode("auto")
    finally:
        close_page(p)
    p2 = new_page(s)  # mở lại trang: mở lại thư mục đã nhớ, vẫn nhanh
    try:
        t = time.time()
        p2.shown()
        pump(0.1)
        assert time.time() - t < 2.0 and p2.folder() == d and 20231105 in p2.scenes()
    finally:
        close_page(p2)


def test_last_folder_saved_only_after_scan(env, tmp_path, monkeypatch):
    from loopstation.ui.cull_page import CullPage
    d = tmp_path / "bad"
    d.mkdir()
    s = settings(tmp_path)
    p = new_page(s)
    try:
        def boom(self):
            raise MemoryError

        monkeypatch.setattr(CullPage, "rescan", boom)
        with pytest.raises(MemoryError):
            p.open_folder(str(d))
        assert not s.value("cull/last_folder")  # thư mục làm hỏng lần quét không bị mở lại mỗi lần vào trang
    finally:
        monkeypatch.undo()
        close_page(p)


def test_open_folder_recovers_stuck_tmp(env, folder, tmp_path):
    os.rename(folder / "2_a.png", folder / "2_a.png.ktls_tmp")  # app tắt giữa hai bước đổi tên
    p = new_page(settings(tmp_path))
    notices = []
    p.notice.connect(lambda t, k: notices.append((t, k)))
    try:
        p.open_folder(str(folder))
        pump(0.1)
        assert (folder / "2_a.png").exists() and not (folder / "2_a.png.ktls_tmp").exists()
        assert len(p._groups[2]) == 2
        assert ("Đã khôi phục 1 file bị kẹt tên tạm", "warn") in notices
    finally:
        close_page(p)


def test_empty_trash_refused_on_drive_without_recycle_bin(page, folder, monkeypatch):
    from PySide6.QtCore import QFile
    from loopstation.ui import cull_page
    from loopstation.ui import widgets as w
    page.grid_trash(2)
    pump(0.1)
    before = trashed(folder)
    assert before == ["1_c.png", "4_old.png"] and len(page.undo_stack) == 1
    sent, asked, opened, refused = [], [], [], []
    monkeypatch.setattr(QFile, "moveToTrash", staticmethod(lambda path, *a: sent.append(path) or True))
    answer(monkeypatch, True, asked)
    monkeypatch.setattr(w, "open_with_default_app", lambda path: opened.append(path))
    monkeypatch.setattr(page, "_refuse_empty", lambda text: refused.append(text) or True)
    for kind in (cull_page.DRIVE_REMOVABLE, cull_page.DRIVE_REMOTE):
        monkeypatch.setattr(cull_page, "drive_type", lambda _p, k=kind: k)
        page.empty_trash()
        pump(0.05)
        assert sent == [] and asked == []  # không hỏi, không đụng Thùng rác
        assert trashed(folder) == before and len(page.undo_stack) == 1
    assert len(refused) == 2 and "không có Thùng rác Windows" in refused[0]
    assert opened == [str(folder / ".chonhinh_rac")] * 2  # nút "Mở thư mục rác"
    # ổ cứng: dọn như thường (hỏi trước, qua Thùng rác Windows)
    monkeypatch.setattr(cull_page, "drive_type", lambda _p: cull_page.DRIVE_FIXED)
    monkeypatch.setattr(QFile, "moveToTrash", staticmethod(
        lambda path, *a: sent.append(path) or shutil.move(str(path), str(folder.parent / Path(path).name)) or True))
    page.empty_trash()
    pump(0.05)
    assert len(asked) == 1 and len(sent) == 2 and trashed(folder) == [] and len(page.undo_stack) == 0


def test_drive_type_unc_is_remote():
    from loopstation.ui import cull_page
    assert cull_page.drive_type(r"\\server\share\render") == cull_page.DRIVE_REMOTE
    assert not cull_page.has_recycle_bin(r"\\server\share\render")
    assert cull_page.drive_type(str(ROOT)) in (cull_page.DRIVE_FIXED, cull_page.DRIVE_REMOVABLE, cull_page.DRIVE_REMOTE)


def test_go_rename_releases_files_first(page, folder):
    """Trước khi giao file cho trang Đổi tên: nhả trình phát, chờ ảnh bìa đang đọc file — lần đổi tên đầu tiên không gặp
    "file đang mở"."""
    from PySide6.QtCore import QTimer
    page.jump_to(3)
    pump(0.3)
    assert page.pair.left.source()
    loader = page.loader
    k = loader._norm(folder / "1_c.png")
    with loader._lock:
        loader._inflight[k] = 1  # FFmpeg / bộ giải mã đang đọc file này

    def done():
        with loader._lock:
            loader._inflight.pop(k, None)

    QTimer.singleShot(300, done)
    seen = []
    page.renameRequested.connect(lambda files: seen.append(
        (page.pair.left.source(), page.pair.right.source(), loader.busy(files), [Path(f).name for f in files])))
    t = time.time()
    page.go_rename()
    assert time.time() - t >= 0.25
    assert seen and seen[0][0] == "" and seen[0][1] == "" and not seen[0][2]
    assert "1_c.png" in seen[0][3]


def test_poster_loader_cancels_queued_jobs(env, folder):
    import threading
    from loopstation.ui.cull_media import PosterLoader
    gate = threading.Event()
    loader = PosterLoader()
    loader._render = lambda path: gate.wait(5) and None
    try:
        files = [folder / n for n in ("1_a.png", "1_b.png", "1_c.png", "2_a.png", "2_b.png")]
        for f in files:
            loader.request(str(f))
        t = time.time()
        while time.time() - t < 2 and not loader.busy(files[:3]):
            time.sleep(0.01)
        assert loader.cancel_pending() == 2  # 3 việc đang chạy, 2 việc xếp hàng bị huỷ
    finally:
        gate.set()
        loader.shutdown()
        pump(0.1)


def test_rename_drops_cull_undo(win, tmp_path, monkeypatch):
    """Đổi tên trong thư mục đang lọc: các bước hoàn tác của Lọc hình (tên cũ) bị bỏ — Ctrl+Z không trả bản cũ vào cảnh
    đã đánh số lại; quay lại Lọc hình thì báo."""
    import loopstation.ui.main_window as mw
    import loopstation.ui.rename_page as rp
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from loopstation.ui import cull_page
    folder = make_folder(tmp_path)
    cp = win.cull_page
    win.go_to(mw.CULL_PAGE)
    cp.open_folder(str(folder))
    pump(0.2)
    cp.jump_to(3)
    pump(0.2)
    answer(monkeypatch, True)
    cp.trash_scene()
    pump(0.1)
    assert trashed(folder) == ["3_a.mp4", "3_b.mp4"] and len(cp.undo_stack) == 1
    notices = []
    cp.notice.connect(lambda t, k: notices.append(t))
    cp.go_rename()
    pump(0.2)
    assert win.stack.currentIndex() == mw.RENAME_PAGE
    monkeypatch.setattr(rp, "confirm_rename", lambda *a: True)
    win.rename_page.run()
    pump(0.1)
    assert "01_a.png" in names(folder) and "03_x.png" in names(folder)
    assert len(cp.undo_stack) == 0
    win.go_to(mw.CULL_PAGE)
    pump(0.3)
    assert cull_page.RENAMED_NOTE in notices
    win.activateWindow()
    QTest.keyClick(cp, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    pump(0.2)
    cp.undo()
    pump(0.1)
    assert trashed(folder) == ["3_a.mp4", "3_b.mp4"]  # Ctrl+Z không trả gì
    assert not any(n.startswith("3_") for n in names(folder))
    # thư mục khác đổi tên: ngăn hoàn tác của thư mục đang lọc giữ nguyên
    cp.grid_trash(0) if cp.view() == "grid" else None
    k = len(cp.undo_stack)
    assert not cp.renamed_here({tmp_path / "khac"}) and len(cp.undo_stack) == k
    win.go_to(mw.HOME_PAGE)
    pump(0.1)

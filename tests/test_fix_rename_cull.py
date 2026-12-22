"""Các lỗi Đổi tên + Lọc hình tìm thấy khi rà soát 22/12/2026 (mục B1–B10): mất dấu tick khi tên cũ / mới đè nhau, khung
Xem lại hiện file cũ, ghi chú bị ghi đè, app tắt giữa lúc đổi tên, hoàn tác khi thư mục / file chưa dùng được, bản render
thay mới cùng số lượng. Dữ liệu + cài đặt vào thư mục tạm."""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loopstation.core import culling as cu  # noqa: E402
from loopstation.core import renamer as rn  # noqa: E402

R, G, B, Y = (250, 0, 0), (0, 250, 0), (0, 0, 250), (250, 250, 0)


@pytest.fixture(scope="module")
def env():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_fixrc_"))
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
    yield scratch
    mp.undo()
    shutil.rmtree(scratch, ignore_errors=True)


@pytest.fixture
def ui(env, tmp_path, monkeypatch):
    """Hai trang Lọc hình + Đổi tên nối với nhau như cửa sổ chính; hộp hỏi luôn trả lời Có, câu hỏi ghi vào `asked`."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    from loopstation.ui import cull_page, rename_page
    rn.journal_path().unlink(missing_ok=True)

    class Ui:
        said: list = []
        asked: list = []
        made: list = []

        def ini(self):
            return QSettings(str(tmp_path / f"s{len(self.made)}.ini"), QSettings.Format.IniFormat)

        def cull(self, folder):
            p = cull_page.CullPage(self.ini())
            self.made.append(p)
            p.notice.connect(lambda t, k: self.said.append((t, k)))
            p.resize(1200, 760)
            p.show()
            p.open_folder(str(folder))
            pump()
            return p

        def rename(self, cull=None):
            p = rename_page.RenamePage(self.ini())
            self.made.append(p)
            p.notice.connect(lambda t, k: self.said.append((t, k)))
            p.resize(1200, 760)
            if cull is not None:
                p.renamed.connect(cull.renamed_here)

                def go(files):
                    cull.hide()
                    p.show()
                    p.set_files([Path(f) for f in files], mode="scene")
                    p.shown()
                cull.renameRequested.connect(go)
            return p

        def back(self, rename, cull):
            rename.hide()
            cull.show()
            cull.shown()
            pump(0.3)

    u = Ui()
    u.said, u.asked, u.made = [], [], []
    monkeypatch.setattr(rename_page, "confirm_rename", lambda *a: True)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: u.asked.append(a[2]) or QMessageBox.StandardButton.Yes))
    yield u
    for p in u.made:
        p.close()
        p.deleteLater()
    pump(0.05)


def pump(sec=0.12):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


def png(path: Path, rgb=R) -> None:
    from PySide6.QtGui import QColor, QImage
    img = QImage(64, 36, QImage.Format.Format_RGB32)
    img.fill(QColor(*rgb))
    assert img.save(str(path))


def color(path: Path):
    from PySide6.QtGui import QImage
    return QImage(str(path)).pixelColor(5, 5).getRgb()[:3]


def shown_color(review):
    return review.panel.image._item.pixmap().toImage().pixelColor(5, 5).getRgb()[:3]


def pictures(root: Path, files: dict, notes: dict | None = None, name="render") -> Path:
    d = root / name
    d.mkdir()
    for n, rgb in files.items():
        png(d / n, rgb)
    if notes:
        write_notes(d, notes)
    return d


def write_notes(d: Path, notes: dict) -> None:
    (d / cu.NOTES_FILE).write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")


def notes_of(d: Path) -> dict:
    p = d / cu.NOTES_FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def move_dir(a: Path, b: Path) -> None:
    """Đổi tên thư mục đang mở; luồng nền có thể còn đọc ảnh trong đó nên thử lại."""
    for _ in range(30):
        try:
            return os.rename(a, b)
        except PermissionError:
            pump(0.1)
    raise AssertionError("thư mục vẫn bị giữ")


def names(d: Path) -> list[str]:
    return sorted(p.name for p in d.iterdir() if p.is_file() and not p.name.startswith("."))


def trashed(d: Path) -> list[str]:
    t = d / cu.TRASH_DIR
    return sorted(p.name for p in t.iterdir()) if t.is_dir() else []


# ================================================================ B1
def test_ticks_survive_overlapping_names(ui, tmp_path):
    """01–04 → 02–05 rồi 01–04: tên mới của file này là tên cũ của file kia, mọi dấu tick vẫn còn."""
    d = pictures(tmp_path, {f"0{i}_a.png": R for i in range(1, 5)})
    r = ui.rename()
    r.add_paths([str(d)])
    r.start_spin.setValue(2)
    r.run()
    assert names(d) == ["02_a.png", "03_a.png", "04_a.png", "05_a.png"]
    assert all(x.status != "off" for x in r.rows())
    r.start_spin.setValue(1)
    r.run()
    assert names(d) == ["01_a.png", "02_a.png", "03_a.png", "04_a.png"]


def test_rename_undo_rename_keeps_scene_order(ui, tmp_path):
    d = pictures(tmp_path, {"01_a.png": R, "02_a.png": G, "04_a.png": B, "05_a.png": Y})
    r = ui.rename()
    r.add_paths([str(d)])
    want = {"01_a.png": R, "02_a.png": G, "03_a.png": B, "04_a.png": Y}
    r.run()
    assert {n: color(d / n) for n in names(d)} == want
    r.undo()
    r.run()
    assert {n: color(d / n) for n in names(d)} == want


def test_unticked_file_stays_unticked(ui, tmp_path):
    """File bỏ tick mang tên mà file khác vừa rời đi thì vẫn là file bỏ tick, file kia vẫn tick."""
    from PySide6.QtCore import Qt
    d = pictures(tmp_path, {"01_a.png": R, "02_a.png": G, "09_x.png": B})
    r = ui.rename()
    r.add_paths([str(d)])
    r._items[d / "09_x.png"].setCheckState(0, Qt.CheckState.Unchecked)
    r.start_spin.setValue(2)
    r.run()
    assert [(x.path.name, x.status == "off") for x in r.rows()] == [("02_a.png", False), ("03_a.png", False),
                                                                    ("09_x.png", True)]


# ================================================================ B2 + B3
FOUR = {"01_a.png": R, "02_a.png": G, "04_a.png": B, "05_a.png": Y}


def test_review_reloads_after_rename(ui, tmp_path):
    d = pictures(tmp_path, FOUR, {"04_a.png": "của xanh", "05_a.png": "của vàng"})
    c = ui.cull(d)
    r = ui.rename(c)
    c.set_tab("review")
    c.review.open_index(2)  # 04_a, xanh dương
    pump(0.3)
    assert shown_color(c.review) == B
    c.go_rename()
    r.run()
    ui.back(r, c)
    cur = c.review.current()
    assert cur.name == "03_a.png"  # vẫn là file đang xem, tên mới
    assert shown_color(c.review) == color(cur) == B
    assert c.review.note_edit.toPlainText() == "của xanh"
    c.review.delete_current()
    pump()
    assert trashed(d) == ["03_a.png"] and color(d / cu.TRASH_DIR / "03_a.png") == B


def test_review_grid_reloads_after_rename(ui, tmp_path):
    d = pictures(tmp_path, FOUR)
    c = ui.cull(d)
    r = ui.rename(c)
    c.set_tab("review")
    pump(0.3)
    old = c.review.tiles()[2]
    c.renameRequested.disconnect()
    c.hide()
    r.add_paths([str(d)])
    r.run()
    ui.back(r, c)
    t = next(x for x in c.review.tiles() if x.path.name == "04_a.png")  # tên này nay là file vàng
    assert t is not old and t._poster.toImage().pixelColor(5, 5).getRgb()[:3] == Y


@pytest.mark.parametrize("mine", ["", "của 04"])
def test_rename_then_close_keeps_other_notes(ui, tmp_path, mine):
    notes = {"01_a.png": "n1", "05_a.png": "QUAN TRỌNG của 05"}
    if mine:
        notes["04_a.png"] = mine
    d = pictures(tmp_path, FOUR, notes)
    c = ui.cull(d)
    r = ui.rename(c)
    c.set_tab("review")
    c.review.open_index(2)
    c.go_rename()
    r.run()
    want = {"01_a.png": "n1", "04_a.png": "QUAN TRỌNG của 05"} | ({"03_a.png": mine} if mine else {})
    assert notes_of(d) == want
    c.save()  # cửa sổ chính gọi khi đóng app
    c.review.leave()
    assert notes_of(d) == want


def test_review_not_stale_when_file_swapped_outside(ui, tmp_path):
    """Đổi tên ở Explorer khi đang xem: tên 1_a nay là file khác. Del không được chuyển file chưa nhìn thấy; chữ đang gõ
    không rơi vào file mới."""
    d = pictures(tmp_path, {"1_a.png": R, "2_a.png": G}, {"2_a.png": "của 2"})
    os.utime(d / "2_a.png", (1_700_000_000, 1_700_000_000))  # hai ảnh thử có thể ra cùng cỡ, cùng giờ sửa
    c = ui.cull(d)
    c.set_tab("review")
    c.review.open_index(0)
    pump(0.3)
    c.review.note_edit.setPlainText("chữ của file đỏ")
    (d / "1_a.png").unlink()
    time.sleep(0.02)
    os.rename(d / "2_a.png", d / "1_a.png")
    write_notes(d, {"1_a.png": "của 2"})
    c.review.delete_current()
    pump(0.3)
    assert names(d) == ["1_a.png"] and trashed(d) == []
    assert shown_color(c.review) == G and c.review.note_edit.toPlainText() == "của 2"
    n = notes_of(d)
    assert n.pop("1_a.png") == "của 2"
    assert list(n.values()) == ["chữ của file đỏ"]  # chữ vẫn còn trên đĩa, không gắn với file nào


def test_untouched_note_never_written(ui, tmp_path, monkeypatch):
    """Chỉ xem, không gõ: chữ trên đĩa do phần mềm khác vừa sửa không bị chữ cũ trong ô ghi đè."""
    d = pictures(tmp_path, {"1_a.png": R, "2_a.png": G}, {"1_a.png": "cũ"})
    c = ui.cull(d)
    c.set_tab("review")
    c.review.open_index(0)
    write_notes(d, {"1_a.png": "sửa ở ChonHinh"})
    c.review.step(1)
    assert notes_of(d) == {"1_a.png": "sửa ở ChonHinh"}


# ================================================================ B4
def test_notes_with_bom_are_read(tmp_path):
    (tmp_path / cu.NOTES_FILE).write_bytes(b"\xef\xbb\xbf" + json.dumps({"1_a.png": "n1"}).encode())
    assert cu.load_notes(tmp_path) == {"1_a.png": "n1"}


@pytest.mark.parametrize("raw", [b'{"01_a.png":"n1",}', b"\xff\xfe\x00", b'["x"]'])
def test_unreadable_notes_backed_up(ui, tmp_path, raw):
    d = pictures(tmp_path, {"01_a.png": R, "02_a.png": G})
    (d / cu.NOTES_FILE).write_bytes(raw)
    c = ui.cull(d)
    assert any(cu.NOTES_FILE in t and k == "warn" for t, k in ui.said)  # nói ngay lúc mở thư mục
    ui.said.clear()
    c.set_tab("review")
    c.review.open_index(1)
    c.review.note_edit.setPlainText("mới")
    c.review.step(-1)
    assert notes_of(d) == {"02_a.png": "mới"}
    kept = [p for p in d.iterdir() if p.name.startswith(".renderrefine_notes") and p.name != cu.NOTES_FILE]
    assert [p.read_bytes() for p in kept] == [raw]
    assert any(kept[0].name in t for t, _ in ui.said)


def test_rename_leaves_unreadable_notes_alone(tmp_path):
    f = tmp_path / "5_a.mp4"
    f.write_bytes(b"x")
    (tmp_path / cu.NOTES_FILE).write_bytes(b'{"5_a.mp4":"n",}')
    res = rn.apply(rn.plan([f], rn.RenameRule(), {f}), tmp_path / "j.json")
    assert len(res.done) == 1 and any("ghi chú" in e for e in res.errors)
    assert (tmp_path / cu.NOTES_FILE).read_bytes() == b'{"5_a.mp4":"n",}'


@pytest.mark.parametrize("save", [lambda d: cu.save_notes(d, {"1_a.png": "mới"}),
                                  lambda d: cu.save_progress(d, {1: 9})])
def test_notes_and_progress_written_atomically(tmp_path, monkeypatch, save):
    """Bị tắt ngay trước bước thay file: file cũ còn nguyên."""
    cu.save_notes(tmp_path, {"1_a.png": "cũ"})
    cu.save_progress(tmp_path, {1: 2})

    def stop(*_a, **_k):
        raise Killed

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(Killed):
        save(tmp_path)
    monkeypatch.undo()
    assert cu.load_notes(tmp_path) == {"1_a.png": "cũ"} and cu.load_progress(tmp_path) == {1: 2}


# ================================================================ B5
class Killed(BaseException):
    """App bị tắt ngang (không khối except OSError nào chạy tiếp)."""


def kill_at(mp, k: int) -> dict:
    """Tắt app ngay trước lần đụng đĩa thứ k (đổi tên / thay file / xoá file)."""
    n = {"c": 0, "hit": False}
    for fn in ("rename", "replace", "unlink"):
        real = getattr(os, fn)

        def f(*a, _real=real, **kw):
            n["c"] += 1
            if n["c"] == k:
                n["hit"] = True
            if n["hit"]:
                raise Killed
            return _real(*a, **kw)
        mp.setattr(os, fn, f)
    return n


OLD = {"01_a.mp4": b"A", "02_a.mp4": b"BB", "04_a.mp4": b"CCC", "05_a.mp4": b"DDDD"}
NEW = {"01_a.mp4": b"A", "02_a.mp4": b"BB", "03_a.mp4": b"CCC", "04_a.mp4": b"DDDD"}
OLD_NOTES = {"04_a.mp4": "n4", "05_a.mp4": "n5", "02_a.mp4": "n2", "khac.txt": "k"}
NEW_NOTES = {"03_a.mp4": "n4", "04_a.mp4": "n5", "02_a.mp4": "n2", "khac.txt": "k"}


def _start(root: Path) -> Path:
    d = root / "f"
    shutil.rmtree(root, ignore_errors=True)
    d.mkdir(parents=True)
    for n, data in OLD.items():
        (d / n).write_bytes(data)
    write_notes(d, OLD_NOTES)
    cu.save_progress(d, {4: 2})
    return d


def _state(d: Path):
    return {n: (d / n).read_bytes() for n in names(d)}, cu.load_notes(d)


def _apply(d: Path):
    files = sorted(d.glob("*.mp4"))
    return rn.apply(rn.plan(files, rn.RenameRule(), set(files)), rn.journal_path())


def test_kill_at_every_step_of_rename(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    stops = 0
    for k in range(1, 60):
        d = _start(tmp_path / "w")
        with monkeypatch.context() as mp:
            n = kill_at(mp, k)
            try:
                _apply(d)
            except Killed:
                pass
        if not n["hit"]:
            break
        stops += 1
        rn.recover_leftovers(d)
        assert _state(d) == (OLD, OLD_NOTES), k
        assert cu.load_progress(d) == {4: 2}, k
        assert rn.last_batch(rn.journal_path()) is None, k
        assert len(_apply(d).done) == 2 and _state(d) == (NEW, NEW_NOTES), k  # làm lại được bình thường
    assert stops >= 6
    assert _state(d) == (NEW, NEW_NOTES)


def test_kill_again_while_recovering(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    for k in range(1, 40):
        for m in range(1, 40):
            d = _start(tmp_path / "w")
            with monkeypatch.context() as mp:
                n = kill_at(mp, k)
                try:
                    _apply(d)
                except Killed:
                    pass
            with monkeypatch.context() as mp:
                n2 = kill_at(mp, m)
                try:
                    rn.recover_leftovers(d)
                except Killed:
                    pass
            rn.recover_leftovers(d)
            if not n["hit"]:
                return
            assert _state(d) == (OLD, OLD_NOTES) and cu.load_progress(d) == {4: 2}, (k, m)
            assert rn.last_batch(rn.journal_path()) is None, (k, m)
            if not n2["hit"]:
                break


def test_kill_at_every_step_of_undo(tmp_path, monkeypatch):
    """Tắt giữa lúc hoàn tác: về lại như trước khi hoàn tác, và hoàn tác lại được."""
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    for k in range(1, 60):
        d = _start(tmp_path / "w")
        _apply(d)
        with monkeypatch.context() as mp:
            n = kill_at(mp, k)
            try:
                rn.undo_last(rn.journal_path())
            except Killed:
                pass
        if not n["hit"]:
            break
        if k % 2:  # mở lại thư mục rồi mới hoàn tác, hoặc hoàn tác luôn
            rn.recover_leftovers(d)
            assert _state(d) == (NEW, NEW_NOTES), k
        assert len(rn.last_batch(rn.journal_path())["pairs"]) == 2
        res = rn.undo_last(rn.journal_path())
        assert res.errors == [] and _state(d) == (OLD, OLD_NOTES), k
        assert rn.last_batch(rn.journal_path()) is None
    assert k > 6


def test_undo_button_rolls_back_interrupted_rename(tmp_path, monkeypatch):
    """Chưa mở lại thư mục mà bấm Hoàn tác: trả đúng lượt bị ngắt, không đụng lượt trước đó."""
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    d = _start(tmp_path / "w")
    z = d.parent / "z"
    z.mkdir()
    (z / "7_q.mp4").write_bytes(b"q")
    _apply(z)
    with monkeypatch.context() as mp:
        kill_at(mp, 6)
        with pytest.raises(Killed):
            _apply(d)
    assert len(rn.last_batch(rn.journal_path())["pairs"]) == 2
    res = rn.undo_last(rn.journal_path())
    assert res.errors == [] and _state(d) == (OLD, OLD_NOTES)
    assert names(z) == ["01_q.mp4"] and len(rn.last_batch(rn.journal_path())["pairs"]) == 1


def test_interrupted_batch_over_two_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    files = []
    for sub in ("A", "B"):
        (tmp_path / sub).mkdir()
        for n in ("5_x.mp4", "7_x.mp4"):
            p = tmp_path / sub / n
            p.write_bytes((sub + n).encode())
            files.append(p)
    with monkeypatch.context() as mp:
        kill_at(mp, 9)  # giữa bước 2
        with pytest.raises(Killed):
            rn.apply(rn.plan(files, rn.RenameRule(), set(files)), rn.journal_path())
    rn.recover_leftovers(tmp_path / "A")
    assert names(tmp_path / "A") == ["5_x.mp4", "7_x.mp4"]
    rn.recover_leftovers(tmp_path / "B")
    assert [p.read_bytes().decode() for p in files] == ["A5_x.mp4", "A7_x.mp4", "B5_x.mp4", "B7_x.mp4"]
    assert rn.last_batch(rn.journal_path()) is None


def test_recovery_leaves_replaced_file_alone(tmp_path, monkeypatch):
    """Sau khi app tắt, người dùng chép file khác vào tên mới: không đổi tên file đó."""
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    d = _start(tmp_path / "w")
    with monkeypatch.context() as mp:
        kill_at(mp, 6)
        with pytest.raises(Killed):
            _apply(d)
    done = [n for n in names(d) if n == "03_a.mp4"]
    (d / "03_a.mp4").write_bytes(b"file khac hoan toan")
    rn.recover_leftovers(d)
    assert (d / "03_a.mp4").read_bytes() == b"file khac hoan toan" and len(done) <= 1
    assert (d / "05_a.mp4").read_bytes() == b"DDDD"


def test_no_rename_when_journal_cannot_be_written(tmp_path):
    d = _start(tmp_path / "w")
    (tmp_path / "chan").write_bytes(b"")  # chỗ của thư mục dữ liệu là một file
    files = sorted(d.glob("*.mp4"))
    res = rn.apply(rn.plan(files, rn.RenameRule(), set(files)), tmp_path / "chan" / "j.json")
    assert res.done == [] and "nhật ký hoàn tác" in res.errors[0] and _state(d) == (OLD, OLD_NOTES)


def test_old_journal_loads_and_undoes(tmp_path):
    j = tmp_path / "j.json"
    (tmp_path / "01_a.mp4").write_bytes(b"A")
    j.write_text(json.dumps([{"time": "2026-12-02T14:00:00", "pairs": [
        [str(tmp_path / "5_a.mp4"), str(tmp_path / "01_a.mp4")]]}]), encoding="utf-8")
    assert rn.last_batch(j)["time"] == "2026-12-02T14:00:00"
    assert rn.undo_last(j).errors == [] and (tmp_path / "5_a.mp4").read_bytes() == b"A"


def test_new_journal_readable_by_old_app(tmp_path, monkeypatch):
    """Bản cũ chỉ nhận mục có "pairs" là danh sách: mục đang dở không có "pairs" nên bị bỏ qua, mục xong thì như cũ."""
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "w" / "data"))
    d = _start(tmp_path / "w")
    with monkeypatch.context() as mp:
        kill_at(mp, 4)
        with pytest.raises(Killed):
            _apply(d)
    data = json.loads(rn.journal_path().read_text(encoding="utf-8"))
    assert len(data) == 1 and "pairs" not in data[0]
    rn.recover_leftovers(d)
    _apply(d)
    data = json.loads(rn.journal_path().read_text(encoding="utf-8"))
    assert [sorted(b) for b in data] == [["pairs", "time"]]


def test_recover_message_in_page(ui, tmp_path, monkeypatch):
    d = pictures(tmp_path, FOUR)
    files = sorted(d.glob("*.png"))
    with monkeypatch.context() as mp:
        kill_at(mp, 5)
        with pytest.raises(Killed):
            rn.apply(rn.plan(files, rn.RenameRule(), set(files)), rn.journal_path())
    r = ui.rename()
    r.add_paths([str(d)])
    assert names(d) == sorted(FOUR)
    assert any("ngắt giữa chừng" in t and k == "warn" for t, k in ui.said)
    assert not r.undo_btn.isEnabled()


# ================================================================ B6
def test_undo_rename_folder_unavailable_keeps_batch(ui, tmp_path):
    d = pictures(tmp_path, {"5_a.png": R, "7_a.png": G})
    r = ui.rename()
    r.add_paths([str(d)])
    r.run()
    away = d.with_name("rut_o")
    d.rename(away)
    ui.said.clear()
    r.undo()
    assert ui.said[-1][1] == "warn" and "render" in ui.said[-1][0]
    assert len(rn.last_batch(rn.journal_path())["pairs"]) == 2
    away.rename(d)
    r.undo()
    assert names(d) == ["5_a.png", "7_a.png"] and rn.last_batch(rn.journal_path()) is None


def test_undo_skips_unavailable_folder(tmp_path):
    """Lượt mới nhất ở ổ đã rút không chặn mãi các lượt trước ở thư mục khác."""
    j = tmp_path / "j.json"
    for sub in ("A", "B"):
        (tmp_path / sub).mkdir()
        f = tmp_path / sub / "5_a.mp4"
        f.write_bytes(b"x")
        rn.apply(rn.plan([f], rn.RenameRule(), {f}), j)
    (tmp_path / "B").rename(tmp_path / "xa")
    assert "A" == Path(rn.last_batch(j)["pairs"][0][1]).parent.name
    assert rn.undo_last(j).errors == [] and names(tmp_path / "A") == ["5_a.mp4"]
    (tmp_path / "xa").rename(tmp_path / "B")
    assert rn.undo_last(j).errors == [] and names(tmp_path / "B") == ["5_a.mp4"]


def test_undo_trash_locked_file_can_retry(ui, tmp_path, monkeypatch):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G, "1_c.png": B, "1_d.png": Y}, {"1_a.png": "na", "1_b.png": "nb"})
    c = ui.cull(d)
    monkeypatch.setattr(c, "_ask", lambda *a: True)
    c.grid_trash_all()
    pump()
    real = os.rename

    def locked(src, dst):
        if Path(src).name == "1_a.png":
            raise PermissionError("đang mở")
        return real(src, dst)

    ui.said.clear()
    with monkeypatch.context() as mp:
        mp.setattr(os, "rename", locked)
        mp.setattr(cu.time, "sleep", lambda s: None)
        c.undo()
    assert names(d) == ["1_b.png", "1_c.png", "1_d.png"] and notes_of(d) == {"1_b.png": "nb"}
    assert any("1_a.png" in t and "Ctrl+Z" in t for t, _ in ui.said)
    c.undo()
    assert "1_a.png" in names(d) and trashed(d) == [] and notes_of(d) == {"1_a.png": "na", "1_b.png": "nb"}
    assert len(c.undo_stack) == 0


def test_undo_trash_while_folder_away(ui, tmp_path):
    """Ổ rút ra lúc bấm Ctrl+Z: không tạo thư mục mới ở chỗ cũ, cắm lại thì hoàn tác được."""
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G, "1_c.png": B}, {"1_a.png": "na"})
    c = ui.cull(d)
    c.grid_trash(0)
    pump()
    c._release_all()
    away = d.with_name("rut_o")
    move_dir(d, away)
    c.undo()
    assert not d.exists() and len(c.undo_stack) == 1
    move_dir(away, d)
    c.undo()
    assert "1_a.png" in names(d) and notes_of(d) == {"1_a.png": "na"} and len(c.undo_stack) == 0


# ================================================================ B7
def test_replaced_takes_are_offered_again(ui, tmp_path):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G, "2_a.png": B, "2_b.png": Y})
    c = ui.cull(d)
    c.skip()  # cảnh 1
    pump()
    assert c.scene_status(1) == "done"
    c.shown()
    assert c.scene_status(1) == "done"  # Bỏ qua vẫn tính là xong
    (d / "1_a.png").unlink()
    (d / "1_b.png").unlink()
    png(d / "1_moi1.png")
    png(d / "1_moi2.png")
    c.shown()
    assert c.scene_status(1) == "pending"


def test_replaced_after_trash_same_count(ui, tmp_path):
    d = pictures(tmp_path, {f"1_{x}.png": R for x in "abcd"})
    c = ui.cull(d)
    c.force_pair()
    c.keep_both()
    c.jump_to(1)
    c.grid_trash(0)
    c.grid_trash(0)
    c.open_folder(str(d))
    assert c.view() == "done"  # bớt bản thì vẫn là đã xong
    png(d / "1_n1.png")
    png(d / "1_n2.png")
    c.open_folder(str(d))
    assert c.view() == "grid" and c.current_scene() == 1


def test_old_progress_file_still_counts(ui, tmp_path):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G, "2_a.png": B, "2_b.png": Y, "3_a.png": R, "3_b.png": R})
    (d / cu.PROGRESS_FILE).write_text('{"v": 1, "done": {"1": 2, "2": 1}}', encoding="utf-8")
    c = ui.cull(d)
    assert (c.scene_status(1), c.current_scene()) == ("done", 2)  # cảnh 2 có thêm bản
    c.keep_both()
    pump()
    data = json.loads((d / cu.PROGRESS_FILE).read_text(encoding="utf-8"))
    assert data["done"] == {"1": 2, "2": 2}  # bản app cũ vẫn đọc được
    c.open_folder(str(d))
    assert (c.scene_status(1), c.scene_status(2), c.current_scene()) == ("done", "done", 3)


def test_old_count_gets_names_only_when_it_matches():
    groups = {1: [Path("1_a.png"), Path("1_b.png")], 2: [Path("2_a.png"), Path("2_b.png")]}
    assert cu.name_marks({1: 2, 2: 3, 9: 1}, groups) == {1: ["1_a.png", "1_b.png"], 2: 3, 9: 1}


# ================================================================ B8
def test_failed_note_save_is_not_reported_as_saved(ui, tmp_path, monkeypatch):
    d = pictures(tmp_path, {"01_a.png": R, "02_a.png": G}, {"02_a.png": "n2"})
    c = ui.cull(d)
    c.set_tab("review")
    c.review.open_index(0)

    def fail(*_a, **_k):
        raise PermissionError("chỉ đọc")

    ui.said.clear()
    with monkeypatch.context() as mp:
        mp.setattr(cu, "save_notes", fail)
        c.review.note_edit.setPlainText("chữ dài đã gõ")
        c.review.save_note()
        assert ui.said and not any("Đã lưu" in t for t, _ in ui.said)
        c.review.step(1)
        assert c.review.note_edit.toPlainText() == "n2"
        c.review.step(-1)
        assert c.review.note_edit.toPlainText() == "chữ dài đã gõ"
        c.review.step(1)
    ui.said.clear()
    c.review.note_edit.setPlainText("n2 sửa")
    c.review.save_note()  # ghi lại được: chữ còn treo của file kia cũng xuống đĩa
    assert any("Đã lưu" in t for t, _ in ui.said)
    assert notes_of(d) == {"01_a.png": "chữ dài đã gõ", "02_a.png": "n2 sửa"}


def test_note_kept_when_undo_cannot_write_it(ui, tmp_path, monkeypatch):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G}, {"1_a.png": "na"})
    c = ui.cull(d)
    c.keep_right()
    pump()

    def fail(*_a, **_k):
        raise PermissionError("chỉ đọc")

    with monkeypatch.context() as mp:
        mp.setattr(cu, "save_notes", fail)
        c.undo()
    pump()
    c.set_tab("review")
    c.review.open_index(0)
    assert c.review.note_edit.toPlainText() == "na"
    c.review.save_note()
    assert notes_of(d) == {"1_a.png": "na"}


# ================================================================ B9
def test_undo_question_mentions_culling_progress(ui, tmp_path):
    d = pictures(tmp_path, {"5_a.png": R, "5_b.png": G})
    r = ui.rename()
    r.add_paths([str(d)])
    r.run()
    cu.save_progress(d, {1: 2})
    r.undo()
    assert "iến độ lọc" in ui.asked[-1] and "render" in ui.asked[-1]
    r.run()
    r.undo()
    assert "iến độ lọc" not in ui.asked[-1]  # không có tiến độ thì không nhắc


# ================================================================ B10
def test_undo_after_folder_vanished(ui, tmp_path):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G, "2_a.png": B, "2_b.png": Y})
    c = ui.cull(d)
    c.keep_both()
    move_dir(d, d.with_name("khac"))
    c.shown()
    assert len(c.undo_stack) == 0 and not c.undo_btn.isEnabled()
    c.undo()
    assert ui.said[-1][0] == "Không còn gì để hoàn tác"


def test_orphan_note_not_attached_to_renamed_file(tmp_path):
    j = tmp_path / "data" / "j.json"
    d = tmp_path / "f"
    d.mkdir()
    for n in ("5_a.mp4", "7_a.mp4"):
        (d / n).write_bytes(n.encode())
    write_notes(d, {"01_a.mp4": "XẤU, bỏ", "7_a.mp4": "n7"})  # 01_a đã bị xoá ở Explorer
    files = sorted(d.glob("*.mp4"))
    res = rn.apply(rn.plan(files, rn.RenameRule(), set(files)), j)
    notes = notes_of(d)
    assert res.errors == [] and notes.pop("02_a.mp4") == "n7" and "01_a.mp4" not in notes
    (key, text), = notes.items()  # chữ không bị xoá, chỉ không gắn vào file nào
    assert text == "XẤU, bỏ" and "01_a.mp4" in key and any("01_a.mp4" in t for t in res.notes)
    rn.undo_last(j)
    assert notes_of(d) == {"01_a.mp4": "XẤU, bỏ", "7_a.mp4": "n7"}


def test_trashed_note_survives_restart(ui, tmp_path):
    """Loại file có ghi chú, đóng app, rồi tự kéo file từ thùng rác ra: ghi chú về theo file."""
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G}, {"1_a.png": "na"})
    c = ui.cull(d)
    c.keep_right()
    pump()
    assert notes_of(d) == {} and trashed(d) == ["1_a.png"]  # không thêm file nào vào thùng rác của ChonHinh
    c.shutdown()
    c2 = ui.cull(d)
    assert notes_of(d) == {}
    os.rename(d / cu.TRASH_DIR / "1_a.png", d / "1_a.png")
    c2.shown()
    assert notes_of(d) == {"1_a.png": "na"}


def test_trashed_note_not_given_to_another_file(ui, tmp_path):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G}, {"1_a.png": "na"})
    c = ui.cull(d)
    c.keep_right()
    pump()
    (d / cu.TRASH_DIR / "1_a.png").unlink()
    time.sleep(0.02)
    png(d / "1_a.png", Y)  # bản render mới, trùng tên
    c.shown()
    assert notes_of(d) == {}


def test_extra_files_in_trash_ignored(ui, tmp_path):
    d = pictures(tmp_path, {"1_a.png": R, "1_b.png": G})
    t = d / cu.TRASH_DIR
    t.mkdir()
    png(t / "4_old.png")
    for n in ("7_ghichu.json", "Thumbs.db", ".8_an.png"):
        (t / n).write_bytes(b"xyz")
    assert cu.trash_stats(d) == (1, (t / "4_old.png").stat().st_size) and cu.trashed_scenes(d) == {4}
    c = ui.cull(d)
    text = c.export_report().read_text(encoding="utf-8")
    assert "FILE ĐÃ LOẠI (1 file)" in text and "Thumbs.db" not in text
    assert cu.empty_trash(d, lambda p: p.unlink() or True) == 1
    assert trashed(d) == [".8_an.png", "7_ghichu.json", "Thumbs.db"]

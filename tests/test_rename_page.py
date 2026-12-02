"""Trang Đổi tên hàng loạt (giao diện, offscreen): tên mới hiện ngay khi gõ, hai cách đánh số, bỏ tick, mẫu lỗi khoá nút,
gõ tay tên một file, chạy thật + hoàn tác trên thư mục tạm, tên có "&" / "%" / dấu, thanh bên + trang Bắt đầu.
Dữ liệu + cài đặt vào thư mục tạm."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NAMES = ("5_TakeA.mp4", "5_TakeB.mp4", "7_fly.png", "x.png", "Tên & %có dấu.png")


@pytest.fixture(scope="module")
def env():
    mp = pytest.MonkeyPatch()
    scratch = Path(tempfile.mkdtemp(prefix="ktls_renamepage_"))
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


def pump(sec=0.1):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while time.time() - t < sec:
        QApplication.processEvents()
        time.sleep(0.01)


@pytest.fixture
def folder(env, tmp_path):
    d = tmp_path / "render"
    d.mkdir()
    for n in NAMES:
        (d / n).write_bytes(b"")
    return d


@pytest.fixture
def page(env, folder, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.core import renamer
    renamer.journal_path().unlink(missing_ok=True)  # mỗi test một nhật ký hoàn tác sạch
    from loopstation.ui.rename_page import RenamePage
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    p = RenamePage(s)
    p.resize(1200, 760)
    p.show()
    p.add_paths([str(folder)])
    pump()
    yield p
    p.close()
    p.deleteLater()
    pump(0.05)


def items(page):
    t = page.table
    return [t.topLevelItem(i) for i in range(t.topLevelItemCount())]


def first_number(text: str) -> int:
    return int(text.split()[0])


def test_list_order_and_default_names(page):
    assert [it.text(0) for it in items(page)] == ["5_TakeA.mp4", "5_TakeB.mp4", "7_fly.png", "Tên & %có dấu.png",
                                                 "x.png"]
    assert [r.new_name for r in page.rows()] == ["01_TakeA.mp4", "01_TakeB.mp4", "02_fly.png",
                                                 "03_Tên & %có dấu.png", "04_x.png"]
    assert page.table.isColumnHidden(2)  # một thư mục: ẩn cột Thư mục


def test_live_preview_updates(page):
    page.template_edit.setText("Canh_{số}")
    assert items(page)[0].text(1) == "Canh_01.mp4"
    page.digits_box.setCurrentIndex(page.digits_box.findData(3))
    assert items(page)[0].text(1) == "Canh_001.mp4"
    # mẫu không bắt đầu bằng số cảnh: có câu nhắc
    assert "không bắt đầu bằng số cảnh" in page.hint_label.text()
    page.template_edit.setText("{số}_{đuôi cũ}")
    assert "không bắt đầu bằng số cảnh" not in page.hint_label.text()


def test_insert_buttons(page):
    page.template_edit.setText("")
    page.insert_btns["{số}"].click()
    page.template_edit.insert("_")
    page.insert_btns["{tên cũ}"].click()
    assert page.template_edit.text() == "{số}_{tên cũ}"
    assert items(page)[0].text(1) == "01_5_TakeA.mp4"


def test_modes_and_example_line(page):
    assert "5_TakeA" in page.example_label.text() and "→" in page.example_label.text()
    assert "01_TakeA, 01_TakeB" in page.example_label.text()  # theo cảnh: cùng số cảnh = cùng số mới
    page.mode_box.setCurrentIndex(page.mode_box.findData("each"))
    nums = [r.new_name.split("_")[0] for r in page.rows()]
    assert len(set(nums)) == len(nums) == 5
    assert "5_TakeA" in page.example_label.text() and "02_TakeB" in page.example_label.text()
    assert not page.no_scene_box.isVisibleTo(page)  # mỗi file một số: không hỏi file không có số cảnh
    page.mode_box.setCurrentIndex(page.mode_box.findData("scene"))
    assert page.no_scene_box.isVisibleTo(page)
    assert "2" in page.no_scene_label.text()  # 2 file không có số cảnh
    page.no_scene_box.setCurrentIndex(page.no_scene_box.findData("keep"))
    assert page.rows()[4].status == "same" and "giữ nguyên" in items(page)[4].text(1)


def test_untick_and_summary(page):
    from PySide6.QtCore import Qt
    before = first_number(page.summary_label.text())
    assert before == 5 and "sẽ đổi" in page.summary_label.text()
    items(page)[2].setCheckState(0, Qt.CheckState.Unchecked)
    assert first_number(page.summary_label.text()) == before - 1
    assert "giữ nguyên" in items(page)[2].text(1)
    assert page.all_chk.checkState() == Qt.CheckState.PartiallyChecked
    page.all_chk.click()  # tick một phần → bấm = tick hết
    assert first_number(page.summary_label.text()) == before
    page.all_chk.click()  # đã tick hết → bấm = bỏ hết
    assert first_number(page.summary_label.text()) == 0 and not page.run_btn.isEnabled()


def test_invalid_template_disables_run(page):
    assert page.run_btn.isEnabled() and "5" in page.run_btn.text()
    page.template_edit.setText("Canh")
    assert not page.run_btn.isEnabled()
    assert "Mẫu cần có {số}" in page.run_btn.toolTip()
    assert "Mẫu cần có {số}" in page.run_note.text()
    assert "Mẫu cần có {số}" in items(page)[0].text(1) and "5_TakeA" not in items(page)[0].text(1)
    page.template_edit.setText("{số}_{xyz}")
    assert "Không hiểu {xyz}" in page.run_btn.toolTip()
    page.template_edit.setText("{số}_{đuôi cũ}")
    assert page.run_btn.isEnabled()


def test_conflict_shown(page, folder):
    (folder / "01_TakeA.mp4").write_bytes(b"")  # file sẵn có ngoài danh sách chiếm tên
    page.shown()  # quay lại trang: đọc lại thư mục
    row = next(it for it in items(page) if it.text(0) == "5_TakeA.mp4")
    assert "trùng tên" in row.text(1)
    assert "1 trùng tên" in page.summary_label.text()
    assert page.run_btn.isEnabled()  # trùng không chặn: chạy sẽ thêm (2)


def test_override_by_double_click(page):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit
    it = items(page)[0]
    page.table.itemDoubleClicked.emit(it, 1)
    pump()
    eds = [e for e in page.table.viewport().findChildren(QLineEdit) if e.isVisible()]
    assert eds
    ed = eds[0]
    assert ed.text() == "01_TakeA"  # sửa từ tên mới đang hiện, không có đuôi file
    ed.setText("mo_dau")
    QTest.keyClick(ed, Qt.Key.Key_Return)
    pump()
    assert page.rows()[0].new_name == "mo_dau.mp4"
    assert "✎" in items(page)[0].text(1) and "mo_dau.mp4" in items(page)[0].text(1)
    # mẫu đổi: tên gõ tay vẫn giữ
    page.template_edit.setText("Canh_{số}")
    assert page.rows()[0].new_name == "mo_dau.mp4"
    assert page.clear_override_btn.isVisibleTo(page)
    page.clear_override_btn.click()
    assert page.rows()[0].new_name == "Canh_01.mp4"
    assert not page.clear_override_btn.isVisibleTo(page)


def test_delete_key_removes_row_not_file(page, folder):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    page.table.setCurrentItem(items(page)[3])
    items(page)[3].setSelected(True)
    QTest.keyClick(page.table, Qt.Key.Key_Delete)
    assert len(items(page)) == 4
    assert (folder / "Tên & %có dấu.png").exists()


def test_run_and_undo(page, folder, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import loopstation.ui.rename_page as rp
    asked = []
    monkeypatch.setattr(rp, "confirm_rename", lambda parent, rows, progress: asked.append(rows) or True)
    assert not page.undo_btn.isEnabled()
    page.run()
    pump()
    assert asked and len([r for r in asked[0] if r.status in ("rename", "conflict")]) == 5
    names = sorted(p.name for p in folder.iterdir())
    assert names == sorted(["01_TakeA.mp4", "01_TakeB.mp4", "02_fly.png", "03_Tên & %có dấu.png", "04_x.png"])
    assert [it.text(0) for it in items(page)][0] == "01_TakeA.mp4"  # bảng quét lại tên mới
    assert first_number(page.summary_label.text()) == 0  # tên đã đúng mẫu: không còn gì để đổi
    assert not page.run_btn.isEnabled()
    assert page.undo_btn.isEnabled() and "5 file" in page.undo_btn.toolTip()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    page.undo()
    pump()
    assert sorted(p.name for p in folder.iterdir()) == sorted(NAMES)
    assert [it.text(0) for it in items(page)][0] == "5_TakeA.mp4"
    assert not page.undo_btn.isEnabled()


def test_run_cancelled_does_nothing(page, folder, monkeypatch):
    import loopstation.ui.rename_page as rp
    monkeypatch.setattr(rp, "confirm_rename", lambda *a: False)
    page.run()
    assert sorted(p.name for p in folder.iterdir()) == sorted(NAMES)


def test_confirm_dialog_lists_and_warns_progress(page, folder):
    from PySide6.QtWidgets import QLabel, QPlainTextEdit
    from loopstation.ui.rename_page import ConfirmDialog
    dlg = ConfirmDialog(page.rows(), [folder], page)
    text = dlg.findChild(QPlainTextEdit).toPlainText()
    assert "5_TakeA.mp4  →  01_TakeA.mp4" in text and "Tên & %có dấu.png" in text
    words = " ".join(lab.text() for lab in dlg.findChildren(QLabel))
    assert "tiến độ lọc" in words
    dlg.deleteLater()
    dlg2 = ConfirmDialog(page.rows(), [], page)
    assert "tiến độ lọc" not in " ".join(lab.text() for lab in dlg2.findChildren(QLabel))
    dlg2.deleteLater()


def test_special_names_render(page):
    row = next(it for it in items(page) if it.text(0).startswith("Tên"))
    assert row.text(0) == "Tên & %có dấu.png"
    assert row.text(1) == "03_Tên & %có dấu.png"
    page.mode_box.setCurrentIndex(page.mode_box.findData("each"))
    page.table.clearSelection()
    row.setSelected(True)
    from PySide6.QtCore import Qt
    for it in items(page):
        if it is not row:
            it.setCheckState(0, Qt.CheckState.Unchecked)
    assert "Tên & %có dấu" in page.example_label.text()


def test_many_files_stay_fast(page, tmp_path):
    """Thư mục 300+ file, tên có dấu cách đôi / dấu: gõ mẫu vẫn cập nhật ngay, không khựng."""
    big = tmp_path / "nhieu"
    big.mkdir()
    for i in range(1, 321):
        (big / f"{i}_cảnh  mở đầu.png").write_bytes(b"")
    page.add_paths([str(big)])
    assert page.table.topLevelItemCount() == 325
    assert not page.table.isColumnHidden(2)  # hai thư mục: hiện cột Thư mục
    t = time.perf_counter()
    for text in ("C", "Ca", "Can", "Canh_{số}"):
        page.template_edit.setText(text)
    per_key = (time.perf_counter() - t) / 4
    assert per_key < 0.25, per_key
    row = next(it for it in items(page) if it.text(0) == "1_cảnh  mở đầu.png")
    assert row.text(1) == "Canh_01.png"


def test_readd_same_files_says_so(page, folder):
    got = []
    page.notice.connect(lambda text, kind: got.append(text))
    page.add_paths([str(folder)])
    page.add_paths([str(folder / "x.png")])
    assert got == ["Các file này đã có trong danh sách"] * 2
    assert page.table.topLevelItemCount() == len(NAMES)


def test_stuck_tmp_result_never_shown(page, folder, monkeypatch):
    """Lõi trả về file kẹt ở tên tạm (.ktls_tmp): trang khôi phục ngay, không bao giờ hiện dòng .ktls_tmp."""
    import os
    import loopstation.ui.rename_page as rp
    from loopstation.core import renamer

    def stuck_apply(rows, journal):
        old = folder / "5_TakeA.mp4"
        tmp = folder / ("5_TakeA.mp4" + renamer.TMP_SUFFIX)
        os.rename(old, tmp)
        return renamer.RenameResult([(old, tmp)], ["5_TakeA.mp4: Không trả lại được, file đang tên tạm"])

    monkeypatch.setattr(rp, "confirm_rename", lambda *a: True)
    monkeypatch.setattr(rp.renamer, "apply", stuck_apply)
    page.run()
    shown = [it.text(0) for it in items(page)]
    assert not any(t.endswith(renamer.TMP_SUFFIX) for t in shown)
    assert "5_TakeA.mp4" in shown and (folder / "5_TakeA.mp4").exists()
    assert "Khôi phục 5_TakeA.mp4.ktls_tmp → 5_TakeA.mp4" in page.log.toPlainText()
    # không khôi phục được (file vẫn bị giữ): bỏ dòng khỏi danh sách, ghi nhật ký
    monkeypatch.setattr(rp.renamer, "recover_leftovers", lambda d: [])
    page.run()
    shown = [it.text(0) for it in items(page)]
    assert not any(t.endswith(renamer.TMP_SUFFIX) for t in shown) and "5_TakeA.mp4" not in shown
    assert "vẫn đang tên tạm" in page.log.toPlainText()


def test_recovers_leftover_tmp(env, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.ui.rename_page import RenamePage
    d = tmp_path / "ket"
    d.mkdir()
    (d / "3_a.png.ktls_tmp").write_bytes(b"")
    s = QSettings(str(tmp_path / "s2.ini"), QSettings.Format.IniFormat)
    p = RenamePage(s)
    got = []
    p.notice.connect(lambda text, kind: got.append(text))
    p.add_paths([str(d)])
    assert (d / "3_a.png").exists()
    assert any("Đã khôi phục 1 file bị kẹt tên tạm" in t for t in got)
    assert [r.path.name for r in p.rows()] == ["3_a.png"]
    p.deleteLater()


def test_settings_remembered_and_set_files(env, folder, tmp_path):
    from PySide6.QtCore import QSettings
    from loopstation.ui.rename_page import RenamePage
    s = QSettings(str(tmp_path / "s3.ini"), QSettings.Format.IniFormat)
    p = RenamePage(s)
    p.template_edit.setText("{số}-{tên cũ}")
    p.start_spin.setValue(10)
    p.digits_box.setCurrentIndex(p.digits_box.findData(3))
    p.mode_box.setCurrentIndex(p.mode_box.findData("each"))
    p.save()
    p.deleteLater()
    p2 = RenamePage(s)
    assert p2.template_edit.text() == "{số}-{tên cũ}" and p2.start_spin.value() == 10
    assert p2.digits_box.currentData() == 3 and p2.mode_box.currentData() == "each"
    assert p2.start_spin.maximum() == 99999 and p2.start_spin.minimum() == 1
    # Lọc hình gọi "Sang Đổi tên": thay danh sách, chế độ Theo cảnh, không tự đổi cài đặt đã nhớ
    p2.set_files([folder / "7_fly.png", folder / "5_TakeA.mp4"], mode="scene")
    assert [r.path.name for r in p2.rows()] == ["5_TakeA.mp4", "7_fly.png"]
    assert p2.mode_box.currentData() == "scene"
    p2.save()
    assert s.value("rename/mode") == "each"
    assert sorted(x.name for x in folder.iterdir()) == sorted(NAMES)  # không đổi gì
    p2.deleteLater()


def test_sidebar_and_home(env, tmp_path):
    from PySide6.QtCore import QSettings
    import loopstation.ui.main_window as mw
    ini = str(tmp_path / "w.ini")
    mp = pytest.MonkeyPatch()
    mp.setattr(mw, "QSettings", lambda o, n: QSettings(ini, QSettings.Format.IniFormat))
    QSettings(ini, QSettings.Format.IniFormat).setValue("ui/welcome_done", "1")
    win = mw.MainWindow()
    try:
        win.resize(1440, 900)
        win.show()
        pump(0.3)
        assert mw.RENAME_PAGE == 10
        assert win.nav.button(mw.RENAME_PAGE) is win.rename_btn
        sv = win.side.layout()
        order = [sv.itemAt(i).widget() for i in range(sv.count()) if sv.itemAt(i).widget() is not None]
        assert order.index(win.cut_btn) < order.index(win.rename_btn) < order.index(win.util_label)
        assert win.rename_tool_new is not None and win.rename_tool_new.isVisibleTo(win)
        assert win.home.cards["rename"].new_tag.isVisibleTo(win.home)
        win.rename_btn.click()
        pump(0.2)
        assert win.stack.currentIndex() == mw.RENAME_PAGE
        assert win.stack.currentWidget().widget() is win.rename_page
        assert win.settings.value("new/rename_seen") == "1"
        assert not win.rename_tool_new.isVisibleTo(win) and win.home.cards["rename"].new_tag.isHidden()
        assert not win.viewer.isVisible()  # trang riêng, không có trình phát cạnh trang
        assert win._space._target(win.rename_page.table) is None  # Space không điều khiển trình phát chính
        win.go_to(mw.HOME_PAGE)
        pump(0.1)
        win.home.cards["rename"].click()
        pump(0.2)
        assert win.stack.currentIndex() == mw.RENAME_PAGE and win.rename_btn.isChecked()
        # Ctrl+Z ngay sau khi bấm thanh bên (tiêu điểm còn ở nút thanh bên): hỏi Hoàn tác lần đổi tên trước
        import json
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        from loopstation.core import renamer
        journal = renamer.journal_path()
        journal.write_text(json.dumps([{"time": "2026-12-02T10:00:00", "pairs": [
            [str(tmp_path / "5_a.png"), str(tmp_path / "01_a.png")]]}]), encoding="utf-8")
        asked = []
        mp.setattr(QMessageBox, "question",
                   staticmethod(lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No))
        win.activateWindow()
        win.rename_btn.setFocus()
        pump(0.1)
        QTest.keyClick(win.rename_btn, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        pump(0.1)
        assert asked and "Trả 1 file" in asked[0]
        # đang gõ trong ô mẫu tên: Ctrl+Z là hoàn tác chữ, không hỏi
        asked.clear()
        win.rename_page.template_edit.setFocus()
        pump(0.1)
        QTest.keyClick(win.rename_page.template_edit, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        pump(0.1)
        assert not asked
        # trang khác: Ctrl+Z không hỏi đổi tên
        win.go_to(mw.HOME_PAGE)
        pump(0.1)
        QTest.keyClick(win.nav.button(mw.HOME_PAGE), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        pump(0.1)
        assert not asked
        journal.unlink()
        win.go_to(0)
        pump(0.2)
    finally:
        win._closing = True
        win.close()
        mp.undo()
        pump(0.1)


# ---------- vòng sửa cuối (trước phát hành) ----------
def test_set_files_reports_lost_overrides(page, folder):
    notices = []
    page.notice.connect(lambda t, k: notices.append((t, k)))
    page.set_override(folder / "x.png", "Tên riêng")
    assert page._overrides
    page.set_files([folder / "5_TakeA.mp4", folder / "7_fly.png"], mode="scene")
    assert ("Danh sách cũ (có 1 tên gõ tay) đã được thay bằng file từ Lọc hình", "warn") in notices
    assert "1 tên gõ tay" in page.log.toPlainText()
    notices.clear()
    page.set_files([folder / "5_TakeA.mp4"], mode="scene")  # không có tên gõ tay: không báo
    assert not any("tên gõ tay" in t for t, _ in notices)


def test_scene_gap_hint(page, folder):
    # 5, 7 (thiếu 6): cảnh 7 bị dồn thành 02
    hint = page.gap_hint()
    assert "Cảnh 6 không có file được chọn" in hint and "cảnh 7 sẽ thành 02" in hint
    assert "Bắt đầu từ" in hint
    page.start_spin.setValue(5)
    assert "cảnh 7 sẽ thành 06" in page.gap_hint()
    page.digits_box.setCurrentIndex(page.digits_box.findData(3))
    assert "cảnh 7 sẽ thành 006" in page.gap_hint()
    page.mode_box.setCurrentIndex(page.mode_box.findData("each"))  # mỗi file một số: không nói chỗ hở
    assert page.gap_hint() == ""
    page.mode_box.setCurrentIndex(page.mode_box.findData("scene"))
    it = next(it for it in items(page) if it.text(0) == "7_fly.png")
    from PySide6.QtCore import Qt
    it.setCheckState(0, Qt.CheckState.Unchecked)  # bỏ tick cảnh 7: không còn chỗ hở
    assert page.gap_hint() == ""
    (folder / "1_a.png").write_bytes(b"")
    (folder / "4_a.png").write_bytes(b"")
    page.set_files([folder / "1_a.png", folder / "4_a.png"], mode="scene")
    assert "Cảnh 2–3 không có file được chọn — cảnh 4 sẽ thành" in page.gap_hint()


def test_renamed_signal_lists_folders(page, folder, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import loopstation.ui.rename_page as rp
    got = []
    page.renamed.connect(lambda folders: got.append(set(folders)))
    monkeypatch.setattr(rp, "confirm_rename", lambda *a: True)
    page.run()
    assert got == [{folder}]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    page.undo()
    assert got == [{folder}, {folder}]

"""Kiểm lõi Đổi tên hàng loạt (không Qt): tính tên mới, đổi hai bước, nhật ký hoàn tác."""
import json
import os
from pathlib import Path

import pytest

from loopstation.core import culling as cu
from loopstation.core import renamer as rn


def _mk(folder: Path, name: str, data: bytes | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_bytes(data if data is not None else name.encode("utf-8"))
    return p


def _names(rows):
    return [r.new_name for r in rows]


def _base(tmp_path):
    return [_mk(tmp_path, n) for n in ("5_TakeA.mp4", "5_TakeB.mp4", "7_fly.mp4", "12_mua.MP4")]


def _no_tmp_left(folder: Path) -> bool:
    return not any(p.name.endswith(".ktls_tmp") for p in folder.iterdir())


def test_scene_mode_numbers_scenes(tmp_path):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files))
    assert _names(rows) == ["01_TakeA.mp4", "01_TakeB.mp4", "02_fly.mp4", "03_mua.MP4"]
    assert all(r.status == "rename" for r in rows)
    assert rn.summary(rows) == (4, 0, 0)


def test_each_mode_and_start_digits(tmp_path):
    files = _base(tmp_path)
    rule = rn.RenameRule(mode="each", template="Canh_{số}", start=9, digits=3)
    rows = rn.plan(files, rule, set(files))
    assert _names(rows) == ["Canh_009.mp4", "Canh_010.mp4", "Canh_011.mp4", "Canh_012.MP4"]


def test_each_mode_follows_given_order(tmp_path):
    files = _base(tmp_path)[::-1]
    rule = rn.RenameRule(mode="each", template="{số}_{tên cũ}")
    rows = rn.plan(files, rule, set(files))
    assert _names(rows) == ["01_12_mua.MP4", "02_7_fly.mp4", "03_5_TakeB.mp4", "04_5_TakeA.mp4"]


def test_legacy_n_and_template_errors(tmp_path):
    assert rn.template_error("Canh_{n}") == ""
    assert rn.template_error("{số}_{đuôi cũ}") == ""
    assert rn.template_error("Canh") == "Mẫu cần có {số}"
    assert rn.template_error("{số}_{xyz}") == "Không hiểu {xyz}"
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(template="Canh_{n}"), set(files))
    assert _names(rows)[:3] == ["Canh_01.mp4", "Canh_01.mp4", "Canh_02.mp4"]


def test_bad_template_rows_invalid(tmp_path):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(template="Canh"), set(files))
    assert all(r.status == "invalid" and r.reason == "Mẫu cần có {số}" for r in rows)


def test_template_cleanup(tmp_path):
    files = [_mk(tmp_path, "5_.mp4"), _mk(tmp_path, "7-fly.mp4")]
    rows = rn.plan(files, rn.RenameRule(template="_{số}__{đuôi cũ}_"), set(files))
    assert _names(rows) == ["01.mp4", "02_fly.mp4"]


def test_no_scene_number_or_keep(tmp_path):
    files = _base(tmp_path) + [_mk(tmp_path, "x.png")]
    rows = rn.plan(files, rn.RenameRule(no_scene="number"), set(files))
    assert rows[-1].new_name == "04_x.png" and rows[-1].status == "rename"
    rows = rn.plan(files, rn.RenameRule(no_scene="keep"), set(files))
    assert rows[-1].new_name == "x.png" and rows[-1].status == "same"


def test_unticked_keep_name_and_no_number(tmp_path):
    files = _base(tmp_path)
    enabled = set(files) - {files[2]}          # bỏ cả cảnh 7
    rows = rn.plan(files, rn.RenameRule(), enabled)
    assert rows[2].status == "off" and rows[2].new_name == "7_fly.mp4"
    assert rows[3].new_name == "02_mua.MP4"
    enabled = set(files) - {files[1]}          # bỏ một file của cảnh 5
    rows = rn.plan(files, rn.RenameRule(), enabled)
    assert rows[0].new_name == "01_TakeA.mp4"
    assert rows[1].status == "off" and rows[1].new_name == "5_TakeB.mp4"
    assert rows[2].new_name == "02_fly.mp4"


def test_overrides(tmp_path):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files), {files[2]: "mo_dau"})
    assert rows[2].new_name == "mo_dau.mp4" and rows[2].status == "rename"
    # cả cảnh 7 gõ tay: cảnh đó không chiếm số, cảnh sau dồn lên (như bỏ tick)
    assert rows[3].new_name == "02_mua.MP4"


def test_override_takes_no_number(tmp_path):
    files = _base(tmp_path)
    # gõ tay một file của cảnh 5: file còn lại vẫn nhận số của cảnh, các cảnh sau không đổi
    rows = rn.plan(files, rn.RenameRule(), set(files), {files[0]: "mo_dau"})
    assert _names(rows) == ["mo_dau.mp4", "01_TakeB.mp4", "02_fly.mp4", "03_mua.MP4"]
    # gõ tay cả cảnh 5: không chiếm số
    rows = rn.plan(files, rn.RenameRule(), set(files), {files[0]: "a", files[1]: "b"})
    assert _names(rows) == ["a.mp4", "b.mp4", "01_fly.mp4", "02_mua.MP4"]
    # mỗi file một số: file gõ tay không chiếm số
    rows = rn.plan(files, rn.RenameRule(mode="each"), set(files), {files[1]: "giua"})
    assert _names(rows) == ["01_TakeA.mp4", "giua.mp4", "02_fly.mp4", "03_mua.MP4"]
    # file không có số cảnh, "Đánh số tiếp": số tiếp sau cảnh cuối không tính cảnh gõ tay
    x = _mk(tmp_path, "x.png")
    rows = rn.plan(files + [x], rn.RenameRule(), set(files) | {x}, {files[2]: "mo_dau"})
    assert rows[-1].new_name == "03_x.png"


@pytest.mark.parametrize("bad", ["a:b", "", "con", "x.", "x ", "LPT3", "nul.backup", "a/b", "x" * 250])
def test_invalid_names(tmp_path, bad):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files), {files[0]: bad})
    assert rows[0].status == "invalid" and rows[0].reason
    assert rn.summary(rows)[2] == 1


def test_conflict_within_batch(tmp_path):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files), {files[3]: "01_takea"})
    assert rows[0].status == "rename"
    assert rows[3].status == "conflict" and rows[3].reason == "trùng tên, sẽ thêm (2)"
    assert rn.summary(rows) == (4, 1, 0)


def test_conflict_with_off_file(tmp_path):
    files = _base(tmp_path)
    enabled = set(files) - {files[2]}
    rows = rn.plan(files, rn.RenameRule(), enabled, {files[0]: "7_FLY"})
    assert rows[0].status == "conflict"


def test_conflict_with_existing_file(tmp_path):
    files = _base(tmp_path)
    keep = _mk(tmp_path, "01_TakeA.mp4", b"KEEP")
    rows = rn.plan(files, rn.RenameRule(), set(files))
    assert rows[0].status == "conflict" and rows[0].reason == "trùng tên, sẽ thêm (2)"
    res = rn.apply(rows, tmp_path / "j.json")
    assert res.errors == []
    assert keep.read_bytes() == b"KEEP"
    assert (tmp_path / "01_TakeA (2).mp4").read_bytes() == b"5_TakeA.mp4"
    assert _no_tmp_left(tmp_path)


def test_case_only_rename(tmp_path):
    a = _mk(tmp_path, "a.mp4", b"A")
    rows = rn.plan([a], rn.RenameRule(), {a}, {a: "A"})
    assert rows[0].status == "rename"
    res = rn.apply(rows, tmp_path / "j.json")
    assert res.errors == []
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".mp4"] == ["A.mp4"]
    assert (tmp_path / "A.mp4").read_bytes() == b"A"


def test_swap_names_two_phase(tmp_path):
    a, b = _mk(tmp_path, "a.mp4", b"AAA"), _mk(tmp_path, "b.mp4", b"BBB")
    rows = rn.plan([a, b], rn.RenameRule(), {a, b}, {a: "b", b: "a"})
    assert [r.status for r in rows] == ["rename", "rename"]
    res = rn.apply(rows, tmp_path / "j.json")
    assert res.errors == [] and len(res.done) == 2
    assert a.read_bytes() == b"BBB" and b.read_bytes() == b"AAA"
    assert _no_tmp_left(tmp_path)


def test_phase1_failure_rolls_back(tmp_path, monkeypatch):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files))
    real = os.rename

    def fake(src, dst):
        if Path(src).name == "5_TakeB.mp4":
            raise OSError("đang bị khoá")
        return real(src, dst)

    monkeypatch.setattr(rn.os, "rename", fake)
    j = tmp_path / "j.json"
    res = rn.apply(rows, j)
    assert res.done == [] and res.errors and "5_TakeB.mp4" in res.errors[0]
    assert all(f.exists() for f in files)
    assert [f.read_bytes() for f in files] == [f.name.encode() for f in files]
    assert _no_tmp_left(tmp_path)
    assert rn.last_batch(j) is None


def test_phase2_failure_one_file_returns(tmp_path, monkeypatch):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files))
    real = os.rename

    def fake(src, dst):
        if Path(dst).name == "02_fly.mp4":
            raise OSError("không được")
        return real(src, dst)

    monkeypatch.setattr(rn.os, "rename", fake)
    res = rn.apply(rows, tmp_path / "j.json")
    assert len(res.done) == 3 and len(res.errors) == 1 and "7_fly.mp4" in res.errors[0]
    assert (tmp_path / "7_fly.mp4").exists()
    assert (tmp_path / "01_TakeA.mp4").exists() and (tmp_path / "03_mua.MP4").exists()
    assert _no_tmp_left(tmp_path)


def test_undo_after_restart(tmp_path):
    j = tmp_path / "data" / "j.json"
    folder = tmp_path / "f"
    files = _base(folder)
    rn.apply(rn.plan(files, rn.RenameRule(), set(files)), j)
    a2 = _mk(folder, "a.mp4")
    rn.apply(rn.plan([a2], rn.RenameRule(), {a2}, {a2: "b"}), j)
    data = json.loads(j.read_text(encoding="utf-8"))
    assert len(data) == 2 and data[0]["pairs"][0][1].endswith("b.mp4")
    lb = rn.last_batch(j)
    assert lb and len(lb["pairs"]) == 1 and lb["time"]
    res = rn.undo_last(j)                    # lượt mới nhất: b → a
    assert res.errors == [] and (folder / "a.mp4").exists()
    res = rn.undo_last(j)                    # lượt trước: đổi lại 4 file
    assert res.errors == [] and len(res.done) == 4
    assert all(f.exists() for f in files)
    assert [f.read_bytes() for f in files] == [f.name.encode() for f in files]
    assert rn.last_batch(j) is None
    assert _no_tmp_left(folder)


def test_undo_when_file_gone(tmp_path):
    j = tmp_path / "j.json"
    folder = tmp_path / "f"
    files = _base(folder)
    rn.apply(rn.plan(files, rn.RenameRule(), set(files)), j)
    (folder / "02_fly.mp4").unlink()
    res = rn.undo_last(j)
    assert len(res.done) == 3
    assert res.errors == ["02_fly.mp4 không còn"]
    assert files[0].exists() and files[3].exists() and not files[2].exists()
    assert rn.last_batch(j) is None


def test_undo_old_name_taken(tmp_path):
    j = tmp_path / "j.json"
    a = _mk(tmp_path, "a.mp4", b"A")
    rn.apply(rn.plan([a], rn.RenameRule(), {a}, {a: "z"}), j)
    _mk(tmp_path, "a.mp4", b"NEW")
    res = rn.undo_last(j)
    assert res.errors == []
    assert (tmp_path / "a.mp4").read_bytes() == b"NEW"
    assert (tmp_path / "a (2).mp4").read_bytes() == b"A"


def test_undo_empty_journal(tmp_path):
    res = rn.undo_last(tmp_path / "none.json")
    assert res.done == [] and res.errors


def test_journal_keeps_20(tmp_path):
    j = tmp_path / "j.json"
    p = _mk(tmp_path, "f0.mp4")
    for i in range(1, 23):
        rows = rn.plan([p], rn.RenameRule(), {p}, {p: f"f{i}"})
        res = rn.apply(rows, j)
        p = res.done[0][1]
    assert len(json.loads(j.read_text(encoding="utf-8"))) == 20


def test_notes_follow_rename_and_progress_cleared(tmp_path):
    files = _base(tmp_path)
    cu.save_notes(tmp_path, {"7_fly.mp4": "đẹp", "khac.txt": "x"})
    (tmp_path / cu.PROGRESS_FILE).write_text("{}", encoding="utf-8")
    rn.apply(rn.plan(files, rn.RenameRule(), set(files)), tmp_path / "j.json")
    assert cu.load_notes(tmp_path) == {"02_fly.mp4": "đẹp", "khac.txt": "x"}
    assert not (tmp_path / cu.PROGRESS_FILE).exists()
    rn.undo_last(tmp_path / "j.json")
    assert cu.load_notes(tmp_path) == {"7_fly.mp4": "đẹp", "khac.txt": "x"}


def test_per_folder_numbering(tmp_path):
    f1 = [_mk(tmp_path / "A", n) for n in ("3_a.mp4", "4_b.mp4")]
    f2 = [_mk(tmp_path / "B", n) for n in ("8_c.mp4", "9_a.mp4")]
    files = f1 + f2
    rows = rn.plan(files, rn.RenameRule(), set(files))
    assert _names(rows) == ["01_a.mp4", "02_b.mp4", "01_c.mp4", "02_a.mp4"]
    assert all(r.status == "rename" for r in rows)   # 01_a ở hai thư mục khác nhau: không trùng


def test_journal_path_follows_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "dd"))
    assert rn.journal_path() == tmp_path / "dd" / "rename_journal.json"


def _fail_on_dst(monkeypatch, name, exc=OSError):
    real = os.rename

    def fake(src, dst):
        if Path(dst).name == name:
            raise exc("không được")
        return real(src, dst)

    monkeypatch.setattr(rn.os, "rename", fake)


def test_phase2_failure_old_name_taken_rotation(tmp_path, monkeypatch):
    j = tmp_path / "data" / "j.json"
    f = tmp_path / "f"
    a, b = _mk(f, "a.mp4", b"A"), _mk(f, "b.mp4", b"B")
    rows = rn.plan([a, b], rn.RenameRule(), {a, b}, {a: "b", b: "c"})
    assert [r.status for r in rows] == ["rename", "rename"]
    _fail_on_dst(monkeypatch, "c.mp4")
    res = rn.apply(rows, j)
    assert len(res.errors) == 1 and "b (2).mp4" in res.errors[0]
    assert (f / "b.mp4").read_bytes() == b"A"
    assert (f / "b (2).mp4").read_bytes() == b"B"
    assert _no_tmp_left(f)
    assert sorted((o.name, n.name) for o, n in res.done) == [("a.mp4", "b.mp4"), ("b.mp4", "b (2).mp4")]
    monkeypatch.undo()
    res = rn.undo_last(j)                     # nhật ký có cả file bị dời: trả đủ cả hai
    assert res.errors == []
    assert (f / "a.mp4").read_bytes() == b"A" and (f / "b.mp4").read_bytes() == b"B"
    assert sorted(p.name for p in f.iterdir()) == ["a.mp4", "b.mp4"]
    assert rn.last_batch(j) is None


def test_undo_phase2_failure_displaced_kept_in_journal(tmp_path, monkeypatch):
    j = tmp_path / "data" / "j.json"
    f = tmp_path / "f"
    a, b = _mk(f, "a.mp4", b"A"), _mk(f, "b.mp4", b"B")
    rows = rn.plan([b, a], rn.RenameRule(), {a, b}, {b: "c", a: "b"})
    assert rn.apply(rows, j).errors == []
    assert (f / "b.mp4").read_bytes() == b"A" and (f / "c.mp4").read_bytes() == b"B"
    _fail_on_dst(monkeypatch, "a.mp4")
    res = rn.undo_last(j)
    assert len(res.errors) == 1
    assert (f / "b.mp4").read_bytes() == b"B" and (f / "b (2).mp4").read_bytes() == b"A"
    assert _no_tmp_left(f)
    lb = rn.last_batch(j)
    assert lb and len(lb["pairs"]) == 1 and lb["pairs"][0][1].endswith("b (2).mp4")
    monkeypatch.undo()
    res = rn.undo_last(j)
    assert res.errors == [] and (f / "a.mp4").read_bytes() == b"A"
    assert sorted(p.name for p in f.iterdir()) == ["a.mp4", "b.mp4"]
    assert rn.last_batch(j) is None


def test_recover_leftovers(tmp_path):
    _mk(tmp_path, "a.mp4.ktls_tmp", b"A")
    _mk(tmp_path, "b.mp4.1.ktls_tmp", b"B")
    _mk(tmp_path, "a.mp4", b"X")
    _mk(tmp_path, "c.mp4", b"C")
    pairs = rn.recover_leftovers(tmp_path)
    assert sorted((t.name, n.name) for t, n in pairs) == [("a.mp4.ktls_tmp", "a (2).mp4"),
                                                         ("b.mp4.1.ktls_tmp", "b.mp4")]
    assert (tmp_path / "a.mp4").read_bytes() == b"X"
    assert (tmp_path / "a (2).mp4").read_bytes() == b"A"
    assert (tmp_path / "b.mp4").read_bytes() == b"B"
    assert _no_tmp_left(tmp_path)
    assert rn.recover_leftovers(tmp_path) == []


def test_apply_skips_missing_and_duplicates(tmp_path):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files))
    files[2].unlink()
    res = rn.apply(rows + rows[:1], tmp_path / "j.json")
    assert res.errors == ["7_fly.mp4 không còn"]
    assert sorted(n.name for _, n in res.done) == ["01_TakeA.mp4", "01_TakeB.mp4", "03_mua.MP4"]
    assert _no_tmp_left(tmp_path)


def test_locked_file_message(tmp_path, monkeypatch):
    files = _base(tmp_path)
    rows = rn.plan(files, rn.RenameRule(), set(files))
    real = os.rename

    def fake(src, dst):
        if Path(src).name == "5_TakeB.mp4":
            raise PermissionError(13, "[WinError 32] The process cannot access the file")
        return real(src, dst)

    monkeypatch.setattr(rn.os, "rename", fake)
    monkeypatch.setattr(rn.time, "sleep", lambda s: None)
    res = rn.apply(rows, tmp_path / "j.json")
    assert res.done == []
    assert "5_TakeB.mp4: file đang mở ở chương trình khác" in res.errors[0]
    assert "WinError" not in res.errors[0]
    assert all(f.exists() for f in files) and _no_tmp_left(tmp_path)


def test_path_too_long(tmp_path):
    a = _mk(tmp_path, "a.mp4")
    n = 260 - len(rn.TMP_SUFFIX) - 4 - len(str(tmp_path)) - 1 - len(".mp4")
    assert 0 < n <= 236
    rows = rn.plan([a], rn.RenameRule(), {a}, {a: "y" * n})
    assert rows[0].status == "invalid" and rows[0].reason == "đường dẫn quá dài"
    rows = rn.plan([a], rn.RenameRule(), {a}, {a: "y" * (n - 1)})
    assert rows[0].status == "rename"


def _long_file(folder: Path, total: int) -> Path:
    """File "aaa….mp4" trong folder, đường dẫn dài đúng `total` ký tự."""
    n = total - len(str(folder)) - 1 - len(".mp4")
    assert 0 < n <= 250
    return _mk(folder, "a" * n + ".mp4")


def test_long_old_path_short_new_invalid(tmp_path):
    a = _long_file(tmp_path, 248)             # tên tạm: 248 + 9 (+4) >= 260
    rows = rn.plan([a], rn.RenameRule(mode="each", template="{số}"), {a})
    assert rows[0].new_name == "01.mp4" and len(str(tmp_path / "01.mp4")) < 100
    assert rows[0].status == "invalid" and rows[0].reason == "đường dẫn quá dài"


def test_short_old_path_long_new_invalid(tmp_path):
    a = _mk(tmp_path, "a.mp4")
    n = 250 - len(str(tmp_path)) - 1 - len(".mp4")
    rows = rn.plan([a], rn.RenameRule(), {a}, {a: "y" * n})
    assert rows[0].status == "invalid" and rows[0].reason == "đường dẫn quá dài"


def test_long_path_keeping_name_is_same(tmp_path):
    a = _long_file(tmp_path, 255)
    rows = rn.plan([a], rn.RenameRule(no_scene="keep"), {a})
    assert rows[0].status == "same"
    assert rn.summary(rows) == (0, 0, 0)


def test_locked_tmp_message_phase2(tmp_path, monkeypatch):
    a = _mk(tmp_path, "a.mp4", b"A")
    rows = rn.plan([a], rn.RenameRule(), {a}, {a: "z"})
    real = os.rename

    def fake(src, dst):
        if Path(src).name.endswith(rn.TMP_SUFFIX):   # bước 2 và cả lúc trả lại đều bị khoá
            raise PermissionError(13, "[WinError 32] locked")
        return real(src, dst)

    monkeypatch.setattr(rn.os, "rename", fake)
    monkeypatch.setattr(rn.time, "sleep", lambda s: None)
    res = rn.apply(rows, tmp_path / "j.json")
    assert len(res.errors) == 1
    msg = res.errors[0]
    assert "a.mp4.ktls_tmp" in msg and "mở lại thư mục để app tự khôi phục" in msg
    assert "tên cũ đã có file khác" not in msg
    monkeypatch.undo()
    assert rn.recover_leftovers(tmp_path)[0][1].name == "a.mp4"
    assert (tmp_path / "a.mp4").read_bytes() == b"A"

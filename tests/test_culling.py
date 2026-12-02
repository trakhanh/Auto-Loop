"""Kiểm lõi Lọc hình (không Qt): thùng rác, hoàn tác, tiến độ, báo cáo, ghi chú."""
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from loopstation.core import culling as cu


def _mk(folder: Path, name: str, data: bytes = b"x") -> Path:
    p = folder / name
    p.write_bytes(data)
    return p


def test_move_and_restore_roundtrip(tmp_path):
    a, b = _mk(tmp_path, "1_a.mp4"), _mk(tmp_path, "2_b.png")
    pairs = cu.move_to_trash(tmp_path, [a, b])
    assert len(pairs) == 2
    assert (tmp_path / ".chonhinh_rac" / "1_a.mp4").exists()
    assert not a.exists() and not b.exists()
    done, errs = cu.restore(pairs)
    assert errs == [] and sorted(done) == sorted([a, b])
    assert a.exists() and b.exists()


def test_move_skips_missing(tmp_path):
    assert cu.move_to_trash(tmp_path, [tmp_path / "none.mp4"]) == []


def test_trash_name_clash(tmp_path):
    (tmp_path / ".chonhinh_rac").mkdir()
    _mk(tmp_path / ".chonhinh_rac", "5_a.mp4")
    pairs = cu.move_to_trash(tmp_path, [_mk(tmp_path, "5_a.mp4")])
    assert pairs[0][1].name == "5_a_1.mp4"
    pairs2 = cu.move_to_trash(tmp_path, [_mk(tmp_path, "5_a.mp4")])
    assert pairs2[0][1].name == "5_a_2.mp4"


def test_locked_file_retries_then_fails(tmp_path, monkeypatch):
    real = os.rename
    n = {"c": 0}

    def flaky(src, dst):
        n["c"] += 1
        if n["c"] <= 3:
            raise PermissionError("locked")
        return real(src, dst)

    monkeypatch.setattr(os, "rename", flaky)
    f = _mk(tmp_path, "1_a.mp4")
    pairs = cu.move_to_trash(tmp_path, [f], retries=10, delay=0)
    assert len(pairs) == 1 and n["c"] == 4

    # luôn khoá: file thứ nhất đã chuyển thì được trả lại
    g, h = _mk(tmp_path, "2_g.mp4"), _mk(tmp_path, "3_h.mp4")
    cu.restore(pairs)

    def lock_h(src, dst):
        if Path(src).name == "3_h.mp4":
            raise PermissionError("locked")
        return real(src, dst)

    monkeypatch.setattr(os, "rename", lock_h)
    with pytest.raises(OSError) as ei:
        cu.move_to_trash(tmp_path, [g, h], retries=3, delay=0)
    assert "3_h.mp4" in str(ei.value)
    assert g.exists() and h.exists()
    assert cu.trash_stats(tmp_path) == (0, 0)


def test_locked_leaves_no_copy_in_trash(tmp_path, monkeypatch):
    def always(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr(os, "rename", always)
    f = _mk(tmp_path, "1_a.mp4")
    with pytest.raises(OSError) as ei:
        cu.move_to_trash(tmp_path, [f], retries=3, delay=0)
    assert "1_a.mp4" in str(ei.value)
    assert f.exists()
    assert list(cu.trash_dir(tmp_path).glob("*")) == []


def test_restore_never_overwrites(tmp_path):
    a = _mk(tmp_path, "1_a.mp4", b"old")
    pairs = cu.move_to_trash(tmp_path, [a])
    _mk(tmp_path, "1_a.mp4", b"new")
    done, errs = cu.restore(pairs)
    assert errs == []
    assert done[0].name == "1_a (2).mp4"
    assert a.read_bytes() == b"new" and done[0].read_bytes() == b"old"


def test_undo_stack_cap():
    st = cu.UndoStack()
    for i in range(55):
        st.push(cu.UndoStep([], {}, i, "skip"))
    assert len(st) == 50
    assert st.pop().scene == 54
    st.clear()
    assert len(st) == 0 and st.pop() is None


def test_trashed_scenes_and_stats(tmp_path):
    assert cu.trash_stats(tmp_path) == (0, 0)
    assert cu.trashed_scenes(tmp_path) == set()
    cu.move_to_trash(tmp_path, [_mk(tmp_path, "2_a.mp4", b"abc"), _mk(tmp_path, "x.png", b"12")])
    assert cu.trash_stats(tmp_path) == (2, 5)
    assert cu.trashed_scenes(tmp_path) == {2}


def test_empty_trash_uses_callback(tmp_path):
    cu.move_to_trash(tmp_path, [_mk(tmp_path, "1_a.mp4"), _mk(tmp_path, "2_b.mp4")])
    seen = []
    n = cu.empty_trash(tmp_path, lambda p: seen.append(p) or True)
    assert n == 2 and len(seen) == 2
    assert cu.trash_dir(tmp_path).is_dir()


def test_empty_trash_failure(tmp_path):
    cu.move_to_trash(tmp_path, [_mk(tmp_path, "1_a.mp4")])
    with pytest.raises(OSError):
        cu.empty_trash(tmp_path, lambda p: False)


def test_progress_roundtrip_and_corrupt(tmp_path):
    assert cu.load_progress(tmp_path) == {}
    cu.save_progress(tmp_path, {5: 3})
    assert json.loads((tmp_path / ".ktls_cull.json").read_text("utf-8")) == {"v": 1, "done": {"5": 3}}
    assert cu.load_progress(tmp_path) == {5: 3}
    (tmp_path / ".ktls_cull.json").write_text("{xx", "utf-8")
    assert cu.load_progress(tmp_path) == {}
    cu.save_progress(tmp_path, {1: 2})
    cu.clear_progress(tmp_path)
    assert not (tmp_path / ".ktls_cull.json").exists()


def test_scene_open():
    assert cu.scene_open(1, None) is False
    assert cu.scene_open(3, None) is True
    assert cu.scene_open(3, 3) is False
    assert cu.scene_open(4, 3) is True


NOW = datetime(2026, 12, 2, 9, 30, 0)


def test_report_text_missing(tmp_path):
    k = _mk(tmp_path, "1_a.mp4", b"x" * 1024)
    cu.move_to_trash(tmp_path, [_mk(tmp_path, "3_c.mp4")])
    t = cu.report_text(tmp_path, [k], list(cu.trash_dir(tmp_path).iterdir()), [2, 4], 4, NOW)
    assert "=" * 60 in t and "KT LOOP STATION" in t
    assert "FILE GIỮ LẠI (1" in t and "FILE ĐÃ LOẠI (1" in t and "MB" in t
    assert "Cảnh số 2, 4" in t and "CẢNH BÁO THIẾU CẢNH" in t
    t2 = cu.report_text(tmp_path, [k], [], [], 3, NOW)
    assert "Đã kiểm tra Cảnh 1–3" in t2
    p = cu.write_report(tmp_path, t)
    assert p.name == "culling_report.txt" and p.read_text("utf-8") == t


def test_export_kept_copies(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    a = _mk(src, "1_a.mp4")
    n, errs = cu.export_kept([a], dst)
    assert (n, errs) == (1, []) and a.exists() and (dst / "1_a.mp4").exists()
    n, errs = cu.export_kept([a], dst)
    assert n == 1 and (dst / "1_a_1.mp4").exists()
    with pytest.raises(ValueError):
        cu.export_kept([a], src)
    afile = _mk(tmp_path, "afile")
    with pytest.raises(ValueError):
        cu.export_kept([a], afile)


def test_notes_compat_and_rename(tmp_path):
    f = tmp_path / ".renderrefine_notes.json"
    f.write_text(json.dumps({"1_a.mp4": "đẹp", "2_b.mp4": "x"}, ensure_ascii=False, indent=2), "utf-8")
    assert cu.load_notes(tmp_path) == {"1_a.mp4": "đẹp", "2_b.mp4": "x"}
    cu.rename_notes(tmp_path, [("1_a.mp4", "9_z.mp4")])
    assert cu.load_notes(tmp_path) == {"9_z.mp4": "đẹp", "2_b.mp4": "x"}
    cu.rename_notes(tmp_path, [("9_z.mp4", "2_b.mp4"), ("2_b.mp4", "9_z.mp4")])  # đổi vòng
    assert cu.load_notes(tmp_path) == {"2_b.mp4": "đẹp", "9_z.mp4": "x"}
    assert "đẹp" in f.read_text("utf-8")  # ensure_ascii=False
    cu.save_notes(tmp_path, {"a": "  ", "b": ""})
    assert not f.exists()
    assert cu.load_notes(tmp_path) == {}


def test_restore_uses_rename_and_retries_when_locked(tmp_path, monkeypatch):
    import shutil
    real = os.rename
    f = _mk(tmp_path, "1_a.mp4", b"data")
    pairs = cu.move_to_trash(tmp_path, [f])
    n = {"c": 0}

    def flaky(src, dst):
        n["c"] += 1
        if n["c"] <= 2:
            raise PermissionError("locked")
        return real(src, dst)

    def no_copy(*_a, **_k):
        raise AssertionError("restore không được chép")

    monkeypatch.setattr(shutil, "move", no_copy)
    monkeypatch.setattr(shutil, "copy2", no_copy)
    monkeypatch.setattr(os, "rename", flaky)
    done, errs = cu.restore(pairs, retries=10, delay=0)
    assert errs == [] and n["c"] == 3
    assert done == [f] and f.read_bytes() == b"data" and cu.trash_stats(tmp_path) == (0, 0)


def test_restore_always_locked_reports_and_keeps_file_in_trash(tmp_path, monkeypatch):
    f = _mk(tmp_path, "1_a.mp4", b"data")
    pairs = cu.move_to_trash(tmp_path, [f])

    def always(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr(os, "rename", always)
    done, errs = cu.restore(pairs, retries=3, delay=0)
    assert done == [] and len(errs) == 1 and "1_a.mp4" in errs[0]
    assert not f.exists()  # không có bản chép dở ở chỗ cũ
    assert pairs[0][1].exists() and pairs[0][1].read_bytes() == b"data"

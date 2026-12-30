"""Chuẩn hoá video với thư mục Google Drive (ổ G:). Không đụng Drive thật: thư mục tên "My Drive" trong máy được app nhận ra
là Google Drive (core/cloud.py), các lỗi của Drive (đang giữ tệp, mất kết nối, ổ C: đầy) được giả lập."""
import os
import shutil
from pathlib import Path

import pytest

from tests.test_normalizer import ROOT, SMALL, by_name, clips, enc, go, put, space, tree  # noqa: F401 — dùng lại fixture

from loopstation.core import ffmpeg_tools as ft
from loopstation.core import normalizer as nz

assert ROOT


@pytest.fixture
def drive(space, monkeypatch):  # noqa: F811
    """Cả nguồn và nhận nằm trên "Drive"; mọi khoảng chờ rút ngắn."""
    _, _, work = space
    top = work.parent / "My Drive"
    src, dst = top / "Video thô", top / "Kho phát live"
    src.mkdir(parents=True)
    monkeypatch.setattr(nz, "DRIVE_PAUSE", 0.01)
    monkeypatch.setattr(nz, "DRIVE_ROOM_EVERY", 0.01)
    return src, dst, work


def phases(events, name):
    out = []
    for e in events:
        if e["type"] == "progress" and e["name"] == name and e.get("phase") not in out[-1:]:
            out.append(e.get("phase"))
    return out


def test_source_is_copied_to_this_computer_first(clips, drive, monkeypatch):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "dung.mp4", "60.mp4>con/Mưa đêm.mp4")
    read, real = [], nz.inspect

    def watch(path, runner):
        read.append(Path(path))
        return real(path, runner)
    monkeypatch.setattr(nz, "inspect", watch)
    total, ev = go(drive)
    assert (total.done, total.failed) == (2, 0) and tree(dst) == ["con/Mưa đêm.mp4", "dung.mp4"]
    assert read and all(work in p.parents for p in read)  # FFmpeg không đọc thẳng trên Drive
    assert phases(ev, "dung.mp4")[0] == "fetch" and phases(ev, "dung.mp4")[-1] == "copy"
    assert phases(ev, "con/Mưa đêm.mp4") == ["fetch", None, "check", "copy"]
    assert (dst / "dung.mp4").read_bytes() == (src / "dung.mp4").read_bytes()
    assert tree(work) == [] and tree(src) == ["con/Mưa đêm.mp4", "dung.mp4"]
    assert go(drive)[0].skipped == 2


def test_local_folders_do_not_fetch(clips, space):  # noqa: F811
    put(clips, space[0], "60.mp4")
    assert "fetch" not in phases(go(space)[1], "60.mp4")


def test_fetch_retries_then_explains(clips, drive, monkeypatch):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "dung.mp4", "60.mp4")
    real, tries = nz._copy, []

    def flaky(a, b, *rest):
        if Path(a).name == "60.mp4":
            tries.append(1)
            if len(tries) != 2:  # lần đầu mạng rớt; lần hai được
                raise OSError(22, "Drive mất kết nối")
        return real(a, b, *rest)
    monkeypatch.setattr(nz, "_copy", flaky)
    assert go(drive)[0].done == 2

    def dead(a, b, *rest):
        raise OSError(22, "Drive mất kết nối")
    shutil.rmtree(dst)
    monkeypatch.setattr(nz, "_copy", dead)
    total, ev = go(drive)
    bad = by_name(ev, "failed")["60.mp4"]
    assert total.failed == 2 and bad["code"] == "DRIVE" and "Google Drive" in bad["message"] and "mất kết nối" in bad["detail"]
    assert tree(work) == [] and tree(dst) == []


def test_short_fetch_is_not_used(clips, drive, monkeypatch):  # noqa: F811
    src, dst, _ = drive
    put(clips, src, "dung.mp4")
    monkeypatch.setattr(nz, "_copy", lambda a, b, *rest: Path(b).write_bytes(b"thieu"))
    _, ev = go(drive)
    assert by_name(ev, "failed")["dung.mp4"]["code"] == "DRIVE" and tree(dst) == []


def test_rename_held_by_drive_is_retried(clips, drive, monkeypatch):  # noqa: F811
    src, dst, _ = drive
    put(clips, src, "60.mp4")
    real, tries = os.rename, []

    def held(a, b):
        if str(a).endswith(nz.WAITING):
            tries.append(1)
            if len(tries) < 12:  # Drive giữ tệp lâu hơn số lần thử của ổ thường
                raise PermissionError(13, "đang được dùng")
        return real(a, b)
    monkeypatch.setattr(nz.os, "rename", held)
    monkeypatch.setattr(nz, "_pause", lambda sec, runner: runner.check())
    total, _ = go(drive)
    assert total.done == 1 and tree(dst) == ["60.mp4"]


def test_upload_failure_keeps_the_finished_video_and_next_run_only_copies(clips, drive, monkeypatch):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "60.mp4>con/a.mp4", "dung.mp4")
    real = nz._copy

    def no_upload(a, b, *rest):
        if dst in Path(b).parents:
            raise OSError(22, "Drive mất kết nối")
        return real(a, b, *rest)
    with monkeypatch.context() as m:
        m.setattr(nz, "_copy", no_upload)
        total, ev = go(drive)
    bad = by_name(ev, "failed")["con/a.mp4"]
    kept = tree(work)
    assert total.failed == 2 and bad["code"] == "DRIVE" and tree(dst) == []
    assert len(kept) == 1 and str(work) in bad["message"]  # video đã nén được giữ; video chép nguyên thì không cần
    monkeypatch.setattr(nz, "command", lambda *a: pytest.fail("không được nén lại"))
    with monkeypatch.context() as m:  # Drive vẫn chưa nhận: video vẫn được giữ, vẫn chỉ rõ chỗ
        m.setattr(nz, "_copy", no_upload)
        _, ev = go(drive)
    assert tree(work) == kept and str(work) in by_name(ev, "failed")["con/a.mp4"]["message"]
    total, ev = go(drive)
    assert total.done == 2 and tree(dst) == ["con/a.mp4", "dung.mp4"] and tree(work) == []
    assert by_name(ev, "done")["con/a.mp4"]["action"] == "encode"
    i = nz.inspect(dst / "con/a.mp4", ft.Runner())
    assert nz.decide(i, SMALL) == ("keep", [])
    assert go(drive)[0].skipped == 2


def test_kept_video_is_not_used_when_source_changed(clips, drive, monkeypatch):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "60.mp4")
    real = nz._copy
    with monkeypatch.context() as m:
        m.setattr(nz, "_copy", lambda a, b, *rest: (_ for _ in ()).throw(OSError(22, "x")) if dst in Path(b).parents
                  else real(a, b, *rest))
        go(drive)
    put(clips, src, "cam.mp4>60.mp4")
    total, ev = go(drive)
    assert total.done == 1 and by_name(ev, "done")["60.mp4"]["action"] == "audio" and tree(work) == []


def test_waits_for_drive_to_free_the_disk(clips, drive, monkeypatch):  # noqa: F811
    src, dst, _ = drive
    put(clips, src, "60.mp4")
    asked = []

    def free(p):
        if "My Drive" not in str(p):
            return 10 ** 12
        asked.append(1)
        return 10 ** 6 * len(asked) if len(asked) < 5 else 10 ** 12  # Drive tải lên xong thì trống dần
    monkeypatch.setattr(nz.ft, "disk_free", free)
    total, ev = go(drive)
    assert total.done == 1 and "room" in phases(ev, "60.mp4") and tree(dst) == ["60.mp4"]


def test_gives_up_waiting_when_disk_never_frees(clips, drive, monkeypatch):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "60.mp4")
    monkeypatch.setattr(nz, "DRIVE_ROOM_LIMIT", 0.1)
    monkeypatch.setattr(nz.ft, "disk_free", lambda p: 10 ** 6 if "My Drive" in str(p) else 10 ** 12)
    _, ev = go(drive)
    bad = by_name(ev, "failed")["60.mp4"]
    assert bad["code"] == "DISK_FULL" and "Google Drive" in bad["message"] and tree(dst) == [] and len(tree(work)) == 1


def test_stop_while_waiting_or_fetching(clips, drive):  # noqa: F811
    src, dst, work = drive
    put(clips, src, "60.mp4")
    runner = ft.Runner()

    def watch(e):
        if e.get("phase") == "fetch":
            runner.cancel()
    with pytest.raises(ft.CancelledError):
        nz.process_folder(src, dst, SMALL, [enc("libx264")], work_root=work, runner=runner, on_event=watch)
    assert tree(dst) == [] and tree(work) == []


def test_drive_turned_off_and_work_folder_on_drive(clips, drive):  # noqa: F811
    src, dst, work = drive
    gone = src.parent.parent / "khong co" / "My Drive" / "a"
    with pytest.raises(nz.VideoError) as e:
        go((gone, dst, work))
    assert e.value.code == "DRIVE" and "Google Drive" in e.value.message
    with pytest.raises(nz.VideoError) as e:
        go((src, dst, src.parent / "tam"))
    assert e.value.code == "DRIVE" and "Chỗ làm tạm" in e.value.message


def test_drive_system_folders_are_not_listed(clips, drive):  # noqa: F811
    src, _, _ = drive
    put(clips, src, "dung.mp4", "dung.mp4>.shortcut-targets-by-id/x/b.mp4", "dung.mp4>.Trash/c.mp4")
    assert nz.list_videos(src) == ["dung.mp4"]

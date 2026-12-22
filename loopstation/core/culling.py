"""Lõi Lọc hình: thùng rác, hoàn tác, tiến độ, báo cáo, ghi chú. Không dùng Qt.

Giữ tương thích file với ChonHinh: .chonhinh_rac, .renderrefine_notes.json, culling_report.txt.
Không xoá hẳn file nào: "loại" là chuyển vào thư mục rác con.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from loopstation.core import scenes

TRASH_DIR = ".chonhinh_rac"
NOTES_FILE = ".renderrefine_notes.json"
PROGRESS_FILE = ".ktls_cull.json"
TRASH_NOTES_FILE = ".ktls_trash_notes.json"  # ghi chú của file đang trong rác; để ngoài thùng rác cho ChonHinh khỏi đếm
REPORT_FILE = "culling_report.txt"
ORPHAN_SUFFIX = " (file không còn)"  # ghi chú không còn file: giữ chữ dưới tên này, không gắn nhầm vào file khác


# ---------------------------------------------------------------- ghi file an toàn, nhận ra file

def write_atomic(path: Path, text: str, retries: int = 5, delay: float = 0.1) -> None:
    """Ghi ra file tạm rồi thay file cũ: app tắt giữa chừng thì file cũ còn nguyên."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(max(1, retries)):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # phần mềm khác vừa mở file: thử lại vài lần
                if attempt >= retries - 1:
                    raise
                time.sleep(delay)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def stamp(path) -> tuple[int, int, int] | None:
    """(cỡ, giờ sửa, số hiệu file trên ổ) để biết một tên có còn là đúng file cũ không; None khi không đọc được."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns, st.st_ino


def same_file(a, b) -> bool:
    """Hai dấu stamp() của cùng một file. File sửa tại chỗ giữ số hiệu, file đổi tên giữ cỡ + giờ sửa."""
    return bool(a and b) and (a[:2] == b[:2] or (a[2] != 0 and a[2] == b[2]))


def find_file(mark, files) -> Path | None:
    """File trong `files` mang dấu `mark` (đã đổi tên ở đâu đó); không chắc chắn là file nào thì None."""
    if not mark:
        return None
    marks = {Path(f): stamp(f) for f in files}
    for pick in (lambda m: m == mark, lambda m: m is not None and m[:2] == mark[:2]):
        hits = [f for f, m in marks.items() if pick(m)]
        if len(hits) == 1:
            return hits[0]
    return None


def trash_dir(folder) -> Path:
    return Path(folder) / TRASH_DIR


def _unique(dest_dir: Path, name: str, pattern: str = "{stem}_{n}{ext}") -> Path:
    """Đường dẫn chưa tồn tại trong dest_dir; trùng thì thêm hậu tố theo pattern."""
    p = dest_dir / name
    if not p.exists():
        return p
    stem, ext = Path(name).stem, Path(name).suffix
    n = 1
    while True:
        cand = dest_dir / pattern.format(stem=stem, n=n, ext=ext)
        if not cand.exists():
            return cand
        n += 1


# ---------------------------------------------------------------- thùng rác

def move_to_trash(folder: Path, files: list[Path], retries: int = 10,
                  delay: float = 0.1) -> list[tuple[Path, Path]]:
    """Chuyển file vào thư mục rác. Trả [(chỗ cũ, chỗ mới)].

    Windows có thể còn giữ file (trình phát) nên thử lại khi PermissionError.
    Nếu vẫn lỗi thì trả lại những file đã chuyển của lượt này rồi ném OSError nói tên file.
    """
    tdir = trash_dir(folder)
    done: list[tuple[Path, Path]] = []
    for f in files:
        f = Path(f)
        if not f.exists():
            continue
        tdir.mkdir(exist_ok=True)
        dest = _unique(tdir, f.name)
        last: OSError | None = None
        for attempt in range(max(1, retries)):
            try:
                os.rename(f, dest)  # cùng ổ, nguyên tử, không chép; Windows không ghi đè
                last = None
                break
            except PermissionError as e:
                last = e
                if attempt < retries - 1:
                    time.sleep(delay)
            except OSError as e:
                last = e
                break
        if last is not None:
            _, rerrs = restore(done)
            msg = f"Không chuyển được {f.name} vào thùng rác: {last}"
            if rerrs:
                msg += " | Không trả lại được: " + "; ".join(rerrs)
            raise OSError(msg) from last
        done.append((f, dest))
    return done


def restore(pairs, retries: int = 10, delay: float = 0.1) -> tuple[list[Path], list[str]]:
    """Trả file về chỗ cũ. Chỗ cũ đã có file thì đặt "tên (2).ext". Trả (đã trả, lỗi).

    os.rename (cùng ổ, không chép), thử lại khi PermissionError như move_to_trash; không bao giờ chép rồi xoá."""
    ok: list[Path] = []
    errs: list[str] = []
    for orig, trashed in pairs:
        orig, trashed = Path(orig), Path(trashed)
        try:
            if not trashed.exists():
                errs.append(f"{trashed.name}: không còn trong thùng rác")
                continue
            orig.parent.mkdir(parents=True, exist_ok=True)
            dest = orig
            if orig.exists():
                n = 2  # bản thứ hai: "tên (2).ext"
                while (orig.parent / f"{orig.stem} ({n}){orig.suffix}").exists():
                    n += 1
                dest = orig.parent / f"{orig.stem} ({n}){orig.suffix}"
            for attempt in range(max(1, retries)):
                try:
                    os.rename(trashed, dest)  # Windows không ghi đè
                    break
                except PermissionError:
                    if attempt >= retries - 1:
                        raise
                    time.sleep(delay)
            ok.append(dest)
        except OSError as e:
            errs.append(f"{trashed.name}: {e}")
    return ok, errs


@dataclass
class UndoStep:
    pairs: list[tuple[Path, Path]] = field(default_factory=list)
    notes: dict[str, str] = field(default_factory=dict)
    scene: int | None = None
    kind: str = "trash"  # "trash" (loại ở thẻ Lọc) | "review" (chuyển ở thẻ Xem lại) | "keep" | "skip"


class UndoStack:
    def __init__(self, max_steps: int = 50):
        self._max = max_steps
        self._steps: list[UndoStep] = []

    def push(self, step: UndoStep) -> None:
        self._steps.append(step)
        if len(self._steps) > self._max:
            del self._steps[0:len(self._steps) - self._max]

    def pop(self) -> UndoStep | None:
        return self._steps.pop() if self._steps else None

    def clear(self) -> None:
        self._steps.clear()

    def __len__(self) -> int:
        return len(self._steps)


def trash_files(folder) -> list[Path]:
    """Ảnh / video trong thùng rác. File khác (Thumbs.db, ghi chú…) không phải file app loại: không đếm, không đụng."""
    t = trash_dir(folder)
    try:
        return [p for p in t.iterdir() if not p.name.startswith(".") and scenes.is_media(p) and p.is_file()]
    except OSError:
        return []


def trash_stats(folder) -> tuple[int, int]:
    """(số file, tổng byte) trong thùng rác."""
    files = trash_files(folder)
    total = 0
    for p in files:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return len(files), total


def trashed_scenes(folder) -> set[int]:
    out: set[int] = set()
    for p in trash_files(folder):
        n = scenes.scene_of(p.name)
        if n is not None:
            out.add(n)
    return out


def empty_trash(folder, to_os_trash: Callable[[Path], bool]) -> int:
    """Đưa từng ảnh / video trong thùng rác qua to_os_trash (Thùng rác Windows). Trả số file đã đưa."""
    n = 0
    for p in sorted(trash_files(folder)):
        if not to_os_trash(p):
            raise OSError(f"Không đưa được {p.name} vào Thùng rác của Windows")
        n += 1
    return n


# ---------------------------------------------------------------- tiến độ

# Dấu "đã xong" của một cảnh: tên các bản lúc đánh dấu, hoặc chỉ số bản (file của bản app cũ).

def _name_key(name) -> str:
    return unicodedata.normalize("NFC", str(name)).casefold()


def load_progress(folder) -> dict[int, int | list[str]]:
    try:
        data = json.loads((Path(folder) / PROGRESS_FILE).read_text(encoding="utf-8-sig"))
        out: dict[int, int | list[str]] = {int(k): int(v) for k, v in dict(data["done"]).items()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    files = data.get("files")
    for k, v in (files.items() if isinstance(files, dict) else ()):
        if str(k).isdigit() and int(k) in out and isinstance(v, list):
            out[int(k)] = [str(x) for x in v]
    return out


def save_progress(folder, done: dict[int, int | list[str]]) -> None:
    """"done" vẫn là số bản như trước (bản app cũ đọc được), "files" thêm tên các bản."""
    payload = {"v": 1, "done": {str(k): v if isinstance(v, int) else len(v) for k, v in done.items()}}
    files = {str(k): list(v) for k, v in done.items() if not isinstance(v, int)}
    if files:
        payload["files"] = files
    write_atomic(Path(folder) / PROGRESS_FILE, json.dumps(payload, ensure_ascii=False))


def name_marks(done: dict[int, int | list[str]], groups: dict[int, list[Path]]) -> dict[int, int | list[str]]:
    """Dấu cũ chỉ có số bản, cảnh vẫn đúng số bản đó: ghi luôn tên các bản, từ nay thay bản mới là biết."""
    return {n: [p.name for p in groups[n]] if isinstance(m, int) and 0 < m == len(groups.get(n, [])) else m
            for n, m in done.items()}


def clear_progress(folder) -> None:
    try:
        (Path(folder) / PROGRESS_FILE).unlink()
    except OSError:
        pass


def scene_open(n_files: int, mark: int | None) -> bool:
    """Cảnh còn cần chọn: nhiều hơn 1 bản, và chưa đánh dấu hoặc có thêm bản mới."""
    return n_files > 1 and (mark is None or n_files > mark)


def needs_pick(files: list[Path], mark: int | list[str] | None) -> bool:
    """Như scene_open nhưng nhớ tên: bản mới thay bản cũ, cùng số lượng, vẫn là cảnh cần chọn."""
    if mark is None or isinstance(mark, int):
        return scene_open(len(files), mark)
    known = {_name_key(n) for n in mark}
    return len(files) > 1 and any(_name_key(Path(p).name) not in known for p in files)


# ---------------------------------------------------------------- báo cáo / xuất

def _mb(p: Path) -> float:
    try:
        return p.stat().st_size / (1024 * 1024)
    except OSError:
        return 0.0


def report_text(folder, kept: list[Path], trashed: list[Path], missing: list[int],
                expected: int, now: datetime) -> str:
    lines = ["=" * 60,
             "📋 BÁO CÁO KẾT QUẢ CHỌN LỌC MEDIA - KT LOOP STATION",
             f"📁 Thư mục: {folder}",
             f"📅 Thời gian: {now.strftime('%Y-%m-%d %H:%M:%S')}",
             "=" * 60, ""]
    lines.append(f"✅ FILE GIỮ LẠI ({len(kept)} file):")
    lines.append("-" * 40)
    for p in kept:
        lines.append(f"  ✓ {Path(p).name} ({_mb(Path(p)):.2f} MB)")
    lines.append("")
    if trashed:
        lines.append(f"🗑️ FILE ĐÃ LOẠI ({len(trashed)} file):")
        lines.append("-" * 40)
        for p in sorted(trashed, key=lambda q: q.name):
            lines.append(f"  ✗ {Path(p).name} ({_mb(Path(p)):.2f} MB)")
        lines.append("")
    if missing:
        lines.append("⚠️ CẢNH BÁO THIẾU CẢNH (so với kịch bản / số cảnh dự kiến):")
        lines.append("   Cảnh số " + ", ".join(str(n) for n in missing))
    elif expected > 0:
        lines.append(f"✅ Đã kiểm tra Cảnh 1–{expected}: không thiếu cảnh nào.")
    return "\n".join(lines)


def write_report(folder, text: str) -> Path:
    p = Path(folder) / REPORT_FILE
    p.write_text(text, encoding="utf-8")
    return p


def export_kept(files: list[Path], dest: Path) -> tuple[int, list[str]]:
    """Chép (copy2) file giữ lại sang thư mục khác; trùng tên thì thêm _1, _2."""
    dest = Path(dest)
    if dest.exists() and not dest.is_dir():
        raise ValueError("Thư mục đích là một file, không phải thư mục")
    for f in files:
        if Path(f).parent.resolve() == dest.resolve():
            raise ValueError("Thư mục đích trùng thư mục nguồn")
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    errs: list[str] = []
    for f in files:
        f = Path(f)
        try:
            shutil.copy2(f, _unique(dest, f.name))
            n += 1
        except OSError as e:
            errs.append(f"{f.name}: {e}")
    return n, errs


# ---------------------------------------------------------------- ghi chú

def read_notes(folder) -> dict[str, str]:
    """{tên file: ghi chú}; chưa có file thì {}. File có mà không đọc được: OSError (đang bị giữ…) hoặc ValueError
    (sai cú pháp) — khác hẳn với chưa có ghi chú."""
    try:
        text = (Path(folder) / NOTES_FILE).read_text(encoding="utf-8-sig")  # Notepad có thể thêm BOM
    except FileNotFoundError:
        return {}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("không phải bảng ghi chú")
    return {str(k): str(v) for k, v in data.items()}


def load_notes(folder) -> dict[str, str]:
    """Như read_notes nhưng không đọc được thì {} — chỉ để hiện. save_notes tự lo phần không đè mất file đó."""
    try:
        return read_notes(folder)
    except (OSError, ValueError):
        return {}


def save_notes(folder, notes: dict[str, str]) -> Path | None:
    """Ghi ghi chú. File đang có mà sai cú pháp thì cất sang tên khác trước, trả đường dẫn bản cất để báo người dùng;
    file đang có mà không mở được thì OSError, không ghi gì."""
    clean = {k: v for k, v in notes.items() if v and v.strip()}
    path = Path(folder) / NOTES_FILE
    backup = None
    try:
        read_notes(folder)
    except ValueError:
        if not clean:
            return None  # không có gì để ghi: để nguyên file hỏng cho người dùng tự sửa
        backup = _unique(path.parent, f"{path.stem}_hong_{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
        os.rename(path, backup)
    if not clean:
        path.unlink(missing_ok=True)
        return None
    write_atomic(path, json.dumps(clean, ensure_ascii=False, indent=2))
    return backup


def orphan_key(name: str, notes: dict[str, str]) -> str:
    """Tên khoá chưa dùng để giữ ghi chú của file `name` không còn."""
    key, n = name + ORPHAN_SUFFIX, 2
    while key in notes:
        key, n = f"{name}{ORPHAN_SUFFIX} {n}", n + 1
    return key


def move_notes(notes: dict[str, str], pairs: list[tuple[str, str]]) -> tuple[dict[str, str], list[str]]:
    """Ghi chú sau khi đổi tên `pairs` (đổi vòng an toàn). Tên mới đang có ghi chú của một file đã mất thì ghi chú đó
    sang khoá riêng, không gắn vào file vừa đổi. Trả (ghi chú mới, các tên có ghi chú mồ côi)."""
    out = dict(notes)
    olds, news = {o for o, _ in pairs}, {n for _, n in pairs}
    moved = {o: out.pop(o) for o in olds if o in out}
    orphans = []
    for new in sorted(news - olds):
        if new in out:
            out[orphan_key(new, out)] = out.pop(new)
            orphans.append(new)
    for old, new in pairs:
        if old in moved:
            out[new] = moved[old]
    for old in olds - news:  # hoàn tác: tên trống trở lại thì ghi chú mồ côi về chỗ cũ
        if old not in out and old + ORPHAN_SUFFIX in out:
            out[old] = out.pop(old + ORPHAN_SUFFIX)
    return out, orphans


def rename_notes(folder, pairs: list[tuple[str, str]]) -> list[str]:
    """Đổi khoá ghi chú theo basename. Trả các tên có ghi chú mồ côi được giữ riêng. Không đọc được file ghi chú thì ném
    lỗi, không ghi gì."""
    notes = read_notes(folder)
    out, orphans = move_notes(notes, pairs)
    if out != notes:
        save_notes(folder, out)
    return orphans


# ---------------------------------------------------------------- ghi chú của file trong rác

def _load_trash_notes(folder) -> dict[str, dict]:
    try:
        data = json.loads((Path(folder) / TRASH_NOTES_FILE).read_text(encoding="utf-8-sig"))["notes"]
        return {str(k): v for k, v in data.items() if isinstance(v, dict) and v.get("note")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _save_trash_notes(folder, notes: dict[str, dict]) -> None:
    path = Path(folder) / TRASH_NOTES_FILE
    if notes:
        write_atomic(path, json.dumps({"v": 1, "notes": notes}, ensure_ascii=False, indent=2))
    else:
        path.unlink(missing_ok=True)


def keep_trash_notes(folder, pairs, notes: dict[str, str]) -> None:
    """Nhớ ghi chú của các file vừa vào rác [(chỗ cũ, chỗ mới)], để còn lại sau khi đóng app."""
    kept = _load_trash_notes(folder)
    before = dict(kept)
    for orig, trashed in pairs:
        orig, trashed = Path(orig), Path(trashed)
        kept.pop(trashed.name, None)  # của file trước đây cùng tên trong rác
        mark = stamp(trashed)
        if notes.get(orig.name) and mark:
            kept[trashed.name] = {"name": orig.name, "note": notes[orig.name], "size": mark[0], "mtime": mark[1]}
    if kept != before:
        _save_trash_notes(folder, kept)


def drop_trash_notes(folder, names) -> None:
    kept = _load_trash_notes(folder)
    left = {k: v for k, v in kept.items() if k not in set(names)}
    if left != kept:
        _save_trash_notes(folder, left)


def claim_trash_notes(folder) -> list[str]:
    """File được lấy ra khỏi rác bằng tay (Explorer): trả ghi chú về theo file. Chỉ nhận đúng file đó (cùng cỡ, cùng giờ
    sửa) và file chưa có ghi chú khác. Trả tên các file vừa được trả ghi chú."""
    kept = _load_trash_notes(folder)
    if not kept:
        return []
    folder = Path(folder)
    back: dict[str, str] = {}
    used = []
    for tname, item in kept.items():
        if (trash_dir(folder) / tname).exists():
            continue
        for name in dict.fromkeys((str(item.get("name")), tname)):
            mark = stamp(folder / name)
            if mark and mark[:2] == (item.get("size"), item.get("mtime")):
                back[name] = str(item["note"])
                used.append(tname)
                break
    if not back:
        return []
    try:
        notes = read_notes(folder)
        new = {k: v for k, v in back.items() if not notes.get(k, "").strip()}
        if new:
            save_notes(folder, {**notes, **new})
        drop_trash_notes(folder, used)
    except (OSError, ValueError):
        return []  # lần quét sau thử lại
    return sorted(new)

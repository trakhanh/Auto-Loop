"""Lõi Lọc hình: thùng rác, hoàn tác, tiến độ, báo cáo, ghi chú. Không dùng Qt.

Giữ tương thích file với ChonHinh: .chonhinh_rac, .renderrefine_notes.json, culling_report.txt.
Không xoá hẳn file nào: "loại" là chuyển vào thư mục rác con.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from loopstation.core import scenes

TRASH_DIR = ".chonhinh_rac"
NOTES_FILE = ".renderrefine_notes.json"
PROGRESS_FILE = ".ktls_cull.json"
REPORT_FILE = "culling_report.txt"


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


def _trash_files(folder) -> list[Path]:
    t = trash_dir(folder)
    try:
        return [p for p in t.iterdir() if p.is_file()]
    except OSError:
        return []


def trash_stats(folder) -> tuple[int, int]:
    """(số file, tổng byte) trong thùng rác."""
    files = _trash_files(folder)
    total = 0
    for p in files:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return len(files), total


def trashed_scenes(folder) -> set[int]:
    out: set[int] = set()
    for p in _trash_files(folder):
        n = scenes.scene_of(p.name)
        if n is not None:
            out.add(n)
    return out


def empty_trash(folder, to_os_trash: Callable[[Path], bool]) -> int:
    """Đưa từng mục trong thùng rác qua to_os_trash (Thùng rác Windows). Trả số mục đã đưa."""
    t = trash_dir(folder)
    if not t.is_dir():
        return 0
    n = 0
    for p in sorted(t.iterdir()):
        if not to_os_trash(p):
            raise OSError(f"Không đưa được {p.name} vào Thùng rác của Windows")
        n += 1
    t.mkdir(exist_ok=True)
    return n


# ---------------------------------------------------------------- tiến độ

def load_progress(folder) -> dict[int, int]:
    try:
        data = json.loads((Path(folder) / PROGRESS_FILE).read_text(encoding="utf-8"))
        return {int(k): int(v) for k, v in dict(data["done"]).items()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def save_progress(folder, done: dict[int, int]) -> None:
    payload = {"v": 1, "done": {str(k): v for k, v in done.items()}}
    (Path(folder) / PROGRESS_FILE).write_text(json.dumps(payload), encoding="utf-8")


def clear_progress(folder) -> None:
    try:
        (Path(folder) / PROGRESS_FILE).unlink()
    except OSError:
        pass


def scene_open(n_files: int, mark: int | None) -> bool:
    """Cảnh còn cần chọn: nhiều hơn 1 bản, và chưa đánh dấu hoặc có thêm bản mới."""
    return n_files > 1 and (mark is None or n_files > mark)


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

def load_notes(folder) -> dict[str, str]:
    try:
        data = json.loads((Path(folder) / NOTES_FILE).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in dict(data).items()}
    except (OSError, ValueError, TypeError):
        return {}


def save_notes(folder, notes: dict[str, str]) -> None:
    clean = {k: v for k, v in notes.items() if v and v.strip()}
    path = Path(folder) / NOTES_FILE
    if not clean:
        try:
            path.unlink()
        except OSError:
            pass
        return
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def rename_notes(folder, pairs: list[tuple[str, str]]) -> None:
    """Đổi khoá ghi chú theo basename (đổi vòng an toàn: đọc hết khoá cũ rồi mới ghi)."""
    notes = load_notes(folder)
    moved = {old: notes.pop(old) for old, _ in pairs if old in notes}
    if not moved:
        return
    for old, new in pairs:
        if old in moved:
            notes[new] = moved[old]
    save_notes(folder, notes)

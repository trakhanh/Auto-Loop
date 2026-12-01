"""Lõi Đổi tên hàng loạt: tính tên mới, đổi hai bước, nhật ký hoàn tác lưu đĩa. Không dùng Qt.

An toàn dữ liệu trước hết:
- không ghi đè file nào: đích đã có thì thêm " (2)", " (3)"…;
- đổi hai bước (sang tên tạm ".ktls_tmp" rồi mới sang tên cuối) nên đổi vòng a → b, b → a không mất file;
- lỗi giữa chừng thì trả file về tên cũ, không để sót tên tạm.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from loopstation.core import culling, ffmpeg_tools
from loopstation.core.scenes import split_scene

VARS = {"{số}", "{n}", "{đuôi cũ}", "{tên cũ}"}
TMP_SUFFIX = ".ktls_tmp"
JOURNAL_NAME = "rename_journal.json"
JOURNAL_MAX = 20
CONFLICT_REASON = "trùng tên, sẽ thêm (2)"

_VAR_RE = re.compile(r"\{[^{}]*\}")
_BAD_CHARS = set('\\/:*?"<>|')
_RESERVED = {"CON", "PRN", "AUX", "NUL",
             *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


@dataclass
class RenameRule:
    mode: str = "scene"            # "scene" | "each"
    template: str = "{số}_{đuôi cũ}"
    start: int = 1
    digits: int = 2
    no_scene: str = "number"       # "number" | "keep"


@dataclass
class Row:
    path: Path
    new_name: str                  # gồm đuôi file
    status: str                    # "same" | "rename" | "conflict" | "invalid" | "off"
    reason: str = ""


@dataclass
class RenameResult:
    done: list[tuple[Path, Path]]
    errors: list[str]


# ---------------------------------------------------------------- mẫu tên

def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def template_error(template: str) -> str:
    """"" khi mẫu dùng được; không thì câu báo lỗi."""
    t = _nfc(template)
    for var in _VAR_RE.findall(t):
        if var not in VARS:
            return f"Không hiểu {var}"
    if "{số}" not in t and "{n}" not in t:
        return "Mẫu cần có {số}"
    return ""


def _fill(template: str, number: int, digits: int, stem: str) -> str:
    _, tail = split_scene(stem)
    num = str(number).zfill(max(1, int(digits)))
    out = (_nfc(template).replace("{số}", num).replace("{n}", num)
           .replace("{đuôi cũ}", tail).replace("{tên cũ}", stem))
    out = re.sub(r"_{2,}", "_", out)
    return out.strip("_- ")


def name_error(stem: str) -> str:
    """Lý do tên (không đuôi file) không dùng được trên Windows; "" khi được."""
    if not stem or not stem.strip():
        return "tên trống"
    bad = sorted({c for c in stem if c in _BAD_CHARS or ord(c) < 32})
    if bad:
        shown = " ".join(c if ord(c) >= 32 else "ký tự điều khiển" for c in bad)
        return f"có ký tự không dùng được: {shown}"
    if stem.endswith(".") or stem.endswith(" "):
        return "tên không được kết thúc bằng dấu chấm hoặc dấu cách"
    if stem.split(".")[0].strip().upper() in _RESERVED:
        return "tên dành riêng của Windows"
    return ""


# ---------------------------------------------------------------- tính tên mới

def _folder_key(p: Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _numbers(paths: list[Path], rule: RenameRule, enabled) -> dict[int, int | None]:
    """{chỉ số trong paths: số mới} cho file được bật; None = giữ tên (không số cảnh, "keep")."""
    out: dict[int, int | None] = {}
    on = [(i, p) for i, p in enumerate(paths) if p in enabled]
    n = int(rule.start)
    if rule.mode == "each":
        for i, _ in on:
            out[i] = n
            n += 1
        return out
    scene_of = {i: split_scene(p.stem)[0] for i, p in on}
    scenes = sorted({s for s in scene_of.values() if s is not None})
    mapping = {s: n + k for k, s in enumerate(scenes)}
    n += len(scenes)
    for i, _ in on:
        s = scene_of[i]
        if s is not None:
            out[i] = mapping[s]
        elif rule.no_scene == "number":
            out[i] = n
            n += 1
        else:
            out[i] = None
    return out


def _existing_names(folder: Path) -> set[str]:
    try:
        return {_nfc(e.name).casefold() for e in os.scandir(folder)}
    except OSError:
        return set()


def _length_error(p: Path, new: str) -> str:
    """Giới hạn độ dài khi đổi tên. Tên tạm bước 1 dựng từ tên CŨ ("<cũ>.ktls_tmp[.N]"), bước 2 là tên mới
    (có thể thêm " (2)"), nên tính đường dẫn dài hơn trong hai đường dẫn, cộng phần tạm và phần " (2)"."""
    if len(new) > 240:  # chừa chỗ cho ".ktls_tmp" và " (2)" dưới giới hạn 255 của một tên
        return "tên quá dài"
    if max(len(str(p.parent / new)), len(str(p))) + len(TMP_SUFFIX) + 4 >= 260:
        return "đường dẫn quá dài"  # MAX_PATH của Windows
    return ""


def plan(files: list[Path], rule: RenameRule, enabled: set[Path],
         overrides: dict[Path, str] | None = None) -> list[Row]:
    """Tên mới cho từng file, theo thứ tự `files`. Đánh số và kiểm trùng theo từng thư mục."""
    overrides = overrides or {}
    files = [Path(f) for f in files]
    enabled = {Path(p) for p in enabled}
    overrides = {Path(k): v for k, v in overrides.items()}
    terr = template_error(rule.template)

    groups: dict[str, list[int]] = {}
    for i, p in enumerate(files):
        groups.setdefault(_folder_key(p.parent), []).append(i)

    rows: list[Row | None] = [None] * len(files)
    for idxs in groups.values():
        paths = [files[i] for i in idxs]
        # file gõ tay tên không chiếm số (như bỏ tick): cảnh mà mọi file tick đều gõ tay thì không chiếm số
        nums = _numbers(paths, rule, {p for p in enabled if p not in overrides})
        for k, p in enumerate(paths):
            gi = idxs[k]
            if p not in enabled:
                rows[gi] = Row(p, p.name, "off")
                continue
            if p in overrides:
                stem, err = overrides[p], ""
            elif nums.get(k) is None:
                stem, err = p.stem, ""
            elif terr:
                stem, err = p.stem, terr
            else:
                stem, err = _fill(rule.template, nums[k], rule.digits, p.stem), ""
            err = err or name_error(stem)
            new = stem + p.suffix
            if not err and new != p.name:
                err = _length_error(p, new)
            if err:
                rows[gi] = Row(p, new, "invalid", err)
            elif new == p.name:
                rows[gi] = Row(p, new, "same")
            else:
                rows[gi] = Row(p, new, "rename")

        # Kiểm trùng: tên đang đứng yên (file ngoài lượt, dòng off / same / invalid) giữ chỗ trước,
        # rồi các dòng đổi lần lượt giành tên; dòng đến sau thì "conflict" (khi chạy sẽ thêm " (2)").
        folder = paths[0].parent
        batch = {_nfc(p.name).casefold() for p in paths}
        taken = {n for n in _existing_names(folder) if n not in batch}
        for gi in idxs:
            r = rows[gi]
            if r.status in ("off", "same", "invalid"):
                taken.add(_nfc(r.path.name).casefold())
        for gi in idxs:
            r = rows[gi]
            if r.status != "rename":
                continue
            key = _nfc(r.new_name).casefold()
            if key in taken:
                r.status, r.reason = "conflict", CONFLICT_REASON
            else:
                taken.add(key)
    return [r for r in rows if r is not None]


def summary(rows) -> tuple[int, int, int]:
    """(sẽ đổi, trùng, lỗi). "Sẽ đổi" tính cả dòng trùng (chạy sẽ thêm " (2)")."""
    rename = sum(1 for r in rows if r.status == "rename")
    conflict = sum(1 for r in rows if r.status == "conflict")
    invalid = sum(1 for r in rows if r.status == "invalid")
    return rename + conflict, conflict, invalid


# ---------------------------------------------------------------- đổi hai bước

def _rename(src: Path, dst: Path, retries: int = 5, delay: float = 0.1) -> None:
    """os.rename cùng thư mục (không chép). Windows không ghi đè; vẫn kiểm trước cho chắc.
    PermissionError (file đang bị giữ) thì thử lại vài lần."""
    for attempt in range(max(1, retries)):
        if dst.exists() and _nfc(dst.name).casefold() != _nfc(src.name).casefold():
            raise FileExistsError(f"{dst.name} đã có")
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            if attempt >= retries - 1:
                raise
            time.sleep(delay)


def _tmp_for(src: Path) -> Path:
    cand = src.with_name(src.name + TMP_SUFFIX)
    k = 1
    while cand.exists():
        cand = src.with_name(f"{src.name}.{k}{TMP_SUFFIX}")
        k += 1
    return cand


def _free_target(folder: Path, name: str) -> Path:
    dest = folder / name
    if not dest.exists():
        return dest
    stem, ext = Path(name).stem, Path(name).suffix
    n = 2
    while (folder / f"{stem} ({n}){ext}").exists():
        n += 1
    return folder / f"{stem} ({n}){ext}"


def _why(name: str, e: OSError) -> str:
    """Câu báo lỗi dễ hiểu; file đang bị giữ thì không đưa nguyên văn WinError."""
    if isinstance(e, PermissionError):
        return f"{name}: file đang mở ở chương trình khác"
    return f"{name}: {e}"


def _put_back(tmp: Path, orig: Path) -> Path:
    """Trả file tạm về tên cũ; tên cũ đã bị chiếm thì sang "tên (2)". Không được thì để nguyên tên tạm."""
    try:
        _rename(tmp, orig)
        return orig
    except OSError:
        pass
    try:
        dest = _free_target(orig.parent, orig.name)
        _rename(tmp, dest)
        return dest
    except OSError:
        return tmp


def _where(cur: Path, tmp: Path) -> str:
    """Nói đúng file đang nằm ở đâu sau khi không về được tên cũ."""
    if cur == tmp:
        return f"Không trả lại được, file đang tên {cur.name} — mở lại thư mục để app tự khôi phục"
    return f"tên cũ đã có file khác nên file đang tên {cur.name}"


def _two_phase(moves: list[tuple[Path, str]]) -> tuple[list[tuple[Path, Path]], list[str],
                                                        list[tuple[Path, Path, str]], bool]:
    """Đổi (file, tên mới) theo hai bước.

    Trả (đã đổi [(cũ, mới)], lỗi, các file không đổi được [(cũ, chỗ đang nằm, tên mới định đặt)],
    hỏng ở bước 1?). "Chỗ đang nằm" thường là tên cũ; tên cũ đã bị chiếm thì là "tên (2)", tệ nhất là
    tên tạm — file không bao giờ mất, và người gọi ghi nhật ký những file bị dời chỗ.
    Bước 1 hỏng: mọi file đã sang tên tạm được trả về, không đổi file nào.
    Bước 2 hỏng một file: file đó được trả về, các file khác vẫn xong.
    """
    errors: list[str] = []
    staged: list[tuple[Path, Path, str]] = []
    for k, (src, new_name) in enumerate(moves):
        try:
            if not src.exists():
                raise FileNotFoundError("không còn")
            tmp = _tmp_for(src)
            _rename(src, tmp)
            staged.append((src, tmp, new_name))
        except OSError as e:
            errors.append(f"Không đổi được {_why(src.name, e)}. Chưa đổi file nào.")
            failed: list[tuple[Path, Path, str]] = []
            for orig, tmp, nn in reversed(staged):
                cur = _put_back(tmp, orig)
                if cur != orig:
                    errors.append(f"{orig.name}: " + _where(cur, tmp))
                failed.append((orig, cur, nn))
            failed.reverse()
            failed.extend((s, s, nn) for s, nn in moves[k:])
            return [], errors, failed, True

    done: list[tuple[Path, Path]] = []
    failed = []
    for orig, tmp, new_name in staged:
        try:
            dest = _free_target(orig.parent, new_name)
            _rename(tmp, dest)
            done.append((orig, dest))
        except OSError as e:
            msg = f"Không đổi được {_why(orig.name, e)} (định đặt {new_name})"
            cur = _put_back(tmp, orig)
            if cur != orig:
                msg += "; " + _where(cur, tmp)
            errors.append(msg)
            failed.append((orig, cur, new_name))
    return done, errors, failed, False


def recover_leftovers(folder: Path) -> list[tuple[Path, Path]]:
    """Trả các file "*.ktls_tmp" còn sót (app tắt giữa hai bước) về tên cũ, không ghi đè. Trả [(tạm, mới)]."""
    folder = Path(folder)
    out: list[tuple[Path, Path]] = []
    try:
        entries = [Path(e.path) for e in os.scandir(folder)
                   if e.name.endswith(TMP_SUFFIX) and e.is_file()]
    except OSError:
        return out
    for tmp in sorted(entries, key=lambda p: p.name.lower()):
        base = tmp.name[:-len(TMP_SUFFIX)]
        m = re.match(r"^(.+)\.\d+$", base)  # dạng có số đếm "a.mp4.1.ktls_tmp"
        if m and Path(m.group(1)).suffix:
            base = m.group(1)
        if not base:
            continue
        try:
            dest = _free_target(folder, base)
            _rename(tmp, dest)
            out.append((tmp, dest))
        except OSError:
            continue
    return out


def _after_rename(done: list[tuple[Path, Path]], errors: list[str]) -> None:
    """Ghi chú theo tên mới; tiến độ lọc của thư mục bị xoá (số cảnh đã đổi)."""
    by_folder: dict[str, tuple[Path, list[tuple[str, str]]]] = {}
    for old, new in done:
        key = _folder_key(new.parent)
        by_folder.setdefault(key, (new.parent, []))[1].append((old.name, new.name))
    for folder, pairs in by_folder.values():
        try:
            culling.rename_notes(folder, pairs)
        except OSError as e:
            errors.append(f"Không cập nhật được ghi chú ở {folder.name}: {e}")
        if (folder / culling.PROGRESS_FILE).exists():
            culling.clear_progress(folder)


# ---------------------------------------------------------------- nhật ký

def journal_path() -> Path:
    return ffmpeg_tools.data_dir() / JOURNAL_NAME


def _load_journal(journal: Path) -> list[dict]:
    try:
        data = json.loads(Path(journal).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [b for b in data if isinstance(b, dict) and isinstance(b.get("pairs"), list)]


def _save_journal(journal: Path, batches: list[dict]) -> None:
    journal = Path(journal)
    journal.parent.mkdir(parents=True, exist_ok=True)
    tmp = journal.with_name(journal.name + ".tmp")
    tmp.write_text(json.dumps(batches[:JOURNAL_MAX], ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, journal)


def last_batch(journal: Path) -> dict | None:
    """Lượt đổi mới nhất {time, pairs} (để ghi "lần trước đổi N file lúc HH:MM"), hoặc None."""
    batches = _load_journal(journal)
    return batches[0] if batches else None


def _record(journal: Path, pairs: list[tuple[Path, Path]], errors: list[str]) -> None:
    try:
        batches = _load_journal(journal)
        batches.insert(0, {"time": datetime.now().isoformat(timespec="seconds"),
                           "pairs": [[str(o), str(n)] for o, n in pairs]})
        _save_journal(journal, batches)
    except OSError as e:
        errors.append(f"Không ghi được nhật ký hoàn tác: {e}")


def apply(rows, journal: Path) -> RenameResult:
    """Đổi các dòng "rename" / "conflict" theo hai bước, ghi nhật ký hoàn tác.

    File không còn lúc chạy thì bỏ qua và báo "<tên> không còn"; file trùng trong danh sách chỉ đổi một lần.
    `done` gồm mọi file đã dời chỗ (cả file hỏng mà không về được tên cũ), và tất cả đều vào nhật ký.
    """
    errors: list[str] = []
    moves: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for r in rows:
        if r.status not in ("rename", "conflict"):
            continue
        p = Path(r.path)
        key = _folder_key(p)
        if key in seen:
            continue
        seen.add(key)
        if not p.exists():
            errors.append(f"{p.name} không còn")
            continue
        moves.append((p, r.new_name))
    if not moves:
        return RenameResult([], errors)
    done, errs, failed, _ = _two_phase(moves)
    errors.extend(errs)
    moved = done + [(o, c) for o, c, _ in failed if c != o]
    if moved:
        _record(journal, moved, errors)
        _after_rename(moved, errors)
    return RenameResult(moved, errors)


def undo_last(journal: Path) -> RenameResult:
    """Đổi ngược lượt mới nhất (hai bước). File không còn thì bỏ qua và báo; tên cũ bị chiếm thì " (2)".

    Xong thì bỏ lượt khỏi nhật ký; file chưa trả được (lỗi) thì còn lại trong lượt để hoàn tác lần sau.
    """
    batches = _load_journal(journal)
    if not batches:
        return RenameResult([], ["Chưa có lượt đổi tên nào để hoàn tác"])
    batch = batches[0]
    errors: list[str] = []
    moves: list[tuple[Path, str]] = []
    for pair in batch["pairs"]:
        try:
            old, new = Path(pair[0]), Path(pair[1])
        except (TypeError, IndexError):
            continue
        if not new.exists():
            errors.append(f"{new.name} không còn")
            continue
        moves.append((new, old.name))
    done, errs, failed, _ = _two_phase(moves) if moves else ([], [], [], False)
    errors.extend(errs)
    keep = [[str(cur.parent / old_name), str(cur)] for _, cur, old_name in failed]
    if keep:
        batches[0] = {"time": batch.get("time", ""), "pairs": keep}
    else:
        batches.pop(0)
    try:
        _save_journal(journal, batches)
    except OSError as e:
        errors.append(f"Không ghi được nhật ký hoàn tác: {e}")
    moved = done + [(o, c) for o, c, _ in failed if c != o]
    if moved:
        _after_rename(moved, errors)
    return RenameResult(moved, errors)

"""Lõi Đổi tên hàng loạt: tính tên mới, đổi hai bước, nhật ký hoàn tác lưu đĩa. Không dùng Qt.

An toàn dữ liệu trước hết:
- không ghi đè file nào: đích đã có thì thêm " (2)", " (3)"…;
- đổi hai bước (sang tên tạm ".ktls_tmp" rồi mới sang tên cuối) nên đổi vòng a → b, b → a không mất file;
- lỗi giữa chừng thì trả file về tên cũ, không để sót tên tạm;
- ghi lượt sắp đổi vào nhật ký trước khi đụng file: app tắt ngang thì lần mở thư mục sau trả cả lượt về như cũ.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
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
    notes: list[str] = field(default_factory=list)  # điều cần nói thêm, không phải lỗi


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


def _free_target(folder: Path, name: str, taken=()) -> Path:
    """Chỗ trống cho `name`, thêm " (2)", " (3)"… khi đã có file. `taken`: khoá của các chỗ đã hứa cho file khác."""
    stem, ext = Path(name).stem, Path(name).suffix
    dest, n = folder / name, 2
    while dest.exists() or _folder_key(dest) in taken:
        dest, n = folder / f"{stem} ({n}){ext}", n + 1
    return dest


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


def _entry(moves: list[tuple[Path, str]], kind: str) -> dict:
    """Mục nhật ký cho lượt sắp đổi, ghi trước khi đụng file. Không có "pairs" nên bản app cũ bỏ qua mục này.

    plan: [tên cũ, tên tạm, tên mới, cỡ, giờ sửa]; stage 1 = đang sang tên tạm, 2 = đang sang tên mới, 3 = đang trả về
    (1 và 3: file ở tên tạm, không thì ở tên cũ). notes / progress: ghi chú + tiến độ lọc của từng thư mục lúc chưa đổi.
    """
    plan, folders = [], {}
    for src, new_name in moves:
        mark = culling.stamp(src) or (0, 0, 0)
        plan.append([str(src), str(_tmp_for(src)), str(src.parent / new_name), mark[0], mark[1]])
        folders.setdefault(_folder_key(src.parent), src.parent)
    notes, progress = {}, {}
    for key, folder in folders.items():
        try:
            notes[key] = culling.read_notes(folder)
        except (OSError, ValueError):
            pass
        try:
            progress[key] = (folder / culling.PROGRESS_FILE).read_text(encoding="utf-8")
        except (OSError, ValueError):
            pass
    return {"time": datetime.now().isoformat(timespec="seconds"), "kind": kind, "stage": 1, "plan": plan,
            "notes": notes, "progress": progress}


def _unstage(staged, rest, errors: list[str]) -> list[tuple[Path, Path, str]]:
    """Bỏ cả lượt ở bước 1: trả các file đã sang tên tạm về tên cũ."""
    failed: list[tuple[Path, Path, str]] = []
    for orig, tmp, new_name in reversed(staged):
        cur = _put_back(tmp, orig)
        if cur != orig:
            errors.append(f"{orig.name}: " + _where(cur, tmp))
        failed.append((orig, cur, new_name))
    failed.reverse()
    failed.extend((s, s, nn) for s, nn in rest)
    return failed


def _two_phase(moves: list[tuple[Path, str]], entry: dict, save) -> tuple[list[tuple[Path, Path]], list[str],
                                                                          list[tuple[Path, Path, str]]]:
    """Đổi (file, tên mới) theo hai bước; `entry` là mục nhật ký của lượt, `save()` ghi nó xuống đĩa.

    Trả (đã đổi [(cũ, mới)], lỗi, các file không đổi được [(cũ, chỗ đang nằm, tên mới định đặt)]).
    "Chỗ đang nằm" thường là tên cũ; tên cũ đã bị chiếm thì là "tên (2)", tệ nhất là tên tạm — file không bao giờ mất,
    và người gọi ghi nhật ký những file bị dời chỗ.
    Bước 1 hỏng: mọi file đã sang tên tạm được trả về, không đổi file nào.
    Bước 2 hỏng một file: file đó được trả về, các file khác vẫn xong.
    """
    errors: list[str] = []
    staged: list[tuple[Path, Path, str]] = []
    plan = entry["plan"]
    for k, (src, new_name) in enumerate(moves):
        try:
            if not src.exists():
                raise FileNotFoundError("không còn")
            tmp = Path(plan[k][1])
            _rename(src, tmp)
            staged.append((src, tmp, new_name))
        except OSError as e:
            errors.append(f"Không đổi được {_why(src.name, e)}. Chưa đổi file nào.")
            return [], errors, _unstage(staged, moves[k:], errors)

    taken: set[str] = set()
    for item, (orig, _tmp, new_name) in zip(plan, staged):
        dest = _free_target(orig.parent, new_name, taken)
        taken.add(_folder_key(dest))
        item[2] = str(dest)
    entry["stage"] = 2
    try:
        save()  # từ đây app tắt ngang thì biết file nào đang ở tên mới
    except OSError as e:
        errors.append(f"Không ghi được nhật ký hoàn tác: {e}. Chưa đổi file nào.")
        return [], errors, _unstage(staged, [], errors)

    done: list[tuple[Path, Path]] = []
    failed: list[tuple[Path, Path, str]] = []
    for item, (orig, tmp, new_name) in zip(plan, staged):
        try:
            dest = Path(item[2])
            if dest.exists():  # vừa có file khác chiếm chỗ
                dest = _free_target(orig.parent, new_name, taken)
            _rename(tmp, dest)
            done.append((orig, dest))
        except OSError as e:
            msg = f"Không đổi được {_why(orig.name, e)} (định đặt {new_name})"
            cur = _put_back(tmp, orig)
            if cur != orig:
                msg += "; " + _where(cur, tmp)
            errors.append(msg)
            failed.append((orig, cur, new_name))
    return done, errors, failed


# ---------------------------------------------------------------- khôi phục sau khi app tắt ngang

def _roll_back(part: dict, folder: Path, save, errors: list[str]) -> list[tuple[Path, Path]]:
    """Trả các file của một lượt đổi bị ngắt (đã tách riêng thư mục `folder`) về tên cũ, kèm ghi chú và tiến độ lọc.

    File chưa trả được thì còn lại trong part["plan"]. Bị ngắt lần nữa ở đây thì lần sau làm tiếp được.
    """
    try:
        save()
    except OSError as e:
        errors.append(f"Không ghi được nhật ký hoàn tác: {e}. Chưa khôi phục được file ở {folder.name}")
        return []
    came: dict[Path, Path] = {}  # tên tạm → chỗ nằm lúc bắt đầu
    if part["stage"] == 2:
        # các file đã mang tên mới sang lại tên tạm trước: tên mới của file này có thể là tên cũ của file kia
        for old, tmp, new, size, mtime in part["plan"]:
            old, tmp, new = Path(old), Path(tmp), Path(new)
            if tmp.exists():
                continue
            if (culling.stamp(new) or ())[:2] != (size, mtime):  # không phải file của lượt này: không đụng
                if (culling.stamp(old) or ())[:2] != (size, mtime):
                    errors.append(f"{new.name}: không còn, hoặc đã là file khác — để nguyên")
                continue
            try:
                _rename(new, tmp)
                came[tmp] = new
            except OSError as e:
                errors.append(f"Chưa khôi phục được {_why(new.name, e)}. Đóng chương trình đó rồi mở lại thư mục")
                for t, n in came.items():
                    _put_back(t, n)
                return []
        part["stage"] = 3
        try:
            save()
        except OSError:
            pass  # vẫn trả tiếp; nếu lại bị ngắt thì cỡ + giờ sửa cho biết file nào là file nào
    out: list[tuple[Path, Path]] = []
    left, shifted = [], []
    for item in part["plan"]:
        old, tmp = Path(item[0]), Path(item[1])
        if not tmp.exists():
            continue
        cur = _put_back(tmp, old)
        if cur == tmp:
            errors.append(f"{old.name}: " + _where(cur, tmp))
            left.append(item)
            continue
        out.append((came.get(tmp, tmp), cur))
        if cur != old:
            shifted.append((old, cur))
    _restore_side_files(part, folder, errors)
    if shifted:
        try:
            culling.rename_notes(folder, [(o.name, c.name) for o, c in shifted])
        except (OSError, ValueError) as e:
            errors.append(f"Không cập nhật được ghi chú ở {folder.name}: {e}")
    part["plan"], part["notes"], part["progress"] = left, {}, {}
    return out


def _restore_side_files(part: dict, folder: Path, errors: list[str]) -> None:
    """Ghi chú và tiến độ lọc về như trước lượt đổi. Chỉ đụng ghi chú của các file trong lượt, và chỉ khi ghi chú đã kịp
    đổi theo tên mới (không đè chữ người dùng vừa sửa)."""
    key = _folder_key(folder)
    before = part.get("notes", {}).get(key)
    if isinstance(before, dict):
        pairs = [(Path(o).name, Path(n).name) for o, _t, n, *_ in part["plan"]]
        after, _ = culling.move_notes(before, pairs)
        touched = {k for k in {*before, *after} if before.get(k) != after.get(k)}
        try:
            now = culling.read_notes(folder)
            if touched and all(now.get(k) == after.get(k) for k in touched):
                culling.save_notes(folder, {k: v for k, v in now.items() if k not in touched}
                                   | {k: before[k] for k in touched if k in before})
        except (OSError, ValueError) as e:
            errors.append(f"Không trả lại được ghi chú ở {folder.name}: {e}")
    text = part.get("progress", {}).get(key)
    path = folder / culling.PROGRESS_FILE
    if isinstance(text, str) and not path.exists():
        try:
            culling.write_atomic(path, text)
        except OSError:
            pass  # chỉ phải lọc lại từ đầu


def _roll_back_pending(journal: Path, folder: Path | None, errors: list[str]) -> list[tuple[Path, Path]]:
    """Trả các lượt đổi bị ngắt về tên cũ: trong `folder`, hoặc mọi thư mục đang mở được khi None."""
    batches = _load_journal(journal)
    out: list[tuple[Path, Path]] = []
    for entry in [b for b in batches if "plan" in b]:
        dirs = {_folder_key(Path(it[0]).parent): Path(it[0]).parent for it in entry["plan"]}
        for key, d in dirs.items():
            if (folder is not None and key != _folder_key(folder)) or not d.is_dir():
                continue
            # mỗi thư mục một mục riêng: thư mục khác của lượt này có thể chưa mở được
            part = {**entry, "plan": [it for it in entry["plan"] if _folder_key(Path(it[0]).parent) == key]}
            entry["plan"] = [it for it in entry["plan"] if _folder_key(Path(it[0]).parent) != key]
            at = next(i for i, b in enumerate(batches) if b is entry)
            batches[at:at + 1] = [part, entry] if entry["plan"] else [part]
            back = _roll_back(part, d, lambda: _save_journal(journal, batches), errors)
            out += back
            if not part["plan"]:
                batches[:] = [b for b in batches if b is not part]
            try:
                _save_journal(journal, batches)
            except OSError as e:
                errors.append(f"Không ghi được nhật ký hoàn tác: {e}")
    return out


def recover(folder: Path, journal: Path | None = None) -> RenameResult:
    """Mở lại thư mục sau khi app tắt ngang lúc đang đổi tên: trả cả lượt về như trước (file, ghi chú, tiến độ lọc), rồi
    trả các file ".ktls_tmp" còn sót khác về tên cũ. Không ghi đè. `done` = [(chỗ đang nằm, chỗ mới)]."""
    folder = Path(folder)
    journal = Path(journal) if journal is not None else journal_path()
    res = RenameResult([], [])
    res.done += _roll_back_pending(journal, folder, res.errors)
    if res.done:
        res.notes.append(f"Lần đổi tên trước bị ngắt giữa chừng — đã trả {len(res.done)} file về tên trước đó")
    waiting = {_folder_key(Path(it[1])) for b in _load_journal(journal) for it in b.get("plan", ())}
    loose = _sweep(folder, waiting)
    if loose:
        _follow_leftovers(journal, folder, loose, res.errors)
        res.done += loose
    return res


def recover_leftovers(folder: Path) -> list[tuple[Path, Path]]:
    """Như recover(), chỉ trả [(chỗ đang nằm, chỗ mới)]."""
    return recover(folder).done


def _sweep(folder: Path, skip: set[str]) -> list[tuple[Path, Path]]:
    """Trả các file "*.ktls_tmp" về tên cũ, không ghi đè; bỏ qua các tên trong `skip`. Trả [(tạm, mới)]."""
    out: list[tuple[Path, Path]] = []
    try:
        entries = [Path(e.path) for e in os.scandir(folder)
                   if e.name.endswith(TMP_SUFFIX) and e.is_file() and _folder_key(Path(e.path)) not in skip]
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


def _follow_leftovers(journal: Path, folder: Path, loose: list[tuple[Path, Path]], errors: list[str]) -> None:
    """File từng kẹt tên tạm đã có tên lại: ghi chú và nhật ký hoàn tác đang ghi tên tạm thì theo tên mới."""
    try:
        have = culling.read_notes(folder)
        pairs = [(t.name, d.name) for t, d in loose if t.name in have]
        if pairs:
            culling.rename_notes(folder, pairs)
    except (OSError, ValueError) as e:
        errors.append(f"Không cập nhật được ghi chú ở {folder.name}: {e}")
    batches = _load_journal(journal)
    where = {_folder_key(t): d for t, d in loose}
    changed = False
    for b in batches:
        for pair in b.get("pairs", ()):
            try:
                dest = where.get(_folder_key(Path(pair[1])))
            except (TypeError, IndexError):
                continue
            if dest is not None:
                pair[1], changed = str(dest), True
        if "pairs" in b and changed:
            b["pairs"] = [p for p in b["pairs"] if len(p) < 2 or p[0] != p[1]]
    if changed:
        try:
            _save_journal(journal, [b for b in batches if "plan" in b or b["pairs"]])
        except OSError as e:
            errors.append(f"Không ghi được nhật ký hoàn tác: {e}")


def _after_rename(done: list[tuple[Path, Path]], res: RenameResult) -> None:
    """Ghi chú theo tên mới; tiến độ lọc của thư mục bị xoá (số cảnh đã đổi)."""
    by_folder: dict[str, tuple[Path, list[tuple[str, str]]]] = {}
    for old, new in done:
        key = _folder_key(new.parent)
        by_folder.setdefault(key, (new.parent, []))[1].append((old.name, new.name))
    for folder, pairs in by_folder.values():
        try:
            for name in culling.rename_notes(folder, pairs):
                res.notes.append(f"Ghi chú cũ của {name} (file đó không còn) được giữ riêng dưới tên "
                                 f"“{name}{culling.ORPHAN_SUFFIX}”, không gắn vào file vừa đổi tên")
        except ValueError as e:
            res.errors.append(f"File ghi chú ở {folder.name} không đọc được ({e}) — để nguyên, ghi chú chưa theo tên "
                              "mới")
        except OSError as e:
            res.errors.append(f"Không cập nhật được ghi chú ở {folder.name}: {e}")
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
    return [b for b in data if isinstance(b, dict) and (_plan_ok(b) if "plan" in b
                                                        else isinstance(b.get("pairs"), list))]


def _plan_ok(b: dict) -> bool:
    """Mục đang dở (app tắt ngang) đọc được."""
    return (isinstance(b["plan"], list) and b.get("stage") in (1, 2, 3)
            and all(isinstance(b.get(k, {}), dict) for k in ("notes", "progress"))
            and all(isinstance(it, list) and len(it) == 5 and all(isinstance(x, str) for x in it[:3])
                    for it in b["plan"]))


def _save_journal(journal: Path, batches: list[dict]) -> None:
    journal = Path(journal)
    journal.parent.mkdir(parents=True, exist_ok=True)
    keep, n = [], 0
    for b in batches:
        n += "pairs" in b
        if "plan" in b or n <= JOURNAL_MAX:  # mục đang dở không bao giờ bị cắt bớt
            keep.append(b)
    culling.write_atomic(journal, json.dumps(keep, ensure_ascii=False, indent=2))


def _batch_dirs(batch: dict) -> list[Path]:
    """Các thư mục đang giữ file của một lượt."""
    out: dict[str, Path] = {}
    for pair in batch.get("plan") or batch.get("pairs") or []:
        try:
            d = Path(pair[1]).parent
        except (TypeError, IndexError):
            continue
        out.setdefault(_folder_key(d), d)
    return list(out.values())


def _undo_index(batches: list[dict]) -> int | None:
    """Lượt sẽ hoàn tác: mới nhất, còn ít nhất một thư mục mở được (ổ đã rút thì để dành, không chặn các lượt trước).
    Không lượt nào mở được thì là lượt mới nhất."""
    picks = [i for i, b in enumerate(batches) if b.get("kind") != "undo"]
    roots: dict[str, bool] = {}

    def ok(d: Path) -> bool:
        if d.anchor not in roots:  # ổ không còn thì khỏi hỏi từng thư mục
            roots[d.anchor] = os.path.isdir(d.anchor)
        return roots[d.anchor] and d.is_dir()

    return next((i for i in picks if any(ok(d) for d in _batch_dirs(batches[i]))), picks[0] if picks else None)


def last_batch(journal: Path) -> dict | None:
    """Lượt mà undo_last sẽ hoàn tác {time, pairs} (để ghi "lần trước đổi N file lúc HH:MM"), hoặc None."""
    batches = _load_journal(journal)
    i = _undo_index(batches)
    if i is None:
        return None
    b = batches[i]
    return b if "pairs" in b else {"time": b.get("time", ""), "pairs": [[it[0], it[2]] for it in b["plan"]]}


def _finish(journal: Path, batches: list[dict], res: RenameResult) -> None:
    """Đổi xong: nhật ký bỏ mục đang dở (đã thay trong `batches`)."""
    try:
        _save_journal(journal, batches)
    except OSError as e:
        res.errors.append(f"Không ghi được nhật ký hoàn tác: {e}. Lần mở thư mục sau app có thể trả các file này về "
                          "tên trước đó")


def apply(rows, journal: Path) -> RenameResult:
    """Đổi các dòng "rename" / "conflict" theo hai bước, ghi nhật ký hoàn tác.

    File không còn lúc chạy thì bỏ qua và báo "<tên> không còn"; file trùng trong danh sách chỉ đổi một lần.
    `done` gồm mọi file đã dời chỗ (cả file hỏng mà không về được tên cũ), và tất cả đều vào nhật ký.
    Lượt sắp đổi được ghi vào nhật ký trước; không ghi được thì không đổi file nào (sẽ không hoàn tác được).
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
    res = RenameResult([], errors)
    batches = _load_journal(journal)
    entry = _entry(moves, "rename")
    batches.insert(0, entry)

    def save() -> None:
        _save_journal(journal, batches)

    try:
        save()
    except OSError as e:
        errors.append(f"Không ghi được nhật ký hoàn tác: {e}. Chưa đổi file nào.")
        return res
    done, errs, failed = _two_phase(moves, entry, save)
    errors.extend(errs)
    res.done = done + [(o, c) for o, c, _ in failed if c != o]
    if res.done:
        _after_rename(res.done, res)
        batches[0] = {"time": entry["time"], "pairs": [[str(o), str(n)] for o, n in res.done]}
    else:
        batches.pop(0)
    _finish(journal, batches, res)
    return res


def undo_last(journal: Path) -> RenameResult:
    """Đổi ngược lượt mới nhất (hai bước). File không còn thì bỏ qua và báo; tên cũ bị chiếm thì " (2)".

    Xong thì bỏ lượt khỏi nhật ký; file chưa trả được (đang mở ở chỗ khác, thư mục không mở được) thì còn lại trong lượt
    để hoàn tác lần sau. Lượt bị ngắt giữa chừng thì trả về như lúc chưa đổi.
    """
    batches = _load_journal(journal)
    idx = _undo_index(batches)
    if idx is None:
        return RenameResult([], ["Chưa có lượt đổi tên nào để hoàn tác"])
    res = RenameResult([], [])
    errors = res.errors
    pending = "plan" in batches[idx]
    if any("plan" in b for b in batches):
        dirs = _batch_dirs(batches[idx])
        res.done = _roll_back_pending(journal, None, errors)
        if pending:
            errors += [_away(d) for d in dirs if not d.is_dir()]
            if not res.done and not errors:
                errors.append("Lần đổi tên này bị ngắt trước khi đổi file nào — không có gì để trả")
        if pending or errors:
            return res
        batches = _load_journal(journal)
        idx = _undo_index(batches)
        if idx is None:
            return res
    batch = batches[idx]
    moves: list[tuple[Path, str]] = []
    keep: list[list[str]] = []
    away: dict[str, Path] = {}
    for pair in batch["pairs"]:
        try:
            old, new = Path(pair[0]), Path(pair[1])
        except (TypeError, IndexError):
            continue
        if new.exists():
            moves.append((new, old.name))
        elif new.parent.is_dir():
            errors.append(f"{new.name} không còn")
        else:  # ổ đĩa rút ra, thư mục đổi tên…: để dành
            keep.append([str(old), str(new)])
            away[_folder_key(new.parent)] = new.parent
    errors += [_away(d) for d in away.values()]
    entry = _entry(moves, "undo") if moves else None

    def save() -> None:
        _save_journal(journal, batches if entry is None else [entry, *batches])

    failed: list[tuple[Path, Path, str]] = []
    if entry is not None:
        try:
            save()
        except OSError as e:
            errors.append(f"Không ghi được nhật ký hoàn tác: {e}. Chưa trả file nào.")
            return res
        done, errs, failed = _two_phase(moves, entry, save)
        errors.extend(errs)
        moved = done + [(o, c) for o, c, _ in failed if c != o]
        if moved:
            _after_rename(moved, res)
            then = dict(moved)  # file vừa được khôi phục ở trên rồi đổi tiếp: từ chỗ đầu tới chỗ cuối
            res.done = [(o, then.pop(c, c)) for o, c in res.done] + list(then.items())
    keep = [[str(cur.parent / old_name), str(cur)] for _, cur, old_name in failed] + keep
    if keep:
        batches[idx] = {"time": batch.get("time", ""), "pairs": keep}
    else:
        batches.pop(idx)
    _finish(journal, batches, res)
    return res


def _away(folder: Path) -> str:
    return (f"Không mở được thư mục “{folder.name or folder}” (ổ đĩa rút ra, hoặc thư mục đã đổi tên) — lượt đổi tên "
            "còn giữ, mở được lại thì hoàn tác lần nữa")

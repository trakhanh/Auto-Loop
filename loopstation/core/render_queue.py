"""Hàng đợi xuất: nhiều dự án chạy lần lượt (ví dụ để chạy qua đêm), lưu lại khi đóng app."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .project import Project

STATUS_LABELS = {"pending": "Đang chờ", "running": "Đang chạy", "done": "Xong", "error": "Lỗi",
                 "cancelled": "Đã huỷ"}
KIND_LABELS = {"video": "Video", "audio": "Nhạc"}


@dataclass(eq=False)  # so sánh theo đối tượng, không theo nội dung
class QueueItem:
    project: Project
    output: str
    kind: str = "video"  # video | audio
    status: str = "pending"
    message: str = ""
    summary: str = ""  # "Tập 33 · tình huống 1 → 10 · 39 dòng · dài 1:05:00" (tính lúc thêm, hiện ở hàng đợi)
    seconds: float = 0.0  # độ dài file sẽ xuất — ước tính giờ xong của hàng đợi

    @property
    def finished(self) -> bool:
        return self.status in ("done", "error", "cancelled")

    def to_dict(self) -> dict:
        return {"project": self.project.to_dict(None), "output": self.output, "kind": self.kind,
                "status": self.status, "message": self.message, "summary": self.summary, "seconds": self.seconds}

    @classmethod
    def from_dict(cls, d: dict) -> "QueueItem":
        status = d.get("status", "pending")
        if status == "running":  # app bị tắt giữa chừng → chạy lại
            status = "pending"
        return cls(project=Project.from_dict(d["project"], None), output=d["output"],
                   kind=d.get("kind", "video"), status=status, message=d.get("message", ""),
                   summary=d.get("summary", ""), seconds=float(d.get("seconds", 0.0) or 0.0))


def eta_text(sec: float) -> str:
    """"~4 phút", "~1 giờ 20 phút" — ước tính, làm tròn cho dễ đọc."""
    m = max(1, int(round(sec / 60)))
    return f"~{m} phút" if m < 60 else f"~{m // 60} giờ" + (f" {m % 60} phút" if m % 60 else "")


def fmt_len(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def describe(project: Project, kind: str = "video", total: float = 0.0) -> str:
    """Tóm tắt một mục hàng đợi để biết bên trong có gì, không cần mở ra:
    "Tập 33 · tình huống 1 → 10 · 39 dòng · dài 1:05:00", "12 dòng · dài 3:00:00", "Nhạc · 8 bài · dài 1:00:00"."""
    from . import table_preset as tp
    parts: list[str] = []
    if kind == "audio":
        parts.append(f"Nhạc · {sum(1 for t in project.music.tracks if t.enabled)} bài")
    else:
        clips = [c for c in project.video.clips if c.enabled]
        paths = [c.path for c in clips]
        eps = tp.episodes(paths)
        if eps:
            parts.append("Tập " + ", ".join(map(str, eps)))
        stts = sorted({n for n in map(tp.stt_of, paths) if n is not None})
        if len(stts) > 1:
            parts.append(f"tình huống {stts[0]} → {stts[-1]}")
        parts.append(f"{len(clips)} dòng")
        k = lead_opener(project)
        if k is not None:
            parts.append(f"mở đầu {Path(project.video.clips[k].path).stem}")
        if project.video.order == "shuffle":
            parts.append(f"số mầm {project.video.seed}")  # các bản trộn cùng bảng clip: biết bản nào khác bản nào
    if total > 0:
        parts.append(f"dài {fmt_len(total)}")
    return " · ".join(parts)


def signature(project: Project, kind: str = "video") -> tuple:
    """Nội dung chính của một mục (để báo khi lỡ thêm cùng một video hai lần). Trộn ngẫu nhiên: số mầm khác là bản
    khác (Trộn bản mới), nên số mầm nằm trong chữ ký."""
    if kind == "audio":
        return ("audio", tuple(t.path.lower() for t in project.music.tracks if t.enabled))
    v = project.video
    clips = [c for c in v.clips if c.enabled]
    rand = v.order == "shuffle" or any(c.plays_mode == "random" for c in clips)
    return ("video", tuple((c.path.lower(), c.plays_mode, c.count, c.min, c.max, c.play_seconds, c.pinned)
                           for c in clips), v.intro.lower(), v.outro.lower(), (v.order, v.seed) if rand else None)


DEFAULT_NAME = "Bản trộn"


def next_name(name: str, taken: set[str], default: str = DEFAULT_NAME) -> str:
    """Tên gợi ý cho mục hàng đợi: `name` (đã làm sạch) nếu chưa dùng; trùng thì tăng số cuối ("Tập 9" → "Tập 10",
    "Bản trộn" → "Bản trộn 2"); trống → "<default> 1". `taken`: các tên đã dùng (chữ thường, không đuôi)."""
    import re
    from .render import clean_filename
    name = clean_filename(name)
    if not name:
        name = f"{default} 1"
    if name.lower() not in taken:
        return name
    m = re.match(r"^(.*?)(\d+)$", name)
    base, n = (m.group(1), int(m.group(2)) + 1) if m else (name + " ", 2)
    while f"{base}{n}".lower() in taken:
        n += 1
    return f"{base}{n}"


def remix(project: Project, seed: int, name: str) -> Project:
    """Bản trộn mới: cùng bảng clip (cả clip ghim) và mọi cài đặt, chỉ khác số mầm (video, và nhạc nếu nhạc đang
    xáo) và tên file. Không đụng dự án gốc."""
    import copy
    p = copy.deepcopy(project)
    p.video.seed = seed
    if p.music.order != "list":
        p.music.seed = seed
    p.export.filename = name
    return p


def play_order(project: Project) -> list[tuple[int, int]]:
    """Thứ tự phát lượt đầu [(chỉ số clip, số lần)…] — đúng như khi xuất (cùng số mầm, clip ghim), không cần đọc file.
    Để chi tiết mục hàng đợi cho thấy các bản trộn khác nhau ra sao (thứ tự dòng trong bảng thì bản nào cũng giống)."""
    import random
    from .planner import resolve_round
    v = project.video
    return resolve_round(v.clips, v.order, random.Random(v.seed))


def openers(project: Project) -> list[int]:
    """Chỉ số các clip mở đầu (đang bật), theo thứ tự đánh dấu A, B, C… — không theo dòng, vì mỗi bản đổi chỗ dòng."""
    clips = project.video.clips
    return sorted((i for i, c in enumerate(clips) if c.enabled and c.opener > 0), key=lambda i: (clips[i].opener, i))


def first_slot(project: Project) -> int | None:
    """Dòng bật đầu tiên — chỗ của clip mở đầu."""
    return next((i for i, c in enumerate(project.video.clips) if c.enabled), None)


def lead_opener(project: Project) -> int | None:
    """Clip mở đầu đang đứng đầu (đã ghim ở dòng bật đầu tiên), hoặc None."""
    f = first_slot(project)
    if f is None:
        return None
    c = project.video.clips[f]
    return f if c.opener > 0 and c.pinned else None


def next_opener(project: Project) -> int | None:
    """Clip mở đầu cho bản kế tiếp: sau clip đang đứng đầu theo thứ tự đánh dấu (quay vòng); chưa có thì clip A."""
    ops = openers(project)
    if not ops:
        return None
    cur = lead_opener(project)
    return ops[(ops.index(cur) + 1) % len(ops)] if cur in ops else ops[0]


def with_opener(project: Project, k: int) -> tuple[Project, str]:
    """Bản sao có clip `k` đứng đầu: đổi chỗ với dòng bật đầu tiên rồi ghim (trộn ngẫu nhiên vẫn đứng đầu); các
    clip ghim khác giữ chỗ. Clip bị đổi ra khỏi dòng đầu thôi ghim — nếu đó là clip anh tự ghim, trả về lời báo."""
    import copy
    p = copy.deepcopy(project)
    clips = p.video.clips
    f = first_slot(p)
    note = ""
    if f is None or not 0 <= k < len(clips):
        return p, note
    if f != k:
        old = clips[f]
        if old.pinned and old.opener <= 0:
            note = f"“{Path(old.path).stem}” đang ghim ở đầu — clip mở đầu thay chỗ đó"
        old.pinned = False
        clips[f], clips[k] = clips[k], old
    clips[f].pinned = True
    return p, note


def renamed_output(output: str, new_stem: str, own_folder: bool) -> str:
    """Đổi tên file đích của một mục; "mỗi video một thư mục" thì đổi cả tên thư mục riêng."""
    from .render import clean_filename
    p = Path(output)
    stem = clean_filename(new_stem) or p.stem
    if own_folder and p.parent.name == p.stem:
        return str(p.parent.parent / stem / f"{stem}{p.suffix}")
    return str(p.with_name(f"{stem}{p.suffix}"))


def save(items: list[QueueItem], path: Path) -> None:
    from .project import atomic_write
    atomic_write(path, json.dumps([i.to_dict() for i in items], ensure_ascii=False, indent=1))


def load(path: Path, tries: int = 6) -> list[QueueItem]:
    """Đọc hàng đợi đã lưu; chưa có file → rỗng. File có mà không đọc được (đang bị phần mềm khác giữ) thì thử
    `tries` lần (~1 giây) rồi ném OSError — KHÔNG trả về rỗng, để nơi gọi không lưu đè hàng đợi trống lên file còn tốt."""
    for k in range(tries):
        try:
            raw = path.read_bytes()
            break
        except FileNotFoundError:
            return []
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(0.2)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        data = None
    items, bad = [], data is None or not isinstance(data, list)
    for d in data if isinstance(data, list) else []:
        try:
            items.append(QueueItem.from_dict(d))
        except Exception:  # noqa: BLE001
            bad = True
    if bad:  # giữ lại bản gốc để không mất dữ liệu khi lưu đè (không cất được → ném OSError, nơi gọi không lưu đè)
        keep, n = path.with_name(path.stem + ".hong.json"), 2
        while keep.exists() and keep.read_bytes() != raw:  # bản hỏng của lần trước: giữ cả hai
            keep = path.with_name(f"{path.stem}.hong{n}.json")
            n += 1
        keep.write_bytes(raw)
    return items


def unique_output(path: str, taken: set[str], own_folder: bool = False, used=os.path.exists) -> str:
    """Thêm hậu tố _2, _3… nếu đường dẫn đã có trên đĩa hoặc trong hàng đợi. `own_folder`: đổi cả tên thư mục riêng.
    `used(đường dẫn)`: cách xét đã có trên đĩa (vd tính cả file kèm)."""
    stem, cand, n = Path(path).stem, path, 2
    while cand.lower() in taken or used(cand):
        cand = renamed_output(path, f"{stem}_{n}", own_folder)
        n += 1
    return cand

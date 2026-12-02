"""Lõi nhóm file theo số cảnh (tiền tố "5_" / "5-") và kịch bản. Không dùng Qt."""
from __future__ import annotations

import os
import re
from pathlib import Path

VIDEO_EXTS = frozenset({".mp4", ".mov", ".avi", ".mkv", ".wmv"})
IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png"})
MEDIA_EXTS = VIDEO_EXTS | IMAGE_EXTS

SCENE_RE = re.compile(r"^(\d+)([_\-])")
# Số cảnh lớn nhất được kiểm tra "Thiếu". Tên kiểu 20231105_123456.jpg / 1733123456_x.mp4 cho "số cảnh" rất lớn: vẫn là
# một nhóm riêng, nhưng không dựng range(1, số đó) (treo / hết bộ nhớ).
SCENE_MAX = 9999
_NUM_RE = re.compile(r"(\d+)")


def is_media(p) -> bool:
    return Path(p).suffix.lower() in MEDIA_EXTS


def is_video(p) -> bool:
    return Path(p).suffix.lower() in VIDEO_EXTS


def scene_of(name: str) -> int | None:
    """Số cảnh ở đầu tên ("01_a.mp4" -> 1); không có dấu _ / - sau số thì None."""
    m = SCENE_RE.match(name)
    return int(m.group(1)) if m else None


def split_scene(stem: str) -> tuple[int | None, str]:
    """(số cảnh, phần đuôi sau dấu _ / -). Không có số cảnh: (None, nguyên tên)."""
    m = SCENE_RE.match(stem)
    if not m:
        return None, stem
    return int(m.group(1)), stem[m.end():]


def natural_key(name: str) -> tuple:
    """Khoá xếp tự nhiên: không phân biệt hoa thường, số so theo giá trị."""
    out = []
    for i, part in enumerate(_NUM_RE.split(name.lower())):
        # vị trí lẻ là số; chẵn là chữ. Giữ kiểu cùng vị trí nên so sánh được.
        out.append(int(part) if i % 2 else part)
    return tuple(out)


def scan(folder: Path, recursive: bool = False) -> list[Path]:
    """File media trong thư mục, bỏ tên và thư mục bắt đầu "." (cả .chonhinh_rac)."""
    folder = Path(folder)
    found: list[Path] = []
    if recursive:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                if not f.startswith(".") and is_media(f):
                    found.append(Path(root) / f)
    else:
        try:
            entries = list(folder.iterdir())
        except OSError:
            return []
        for p in entries:
            if not p.name.startswith(".") and is_media(p) and p.is_file():
                found.append(p)
    found.sort(key=lambda p: (natural_key(p.name), str(p.parent).lower()))
    return found


def group_by_scene(paths) -> tuple[dict[int, list[Path]], list[Path]]:
    """({số cảnh: [file]} xếp theo số cảnh, [file không có số cảnh])."""
    groups: dict[int, list[Path]] = {}
    rest: list[Path] = []
    for p in paths:
        n = scene_of(Path(p).name)
        if n is None:
            rest.append(Path(p))
        else:
            groups.setdefault(n, []).append(Path(p))
    for lst in groups.values():
        lst.sort(key=lambda p: natural_key(p.name))
    return dict(sorted(groups.items())), rest


def parse_script(text: str) -> list[str]:
    """Mỗi dòng không trống (đã strip) là một cảnh."""
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def expected_scenes(script_count: int, detected_max: int, manual: int | None) -> int:
    """Số cảnh cần kiểm tra (không quá SCENE_MAX)."""
    base = script_count if manual is None else manual
    return min(max(base, detected_max), SCENE_MAX)


def missing_scenes(present: set[int], expected: int) -> list[int]:
    return [n for n in range(1, min(expected, SCENE_MAX) + 1) if n not in present]

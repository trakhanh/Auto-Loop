"""Clip điểm ảnh không vuông (DV, HDV): ảnh xem trước nhỏ và ảnh xuất ra không bị bóp ngang."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loopstation.core import cutter, ffmpeg_tools as ft  # noqa: E402
from loopstation.core.probe import probe  # noqa: E402


def _clip(path, sar):
    ft.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=288x216:r=24:d=1", "-vf",
            f"setsar={sar}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)])
    return str(path)


@pytest.fixture
def wide(tmp_path):
    return _clip(tmp_path / "dv.mp4", "4/3")  # 288×216 trong file, xem ra 384×216 (16:9)


def _gray(png: bytes, w: int, h: int):
    r = subprocess.run([ft.ffmpeg(), "-v", "error", "-i", "-", "-f", "rawvideo", "-pix_fmt", "gray", "-"], input=png,
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w)


def test_aspect_tile_not_squeezed(wide):
    from loopstation.ui.aspect_hint import preview_png
    img = _gray(preview_png(wide, "letterbox", 160, 90, 0.2), 160, 90)
    assert img[:, 2:8].mean() > 200  # clip 16:9 trong khung 16:9: không có viền đen hai bên


def test_look_preview_not_squeezed(wide, tmp_path):
    from loopstation.core.look import preview_frame
    out = tmp_path / "p.png"
    assert preview_frame(wide, False, 0.2, 160, 90, "letterbox", None, str(out))
    assert _gray(out.read_bytes(), 160, 90)[:, 2:8].mean() > 200


def test_exported_stills_not_squeezed(wide, tmp_path):
    info = probe(wide)
    args = cutter.frame_args(wide, info, cutter.FrameSettings(mode="count", count=2), tmp_path / "a_%02d.jpg")
    assert ft.run([ft.ffmpeg(), "-v", "error", "-y", *args]).returncode == 0
    img = probe(str(tmp_path / "a_01.jpg"))
    assert (img.width, img.height) == (384, 216) == (info.width, info.height)


def test_normal_clip_command_unchanged(tmp_path):
    p = _clip(tmp_path / "n.mp4", "1/1")
    args = cutter.frame_args(p, probe(p), cutter.FrameSettings(mode="every_sec", every_sec=1), tmp_path / "a_%02d.jpg")
    assert args[args.index("-vf") + 1] == "fps=1/1"

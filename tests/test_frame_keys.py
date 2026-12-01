"""Khoá khung xuất: tỉ lệ @ cỡ, giữ khoá cũ khi trùng."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VIDEO = sorted((ROOT / "Mau-Test" / "Video").glob("*.mp4"))

from loopstation.core.encoders import (FRAME_RATIOS, FRAME_SIZES, frame_key, frame_label, frame_size,
                                       parse_frame_key, resolution_size)


def test_frame_size_short_side():
    assert frame_size("1:1", "1080") == (1080, 1080)
    assert frame_size("9:16", "1080") == (1080, 1920)
    assert frame_size("4:5", "1080") == (1080, 1350)
    assert frame_size("16:9", "720") == (1280, 720)
    assert frame_size("9:16", "4k") == (2160, 3840)
    assert frame_size("4:5", "2k") == (1440, 1800)
    for r in FRAME_RATIOS:
        for s in FRAME_SIZES:
            w, h = frame_size(r, s)
            assert w % 2 == 0 and h % 2 == 0 and max(w, h) <= 4096


def test_frame_key_prefers_old_keys():
    assert frame_key("16:9", "1080") == "1080p"
    assert frame_key("9:16", "1080") == "vertical"
    assert frame_key("1:1", "1080") == "square"
    assert frame_key("16:9", "4k") == "4k"
    assert frame_key("source", "720") == "source"
    assert frame_key("4:5", "1080") == "4:5@1080"


def test_parse_roundtrip():
    for r in FRAME_RATIOS:
        for s in FRAME_SIZES:
            assert parse_frame_key(frame_key(r, s)) == (r, s)
    assert parse_frame_key("rác") == ("16:9", "1080")
    assert parse_frame_key("vertical") == ("9:16", "1080")
    assert parse_frame_key("1440p") == ("16:9", "2k")
    assert parse_frame_key("source") == ("source", "1080")


def test_resolution_size_and_label():
    assert resolution_size("source") == (0, 0)
    assert resolution_size("4:5@1080") == (1080, 1350)
    assert resolution_size("1080p") == (1920, 1080)
    assert resolution_size("rác") == (1920, 1080)
    assert frame_label("source") == "Theo clip đầu"
    assert frame_label("square") == "1080×1080 (1:1)"
    assert frame_label("1080p") == "1920×1080 (16:9)"


@pytest.mark.skipif(not VIDEO, reason="thiếu Mau-Test/")
def test_timeline_uses_new_key():
    from loopstation.core import timeline
    from loopstation.core.project import ClipItem, Project
    p = Project()
    p.video.clips = [ClipItem(str(VIDEO[0]), count=1)]
    p.video.length_mode = "manual"
    p.export.resolution = "4:5@1080"
    tl = timeline.build(p)
    assert tl.ok, tl.errors
    assert (tl.width, tl.height) == (1080, 1350)

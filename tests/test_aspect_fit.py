"""2.0.5 — clip khác tỉ lệ khung xuất (vd 16:9 trong khung vuông 1:1): cắt cho đầy khung giữ được phần giữa / trái /
phải; trang Video gợi ý Nền mờ / Cắt kèm ảnh xem trước (người dùng chọn, app không tự đổi)."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_KEEP: list = []


@pytest.fixture(scope="module")
def clip():
    from loopstation.core import ffmpeg_tools as ft
    d = Path(tempfile.mkdtemp(prefix="ktls_aspect_"))
    p = d / "ngang.mp4"
    # nửa trái đen, nửa phải trắng: cắt giữ trái → khung tối, giữ phải → khung sáng
    subprocess.run([ft.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=320x180:d=2:r=24",
                    "-vf", "drawbox=x=160:y=0:w=160:h=180:color=white:t=fill", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    yield p
    shutil.rmtree(d, ignore_errors=True)


def _mean(path, fit):
    from loopstation.ui.aspect_hint import preview_png
    from PySide6.QtGui import QImage
    img = QImage.fromData(preview_png(str(path), fit, 90, 90, 0.5), "PNG").convertToFormat(QImage.Format.Format_Grayscale8)
    assert img.width() == 90 and img.height() == 90
    return float(np.frombuffer(bytes(img.constBits()), np.uint8)[: 90 * img.bytesPerLine()].mean())


def test_crop_keeps_chosen_side(clip):
    from loopstation.core.video_build import fit_chain
    assert "crop=90:90:(iw-ow)*0:(ih-oh)*0" in fit_chain("crop_l", 90, 90)
    assert "(iw-ow)*0.5" in fit_chain("crop", 90, 90) and "(iw-ow)*1" in fit_chain("crop_r", 90, 90)
    left, mid, right = _mean(clip, "crop_l"), _mean(clip, "crop"), _mean(clip, "crop_r")
    assert left < 45 and right > 200 and 90 < mid < 170


def test_choices_and_shapes():
    from loopstation.ui import aspect_hint as ah
    assert ah.differs(1920, 1080, 1080, 1080) and not ah.differs(1920, 1080, 1920, 1080)
    assert not ah.differs(1920, 1040, 1920, 1080)  # lệch nhỏ: không gợi ý
    assert ah.shape(1080, 1080) == "vuông" and ah.shape(1080, 1920) == "dọc"
    assert [v for v, _l in ah.choices(True)] == ["letterbox", "blur", "crop", "crop_l", "crop_r"]
    assert "trái" in ah.choices(True)[3][1] and "trên" in ah.choices(False)[3][1]


def test_timeline_warns_square_from_landscape(clip, tmp_path, monkeypatch):
    monkeypatch.setenv("KTLS_DATA_DIR", str(tmp_path / "data"))
    from loopstation.core import timeline
    from loopstation.core.project import ClipItem, Project
    p = Project(name="vuong", output_kind="video_only")
    p.video.clips = [ClipItem(str(clip), count=2)]
    p.export.resolution = "square"
    tl = timeline.build(p)
    assert (tl.width, tl.height) == (1080, 1080) and any("viền đen" in w for w in tl.warnings)
    p.video.fit = "crop_r"
    assert not any("viền đen" in w for w in timeline.build(p).warnings)


def test_video_tab_hint_and_pick(clip, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from loopstation.core.project import ClipItem, VideoSettings
    from loopstation.ui import theme, video_tab as vt
    theme.apply(app, 10)
    tab = vt.VideoTab(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    _KEEP.append(tab)
    tab.resize(1300, 800)
    tab.show()
    tab.load(VideoSettings(clips=[ClipItem(str(clip), count=3)]))
    tab.set_aspect_hint(1080, 1080, [(str(clip), 320, 180, 2.0)])
    bar = tab.aspect_bar
    assert bar.isVisible() and "1080×1080" in bar.text.text() and "trên và dưới" in bar.text.text()
    t = time.time()
    while time.time() - t < 20 and any(b.icon().isNull() for b in bar._tiles.values()):
        app.processEvents()
        time.sleep(0.02)
    assert not any(b.icon().isNull() for b in bar._tiles.values())  # đủ 5 ảnh xem trước
    bar._tiles["crop_l"].click()
    assert tab.collect().fit == "crop_l" and tab.fit.currentData() == "crop_l"  # 6 cách trong một ô, không còn ô "Khi cắt, giữ"
    assert not hasattr(tab, "crop_keep") and tab.fit.count() == 6
    tab.set_aspect_hint(1080, 1080, [(str(clip), 320, 180, 2.0)])
    assert not bar.isVisible()  # đã chọn Cắt: không gợi ý nữa
    # ảnh xem trước vẫn còn ở thẻ Khung hình, đổi lại bao nhiêu lần cũng được
    assert tab._f_img.isRowVisible(tab.fit_tiles) and tab.fit_tiles._current == "crop_l"
    tab.fit_tiles._tiles["blur"].click()
    assert tab.collect().fit == "blur" and tab.fit_tiles._current == "blur"
    tab.fit_tiles._tiles["crop_r"].click()
    assert tab.collect().fit == "crop_r" and tab.fit_tiles._tiles["crop_r"].isChecked()
    tab.load(VideoSettings(clips=[ClipItem(str(clip), count=3)], fit="crop_r"))
    assert tab.collect().fit == "crop_r" and tab.fit.currentData() == "crop_r"
    for old in ("crop", "crop_l", "stretch", "blur"):  # dự án cũ mở đúng ô
        tab.load(VideoSettings(clips=[ClipItem(str(clip), count=3)], fit=old))
        assert tab.collect().fit == old and tab.fit.currentData() == old
    tab.load(VideoSettings(clips=[ClipItem(str(clip), count=3)], fit="lạ"))
    assert tab.collect().fit == "letterbox"
    tab.load(VideoSettings(clips=[ClipItem(str(clip), count=3)]))
    assert tab.collect().fit == "letterbox"


def test_preview_panel_shrinks_and_wide_toggle(tmp_path):
    """Hàng trên của khung xem trước (thông tin + chất lượng) không còn ép khung rộng hơn chỗ được chia → hình không
    bị cắt mép; nút Khung lớn báo cho cửa sổ chính."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from loopstation.ui.preview_player import PreviewPanel
    pp = PreviewPanel(None)
    _KEEP.append(pp)
    pp.info.setText("1080×1080 · 24 fps · thông tin rất dài " * 3)
    pp.resize(600, 700)
    pp.show()
    app.processEvents()
    assert pp.layout().itemAt(0).minimumSize().width() < 520
    got = []
    pp.wideToggled.connect(got.append)
    pp.wide_btn.click()
    pp.wide_btn.click()
    assert got == [True, False]

"""Chụp ảnh minh hoạ có đánh số ①②③ cho trang Hướng dẫn trong app (không hiện cửa sổ, dữ liệu riêng).

python tests/make_help_images.py      → loopstation/ui/assets/help/*.png
python tests/make_help_images.py reframe queue   → chỉ ghi lại các ảnh có tên đó (ảnh khác giữ nguyên)
Toạ độ số lấy từ vị trí thật của từng nút → giao diện đổi thì chạy lại là ảnh khớp.
"""
import os
import sys
import tempfile
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "loopstation" / "ui" / "assets" / "help"
OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="ktls_help_"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QPA_FONTDIR"] = r"C:\Windows\Fonts"
os.environ["KTLS_DATA_DIR"] = str(tmp / "data")
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
warnings.simplefilter("ignore", DeprecationWarning)

from PySide6.QtCore import QPoint, QRect, QRectF, QSettings, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication, QGroupBox, QLabel  # noqa: E402

app = QApplication([])
from loopstation.ui import theme  # noqa: E402
theme.apply(app, 10)
import loopstation.ui.main_window as mw  # noqa: E402
from loopstation.core.project import AmbientLayer, Project  # noqa: E402

ini = str(tmp / "s.ini")
_st = QSettings(ini, QSettings.Format.IniFormat)
_st.setValue("ui/welcome_done", "1")  # màn hình chào chụp riêng bên dưới
_st.setValue("cut/reframe_folder", r"D:\Video\KT Loop Station\Đổi tỉ lệ")  # ảnh không lộ thư mục của máy chụp
_st.sync()
mw.QSettings = lambda org, name: QSettings(ini, QSettings.Format.IniFormat)
ONLY = set(sys.argv[1:])  # rỗng = ghi mọi ảnh
BADGE = QColor("#f59e0b")
MAX_W = 1200


def wait(sec: float) -> None:
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.02)


def rect_in(widget, top) -> QRect:
    p = widget.mapTo(top, QPoint(0, 0))
    return QRect(p, widget.size())


def shoot(top, marks, name: str, crop: QRect | None = None) -> None:
    """marks: [(widget hoặc QRect, số)] hoặc [(…, số, chỗ đặt)] — khung viền cam + vòng số. Chỗ đặt vòng số:
    mặc định góc trên trái; "tr" = góc trên phải (góc trên trái có nhãn chữ như "Tỉ lệ", "Lưu vào", "Còn 3 video");
    "l" / "r" = bên trái / phải, giữa chiều cao (dòng chữ mỏng sát dòng khác / nhãn chữ ngay bên trái khung);
    "b" = giữa mép dưới (cột hẹp trong bảng, phía trên là nút). Vẽ mọi khung trước rồi mới vẽ vòng số: khung sau không
    đè lên số của khung trước."""
    if ONLY and name not in ONLY:
        return
    img = top.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("Segoe UI", 11)
    f.setBold(True)
    p.setFont(f)
    badges = []
    for target, num, *where in marks:
        r = target if isinstance(target, QRect) else rect_in(target, top)
        p.setPen(QPen(BADGE, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 8, 8)
        # vòng số nằm ngoài góc trên trái (không che chữ), nhưng không lọt ra ngoài ảnh
        if where and where[0] == "tr":
            c = QRectF(min(img.width() - 30, r.right() - 6), max(2, r.top() - 24), 28, 28)
        elif where and where[0] == "l":  # bên trái, giữa chiều cao (dòng chữ sát khung trên / dưới)
            c = QRectF(max(2, r.left() - 32), r.center().y() - 14, 28, 28)
        elif where and where[0] == "r":  # bên phải, giữa chiều cao (nhãn chữ nằm ngay bên trái khung)
            c = QRectF(min(img.width() - 30, r.right() + 4), r.center().y() - 14, 28, 28)
        elif where and where[0] == "b":  # giữa mép dưới
            c = QRectF(r.center().x() - 14, min(img.height() - 30, r.bottom() - 6), 28, 28)
        else:
            c = QRectF(max(2, r.left() - 22), max(2, r.top() - 20), 28, 28)
        badges.append((c, num))
    for c, num in badges:
        p.setPen(QPen(QColor("#111827"), 2))
        p.setBrush(BADGE)
        p.drawEllipse(c)
        p.setPen(QColor("#111827"))
        p.drawText(c, Qt.AlignmentFlag.AlignCenter, str(num))
    p.end()
    if crop is not None:
        img = img.copy(crop)
    if img.width() > MAX_W:
        img = img.scaledToWidth(MAX_W, Qt.TransformationMode.SmoothTransformation)
    img.save(str(OUT / f"{name}.png"), "PNG", 80)
    print("  ", name, img.width(), "x", img.height())


win = mw.MainWindow()
win.resize(1440, 900)
win.show()
wait(2)
win._load_initial_project()
wait(1)

# 1) màn hình Bắt đầu
home = win.home
shoot(win, [(home.cards["video_music"], 1), (home.cards["video_only"], 2), (home.cards["music_only"], 3),
            (home.cards["ambient"], 4), (home.cards["batch"], 5), (home.cards["open"], 6)], "home")

# 1b) màn hình chào: cách làm 3 bước + dự án mẫu
from loopstation.ui.welcome import StepCard  # noqa: E402
win.show_welcome()
wait(1.5)
ov = win._welcome
cards_ = [ov.steps_box.itemAt(i).widget() for i in range(ov.steps_box.count())
          if isinstance(ov.steps_box.itemAt(i).widget(), StepCard)]
steps_r = rect_in(cards_[0], win).united(rect_in(cards_[-1], win))
sample_btn = next(b for b in ov.findChildren(type(ov.start_btn)) if b.text().startswith("Mở dự án mẫu"))
shoot(win, [(steps_r, 1), (sample_btn, 2), (ov.start_btn, 3)], "welcome")
ov._finish()
wait(0.8)

# 2) trang Video
p = Project.load(str(ROOT / "Mau-Test" / "Du-an-mau - Loop 70 lan.lsproj"))
p.music.ambient = [AmbientLayer("builtin:rain_light", volume=60)]
win.load_project(p)
win.go_to(0)
wait(3)
vt = win.video_tab
shoot(win, [(vt.toolbar, 1, "l"), (vt.list, 2, "l"), (vt.arrange_btn, 3), (vt.status_line, 4, "l"), (vt.sel_bar, 5),
            (vt.right_tabs, 6), (win.timeline_wrap, 7), (win.guide, 8), (vt.next_btn, 9)], "video")

# 2b) thẻ Khung hình: khung 1:1 với clip ngang → hiện ô xem trước từng cách lấp khung
fr = vt.frame
vt.right_tabs.setCurrentIndex(vt.TAB_KEYS.index("frame") if "frame" in vt.TAB_KEYS else 1)
fr.ratio.setCurrentIndex(fr.ratio.findData("1:1"))
for _ in range(80):  # ô xem trước dựng ảnh từ clip ở luồng nền
    wait(0.25)
    if vt.fit_tiles.isVisible() and getattr(vt.fit_tiles, "_tiles", True):
        break
wait(2.0)
split_sizes = win.right_split.sizes()
win.resize(1440, 1200)  # chỉ cho ảnh này: khung cài đặt đủ cao để thấy cả ô xem trước (không cuộn trong thẻ)
wait(1.0)
win.right_split.setSizes([200, sum(win.right_split.sizes()) - 200])
wait(1.0)
insp = rect_in(vt.right_tabs, win)
labels = {lab.text(): lab for lab in fr.findChildren(QLabel)}


def with_label(text: str, widget) -> QRect:
    """Khung gồm cả nhãn chữ bên trái ("Tỉ lệ", "Cỡ") — vòng số đặt bên trái nhãn, không đè chữ."""
    r = rect_in(widget, win)
    return (r.united(rect_in(labels[text], win)) if text in labels else r).adjusted(-6, -3, 6, 3)


shoot(win, [(with_label("Tỉ lệ", fr.ratio), 1, "l"), (with_label("Cỡ", fr.size), 2, "l")]
      + ([(rect_in(fr.hint, win).adjusted(-6, -3, 6, 3), 3, "l")] if fr.hint.isVisible() else [])
      + [(vt.fit, 4)] + ([(vt.fit_tiles, 5)] if vt.fit_tiles.isVisible() else []), "frame",
      crop=insp.adjusted(-24, -24, 8, 8).intersected(win.rect()))
fr.ratio.setCurrentIndex(fr.ratio.findData("16:9"))
vt.right_tabs.setCurrentIndex(0)
win.resize(1440, 900)
wait(1.0)
win.right_split.setSizes(split_sizes)
wait(1.0)

# 3) hộp thoại Xen kẽ clip nền
from loopstation.ui.interleave_dialog import InterleaveDialog  # noqa: E402
clips = vt.collect().clips
from loopstation.core.probe import probe_many  # noqa: E402
durs = {os.path.normcase(c.path): i.duration for c, i in zip(clips, probe_many([c.path for c in clips])) if i.ok}
dlg = InterleaveDialog(clips, durs, QSettings(ini, QSettings.Format.IniFormat), win)
dlg.resize(1100, 700)
dlg.show()
wait(1.5)
shoot(dlg, [(dlg.preset, 1), (dlg.base, 2), (dlg.base_plays.parentWidget(), 3), (dlg.repeat.parentWidget(), 4),
            (dlg.tree, 5), (dlg.preview, 6), (dlg.ok_btn, 7)], "interleave")
dlg.done(0)

# 4) trang Nhạc + Bảng trộn âm
win.go_to(1)
wait(2)
mt = win.music_tab
win._scroll_to(mt.mixer)
wait(1)
from loopstation.ui.music_tab import COL_DUR, COL_VOL  # noqa: E402
hdr = mt.list.header()


def col_rect(col: int) -> QRect:
    r = QRect(mt.list.viewport().mapTo(win, QPoint(hdr.sectionViewportPosition(col), 0)), mt.list.viewport().size())
    r.setWidth(hdr.sectionSize(col))
    r.moveTop(r.top() - hdr.height())
    r.setHeight(r.height() + hdr.height())
    return r


win._scroll_to(mt.range_bar)
wait(0.8)
# Bảng trộn âm ở cuối trang (cần cuộn) — có ảnh "mixer" riêng
shoot(win, [(mt.list, 1, "l"), (col_rect(COL_DUR), 2, "b")] + ([(mt.range_bar, 3)] if mt.range_bar.isVisible() else [])
      + [(col_rect(COL_VOL), 4, "b"), (mt.schedule, 5, "l")], "music")
win._scroll_to(mt.mixer)
wait(0.8)
mx = mt.mixer
# số khớp chú thích chủ đề Bảng trộn âm: kiểu tiếng gốc, tự cân, chọn nhanh, 3 thanh, nghe từ, nghe thử
# vòng số bên phải từng dòng: bên trái mỗi dòng là nhãn chữ ("Tiếng gốc clip:", "Chọn nhanh:", "Nghe từ"…)
def in_mx(w) -> QRect:
    return rect_in(w, mx).adjusted(-6, -3, 6, 3)  # nhãn chữ sát mép trái khung: khung lùi ra ngoài


shoot(mx, [(in_mx(mx.mode_box), 1, "r"), (in_mx(mx.level), 2, "r"),
           (in_mx(next(iter(mx._presets.values())).parentWidget()), 3, "r"),
           (mx.music.slider, 4, "r"), (mx.source.slider, 5, "r")] + [(r.slider, 6, "r") for r in mx._amb_rows[:1]]
      + [(in_mx(mx.at.parentWidget()), 7, "r"), (mx.play_btn, 8, "r")], "mixer")

# 5) tiếng nền
win._scroll_to(mt.g_amb)
wait(0.8)
shoot(mt.g_amb, [(mt.ambient, 1, "tr"), (mt.a_lib, 2)], "ambient")

# 6) kiểu Chỉ nhạc: độ dài + số bản
win.set_mode("music_only")
win.go_to(1)
wait(2)
win._scroll_to(mt.g_length)
wait(0.8)
shoot(mt.g_length, [(mt.len_mode, 1, "r"), (mt.len_target_wrap, 2, "r"),
                    (rect_in(mt.versions.parentWidget(), mt.g_length).adjusted(-6, -3, 6, 3), 3, "r")], "music_only")
win.set_mode("video_music")
wait(1)

# 7) trang Xuất
win.go_to(2)
wait(2.5)
et = win.export_tab
g_out = et.out_dir.parentWidget()
while g_out is not None and not isinstance(g_out, QGroupBox):
    g_out = g_out.parentWidget()
# hàng đợi đã thành trang riêng (QUEUE_PAGE = 8): ảnh trang Xuất không còn khối hàng đợi — ảnh "queue" riêng
frame_row = rect_in(et.frame_summary.parentWidget(), win).adjusted(-6, -3, 6, 3)  # chữ "Khung …" sát mép trái
shoot(win, [(et.g_video, 1), (frame_row, 2, "tr"), (et.size_label, 3), (g_out, 4), (et.start_btn, 5),
            (et.queue_add_btn, 6)], "export")

# 7b) trang Hàng đợi: vài mục mẫu (xong / đang chạy / lỗi / chờ), đang chạy hàng đợi, chọn mục lỗi
from loopstation.core.render_queue import QueueItem  # noqa: E402
win.go_to(mw.QUEUE_PAGE)
wait(1.0)
qp = win.queue_page
base = win.collect_project()
out_dir = Path(r"D:\Video\KT Loop Station")  # ảnh không lộ thư mục của máy chụp
demo = [QueueItem(base, str(out_dir / f"{name}.mp4"), status=st, summary=summ, seconds=secs, message=msg)
        for name, st, summ, secs, msg in (
            ("Tập 31", "done", "Tập 31 · tình huống 1 → 10 · 39 dòng · dài 1:00:00", 3600, ""),
            ("Tập 32", "running", "Tập 32 · tình huống 1 → 10 · 41 dòng · dài 1:00:00", 3600, ""),
            ("Tập 33", "error", "Tập 33 · tình huống 1 → 8 · 33 dòng · dài 1:00:00", 3600,
             "Không đọc được file 33_4_LOOP A.mp4 (file đang mở ở chương trình khác?)"),
            ("Tập 34", "pending", "Tập 34 · tình huống 1 → 10 · 40 dòng · dài 1:00:00", 3600, ""),
            ("Bản trộn 2", "pending", "Ngẫu nhiên · số mầm 52817 · 6 clip · dài 3:00:00", 10800, ""))]
qp.set_eta_ratio(0.12)
qp.set_queue(demo)
qp.set_running(True, queue=True)
qp.on_progress(0.42, "Tập 32 · đang ghép video · 42% · còn khoảng 4 phút")
qp.set_queue_eta("Còn <b>3 video</b> · ~25 phút · xong khoảng 23:40")
qp.set_queue_status(1, "Đang chạy · 42%")
qp.queue.topLevelItem(2).setSelected(True)
wait(2.0)
shoot(win, [(qp.toolbar, 1, "tr"), (qp.queue, 2), (qp.q_detail_box, 3), (qp.prog_row, 4), (qp.run_bar, 5)], "queue")
qp.set_running(False)
qp.prog_row.setVisible(False)
qp.set_queue_eta("")
qp.set_queue(win.queue)

# 7c) Cắt & đổi tỉ lệ → thẻ Đổi tỉ lệ: vài video ngang + một video dọc, khung ra 1:1 · 1080, bôi đen dòng đầu
win.go_to(mw.CUT_PAGE)
cp = win.cut_page
cp.set_tab("reframe")
vids = sorted((ROOT / "Mau-Test" / "Video").glob("*.mp4"))
cp.add_files([str(v) for v in vids[:4]] + [str(v) for v in vids if "9x16" in v.name])
for _ in range(120):  # đọc thông tin video ở luồng nền
    wait(0.25)
    if cp.tree.topLevelItemCount() and all(cp.tree.topLevelItem(i).text(2).strip()
                                           for i in range(cp.tree.topLevelItemCount())):
        break
cp.tree.topLevelItem(0).setSelected(True)
for _ in range(80):  # ô xem trước Lấp khung dựng từ video đang chọn
    wait(0.25)
    if cp.reframe_tiles.isVisible():
        break
wait(2.5)
list_r = rect_in(cp.add_btn, win).united(rect_in(cp.tree, win))
folder_r = rect_in(cp.reframe_folder_label, win).united(rect_in(cp.reframe_open_after_chk, win))
fit_w = cp.reframe_tiles if cp.reframe_tiles.isVisible() else cp.reframe_fit_box
shoot(win, [(cp.tabs, 1), (list_r, 2), (cp.reframe_aspect_box, 3, "tr"), (cp.reframe_size_box, 4, "tr"), (fit_w, 5, "tr"),
            (folder_r, 6, "tr"), (cp.start_btn, 7)], "reframe")

# 8) Xuất hàng loạt
from loopstation.ui.batch_dialog import BatchDialog  # noqa: E402
st = QSettings(ini, QSettings.Format.IniFormat)
st.setValue("batch/folder", str(ROOT / "Mau-Test" / "Hang-loat"))
bd = BatchDialog(win.collect_project(), st, win)
bd.resize(1260, 820)  # rộng hơn: cột "Thư mục (= tên video)" đủ chữ (ảnh thu về 1200)
bd.show()
wait(2.5)
for _ in range(80):  # trình phát bên phải nạp xong video của dòng đầu
    wait(0.25)
    if bd.player_panel.player.state == "paused" and bd.player_panel.view.image is not None:
        break
row0 = bd._play_btns.get(0)
edit0 = bd.tree.itemWidget(bd.tree.topLevelItem(0), 5)
shoot(bd, [(bd.kind_bar, 1), (bd.folder, 2), (bd.len_mode, 3), (bd.preset, 4),
           (bd.vol_music.parentWidget(), 5), (bd.tree, 6)]
      + ([(edit0, 7)] if edit0 else []) + ([(row0, 8)] if row0 else [])
      + [(bd.player_panel, 9), (bd.ok_btn, 10)], "batch")
bd.done(0)

# 8b) Trình phát (luôn hiện bên phải bước Video / Nhạc / Xuất) + dòng thời gian ở đáy
win.go_to(0)
pv = win.viewer
for _ in range(120):  # nạp lịch phát + khung hình đầu
    wait(0.25)
    if pv.player.state == "paused" and pv.view.image is not None:
        break
pv.player.seek(pv.player.total * 0.27)
for _ in range(60):
    wait(0.25)
    if pv.player._seek_to is None and pv.view.image is not None:
        break
wait(1.0)
tlb = win.video_tab.timeline
x = int(tlb._x(tlb.playhead or 0))
head = QRect(tlb.mapTo(win, QPoint(x - 12, 0)), QSize(24, tlb.height()))
shoot(win, [(pv.view, 1), (pv.play_btn, 2), (pv.back_btn, 3), (pv.slider, 4), (head, 5), (pv.quality, 6),
            (pv.full_btn, 7)], "preview")

# 9) Cài đặt (thông số + tăng tốc)
win.go_to(3)
wait(2.5)
sp = win.settings_page
for _ in range(80):  # thông số FFmpeg đọc ở luồng nền
    if getattr(getattr(sp, "accel", None), "ffmpeg_path", ""):
        break
    wait(0.25)
# ảnh không lộ thư mục của máy chụp (C:\Users\<tên>\…): dòng đường dẫn FFmpeg ghi chỗ cài app thông thường
FF_SHOW = r"C:\Program Files\KT Loop Station\ffmpeg\bin\ffmpeg.exe"
real_ff = getattr(getattr(sp, "accel", None), "ffmpeg_path", "")
from loopstation.ui.widgets import ElidedLabel  # noqa: E402
for lab in sp.findChildren(ElidedLabel):
    if real_ff and lab.toolTip() == real_ff:
        lab.set_full_text(FF_SHOW, FF_SHOW)
        lab.setToolTip(FF_SHOW)
wait(0.3)
boxes = [b for b in sp.findChildren(QGroupBox) if b.title().startswith(("Thông số", "FFmpeg"))]
shoot(win, [(b, k + 1) for k, b in enumerate(boxes)] + [(sp.mode_box, len(boxes) + 1)], "settings")


# 10) Lọc hình + Đổi tên hàng loạt: thư mục render mẫu (ảnh tô màu có ghi cảnh / bản), dựng trong thư mục tạm
def render_png(path: Path, scene: int, take: str, hue: int) -> None:
    from PySide6.QtGui import QLinearGradient
    img = QImage(960, 540, QImage.Format.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 960, 540)
    g.setColorAt(0, QColor.fromHsv(hue % 360, 150, 225))
    g.setColorAt(1, QColor.fromHsv((hue + 40) % 360, 200, 110))
    p.fillRect(img.rect(), g)
    p.setPen(QColor(255, 255, 255, 235))
    f = QFont("Segoe UI", 54)
    f.setBold(True)
    p.setFont(f)
    p.drawText(img.rect().adjusted(0, -50, 0, -50), Qt.AlignmentFlag.AlignCenter, f"Cảnh {scene}")
    p.setFont(QFont("Segoe UI", 30))
    p.drawText(img.rect().adjusted(0, 90, 0, 90), Qt.AlignmentFlag.AlignCenter, f"Bản {take}")
    p.end()
    img.save(str(path))


render_dir = tmp / "Tap 33 render"
render_dir.mkdir()
for sc, takes in ((1, "ABCD"), (2, "AB"), (3, "ABC"), (5, "A")):
    for k, t in enumerate(takes):
        render_png(render_dir / f"{sc}_Take{t}.png", sc, t, sc * 70 + k * 22)
render_png(render_dir / "anh bia.png", 0, "bìa", 300)
(render_dir / ".chonhinh_rac").mkdir()
render_png(render_dir / ".chonhinh_rac" / "3_TakeD.png", 3, "D", 260)
SHOW_DIR = r"D:\Render\Tập 33"  # ảnh không lộ thư mục của máy chụp
win.go_to(mw.CULL_PAGE)
wait(0.8)
cl = win.cull_page
cl.script_edit.setPlainText("Mở đầu: cô bé đi học\nTrời đổ mưa, cô bé trú dưới mái hiên\nCầu vồng hiện ra\n"
                            "Cô bé về nhà\nĐi ngủ")
win.resize(1440, 1060)  # cột phải đủ cao để thấy cả phần cài đặt lọc (không cuộn)
wait(0.8)
cl.open_folder(str(render_dir))
cl.folder_label.set_full_text(SHOW_DIR, SHOW_DIR)
for _ in range(40):  # ảnh bìa ô lưới dựng ở luồng nền
    wait(0.25)
    if cl.view() == "grid" and len(cl.shown_files()) == 4:
        break
wait(1.5)
PAD = (-6, -3, 6, 3)  # dòng chữ sát mép widget: khung lùi ra ngoài, không đè chữ đầu dòng
tool_r = rect_in(cl.open_btn, win).united(rect_in(cl.trash_btn, win))
head_r = rect_in(cl.head_label, win).united(rect_in(cl.undo_btn, win)).adjusted(*PAD)
bar_r = rect_in(cl.grid_hint, win).united(rect_in(cl.trash_all_btn, win)).adjusted(*PAD)
count_r = rect_in(cl.count_mode_box, win).united(rect_in(cl.script_edit, win)).adjusted(*PAD)
set_r = rect_in(cl.grid_max_box, win).united(rect_in(cl.sound_box, win)).adjusted(*PAD)
prog_r = rect_in(cl.progress_label, win).united(rect_in(cl.progress_bar, win)).adjusted(*PAD)
shoot(win, [(cl.tabs, 1), (tool_r, 2, "tr"), (head_r, 3, "l"), (cl.grid_host, 4, "l"), (bar_r, 5, "l"),
            (count_r, 6, "tr"), (cl.scene_list, 7, "tr"), (set_r, 8, "tr"), (prog_r, 9, "l")], "cull")
cl.jump_to(2)  # cảnh 2 còn 2 bản → so 1-vs-1
for _ in range(40):
    wait(0.25)
    if cl.view() == "pair":
        break
wait(1.5)
keys_r = rect_in(cl.keep_both_btn, win).united(rect_in(cl.trash_scene_btn, win))
keep_r = rect_in(cl.keep_left_btn, win).united(rect_in(cl.keep_right_btn, win))
shoot(win, [(cl.pair, 1, "l"), (keep_r, 2, "l"), (keys_r, 3, "l")], "cull_pair")
win.resize(1440, 900)
wait(0.8)

# 10b) Đổi tên hàng loạt: cảnh 5, 7, 12 + một file không có số cảnh; 02_TakeA.png có sẵn (không trong danh sách)
ren_dir = tmp / "Tap 34 render"
ren_dir.mkdir()
for name, sc, t in (("5_TakeA", 5, "A"), ("5_TakeB", 5, "B"), ("7_TakeA", 7, "A"), ("12_TakeA", 12, "A"),
                    ("12_TakeC", 12, "C"), ("anh bia", 0, "bìa"), ("02_TakeA", 2, "A")):
    render_png(ren_dir / f"{name}.png", sc, t, sc * 40)
win.go_to(mw.RENAME_PAGE)
wait(0.8)
rp = win.rename_page
rp.set_files(sorted(p for p in ren_dir.glob("*.png") if p.name != "02_TakeA.png"), mode="scene")
wait(1.0)
add_r = rect_in(rp.add_dir_btn, win).united(rect_in(rp.recursive_chk, win)).adjusted(*PAD)
num_r = rect_in(rp.start_spin, win).united(rect_in(rp.digits_box, win)).adjusted(*PAD)
sum_r = rect_in(rp.summary_label, win).adjusted(*PAD)
shoot(win, [(add_r, 1), (rp.list_stack, 2), (rp.mode_box, 3, "tr"), (rp.template_edit, 4, "tr"), (num_r, 5, "tr"),
            (rp.no_scene_box, 6, "tr"), (sum_r, 7, "l"), (rp.undo_btn, 8), (rp.run_btn, 9, "tr")], "rename")

# 10c) Chuẩn hoá video: đang chạy giữa chừng. Tệp giả (chỉ cần tên), kết quả từng dòng do ảnh này tự đặt
raw_dir = tmp / "Video thô"
(raw_dir / "Tập 12").mkdir(parents=True)
raw = ["01 Mưa đêm.mp4", "02 Lò sưởi.mkv", "03 Suối rừng.mp4", "04 Tuyết rơi.mov", "05 Quán cà phê.mp4",
       "Tập 12/06 Biển sáng.mp4", "Tập 12/07 Bản nhỏ.mp4", "Tập 12/08 Hoàng hôn.mp4"]
for name in raw:
    (raw_dir / name).write_bytes(b"0")
win.go_to(mw.NORMALIZE_PAGE)
np_ = win.normalize_page
np_.settings.setValue("norm/target", r"D:\Video\Kho phát live")
np_.settings.setValue("norm/work_dir", r"D:\Video\Làm tạm")
np_.set_source(str(raw_dir))
for _ in range(150):
    wait(0.2)
    if np_.encoders() is not None and len(np_._items) == len(raw):
        break
wait(1.0)
np_._seconds = dict.fromkeys(raw, 3600.0)
np_._busy, np_._run = True, {"now": "", "done": 0, "skipped": 0, "failed": 0}


def norm_event(i: int, **kw) -> None:
    np_._on_event({"name": raw[i], "index": i + 1, "count": len(raw), **kw})


for i, action, why, size in ((0, "keep", [], 3.7e9), (1, "remux", ["đổi vỏ sang MP4"], 3.6e9), (2, "audio", ["chưa có tiếng, thêm tiếng im lặng"], 3.7e9)):
    norm_event(i, type="start")
    norm_event(i, type="plan", action=action, why=why)
    norm_event(i, type="done", action=action, why=why, encoder=None, before=size, after=size, target=str(Path(raw[i]).with_suffix(".mp4")))
norm_event(3, type="start")
norm_event(3, type="plan", action="encode", why=["hình là H.264, cần AV1"])
norm_event(3, type="progress", part=0.45, speed=0.35)
np_._busy = False
np_._set_busy(True)
np_.run_bar.setValue(430)
np_.source_label.setText(r"D:\Video\Video thô")
wait(0.3)
shoot(win, [(rect_in(np_.source_label, win).united(rect_in(np_.target_btn, win)).adjusted(*PAD), 1, "tr"),
            (np_.profile_box, 2, "r"), (rect_in(np_.encoder_label, win).united(rect_in(np_.slow_box, win)).adjusted(*PAD), 3, "r"),
            (rect_in(np_.work_label, win).united(rect_in(np_.work_btn, win)).adjusted(*PAD), 4, "r"),
            (np_.list_stack, 5, "tr"), (np_.log, 6, "tr"), (np_.start_btn, 7, "tr")], "normalize")
np_._busy = True
np_._set_busy(False)

win._closing = True
win.close()
wait(0.3)
print("Đã lưu ảnh vào", OUT)

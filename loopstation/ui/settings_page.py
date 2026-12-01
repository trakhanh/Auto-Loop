"""Trang Cài đặt: thông số máy, FFmpeg + tăng tốc phần cứng (CUDA/NVENC…), đo tốc độ, tuỳ chọn hệ thống."""
from __future__ import annotations

import os
import shutil
import threading

from PySide6.QtCore import QObject, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ..core import encoders, sysinfo
from ..core import ffmpeg_tools as ft
from . import icons, motion, theme
from . import widgets as w

LOW_DISK = 8 * 1024 ** 3  # ổ chứa bộ nhớ đệm / thư mục lưu còn dưới mức này: cảnh báo (video 2K 1 giờ ~10 GB)

FONT_SIZES = [("Nhỏ", 9), ("Vừa (mặc định)", 10), ("Lớn", 11), ("Rất lớn", 12)]
VENDOR_ROWS = [
    ("NVIDIA NVENC", ["h264_nvenc", "hevc_nvenc", "av1_nvenc"]),
    ("Intel Quick Sync", ["h264_qsv", "hevc_qsv", "av1_qsv"]),
    ("AMD AMF", ["h264_amf", "hevc_amf", "av1_amf"]),
    ("CPU (phần mềm)", ["libx264", "libx265"]),
]
CODEC_SHORT = {"h264": "H.264", "hevc": "H.265", "av1": "AV1", "libx264": "H.264", "libx265": "H.265"}


def pill(ok: bool | None, text: str, fixed: int = 0) -> QLabel:
    """Chip trạng thái: có (xanh) / không có (xám). fixed > 0: rộng cố định để các chip thẳng hàng, không giãn theo cột."""
    lab = QLabel(("✓ " if ok else "– " if ok is not None else "") + text)
    lab.setObjectName("chip" if ok is None else ("chipOk" if ok else "chipOff"))
    lab.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    lab.setFixedHeight(26)
    if fixed:
        # rộng cố định cho thẳng hàng, nhưng không bao giờ hẹp hơn chữ (trước đây “✓ dùng được” bị cắt thành “dùng đượ”)
        from PySide6.QtGui import QFontMetrics
        f = lab.font()
        f.setBold(True)
        need = QFontMetrics(f).horizontalAdvance(lab.text()) + 30
        lab.setMinimumWidth(max(fixed, need))  # tối thiểu (không cố định): đổi cỡ chữ lớn hơn vẫn đủ chỗ
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lab


def _short(enc: str) -> str:
    return CODEC_SHORT.get(enc) or CODEC_SHORT.get(enc.split("_")[0], enc)


def _swatch(accent: str, selected: bool = False):
    """Chấm màu nhấn (phẳng); bộ màu đang dùng có vòng viền ngoài."""
    from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPixmap
    pm = QPixmap(28, 28)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(5, 5, 18, 18)
    p.fillPath(path, QColor(accent))
    if selected:
        from PySide6.QtGui import QPen
        p.setPen(QPen(theme.qcolor("text"), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(2, 2, 24, 24)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class _Bridge(QObject):
    bench = Signal(str, float)
    bench_done = Signal()
    cache = Signal(str)


class SettingsPage(QWidget):
    prefsChanged = Signal()
    recheckRequested = Signal()
    welcomeRequested = Signal()  # xem lại màn hình chào
    updateCheckRequested = Signal()  # Giới thiệu → Kiểm tra cập nhật
    cacheChanged = Signal()  # đổi nơi đặt / xoá bộ nhớ đệm → cửa sổ chính kiểm tra lại ổ đĩa
    dlToolsChanged = Signal()  # gỡ / cập nhật công cụ tải video → trang Tải video kiểm tra lại
    _dlChecked = Signal(object)  # kết quả kiểm tra bản mới công cụ tải (từ luồng nền)

    def set_update_status(self, text: str, tone: str = "", busy: bool = False) -> None:
        self.update_status.setText(text)
        theme.tag(self.update_status, tone=tone)
        self.update_btn.setEnabled(not busy)

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._label_w = int(160 * max(1.0, theme.scale()))  # cột nhãn cố định, mọi thẻ cùng mép trái
        self.accel: sysinfo.AccelInfo | None = None
        self._bridge = _Bridge()
        self._bridge.bench.connect(self._on_bench)
        self._bridge.bench_done.connect(lambda: self.bench_btn.setEnabled(True))
        self._bridge.cache.connect(lambda t: self.cache_label.setText(t))

        title = QLabel("Cài đặt")
        title.setObjectName("appName")
        sub = QLabel("Giao diện, phần cứng và tuỳ chọn xuất")
        sub.setObjectName("muted")
        recheck = QPushButton("Kiểm tra lại phần cứng")
        recheck.setIcon(icons.icon("refresh", 14, "text_2"))
        recheck.setIconSize(QSize(14, 14))
        recheck.clicked.connect(lambda: self.recheckRequested.emit())
        head = QHBoxLayout()
        tbox = QVBoxLayout()
        tbox.setSpacing(0)
        tbox.addWidget(title)
        tbox.addWidget(sub)
        head.addLayout(tbox)
        head.addStretch(1)
        head.addWidget(recheck, 0, Qt.AlignmentFlag.AlignTop)

        # ----- máy tính -----
        g_sys = QGroupBox("Thông số máy tính")
        self.sys_form = self._form(g_sys)
        self.sys_form.addRow(w.muted("Đang đọc thông số máy…"))

        # ----- tăng tốc -----
        self.verdict = QLabel("Đang kiểm tra FFmpeg và card đồ hoạ…")
        self.verdict.setObjectName("info")
        self.verdict.setWordWrap(True)
        self.accel_grid = QGridLayout()
        self.accel_grid.setHorizontalSpacing(8)
        self.accel_grid.setVerticalSpacing(8)
        g_acc = QGroupBox("FFmpeg && Tăng tốc phần cứng (GPU)")
        av = QVBoxLayout(g_acc)
        av.setSpacing(8)
        av.addWidget(self.verdict)
        av.addLayout(self.accel_grid)

        # ----- đo tốc độ -----
        self.bench_btn = QPushButton("Đo tốc độ mã hoá (khoảng 30 giây)")
        self.bench_btn.setObjectName("accentBtn")
        icons.bind(self.bench_btn, "play", 13, "accent_text")
        self.bench_btn.setIconSize(QSize(13, 13))
        self.bench_btn.clicked.connect(self._run_bench)
        self.bench_rows = QFormLayout()
        self.bench_rows.setVerticalSpacing(8)
        g_bench = QGroupBox("Đo tốc độ mã hoá thực tế")
        bv = QVBoxLayout(g_bench)
        bv.setSpacing(8)
        bv.addWidget(w.muted("Mã hoá thử 10 giây video 1080p bằng từng bộ mã hoá có trên máy. "
                             "Con số càng lớn càng nhanh (×1 = bằng thời gian thực)."))
        bv.addWidget(self.bench_btn, 0, Qt.AlignmentFlag.AlignLeft)
        bv.addLayout(self.bench_rows)
        self._bars: dict[str, tuple[QProgressBar, QLabel]] = {}


        # ----- tuỳ chọn xuất -----
        self.out_dir = QLineEdit(settings.value("pref/output_dir", ""))
        self.out_dir.setPlaceholderText("Mặc định: thư mục Videos")
        self.out_dir.setMinimumWidth(120)
        pick = QPushButton("Chọn…")
        pick.clicked.connect(self._pick_out)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.out_dir, 1)
        row.addWidget(pick)
        self.hwdec = QCheckBox("Giải mã video nguồn bằng GPU (CUDA / D3D11)")
        self.hwdec.setToolTip("Card NVIDIA dùng CUDA, card AMD / Intel dùng D3D11. Thường KHÔNG nhanh hơn với clip "
                              "ngắn (CPU giải mã rất nhanh, card tốn thời gian khởi động). Chỉ nên bật trên máy CPU "
                              "yếu hoặc clip nguồn 4K dài. Card không đọc được clip nào thì app tự chuyển về CPU.")
        self.cut_hwdec = QCheckBox("Dùng card đồ hoạ giải mã khi cắt video")
        self.cut_hwdec.setToolTip("Trang Cắt & đổi tỉ lệ (chia đoạn, đổi tỉ lệ, xuất ảnh) và chuyển H.264 ở trang Tải video: card "
                                  "NVIDIA dùng CUDA (nhanh gấp khoảng 2 lần), card AMD / Intel dùng D3D11 (đỡ việc cho CPU; máy "
                                  "CPU mạnh thì gần như ngang — tắt nếu thấy chậm hơn). App thử "
                                  "trước vài khung của từng video, card không đọc được thì tự dùng CPU.")
        self.open_folder = QCheckBox("Mở thư mục chứa file khi xuất xong")
        self.beep = QCheckBox("Phát âm báo khi xuất xong")
        self.shutdown = QCheckBox("Tắt máy khi chạy xong hàng đợi (có 2 phút để huỷ)")
        self.shutdown.setToolTip("Chỉ áp dụng cho lần chạy hiện tại — mở lại app sẽ tự bỏ tick")
        self.cloud_stage = QCheckBox("Lưu vào Google Drive / OneDrive: xuất ra máy trước rồi tự chép lên")
        self.cloud_stage.setToolTip("Bật (nên dùng): Drive chỉ nhận file đã hoàn chỉnh — ghi thẳng lên Drive dễ lỗi ở "
                                    "bước cuối, nhất là video dài. Cần chỗ trống trên ổ máy bằng cỡ video.\n"
                                    "Tắt: ghi thẳng vào thư mục Drive như thư mục thường.")
        g_exp = QGroupBox("Tuỳ chọn xuất video")
        f = self._form(g_exp)
        f.addRow(self._lab("Thư mục xuất mặc định"), row)
        f.addRow(self.hwdec)
        f.addRow(self.cut_hwdec)
        f.addRow(w.muted("Tốc độ xuất đến chủ yếu từ bộ mã hoá trên card (NVENC/Quick Sync/AMF), app luôn tự dùng. "
                         "Giải mã bằng GPU là tuỳ chọn thêm."))
        f.addRow(self.open_folder)
        f.addRow(self.beep)
        f.addRow(self.shutdown)
        f.addRow(self.cloud_stage)

        # ----- ffmpeg -----
        self.ff_dir = QLineEdit(settings.value("pref/ffmpeg_dir", ""))
        self.ff_dir.setPlaceholderText("Tự động (thư mục bin cạnh app, hoặc PATH)")
        self.ff_dir.setReadOnly(True)
        self.ff_dir.setMinimumWidth(120)
        ff_pick = QPushButton("Chọn…")
        ff_pick.clicked.connect(self._pick_ffmpeg)
        ff_auto = QPushButton("Tự động")
        ff_auto.setObjectName("ghost")
        ff_auto.clicked.connect(lambda: self._set_ffmpeg(""))
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(self.ff_dir, 1)
        r2.addWidget(ff_pick)
        r2.addWidget(ff_auto)
        g_ff = QGroupBox("Đường dẫn FFmpeg")
        f = self._form(g_ff)
        f.addRow(self._lab("Thư mục ffmpeg.exe"), r2)
        f.addRow(w.muted("Chỉ cần đổi khi muốn dùng bản FFmpeg khác. Cần FFmpeg 7 trở lên."))

        # ----- bộ nhớ đệm -----
        self.cache_label = QLabel("…")
        self.cache_label.setObjectName("chip")
        clear = QPushButton("Xoá bộ nhớ đệm")
        clear.setObjectName("danger")
        clear.setIcon(icons.icon("trash", 14, "danger_text"))
        clear.setIconSize(QSize(14, 14))
        clear.clicked.connect(self._clear_cache)
        self.clear_cache_btn = clear
        open_data = QPushButton("Mở thư mục dữ liệu")
        open_data.setObjectName("ghost")
        open_data.setIcon(icons.icon("folder", 14))
        open_data.setIconSize(QSize(14, 14))
        open_data.clicked.connect(lambda: os.startfile(str(ft.data_dir())))  # type: ignore[attr-defined]
        r3_box = QWidget()  # tự xuống dòng khi khung hẹp / chữ to → nút không bị cắt chữ
        r3 = w.FlowLayout(r3_box, spacing=8)
        r3.addWidget(self.cache_label)
        r3.addWidget(open_data)
        r3.addWidget(clear)
        # nơi đặt bộ nhớ đệm: ổ C hay đầy (tới 30 GB khối video) → cho chuyển sang ổ khác
        self.cache_where = w.ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.cache_where.setObjectName("muted")
        self.cache_free = QLabel("")
        self.cache_free.setObjectName("chip")
        move = QPushButton("Đổi nơi lưu…")
        move.setObjectName("pill")
        move.setIcon(icons.icon("folder", 13))
        move.setToolTip("Chọn thư mục ở ổ còn nhiều chỗ (ví dụ D:\\ hoặc E:\\) để chứa bộ nhớ đệm")
        move.clicked.connect(self.pick_cache_dir)
        reset = QPushButton("Về mặc định")
        reset.setObjectName("ghost")
        reset.clicked.connect(lambda: self._set_cache_dir(""))
        self.cache_move_btns = (move, reset)
        r4_box = QWidget()
        r4 = w.FlowLayout(r4_box, spacing=8)
        r4.addWidget(QLabel("Nơi lưu:"))
        r4.addWidget(self.cache_free)
        r4.addWidget(move)
        r4.addWidget(reset)
        g_cache = QGroupBox("Bộ nhớ đệm (Cache)")
        cv = QVBoxLayout(g_cache)
        cv.setSpacing(8)
        cv.addWidget(r3_box)
        cv.addWidget(r4_box)
        cv.addWidget(self.cache_where)
        cv.addWidget(w.muted("Lưu các clip đã mã hoá để lần xuất sau nhanh hơn. Xoá thoải mái khi cần chỗ trống; "
                             "lần xuất sau sẽ mã hoá lại."))

        # ----- giao diện -----
        self.font_combo = QComboBox()
        for label, pt in FONT_SIZES:
            self.font_combo.addItem(label, pt)
        self.font_combo.setCurrentIndex(max(0, self.font_combo.findData(int(settings.value("pref/font_pt", 10)))))
        g_ui = QGroupBox("Giao diện hiển thị")
        f = self._form(g_ui)
        self.font_combo.setMaximumWidth(260)
        f.addRow(self._lab("Cỡ chữ ứng dụng"), self.font_combo)
        # Sáng / Tối / Theo Windows: ba nút có khối sáng trượt, đổi là màu hoà dần sang ngay
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        cur_mode = str(settings.value("pref/theme_mode", theme.MODE) or theme.MODE)
        cur_mode = cur_mode if cur_mode in theme.MODES else "dark"
        for key, ic, tip in (("dark", "moon", "Nền tối, chữ sáng — dịu mắt khi làm buổi tối, xem video rõ màu"),
                             ("light", "sun", "Nền sáng, chữ đậm — dễ đọc ở phòng nhiều ánh sáng"),
                             ("system", "monitor", "Đi theo Windows (Cài đặt → Cá nhân hoá → Màu sắc): "
                                                   "Windows đổi Sáng / Tối thì app đổi theo")):
            b = QPushButton(theme.MODES[key])
            b.setCheckable(True)
            b.setChecked(key == cur_mode)
            b.setIcon(icons.icon(ic, 15, "text_2", active_color="text"))
            b.setToolTip(tip)
            b.setAccessibleName(f"Giao diện {theme.MODES[key]}")
            self.mode_group.addButton(b)
            self.mode_buttons[key] = b
            b.toggled.connect(lambda on, k=key: on and self._save("pref/theme_mode", k))
        self.mode_box = motion.SegmentBox(list(self.mode_buttons.values()))
        self.mode_note = QLabel("")
        self.mode_note.setObjectName("muted")
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(10)
        mode_row.addWidget(self.mode_box)
        mode_row.addWidget(self.mode_note)
        mode_row.addStretch(1)
        mode_wrap = QWidget()
        mode_wrap.setLayout(mode_row)
        f.addRow(self._lab("Giao diện"), mode_wrap)
        self.mode_group.buttonToggled.connect(lambda *_: self._sync_mode_note())
        self._sync_mode_note()
        self.palette_combo = QComboBox()
        for key, (label, accent, _a2, _text, _soft) in theme.PALETTES.items():
            self.palette_combo.addItem(_swatch(accent), label, key)
        self.palette_combo.setIconSize(QSize(14, 14))
        self.palette_combo.setCurrentIndex(max(0, self.palette_combo.findData(
            settings.value("pref/palette", theme.PALETTE))))
        self.palette_combo.setToolTip("Màu của nút chính, thanh chọn, quầng sáng… Đổi là thấy ngay.")
        # bốn chấm màu thay cho ô chọn (ô chọn vẫn là nguồn dữ liệu, ẩn đi): chấm đang dùng có vòng viền
        self.palette_combo.setVisible(False)
        sw_row = QHBoxLayout()
        sw_row.setSpacing(8)
        self._swatches: list[QPushButton] = []
        for key, (label, accent, _a2, _t, _s) in theme.PALETTES.items():
            b = QPushButton("")
            b.setObjectName("ghost")
            b.setProperty("icononly", True)
            b.setFixedSize(36, 36)
            b.setIconSize(QSize(28, 28))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(label)
            b.setAccessibleName(f"Màu {label}")
            b.clicked.connect(lambda _=False, k=key: self.palette_combo.setCurrentIndex(self.palette_combo.findData(k)))
            sw_row.addWidget(b)
            self._swatches.append(b)
        self.palette_name = QLabel("")
        self.palette_name.setObjectName("muted")
        sw_row.addWidget(self.palette_name)
        sw_row.addStretch(1)
        sw_box = QWidget()
        sw_row.setContentsMargins(0, 0, 0, 0)
        sw_box.setLayout(sw_row)
        f.addRow(self._lab("Màu chủ đạo"), sw_box)
        f.addRow(self.palette_combo)
        self.palette_combo.currentIndexChanged.connect(self._sync_swatches)
        self._sync_swatches()
        theme.on_change(self, lambda pg: (pg._sync_swatches(), pg._sync_mode_note()))
        welcome = QPushButton("Xem lại màn hình chào")
        welcome.setObjectName("pill")
        welcome.setIcon(icons.icon("home", 13))
        welcome.setIconSize(QSize(13, 13))
        welcome.clicked.connect(self.welcomeRequested.emit)
        wrow = QHBoxLayout()
        wrow.setContentsMargins(0, 0, 0, 0)
        wrow.addWidget(welcome)
        wrow.addStretch(1)
        f.addRow(wrow)

        right = None
        # ----- giới thiệu: tên app, phiên bản, tác giả -----
        from .theme import APP_NAME, APP_VERSION, AUTHOR
        g_about = QGroupBox("Giới thiệu")
        fa = QFormLayout(g_about)
        fa.setVerticalSpacing(theme.FORM_GAP)
        ver = QLabel(f"<b>{APP_VERSION}</b>")
        ver.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fa.addRow("Ứng dụng", QLabel(f"<b>{APP_NAME}</b>"))
        fa.addRow("Phiên bản", ver)
        fa.addRow("Tác giả", QLabel(AUTHOR.replace("By ", "")))
        from .update_dialog import AUTO_KEY
        self.update_btn = QPushButton("Kiểm tra cập nhật")
        self.update_btn.setObjectName("pill")
        self.update_btn.setIcon(icons.icon("download", 13))
        self.update_btn.setIconSize(QSize(13, 13))
        self.update_btn.setToolTip("Hỏi GitHub xem đã có bản mới chưa; có thì tải và cài ngay trong app")
        self.update_btn.clicked.connect(self.updateCheckRequested.emit)
        self.update_status = w.muted("")
        self.update_status.setWordWrap(True)
        urow = QHBoxLayout()
        urow.setContentsMargins(0, 0, 0, 0)
        urow.setSpacing(theme.SP['md'])
        urow.addWidget(self.update_btn)
        urow.addWidget(self.update_status, 1)
        fa.addRow("Cập nhật", urow)
        self.update_auto = QCheckBox("Tự kiểm tra bản mới khi mở app")
        self.update_auto.setChecked(settings.value(AUTO_KEY, "true") in (True, "true"))
        self.update_auto.toggled.connect(lambda on: settings.setValue(AUTO_KEY, "true" if on else "false"))
        fa.addRow(self.update_auto)
        self.dl_busy = lambda: False  # cửa sổ chính gắn trang Tải video vào đây (đang tải thì không thay / gỡ công cụ)
        self.dl_tools_label = QLabel("")
        self.dl_tools_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.dl_check_btn = QPushButton("Kiểm tra bản mới")
        self.dl_check_btn.setObjectName("pill")
        self.dl_check_btn.setToolTip("Cập nhật yt-dlp / Deno ngay (app vẫn tự kiểm tra mỗi ngày khi mở trang Tải video)")
        self.dl_check_btn.clicked.connect(self._dl_check)
        self.dl_remove_btn = QPushButton("Gỡ")
        self.dl_remove_btn.setObjectName("pill")
        self.dl_remove_btn.setToolTip("Xoá công cụ tải khỏi máy (~150 MB). Lần sau mở trang Tải video sẽ hỏi cài lại.")
        self.dl_remove_btn.clicked.connect(self._dl_remove)
        self._dlChecked.connect(self._dl_checked)
        drow = QHBoxLayout()
        drow.setContentsMargins(0, 0, 0, 0)
        drow.setSpacing(theme.SP['md'])
        drow.addWidget(self.dl_tools_label, 1)
        drow.addWidget(self.dl_check_btn)
        drow.addWidget(self.dl_remove_btn)
        fa.addRow("Công cụ tải", drow)
        self.refresh_dl_tools()
        fa.addRow(w.muted("Báo lỗi: gửi kèm số phiên bản này và file nhật ký (Thư mục dữ liệu → logs)."))
        # bố cục tự cân: màn hình rộng → 2 cột (trái: tuỳ chọn hay đổi · phải: phần cứng), hẹp → 1 cột;
        # cả khối rộng tối đa 1360 px, căn giữa (không còn một cột hẹp giữa màn hình rộng, hai bên trống trơn)
        self._left_groups = (g_ui, g_exp, g_ff, g_cache, g_about)
        self._right_groups = (g_sys, g_acc, g_bench)
        self._one_col_order = (g_ui, g_sys, g_acc, g_exp, g_ff, g_cache, g_bench, g_about)
        column = QWidget()
        column.setMaximumWidth(1360)
        cv_ = QVBoxLayout(column)
        cv_.setContentsMargins(0, 0, 0, 0)
        cv_.setSpacing(theme.SP['lg'])
        cv_.addLayout(head)
        grid = QHBoxLayout()
        grid.setSpacing(theme.SP['lg'])
        self._grid = grid
        self._col_a, self._col_b = QVBoxLayout(), QVBoxLayout()
        for c in (self._col_a, self._col_b):
            c.setSpacing(theme.SP['lg'])
            grid.addLayout(c, 1)
        cv_.addLayout(grid)
        cv_.addStretch(1)
        cols = QHBoxLayout()
        cols.addStretch(1)
        cols.addWidget(column, 100)
        cols.addStretch(1)
        self._cols = cols
        self._two_cols = None
        self._arrange(False)
        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        lay.addLayout(cols, 1)

        for c, key, default in ((self.hwdec, "pref/hwdec", False), (self.cut_hwdec, "pref/cut_hwdec", True),
                                (self.open_folder, "pref/open_folder", True),
                                (self.beep, "pref/beep", True), (self.cloud_stage, "pref/cloud_stage", True)):
            c.setChecked(str(settings.value(key, default)).lower() in ("true", "1"))
            c.toggled.connect(lambda v, k=key: self._save(k, v))
        self.shutdown.toggled.connect(lambda _: self.prefsChanged.emit())
        self.out_dir.editingFinished.connect(lambda: self._save("pref/output_dir", self.out_dir.text().strip()))
        self.font_combo.currentIndexChanged.connect(lambda _: self._save("pref/font_pt", self.font_combo.currentData()))
        self.palette_combo.currentIndexChanged.connect(
            lambda _: self._save("pref/palette", self.palette_combo.currentData()))
        self.refresh_cache()

    # ---------- dữ liệu từ cửa sổ chính ----------
    def _sync_swatches(self, *_) -> None:
        cur = self.palette_combo.currentData()
        for b, (key, (label, accent, *_rest)) in zip(self._swatches, theme.PALETTES.items()):
            b.setIcon(_swatch(accent, key == cur))
            if key == cur:
                self.palette_name.setText(label)

    def _sync_mode_note(self, *_) -> None:
        """"Theo Windows": ghi rõ Windows đang để Sáng hay Tối (biết vì sao app đang sáng / tối)."""
        if self.mode_buttons["system"].isChecked():
            self.mode_note.setText(f"Windows đang để {'Sáng' if theme.system_light() else 'Tối'}")
        else:
            self.mode_note.setText("")

    def set_mode(self, mode: str) -> None:
        """Chọn Sáng / Tối / Theo Windows từ ngoài (test, phím tắt)."""
        if mode in self.mode_buttons:
            self.mode_buttons[mode].setChecked(True)

    def _lab(self, text: str) -> QLabel:
        lb = QLabel(text)
        lb.setMinimumWidth(self._label_w)
        lb.setProperty("role", "fieldlabel")
        return lb

    def _form(self, box: QGroupBox) -> QFormLayout:
        fl = QFormLayout(box)
        fl.setVerticalSpacing(theme.FORM_GAP)
        fl.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        return fl

    def set_system(self, info: sysinfo.SystemInfo) -> None:
        f = self.sys_form
        while f.rowCount():
            f.removeRow(0)
        f.addRow(self._lab("Hệ điều hành"), QLabel(info.os))
        f.addRow(self._lab("CPU"), QLabel(f"{info.cpu} · {info.cores} luồng"))
        f.addRow(self._lab("RAM"), QLabel(f"{info.ram_gb:.0f} GB"))
        for i, g in enumerate(info.gpus or [sysinfo.GPU("Không đọc được")]):
            text = g.name
            details = [x for x in (f"driver {g.driver}" if g.driver else "",
                                   f"{g.vram_mb / 1024:.0f} GB VRAM" if g.vram_mb >= 1024 else "", g.extra) if x]
            lab = QLabel(text + ("\n" + " · ".join(details) if details else ""))
            f.addRow(self._lab("Card đồ hoạ" if i == 0 else ""), lab)
        has_nvidia = any("nvidia" in g.name.lower() for g in info.gpus)
        if info.cuda_version:
            cuda_txt = f"CUDA {info.cuda_version}"
        elif has_nvidia:  # có card nhưng không đọc được số phiên bản: KHÔNG được ghi là "không có card NVIDIA"
            cuda_txt = "Có card NVIDIA (chưa đọc được số phiên bản CUDA)"
        else:
            cuda_txt = "Không có (máy không có card NVIDIA)"
        f.addRow(self._lab("CUDA"), pill(bool(info.cuda_version) or has_nvidia, cuda_txt))
        out = self.out_dir.text().strip() or os.path.expanduser("~/Videos")
        try:
            du = shutil.disk_usage(out if os.path.isdir(out) else os.path.expanduser("~"))
            f.addRow(self._lab("Ổ đĩa xuất"), QLabel(f"còn trống {du.free / 1024 ** 3:.0f} GB / {du.total / 1024 ** 3:.0f} GB"))
        except OSError:
            pass

    def set_accel(self, info: sysinfo.AccelInfo, audio_mf: bool) -> None:
        self.accel = info
        g = self.accel_grid
        while g.count():
            item = g.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if info.error:
            self.verdict.setText(f"Lỗi: {info.error}")
            return
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        g.addWidget(self._lab("FFmpeg"), 0, 0)
        ff = QLabel(f"✓ {info.ffmpeg_version}")
        ff.setObjectName("chipOk")
        ff.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        ff.setFixedHeight(26)
        g.addWidget(ff, 0, 1, 1, 3, left)
        path = w.ElidedLabel(info.ffmpeg_path, Qt.TextElideMode.ElideMiddle)  # đường dẫn dài: rút gọn giữa, đủ trong tooltip
        path.setObjectName("muted")
        path.setToolTip(info.ffmpeg_path)
        g.addWidget(path, 1, 1, 1, 4)
        g.addWidget(self._lab("Giải mã bằng card"), 2, 0)
        g.addWidget(pill(info.cuda_decode, "CUDA" if info.cuda_decode else "CUDA: không", 96), 2, 1, left)
        g.addWidget(pill(info.d3d11_decode, "D3D11" if info.d3d11_decode else "D3D11: không", 96), 2, 2, left)
        r = 3
        for vendor, encs in VENDOR_ROWS:
            g.addWidget(self._lab(vendor), r, 0)
            for c, enc in enumerate(encs):
                g.addWidget(pill(info.encoders.get(enc, False), _short(enc), 96), r, 1 + c, left)
            r += 1
        g.addWidget(self._lab("AAC nhanh (Windows)"), r, 0)
        g.addWidget(pill(audio_mf, "dùng được" if audio_mf else "không có", 96), r, 1, left)
        g.setColumnMinimumWidth(0, self._label_w)
        for c in (1, 2, 3):
            g.setColumnMinimumWidth(c, 96)
        g.setColumnStretch(4, 1)
        card_dec = info.cuda_decode or info.d3d11_decode
        self.hwdec.setEnabled(card_dec)
        if not card_dec:
            self.hwdec.setChecked(False)

        best = next((v for v, encs in VENDOR_ROWS[:3] if info.encoders.get(encs[0])), None)
        if best:
            self.verdict.setText(f"Máy này xuất bằng <b>{best}</b> trên card đồ hoạ — tốc độ cao. "
                                 + ("Giải mã bằng card (CUDA) cũng sẵn sàng. " if info.cuda_decode else
                                    "Giải mã bằng card (D3D11) cũng sẵn sàng. " if info.d3d11_decode else "")
                                 + "Bạn không cần cài thêm gì.")
        else:
            self.verdict.setText("Không dùng được bộ mã hoá trên card đồ hoạ — app sẽ xuất bằng CPU (chậm hơn "
                                 "khoảng 3 lần). Thử cập nhật driver card đồ hoạ rồi bấm 'Kiểm tra lại phần cứng'.")

    def refresh_cache(self) -> None:
        root = ft.cache_root()
        custom = bool(ft.OPTIONS.get("cache_dir"))
        self.cache_where.setText(str(root) + ("" if custom else "  (mặc định)"))
        free = ft.disk_free(root)
        if free >= 0:
            drive = (root.drive or root.anchor).rstrip("\\/")
            self.cache_free.setText(f"Ổ {drive} còn {free / 1024 ** 3:,.1f} GB".replace(",", "."))
            self.cache_free.setObjectName("chipWarn" if free < LOW_DISK else "chipOk")
            self.cache_free.style().unpolish(self.cache_free)
            self.cache_free.style().polish(self.cache_free)

        def work():
            size = ft.cache_size()
            self._bridge.cache.emit(f"Đang dùng {size / 1024 ** 2:,.0f} MB".replace(",", "."))
        threading.Thread(target=work, daemon=True).start()

    # ---------- đo tốc độ ----------
    def _run_bench(self) -> None:
        if not self.accel or self.accel.error:
            return
        encs = [e for e in ("h264_nvenc", "h264_qsv", "h264_amf", "libx264") if self.accel.encoders.get(e)]
        while self.bench_rows.rowCount():
            self.bench_rows.removeRow(0)
        self._bars.clear()
        for e in encs:
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setFormat("đang đo…")
            lab = QLabel("")
            row = QHBoxLayout()
            row.addWidget(bar, 1)
            row.addWidget(lab)
            name = next(v for v, es in VENDOR_ROWS if e in es)
            self.bench_rows.addRow(name, row)
            self._bars[e] = (bar, lab)
        self.bench_btn.setEnabled(False)

        def work():
            for e in encs:  # lần lượt để không tranh nhau tài nguyên
                self._bridge.bench.emit(e, sysinfo.benchmark(e))
            self._bridge.bench_done.emit()
        threading.Thread(target=work, daemon=True).start()

    def _on_bench(self, enc: str, speed: float) -> None:
        bar, lab = self._bars[enc]
        bar.setValue(min(100, int(speed / 10 * 100)))
        bar.setFormat(f"×{speed:.1f}" if speed else "lỗi")
        lab.setText(f"1 phút video ≈ {60 / speed:.0f} giây" if speed else "")

    # ---------- tuỳ chọn ----------
    def _save(self, key: str, value) -> None:
        self.settings.setValue(key, value)
        self.prefsChanged.emit()

    def _pick_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Thư mục xuất mặc định", self.out_dir.text())
        if d:
            self.out_dir.setText(os.path.normpath(d))
            self._save("pref/output_dir", self.out_dir.text())

    def _pick_ffmpeg(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Thư mục chứa ffmpeg.exe và ffprobe.exe", self.ff_dir.text())
        if not d:
            return
        if not (os.path.isfile(os.path.join(d, "ffmpeg.exe")) and os.path.isfile(os.path.join(d, "ffprobe.exe"))):
            QMessageBox.warning(self, "Không đúng thư mục", "Thư mục này không có cả ffmpeg.exe và ffprobe.exe.")
            return
        self._set_ffmpeg(os.path.normpath(d))

    def _set_ffmpeg(self, folder: str) -> None:
        self.ff_dir.setText(folder)
        self.settings.setValue("pref/ffmpeg_dir", folder)
        ft.set_custom_dir(folder or None)
        self.recheckRequested.emit()

    def set_job_running(self, running: bool) -> None:
        """Đang xuất: khoá nút xoá bộ nhớ đệm (xoá giữa chừng làm hỏng lượt xuất đang ghép khối)."""
        self.clear_cache_btn.setEnabled(not running)
        self.clear_cache_btn.setToolTip("Đang xuất file — chờ xuất xong rồi mới xoá được." if running else "")
        for b in self.cache_move_btns:
            b.setEnabled(not running)

    def _clear_cache(self) -> None:
        if QMessageBox.question(self, "Xoá bộ nhớ đệm", "Xoá các clip đã mã hoá sẵn và các bản xem thử nối? Lần xuất sau sẽ chậm hơn một chút.") \
                != QMessageBox.StandardButton.Yes:
            return
        ft.clear_cache()
        self.refresh_cache()
        self.cacheChanged.emit()

    def pick_cache_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa bộ nhớ đệm (nên ở ổ còn nhiều chỗ)",
                                             ft.OPTIONS.get("cache_dir") or "")
        if d:
            self._set_cache_dir(os.path.join(d, "KTLoopStation-cache") if os.path.basename(d) != "KTLoopStation-cache"
                                else d)

    def _set_cache_dir(self, path: str) -> None:
        """Chuyển bộ nhớ đệm sang chỗ mới (khối cũ không mang theo — lần xuất sau mã hoá lại). Hỏi có xoá chỗ cũ."""
        cur = ft.OPTIONS.get("cache_dir") or ""
        if os.path.normcase(path) == os.path.normcase(cur):
            return
        if path and not ft.usable_dir(path):
            QMessageBox.warning(self, "Không dùng được", f"Không ghi được vào thư mục:\n{path}")
            return
        old = ft.cache_root()
        box = QMessageBox(self)
        box.setWindowTitle("Đổi nơi lưu bộ nhớ đệm")
        box.setText(f"Chuyển bộ nhớ đệm sang:\n{path or 'thư mục dữ liệu mặc định (ổ C)'}\n\n"
                    f"Bộ nhớ đệm cũ ở {old} ({ft.cache_size() / 1024 ** 3:,.1f} GB) không mang theo — lần xuất sau "
                    "mã hoá lại. Xoá chỗ cũ để lấy lại dung lượng?".replace(",", "."))
        wipe = box.addButton("Chuyển và xoá chỗ cũ", QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Chuyển, giữ chỗ cũ", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Huỷ", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() not in (wipe, keep):
            return
        if box.clickedButton() is wipe:
            ft.clear_cache()
        ft.OPTIONS["cache_dir"] = path
        self.settings.setValue("pref/cache_dir", path)
        self.refresh_cache()
        self.cacheChanged.emit()

    # ---------- đọc tuỳ chọn ----------
    def pref(self, key: str, default=False) -> bool:
        return str(self.settings.value(key, default)).lower() in ("true", "1")

    def _arrange(self, two: bool) -> None:
        """Đặt các thẻ vào 1 hoặc 2 cột (giữ nguyên thẻ, chỉ đổi chỗ — không dựng lại)."""
        if two == self._two_cols:
            return
        self._two_cols = two
        for c in (self._col_a, self._col_b):
            while c.count():
                item = c.itemAt(0)
                if item.widget() is not None:
                    # removeWidget (không phải takeAt): gỡ sạch mục bố cục cũ — nếu còn sót, thẻ đổi nội dung
                    # (ví dụ thẻ GPU điền kết quả kiểm tra) không tự cao lên, chữ bị chồng
                    c.removeWidget(item.widget())
                else:
                    c.takeAt(0)
        if two:
            for g in self._left_groups:
                self._col_a.addWidget(g)
            for g in self._right_groups:
                self._col_b.addWidget(g)
            self._col_b.addStretch(1)
        else:
            for g in self._one_col_order:
                self._col_a.addWidget(g)
        self._col_a.addStretch(1)
        self._grid.setStretch(1, 1 if two else 0)  # một cột: cột phải rỗng không chiếm nửa bề ngang

    # ---------- công cụ tải video ----------
    def refresh_dl_tools(self, note: str = "") -> None:
        from ..core import dl_tools
        v = dl_tools.versions()
        if dl_tools.installed():
            text = f"yt-dlp {v.get('yt-dlp', '?')} · Deno {v.get('deno', '?')}"
        else:
            text = "Chưa cài (cài ở trang Tải video)"
        self.dl_tools_label.setText(text + (f" — {note}" if note else ""))
        self.dl_check_btn.setEnabled(dl_tools.installed())
        self.dl_remove_btn.setEnabled(dl_tools.installed())

    def _dl_check(self) -> None:
        from datetime import date

        from ..core import dl_tools
        self.dl_check_btn.setEnabled(False)
        self.refresh_dl_tools("đang kiểm tra…")
        busy = self.dl_busy
        threading.Thread(target=lambda: self._dlChecked.emit(dl_tools.update_if_newer(busy, date.today(), True)),
                         daemon=True).start()

    def _dl_checked(self, done: list) -> None:
        self.refresh_dl_tools("đã cập nhật" if done else "đang là bản mới nhất (hoặc chưa kiểm tra được)")
        if done:
            self.dlToolsChanged.emit()

    def _dl_remove(self) -> None:
        from ..core import dl_tools
        if self.dl_busy():
            self.refresh_dl_tools("đang tải video — dừng tải trước khi gỡ")
            return
        if QMessageBox.question(self, "Gỡ công cụ tải", "Gỡ công cụ tải video (yt-dlp, Deno) khỏi máy?") \
                != QMessageBox.StandardButton.Yes:
            return
        dl_tools.uninstall()
        self.refresh_dl_tools()
        self.dlToolsChanged.emit()

    def adapt(self, width: int, height: int = 0) -> None:
        """Rộng ≥ 1180 px: 2 cột cân nhau; hẹp hơn: 1 cột."""
        self._arrange(width >= 1180)

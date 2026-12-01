"""Trang Xuất: codec, độ phân giải, fps, encoder, nơi lưu, nút xuất / thêm vào hàng đợi, tiến trình, nhật ký.

Hàng đợi nằm ở trang riêng (queue_page.py)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget, QButtonGroup, QGridLayout,
    QRadioButton,
)

from ..core import cloud, encoders, ffmpeg_tools
from ..core.project import ExportSettings, MusicSettings, format_hms, parse_hms
from ..core.render_queue import QueueItem
from . import effects, icons, motion, theme
from . import widgets as w
from .video_tab import combo, hms_edit, quick_buttons, set_combo

AUDIO_LENGTH = [("target", "Theo thời lượng đích"), ("rounds", "Theo số lượt phát playlist")]


MAX_FPS_ROWS = 8  # bảng chọn clip giữ nguyên fps: hiện tối đa 8 clip


class ExportTab(QWidget):
    SIZE_TIP = ("Mã hoá thử vài giây của từng clip với đúng cấu hình đang chọn rồi nhân theo "
                "độ dài video — sai số thường dưới 10%.")

    changed = Signal()
    startRequested = Signal()
    cancelRequested = Signal()
    queueAddRequested = Signal()
    queueViewRequested = Signal()  # "Hàng đợi: N chờ — Xem" ở chân trang: sang trang Hàng đợi
    emptyActionRequested = Signal(int)  # nút ở màn hình trống: chuyển tới trang (0 = Video, 1 = Nhạc)

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._loading = False
        self._running = False
        self._can_export = False
        self.available: dict[str, list[str]] | None = None
        self.last_output: str | None = None

        self.preset = QComboBox()
        for p in encoders.PRESETS.values():
            self.preset.addItem(p.label, p.key)
        self.resolution = QComboBox()
        for k, (label, _, _) in encoders.RESOLUTIONS.items():
            self.resolution.addItem(label, k)
        self.fps = QComboBox()
        for k, label in encoders.FPS_CHOICES.items():
            self.fps.addItem(label, k)
        self.encoder = QComboBox()
        self.encoder.addItem("Đang kiểm tra card đồ hoạ…", "auto")
        self.encoder.setEnabled(False)
        self.quality = QComboBox()
        for k, v in encoders.QUALITY_LABELS.items():
            self.quality.addItem(v, k)
        self.audio = QComboBox()
        for k, v in encoders.AUDIO_LABELS.items():
            self.audio.addItem(v, k)
        # ----- giới hạn dung lượng + dự đoán -----
        self.cap = QComboBox()
        for k, v in encoders.BITRATE_CAPS.items():
            self.cap.addItem(v, k)
        self.cap.setToolTip("Bitrate = số dữ liệu hình mỗi giây, quyết định gần như toàn bộ độ nặng file.\n"
                            "Chặn thấp hơn → file nhẹ hơn; cảnh nhiều chi tiết sẽ mềm hơn một chút.")
        self.cap_mbps = QDoubleSpinBox()
        self.cap_mbps.setRange(0.5, 200.0)
        self.cap_mbps.setDecimals(1)
        self.cap_mbps.setSingleStep(1.0)
        self.cap_mbps.setSuffix(" Mbps")
        self.cap_mbps.setValue(8.0)
        self.cap_mbps.setToolTip("Bitrate hình tối đa. Mỗi 1 Mbps ≈ 450 MB cho mỗi giờ video.")
        self.cap_gb = QDoubleSpinBox()
        self.cap_gb.setRange(0.1, 2000.0)
        self.cap_gb.setDecimals(1)
        self.cap_gb.setSingleStep(1.0)
        self.cap_gb.setSuffix(" GB")
        self.cap_gb.setValue(10.0)
        self.cap_gb.setToolTip("Dung lượng tối đa mong muốn của cả file (app tự tính bitrate theo độ dài video)")
        cap_row = QHBoxLayout()
        cap_row.setContentsMargins(0, 0, 0, 0)
        cap_row.setSpacing(6)
        cap_row.addWidget(self.cap, 1)
        cap_row.addWidget(self.cap_mbps)
        cap_row.addWidget(self.cap_gb)
        self.cap_hint = QLabel("")  # gợi ý số Mbps theo độ phân giải đang xuất (ngay dưới ô chọn)
        self.cap_hint.setObjectName("muted")
        self.cap_hint.setWordWrap(True)
        self.cap_hint.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        cap_col = QVBoxLayout()
        cap_col.setContentsMargins(0, 0, 0, 0)
        cap_col.setSpacing(4)
        cap_col.addLayout(cap_row)
        cap_col.addWidget(self.cap_hint)
        cap_box = QWidget()
        cap_box.setLayout(cap_col)
        self._fmt = (1920, 1080, 30.0)  # cỡ khung + fps đang xuất (main_window cập nhật theo dòng thời gian)
        self.size_label = QLabel("—")
        self.size_label.setObjectName("sizeEst")
        self.size_label.setProperty("busy", False)
        self.size_label.setToolTip(self.SIZE_TIP)

        label_w = int(150 * max(1.0, theme.scale()))  # cột nhãn cố định: ô nhập ở mọi thẻ bắt đầu cùng một mép trái

        def lab(text: str) -> QLabel:
            lb = QLabel(text)
            lb.setMinimumWidth(label_w)
            lb.setProperty("role", "fieldlabel")
            return lb

        def form(box: QGroupBox) -> QFormLayout:
            fl = QFormLayout(box)
            fl.setVerticalSpacing(theme.FORM_GAP)
            fl.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            return fl

        g_fmt = QGroupBox("Định dạng && Chất lượng Video")
        f = form(g_fmt)
        f.addRow(lab("Chuẩn nén (Codec)"), self.preset)
        # gợi ý theo clip gốc: đổi độ phân giải / fps là làm lại từng khung (phóng to không nét hơn, tăng fps chỉ lặp khung)
        self.fmt_hint = QLabel("")
        self.fmt_hint.setObjectName("muted")
        self.fmt_hint.setWordWrap(True)
        self.fmt_hint.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.fmt_hint.setToolTip("Đổi độ phân giải / khung hình mỗi giây là làm lại từng khung hình:\n"
                                 "• lớn hơn clip gốc: hình to ra nhưng không nét thêm, file nặng hơn\n"
                                 "• fps cao hơn clip gốc: chỉ lặp lại khung cũ, không mượt hơn\n"
                                 "Mẹo YouTube: tải bản 2K thì YouTube nén tốt hơn — chỉ chọn khi cố ý (nhớ hạ bitrate).")
        self.match_btn = QPushButton("Theo clip gốc")
        theme.tag(self.match_btn, variant="tonal")
        self.match_btn.setToolTip("Đặt độ phân giải và khung hình/giây bằng clip gốc (clip phát nhiều nhất)")
        self.match_btn.clicked.connect(self._match_source)
        self.match_btn.hide()
        self._src = None  # (rộng, cao, fps) của clip chính — main_window cập nhật
        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(theme.SP['md'])
        hint_row.addWidget(self.fmt_hint, 1)
        hint_row.addWidget(self.match_btn, 0, Qt.AlignmentFlag.AlignTop)
        res_col = QVBoxLayout()
        res_col.setContentsMargins(0, 0, 0, 0)
        res_col.setSpacing(4)
        res_col.addWidget(self.resolution)
        res_col.addLayout(hint_row)
        res_box = QWidget()
        res_box.setLayout(res_col)
        res_lab = lab("Độ phân giải")
        res_lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        res_lab.setContentsMargins(0, 6, 0, 0)
        f.addRow(res_lab, res_box)
        f.addRow(lab("Khung hình/giây"), self.fps)
        f.addRow(lab("Bộ mã hoá (GPU/CPU)"), self.encoder)
        self.quality.setToolTip("Độ nét phần HÌNH ẢNH của video. Không ảnh hưởng tới âm thanh.\n"
                                "Đây là thứ quyết định gần như toàn bộ dung lượng file.")
        self.audio.setToolTip("Chất lượng ÂM THANH của video (nhạc + tiếng gốc + tiếng nền), độc lập với hình ảnh.\n"
                              "192 kbps đã đủ cho YouTube; 320 kbps chỉ thêm khoảng 60 MB mỗi giờ nhưng xuất chậm hơn.")
        f.addRow(lab("Chất lượng hình ảnh"), self.quality)
        f.addRow(lab("Chất lượng âm thanh"), self.audio)
        bit_lab = lab("Bitrate hình")
        bit_lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        bit_lab.setContentsMargins(0, 6, 0, 0)  # thẳng hàng với ô chọn (dòng gợi ý nằm dưới)
        f.addRow(bit_lab, cap_box)
        # tuỳ chọn ít khi cần đổi: gấp lại cho gọn (app tự chọn tốt nhất)
        self.adv_btn = QPushButton("Tuỳ chọn nâng cao")
        self.adv_btn.setObjectName("ghost")
        self.adv_btn.setProperty("align", "left")
        self.adv_btn.setIconSize(QSize(12, 12))
        self.adv_btn.setToolTip("Chuẩn nén (codec), khung hình/giây, bộ mã hoá, chất lượng âm thanh. App tự chọn mức tốt nhất.")
        self.adv_btn.setCheckable(True)
        f.addRow(self.adv_btn)
        self._fmt_form = f
        self._adv_widgets = (self.preset, self.fps, self.encoder, self.audio)

        def show_adv(on: bool) -> None:
            for wd in self._adv_widgets:
                f.setRowVisible(wd, on)
            self.adv_btn.setIcon(icons.icon("up" if on else "down", 12, "text_2"))
            self.settings.setValue("ui/export_advanced", "true" if on else "false")

        self.adv_btn.toggled.connect(show_adv)
        self.adv_btn.setChecked(self.settings.value("ui/export_advanced", "false") in (True, "true"))
        show_adv(self.adv_btn.isChecked())

        # ----- xuất nhạc (kiểu "Chỉ nhạc") -----
        self.exp_format = combo([(k, f.label) for k, f in encoders.AUDIO_FORMATS.items()])
        self.exp_info = QLabel("")
        self.exp_info.setObjectName("muted")
        self.exp_info.setWordWrap(True)
        self.g_audio = QGroupBox("Định dạng File nhạc")
        f_aud = form(self.g_audio)
        f_aud.addRow(lab("Định dạng xuất"), self.exp_format)
        f_aud.addRow(self.exp_info)
        f_aud.addRow(w.muted("Độ dài file nhạc (ví dụ 10 bài → 1 giờ) chỉnh ở trang <b>2. Nhạc</b>, "
                             "thẻ <b>Độ dài file nhạc</b> trên cùng bên phải."))
        self.g_audio.hide()
        self.g_video = g_fmt
        self.exp_format.currentIndexChanged.connect(self._emit)
        self.mode = "video_music"

        self.out_dir = QLineEdit()
        browse = QPushButton("Chọn…")
        browse.clicked.connect(self._browse)
        open_dir = QPushButton()  # chỉ biểu tượng: nhường chỗ cho ô đường dẫn (thấy được cả đường dẫn)
        open_dir.setIcon(icons.icon("folder", 14))
        open_dir.setIconSize(QSize(14, 14))
        open_dir.setFixedWidth(36)
        open_dir.setToolTip("Mở thư mục xuất trong Windows Explorer")
        open_dir.clicked.connect(lambda: self.out_dir.text() and w.open_with_default_app(self.out_dir.text()))
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.out_dir, 1)
        row.addWidget(browse)
        row.addWidget(open_dir)
        self.filename = QLineEdit()
        self.filename.setPlaceholderText("Để trống = tự đặt theo Tên dự án + Ngày giờ")
        self.tracklist = w.ElidedCheckBox("Xuất kèm tracklist .txt (dán vào mô tả YouTube để tạo Chapter)")
        self.project_copy = w.ElidedCheckBox("Lưu kèm bản sao dự án (.lsproj) cạnh file xuất để dùng lại sau")
        self.own_folder = w.ElidedCheckBox("Mỗi video một thư mục riêng (video + các file kèm nằm chung)")
        self.own_folder.setToolTip("Ví dụ: Thư mục lưu › Ten-video › Ten-video.mp4 cùng file mốc thời gian, tracklist…")
        self.markers = w.ElidedCheckBox("Xuất kèm file mốc thời gian cho editor (đoạn LOOP / đoạn THƯỜNG)")
        self.markers.setToolTip("4 file: .txt để đọc, .csv mở bằng Excel, .srt kéo vào Premiere / CapCut / DaVinci "
                                "thành track chữ trên timeline, .edl nhập marker vào DaVinci Resolve. "
                                "Đoạn THƯỜNG là cảnh chèn — chỗ editor thêm sound effect.")
        g_out = QGroupBox("Nơi lưu && File xuất kèm")
        f_out = form(g_out)
        f_out.addRow(lab("Thư mục lưu"), row)
        self.cloud_note = w.muted("")
        self.cloud_note.hide()
        f_out.addRow(self.cloud_note)
        f_out.addRow(lab("Tên file"), self.filename)
        # file xuất kèm: một dòng tóm tắt, bấm "Chọn ▾" mới mở 4 ô tick (trước đây 4 câu dài luôn hiện)
        self.extras_summary = QLabel("")
        self.extras_summary.setObjectName("muted")
        self.extras_summary.setWordWrap(True)
        self.extras_toggle = QPushButton("Chọn ▾")
        self.extras_toggle.setObjectName("ghost")
        self.extras_toggle.setCheckable(True)
        self.extras_toggle.setToolTip("Chọn file xuất kèm: thư mục riêng, mốc thời gian cho editor, tracklist, bản sao dự án")
        ex_row = QHBoxLayout()
        ex_row.setSpacing(8)
        ex_row.addWidget(self.extras_summary, 1)
        ex_row.addWidget(self.extras_toggle)
        f_out.addRow(lab("File kèm"), ex_row)
        self.extras_box = QWidget()
        exb = QVBoxLayout(self.extras_box)
        exb.setContentsMargins(0, 0, 0, 0)
        exb.setSpacing(4)
        for cb in (self.own_folder, self.markers, self.tracklist, self.project_copy):
            exb.addWidget(cb)
            cb.toggled.connect(self._update_extras_summary)
        f_out.addRow(self.extras_box)
        self.extras_toggle.toggled.connect(lambda on: self.set_extras_open(on, remember=True))
        self.set_extras_open(self.settings.value("ui/export_extras_open", "false") in (True, "true"))
        self._update_extras_summary()

        # ----- thẻ tóm tắt (đầu trang) -----
        summary_card = QWidget()
        summary_card.setObjectName("quickBar")
        sc = QHBoxLayout(summary_card)
        sc.setContentsMargins(theme.SP['xl'], theme.SP['lg'], theme.SP['xl'], theme.SP['lg'])
        sc.setSpacing(theme.SP['xl'])
        self.summary = QLabel("")
        self.summary.setObjectName("info")
        self.summary.setWordWrap(True)
        self.summary.setProperty("plain", True)  # trong thẻ: không khung riêng
        sc.addWidget(self.summary, 1)
        size_box = QVBoxLayout()
        size_box.setSpacing(2)
        size_cap = QLabel("Dung lượng dự đoán")
        size_cap.setObjectName("muted")
        size_cap.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        size_box.addWidget(size_cap)
        size_box.addWidget(self.size_label)
        self.size_warn = QLabel("")  # cảnh báo ổ đĩa không đủ chỗ (chỉ hiện khi có)
        self.size_warn.setProperty("role", "match")
        self.size_warn.setProperty("tone", "danger")
        self.size_warn.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.size_warn.setVisible(False)
        size_box.addWidget(self.size_warn)
        sc.addLayout(size_box)
        self.summary_card = summary_card
        self._build_fps_card()

        # ----- màn hình trống: chưa có gì để xuất -----
        self.empty_card = QWidget()
        ev = QVBoxLayout(self.empty_card)
        ev.setContentsMargins(0, 32, 0, 24)
        ev.setSpacing(10)
        ev.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        tile = QLabel()
        tile.setObjectName("homeBadge")
        tile.setProperty("tone", "accent")
        icons.bind(tile, "export", 22, "accent_text")
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setFixedSize(48, 48)
        self.empty_title = QLabel("Chưa có gì để xuất")
        self.empty_title.setObjectName("h2")
        self.empty_text = QLabel("")
        self.empty_text.setObjectName("muted")
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_btn = QPushButton("Thêm clip")
        self.empty_btn.setObjectName("primary")
        self.empty_btn.setIcon(icons.icon("plus", 15, "text_on_accent"))
        self.empty_btn.setIconSize(QSize(15, 15))
        self.empty_btn.clicked.connect(lambda: self.emptyActionRequested.emit(self._empty_target))
        self._empty_target = 0
        for wd, al in ((tile, Qt.AlignmentFlag.AlignHCenter), (self.empty_title, Qt.AlignmentFlag.AlignHCenter),
                       (self.empty_text, Qt.AlignmentFlag.AlignHCenter), (self.empty_btn, Qt.AlignmentFlag.AlignHCenter)):
            ev.addWidget(wd, 0, al)
        self.empty_card.setVisible(False)

        # ----- thanh hành động dính đáy (luôn hiện, không bị cắt): một nút chính "Xuất" -----
        footer = self.footer = QWidget()
        footer.setObjectName("exportFooter")
        fv = QVBoxLayout(footer)
        fv.setContentsMargins(theme.SP['xl'], theme.SP['md'], theme.SP['xl'], theme.SP['md'])
        fv.setSpacing(theme.SP['md'])

        self.start_btn = QPushButton("Bắt đầu xuất video")
        self.start_btn.setObjectName("primary")
        self.start_btn.setIcon(icons.icon("play", 15, "text_on_accent"))
        self.start_btn.setIconSize(QSize(15, 15))
        self.start_btn.setMinimumHeight(40)
        self.start_btn.clicked.connect(lambda: self.startRequested.emit())

        self.queue_add_btn = QPushButton("Thêm vào hàng đợi")
        self.queue_add_btn.setIcon(icons.icon("plus", 15, "text_2"))
        self.queue_add_btn.setIconSize(QSize(15, 15))
        self.queue_add_btn.setMinimumHeight(40)
        self.queue_add_btn.setToolTip("Lưu cấu hình hiện tại thành một mục chờ xuất. Thêm nhiều dự án rồi chạy "
                                      "lần lượt qua đêm.")
        self.queue_add_btn.clicked.connect(lambda: self.queueAddRequested.emit())
        self._add_tip = self.queue_add_btn.toolTip()

        # chỉ hiện khi dùng được: đang xuất mới có Huỷ, xuất xong mới có Hiện file
        self.cancel_btn = QPushButton("Huỷ xuất")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setIcon(icons.icon("stop", 14, "danger_text"))
        self.cancel_btn.setIconSize(QSize(14, 14))
        self.cancel_btn.setMinimumHeight(40)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(lambda: self.cancelRequested.emit())

        self.open_out_btn = QPushButton("Hiện file vừa xuất")
        self.open_out_btn.setIcon(icons.icon("folder", 14, "text_2"))
        self.open_out_btn.setIconSize(QSize(14, 14))
        self.open_out_btn.setMinimumHeight(40)
        self.open_out_btn.setEnabled(False)
        self.open_out_btn.setVisible(False)
        self.open_out_btn.clicked.connect(self._open_output)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("%p%")
        self._prog_anim = QPropertyAnimation(self.progress, b"value", self)
        self._prog_anim.setDuration(140)
        self._prog_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._shimmer = effects.Shimmer(self.progress)  # vệt sáng chạy trên thanh tiến trình lúc đang xuất
        self.status = w.ElidedLabel("Sẵn sàng xuất.")
        self.status.setObjectName("muted")

        self.prog_row = QWidget()
        prog_row = QHBoxLayout(self.prog_row)
        prog_row.setContentsMargins(0, 0, 0, 0)
        prog_row.setSpacing(12)
        prog_row.addWidget(self.progress, 2)
        prog_row.addWidget(self.status, 3)
        self.prog_row.setVisible(False)

        self.footer_info = w.ElidedLabel("")
        self.footer_info.setObjectName("muted")
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_row.addWidget(self.footer_info, 1)
        # hàng đợi đã thành trang riêng: ở đây chỉ một dòng nhỏ "Hàng đợi: 3 chờ — Xem" (không có mục chờ thì ẩn)
        self.queue_link = QPushButton("")
        self.queue_link.setObjectName("ghost")
        self.queue_link.setIcon(icons.icon("queue", 14))
        self.queue_link.setIconSize(QSize(14, 14))
        self.queue_link.setToolTip("Mở trang Hàng đợi: xem, sửa, đổi tên, chạy các video đang chờ")
        self.queue_link.clicked.connect(lambda: self.queueViewRequested.emit())
        self.queue_link.setVisible(False)
        act_row.addWidget(self.queue_link)
        for b in (self.open_out_btn, self.cancel_btn, self.queue_add_btn, self.start_btn):
            act_row.addWidget(b)
        fv.addWidget(self.prog_row)
        fv.addLayout(act_row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)

        # ----- nhật ký -----
        g_log = QGroupBox("Nhật ký xử lý (FFmpeg Log)")
        lv_log = QVBoxLayout(g_log)
        lv_log.setContentsMargins(10, 6, 10, 8)
        lv_log.setSpacing(6)
        lv_log.addWidget(self.log, 1)
        log_bar = QHBoxLayout()
        log_hint = w.ElidedLabel("Chi tiết từng bước chuẩn hoá, ghép khối và dựng âm thanh.")
        log_hint.setObjectName("muted")
        log_bar.addWidget(log_hint, 1)
        btn_clear_log = QPushButton("Xoá nhật ký")
        btn_clear_log.setObjectName("ghost")
        btn_clear_log.clicked.connect(self.log.clear)
        log_bar.addWidget(btn_clear_log)
        lv_log.addLayout(log_bar)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(g_fmt, 1)
        top.addWidget(self.g_audio, 1)
        top.addWidget(g_out, 1)
        self.top_layout = top
        self._top_widgets = (g_fmt, self.g_audio, g_out)
        self._empty = None
        self.log.setMinimumHeight(105)

        # nội dung cuộn được; thanh hành động nằm ngoài vùng cuộn nên không bao giờ bị cắt
        content = QWidget()
        cl = QVBoxLayout(content)
        theme.page_layout(cl)
        cl.addWidget(self.empty_card)
        cl.addWidget(summary_card)
        cl.addWidget(self.fps_card)
        cl.addLayout(top)
        cl.addWidget(g_log, 1)
        g_log.setMinimumHeight(280)
        scroll = QScrollArea()
        scroll.setWidget(content)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content_scroll = scroll
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(scroll, 1)
        lay.addWidget(footer)

        for cb in (self.preset, self.resolution, self.fps, self.encoder, self.quality, self.audio, self.cap):
            cb.currentIndexChanged.connect(self._emit)
            # long item texts must not set the page's minimum width (bigger fonts)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(12)
        self.cap.currentIndexChanged.connect(self._update_cap_ui)
        for sb in (self.cap_mbps, self.cap_gb):
            sb.valueChanged.connect(self._emit)
        self.cap_mbps.valueChanged.connect(self._update_cap_ui)
        self._update_cap_ui()
        self.out_dir.textChanged.connect(self._emit)
        self.out_dir.textChanged.connect(self._update_cloud_note)
        self.filename.textChanged.connect(self._emit)
        for c in (self.tracklist, self.project_copy, self.own_folder, self.markers):
            c.toggled.connect(self._emit)

    # ---------- dữ liệu ----------
    def load(self, ex: ExportSettings) -> None:
        self._loading = True
        set_combo(self.preset, ex.preset)
        set_combo(self.resolution, ex.resolution)
        set_combo(self.fps, ex.fps)
        self._wanted_encoder = ex.encoder
        set_combo(self.encoder, ex.encoder)
        set_combo(self.quality, ex.quality)
        set_combo(self.audio, ex.audio)
        default_dir = str(Path.home() / "Videos")
        self.out_dir.setText(ex.output_dir or self.settings.value("pref/output_dir", "")
                             or self.settings.value("dir/output", default_dir))
        self.filename.setText(ex.filename)
        self.tracklist.setChecked(ex.tracklist)
        self.project_copy.setChecked(ex.save_project_copy)
        set_combo(self.cap, ex.bitrate_cap)
        self.cap_mbps.setValue(ex.cap_mbps)
        self.cap_gb.setValue(ex.cap_gb)
        self.own_folder.setChecked(ex.own_folder)
        self.markers.setChecked(ex.markers)
        self._update_cap_ui()
        self._loading = False

    def collect(self) -> ExportSettings:
        return ExportSettings(
            preset=self.preset.currentData(),
            resolution=self.resolution.currentData(),
            fps=self.fps.currentData(),
            encoder=(self.encoder.currentData() if self.encoder.isEnabled()
                     else getattr(self, "_wanted_encoder", "auto")) or "auto",
            quality=self.quality.currentData(),
            audio=self.audio.currentData(),
            output_dir=self.out_dir.text().strip(),
            filename=self.filename.text().strip(),
            tracklist=self.tracklist.isChecked(),
            save_project_copy=self.project_copy.isChecked(),
            bitrate_cap=self.cap.currentData() or "off",
            cap_mbps=self.cap_mbps.value(),
            cap_gb=self.cap_gb.value(),
            own_folder=self.own_folder.isChecked(),
            markers=self.markers.isChecked(),
        )

    # ---------- clip khác fps: bảng từng clip, người dùng chọn clip cần giữ nguyên ----------
    def _build_fps_card(self) -> None:
        """Thẻ hiện khi các clip khác fps (vd Content 30 + loop 24): bảng từng clip (fps, số lần phát, khi xuất ra
        sao). Chọn clip cần giữ nguyên chất lượng → video xuất theo fps của clip đó. App chỉ đề xuất, không tự đổi ngầm."""
        card = QFrame()
        card.setObjectName("featureCard")
        theme.tag(card, state="on")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        ic = QLabel()
        icons.bind(ic, "film", 16, "accent_text")
        ic.setFixedSize(16, 16)
        title = QLabel("Các clip khác fps — chọn clip cần giữ nguyên")
        title.setObjectName("featureTitle")
        head.addWidget(ic)
        head.addWidget(title)
        head.addStretch(1)
        lay.addLayout(head)
        hint = w.muted("Video chỉ có <b>một</b> fps: chọn clip cần giữ nguyên chất lượng, video xuất theo fps của clip đó. "
                       "Clip khác fps được đổi theo — cột <b>Khi xuất</b> ghi rõ từng clip.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.fps_suggest = QLabel("")  # đề xuất + cái giá phải trả: giữ fps cao thì mọi clip còn lại buộc phải nâng lên
        self.fps_suggest.setWordWrap(True)
        lay.addWidget(self.fps_suggest)
        self.fps_grid_box = QWidget()
        self.fps_grid = QGridLayout(self.fps_grid_box)
        self.fps_grid.setContentsMargins(0, 2, 0, 0)
        self.fps_grid.setHorizontalSpacing(14)
        self.fps_grid.setVerticalSpacing(3)
        self.fps_grid.setColumnStretch(3, 1)
        lay.addWidget(self.fps_grid_box)
        card.hide()
        self.fps_card = card
        self._fps_group = QButtonGroup(self)
        self._fps_rows: list[tuple[QRadioButton, QLabel, float]] = []
        self._fps_sig = None

    def set_fps_mix(self, clips: list[tuple[str, float, str]], out_fps: float, main_fps: float) -> None:
        """`clips`: [(tên clip, fps, số lần phát "×57")] — mỗi file một dòng. Chỉ một fps → ẩn thẻ."""
        fps_set = {f for _n, f, _p in clips}
        self.fps_card.setVisible(len(fps_set) > 1)
        if len(fps_set) < 2:
            return
        top = max(fps_set)
        sig = tuple(clips)
        if sig != self._fps_sig:  # đổi bộ clip: dựng lại bảng
            self._fps_sig = sig
            while self.fps_grid.count():
                item = self.fps_grid.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            for b in self._fps_group.buttons():
                self._fps_group.removeButton(b)
            self._fps_rows = []
            for col, text in enumerate(("Giữ nguyên", "fps", "Phát", "Khi xuất")):
                h = QLabel(f"<b>{text}</b>")
                h.setObjectName("muted")
                self.fps_grid.addWidget(h, 0, col)
            shown = clips[:MAX_FPS_ROWS]
            for r, (name, f, plays) in enumerate(shown, start=1):
                rb = QRadioButton(name + ("  · đề xuất" if f == top else ""))
                rb.setToolTip(f"Giữ nguyên {name} ({f:g} fps): video xuất {f:g} fps")
                rb.clicked.connect(lambda _=False, f=f: self._pick_fps(f, top, main_fps))
                self._fps_group.addButton(rb)
                fps_lab = QLabel(f"{f:g}")
                plays_lab = QLabel(plays)
                eff = QLabel("")
                eff.setWordWrap(True)
                for c, wd in enumerate((rb, fps_lab, plays_lab, eff)):
                    self.fps_grid.addWidget(wd, r, c)
                self._fps_rows.append((rb, eff, f))
            if len(clips) > MAX_FPS_ROWS:
                more = w.muted(f"+{len(clips) - MAX_FPS_ROWS} clip khác")
                self.fps_grid.addWidget(more, len(shown) + 1, 0, 1, 4)
        lows = sorted({f for _n, f, _p in clips if f < top})
        low_names = [n for n, f, _p in clips if f < top]
        top_names = [n for n, f, _p in clips if f == top]

        def few(items: list[str]) -> str:
            return ", ".join(items[:3]) + (f" +{len(items) - 3}" if len(items) > 3 else "")
        self.fps_suggest.setText(
            f"<b>Đề xuất:</b> giữ nguyên <b>{few(top_names)}</b> ({top:g} fps). Muốn giữ fps cao này thì <b>buộc phải nâng "
            f"tất cả clip còn lại lên {top:g} fps</b> — {few(low_names)} ({' / '.join(f'{f:g}' for f in lows)} → {top:g} "
            f"fps): app lặp khung, hình không mất khung nào nhưng cũng không mượt hơn. Ngược lại, giữ nguyên clip fps thấp "
            f"thì {few(top_names)} bị hạ xuống, mất bớt khung.")
        picked = False
        for rb, eff, f in self._fps_rows:
            same = abs(f - out_fps) < 0.01
            rb.blockSignals(True)
            if same and not picked:  # nhiều clip cùng fps: đánh dấu clip đầu tiên, các clip kia cũng "giữ nguyên"
                rb.setChecked(True)
                picked = True
            rb.blockSignals(False)
            if same:
                eff.setText(f"<span style='color:{theme.css_color('success_text')}'>✓ Giữ nguyên</span>")
            elif f < out_fps:
                eff.setText(f"Lặp khung lên {out_fps:g} fps — không mất khung")
            else:
                eff.setText(f"<span style='color:{theme.css_color('warn_text')}'>Bỏ bớt {1 - out_fps / f:.0%} khung "
                            f"(→ {out_fps:g} fps) — chuyển động kém mượt hơn</span>")
        if not picked:  # fps xuất không trùng clip nào (vd chọn tay 60): không clip nào được đánh dấu
            self._fps_group.setExclusive(False)
            for rb, _e, _f in self._fps_rows:
                rb.setChecked(False)
            self._fps_group.setExclusive(True)

    def _pick_fps(self, fps: float, top: float, main_fps: float) -> None:
        """Chọn clip giữ nguyên: fps cao nhất = "Giữ đủ khung"; fps của clip phát lâu nhất = "Theo clip chính"; còn lại =
        đúng số đó nếu có trong danh sách."""
        key = "source" if fps == top else "main" if fps == main_fps else str(round(fps))
        if self.fps.findData(key) < 0:
            key = "source"
        set_combo(self.fps, key)

    def set_source(self, src: tuple[int, int, float] | None, out: tuple[int, int, float]) -> None:
        """Clip gốc (clip phát nhiều nhất) so với cỡ / fps sẽ xuất → dòng gợi ý dưới ô Độ phân giải."""
        self._src = src
        text, tone, mismatch = encoders.output_advice(*src, *out) if src else ("", "", False)
        self.fmt_hint.setText(text)
        self.fmt_hint.setVisible(bool(text))
        theme.tag(self.fmt_hint, tone=tone)
        self.match_btn.setVisible(mismatch)
        if src:
            self.match_btn.setToolTip(f"Đặt độ phân giải {encoders.res_name(src[0], src[1])} và {src[2]:g} fps "
                                      "bằng clip gốc (clip phát nhiều nhất)")

    def _match_source(self) -> None:
        if not self._src:
            return
        w_, h_, _ = self._src
        set_combo(self.resolution, encoders.res_key(w_, h_))
        set_combo(self.fps, "source")

    def set_format(self, width: int, height: int, fps: float) -> None:
        """Cỡ khung + fps thật của video sẽ xuất: số Mbps gợi ý / mức YouTube tính theo đó."""
        fmt = (int(width), int(height), float(fps))
        if fmt != self._fmt and width > 0 and height > 0:
            self._fmt = fmt
            self._update_cap_ui()

    def _fmt_name(self) -> str:
        w_, h_, fps = self._fmt
        short = min(w_, h_)
        name = {2160: "4K", 1440: "2K", 1080: "1080p", 720: "720p"}.get(short, f"{w_}×{h_}")
        return f"{name} · {fps:g} fps"

    def _update_cap_ui(self, *_) -> None:
        mode = self.cap.currentData()
        self.cap_mbps.setVisible(mode == "mbps")
        self.cap_gb.setVisible(mode == "size")
        yt = encoders.youtube_mbps(*self._fmt)
        i = self.cap.findData("youtube")
        if i >= 0:
            self.cap.setItemText(i, f"{encoders.BITRATE_CAPS['youtube']} — {yt:g} Mbps")
        per_h = encoders.MB_PER_HOUR_PER_MBPS
        nice, light = max(1, round(yt * 0.6)), max(1, round(yt * 0.35))
        hint = {
            "off": f"File nặng? Chọn <b>Tự đặt bitrate</b> — {self._fmt_name()}: {yt:g} Mbps (YouTube khuyên) · "
                   f"{nice} vẫn đẹp · {light} nhẹ nhất.",
            "youtube": f"{self._fmt_name()}: hình tối đa {yt:g} Mbps ≈ {yt * per_h / 1000:.1f} GB mỗi giờ video.",
            "mbps": f"Gợi ý {self._fmt_name()}: {yt:g} Mbps (YouTube khuyên) · {nice} vẫn đẹp · {light} nhẹ nhất. "
                    f"{self.cap_mbps.value():g} Mbps ≈ {self.cap_mbps.value() * per_h / 1000:.1f} GB mỗi giờ video.",
            "size": "App tự tính bitrate theo độ dài video để cả file không vượt mức này.",
        }.get(mode, "")
        self.cap_hint.setText(hint)
        self.cap_hint.setVisible(bool(hint))

    def set_size(self, text: str, tip: str = "", busy: bool = False, warn: str = "") -> None:
        """Dòng dự đoán dung lượng (busy: đang đo lại → chữ mờ đi; warn: cảnh báo hiện thẳng, vd ổ đĩa đầy)."""
        self.size_label.setText(text)
        self.size_warn.setText(warn)
        self.size_warn.setVisible(bool(warn))
        self.size_label.setProperty("busy", busy)  # màu theo QSS (QLabel#sizeEst[busy=…])
        self.size_label.style().unpolish(self.size_label)
        self.size_label.style().polish(self.size_label)
        self.size_label.setToolTip(tip or self.SIZE_TIP)

    def set_available(self, available: dict[str, list[str]]) -> None:
        self.available = available
        wanted = self.encoder.currentData() if self.encoder.isEnabled() else getattr(self, "_wanted_encoder", "auto")
        self._loading = True
        self.encoder.clear()
        self.encoder.addItem(encoders.VENDOR_LABELS["auto"], "auto")
        vendors = []
        for codec in encoders.ENCODERS:
            for v in available.get(codec, []):
                if v not in vendors:
                    vendors.append(v)
        for v in vendors:
            self.encoder.addItem(encoders.VENDOR_LABELS[v], v)
        set_combo(self.encoder, wanted)
        self.encoder.setEnabled(True)
        self._loading = False
        self._emit()

    def gpu_text(self) -> str:
        if self.available is None:
            return "Đang kiểm tra card đồ hoạ…"
        gpus = [encoders.VENDOR_LABELS[v].split(" ")[0] for v in self.available.get("h264", []) if v != "cpu"]
        return ("GPU: " + ", ".join(gpus)) if gpus else "Không dùng được GPU — sẽ mã hoá bằng CPU"

    def set_extras_open(self, on: bool, remember: bool = False) -> None:
        """Mở / gấp 4 ô tick file xuất kèm (mượt khi đang hiện)."""
        if self.extras_toggle.isChecked() != on:
            self.extras_toggle.blockSignals(True)
            self.extras_toggle.setChecked(on)
            self.extras_toggle.blockSignals(False)
        self.extras_toggle.setText("Thu gọn ▴" if on else "Chọn ▾")
        if self.isVisible() and self.extras_box.isVisible() != on:
            motion.slide_visible(self.extras_box, on, 200)
        else:
            self.extras_box.setVisible(on)
        if remember:
            self.settings.setValue("ui/export_extras_open", "true" if on else "false")

    def _update_extras_summary(self, *_) -> None:
        parts = [name for cb, name in ((self.own_folder, "thư mục riêng"), (self.markers, "mốc thời gian"),
                                        (self.tracklist, "tracklist"), (self.project_copy, "bản sao dự án"))
                 if cb.isChecked() and cb.isEnabled()]
        self.extras_summary.setText(" · ".join(parts) if parts else "Không có file kèm")

    def set_summary(self, text: str) -> None:
        self.summary.setText(text)
        # chân trang (cạnh nút Xuất): chỉ dòng ngắn — đầy đủ đã có ở thẻ tóm tắt đầu trang, rê chuột để xem
        self.footer_info.set_full_text(w.headline(text, 60, plain=True), w.plain_text(text))

    def _update_cloud_note(self) -> None:
        where = cloud.provider(self.out_dir.text().strip())
        self.cloud_note.setVisible(bool(where))
        if where and ffmpeg_tools.OPTIONS.get("cloud_stage", "1"):
            self.cloud_note.setText(f"Thư mục này nằm trên <b>{where}</b>: app xuất ra máy trước rồi tự chép lên khi xong "
                                    "(ghi thẳng lên Drive dễ lỗi ở bước cuối). Cần chỗ trống trên ổ máy bằng cỡ video. "
                                    "Đổi ở Cài đặt → Tuỳ chọn xuất video.")
        elif where:
            self.cloud_note.setText(f"Thư mục này nằm trên <b>{where}</b> — đang ghi thẳng lên đó. Video dài dễ lỗi ở bước "
                                    "cuối: bật <i>xuất ra máy trước rồi tự chép lên</i> ở Cài đặt → Tuỳ chọn xuất video.")

    def _space_dir(self) -> str:
        """Thư mục để tính chỗ trống: thư mục lưu; nằm trên Drive thì là ổ máy nơi xuất tạm (ổ G: của Drive báo dung
        lượng tài khoản, không phải chỗ trống thật)."""
        d = self.out_dir.text().strip()
        staged = ffmpeg_tools.OPTIONS.get("cloud_stage", "1") and d and cloud.provider(d)
        return str(ffmpeg_tools.cache_root()) if staged else d

    def free_bytes(self) -> int | None:
        d = self._space_dir()
        try:
            while d and not os.path.isdir(d):
                d = os.path.dirname(d)
            return shutil.disk_usage(d).free if d else None
        except OSError:
            return None

    def free_space_text(self) -> str:
        d = self._space_dir()
        try:
            while d and not os.path.isdir(d):
                d = os.path.dirname(d)
            free = shutil.disk_usage(d).free if d else 0
        except OSError:
            return ""
        return f"{free / 1024 ** 3:.1f} GB trống" if d else ""

    # ---------- trạng thái render ----------
    def set_empty(self, kind: str | None) -> None:
        """Màn hình trống ("video" | "music" | None): thay thẻ tóm tắt + cài đặt bằng một lời nhắc và một nút việc cần làm."""
        if kind == self._empty:
            return
        self._empty = kind
        on = kind is not None
        if on:
            music = kind == "music"
            self._empty_target = 1 if music else 0
            self.empty_text.setText("Thêm bài nhạc hoặc tiếng nền, rồi quay lại đây để xuất file nhạc." if music
                                    else "Thêm clip vào dự án, rồi quay lại đây để xuất video.")
            self.empty_btn.setText("Thêm nhạc" if music else "Thêm clip")
        self.empty_card.setVisible(on)
        self.summary_card.setVisible(not on)
        self._apply_mode_visibility()
        self._sync_footer()

    def _apply_mode_visibility(self) -> None:
        music = self.mode == "music_only"
        on = self._empty is not None
        self.g_video.setVisible(not on and not music)
        self.g_audio.setVisible(not on and music)
        self._top_widgets[2].setVisible(not on)

    def _sync_footer(self) -> None:
        self.footer.setVisible(self._empty is None or self._running)

    def set_can_export(self, ok: bool) -> None:
        self.set_empty(None)
        self._can_export = ok
        self.start_btn.setEnabled(ok and not self._running)
        self.queue_add_btn.setEnabled(ok)

    def set_running(self, running: bool, clear_log: bool = True) -> None:
        self._running = running
        self._sync_footer()
        self.start_btn.setEnabled(self._can_export and not running)
        self.queue_add_btn.setEnabled(self._can_export)
        self.cancel_btn.setEnabled(running)
        self.cancel_btn.setVisible(running)
        if running:
            self.prog_row.setVisible(True)
            self._shimmer.start()
        else:
            self._shimmer.stop()
        if running:
            self.open_out_btn.setEnabled(False)
            self.open_out_btn.setVisible(False)
            self._prog_anim.stop()
            self.progress.setValue(0)
            if clear_log:
                self.log.clear()

    def on_progress(self, frac: float, status: str) -> None:
        target_val = int(frac * 1000)
        self._prog_anim.stop()
        self._prog_anim.setStartValue(self.progress.value())
        self._prog_anim.setEndValue(target_val)
        self._prog_anim.start()
        self.status.setText(status)

    def append_log(self, line: str) -> None:
        self.log.appendPlainText(line)

    def done(self, output: str | None) -> None:
        self.last_output = output
        self.open_out_btn.setEnabled(bool(output))
        self.open_out_btn.setVisible(bool(output))

    def adapt(self, width: int, height: int = 0) -> None:
        narrow = width < 1100 * max(1.0, theme.scale())  # bigger fonts need more room per column
        self.top_layout.setDirection(QHBoxLayout.Direction.TopToBottom if narrow
                                     else QHBoxLayout.Direction.LeftToRight)

    # ---------- kiểu sản phẩm ----------
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        music = mode == "music_only"
        video_only = mode == "video_only"
        self._apply_mode_visibility()
        self.tracklist.setEnabled(not video_only)
        self._update_extras_summary()
        self.project_copy.setVisible(True)
        self.start_btn.setText("Bắt đầu xuất file nhạc" if music else "Bắt đầu xuất video")
        self._update_audio_enabled()

    def load_audio_export(self, ms: MusicSettings) -> None:
        """Trang Xuất chỉ giữ định dạng file nhạc; độ dài nằm ở trang Nhạc."""
        self._loading = True
        set_combo(self.exp_format, ms.export_format)
        self._loading = False

    def fill_audio_export(self, ms: MusicSettings) -> None:
        ms.export_format = self.exp_format.currentData()

    def set_audio_info(self, text: str) -> None:
        self.exp_info.setText(text)

    def _update_audio_enabled(self) -> None:
        pass  # độ dài file nhạc đã chuyển sang trang Nhạc

    # ---------- hàng đợi (trang riêng; ở đây chỉ còn nút Thêm + dòng "Hàng đợi: N chờ — Xem") ----------
    def set_queue_count(self, pending: int) -> None:
        """Chân trang: "Hàng đợi: N chờ — Xem" (bấm để sang trang Hàng đợi). Không có mục chờ thì ẩn."""
        self.queue_link.setText(f"Hàng đợi: {pending} chờ — Xem")
        self.queue_link.setVisible(pending > 0)

    def set_editing(self, item: QueueItem | None) -> None:
        """Đang sửa một mục hàng đợi: nút Thêm thành "Cập nhật …" để khỏi lỡ thêm thành mục mới."""
        if item is None:
            self.queue_add_btn.setText("Thêm vào hàng đợi")
            self.queue_add_btn.setToolTip(self._add_tip)
        else:
            self.queue_add_btn.setText(f"Cập nhật “{Path(item.output).stem}”")
            self.queue_add_btn.setToolTip("Lưu thay đổi vào đúng mục này trong hàng đợi (không thêm mục mới). "
                                          "Muốn bỏ sửa: Dự án mới hoặc mở dự án khác.")

    def _open_output(self) -> None:
        if self.last_output and os.path.exists(self.last_output):
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(self.last_output)])

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu video", self.out_dir.text())
        if d:
            self.out_dir.setText(os.path.normpath(d))
            self.settings.setValue("dir/output", d)

    def _emit(self, *_) -> None:
        if not self._loading:
            self._update_audio_enabled()
            self.changed.emit()

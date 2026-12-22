"""Hộp thoại "Xuất hàng loạt theo thư mục": mỗi thư mục con = một video, cài đặt lấy theo dự án đang mở."""
from __future__ import annotations

import copy
import os
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QMenu, QMessageBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..core import ambient_lib, batch, encoders, timeline
from ..core import ffmpeg_tools as ft
from ..core.project import Project, format_hms
from . import icons, motion, theme
from . import widgets as w
from ..core.probe import probe_many
from .interleave_dialog import USER_PREFIX, InterleaveDialog, all_presets, arrange_from_preset
from .music_tab import EXPORT_MODE
from .video_tab import LENGTH, quick_buttons
from .frame_panel import fit_name
from .mixer_panel import MixerPanel
from .preview_worker import StemsJob

MUSIC = [("auto", "Nhạc trong từng thư mục; thư mục không có nhạc dùng playlist của dự án đang mở"),
         ("template", "Luôn dùng playlist của dự án đang mở"),
         ("folder", "Chỉ dùng nhạc trong từng thư mục (không có thì không có nhạc)")]
C_NAME, C_BASE, C_CLIPS, C_MUSIC, C_DUR, C_EDIT, C_PLAY, C_NOTE = range(8)


class VolSlider(QWidget):
    """Tên · thanh trượt · ô % (0–200) gọn trên một dòng."""

    def __init__(self, name: str, value: int, tip: str = "", parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSlider, QSpinBox
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        self.label = QLabel(name)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 200)
        self.slider.setFixedWidth(110)
        self.spin = QSpinBox()
        self.spin.setRange(0, 200)
        self.spin.setSuffix(" %")
        self.spin.setFixedWidth(92)  # đủ chỗ cho “200 %”
        self.slider.valueChanged.connect(self.spin.setValue)
        self.spin.valueChanged.connect(self.slider.setValue)
        self.spin.setValue(int(value))
        self.slider.setValue(int(value))
        for wd in (self.label, self.slider, self.spin):
            wd.setToolTip(tip or f"Âm lượng {name} cho cả loạt (100% = giữ nguyên)")
            lay.addWidget(wd)
        self.valueChanged = self.spin.valueChanged

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, v: int) -> None:  # noqa: N802
        self.spin.setValue(int(v))

    def set_usable(self, on: bool, why: str = "") -> None:
        for wd in (self.label, self.slider, self.spin):
            wd.setEnabled(on)
        if why:
            self.setToolTip(why)


class VolumeDialog(QDialog):
    """Âm lượng riêng cho một video của loạt — giống Bảng trộn âm, có nghe thử 20 giây."""

    def __init__(self, proj: Project, vol: dict, info: tuple[float, list[float]], title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Âm lượng riêng — {title}")
        self.setMinimumWidth(520)
        self.proj = proj
        self.reset = False
        self.mixer = MixerPanel(self, hints=False)
        self.mixer.setTitle(f"Âm lượng riêng: {title}")
        self.mixer.set_values(vol["music"], vol["source"])
        self.mixer.set_ambient([(ambient_lib.display_name(a.path), v, a.enabled)
                                for a, v in zip(proj.music.ambient, vol["amb"])])
        v = proj.video
        self.mixer.set_state(proj.output_kind, v.source_audio, bool(v.intro or v.outro) and v.bookend_audio)
        self.mixer.set_timeline(*info)
        self.job = StemsJob(self)
        self.job.done.connect(self._on_stems)
        self.mixer.previewRequested.connect(self._listen)
        note = w.muted("Chỉ áp cho video này. Các video khác vẫn theo hàng <b>Âm lượng</b> chung của hộp thoại "
                       "hàng loạt.")
        note.setWordWrap(True)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        theme.tag(bb.button(QDialogButtonBox.StandardButton.Ok), variant="primary")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Huỷ")
        use_common = bb.addButton("Dùng mức chung của loạt", QDialogButtonBox.ButtonRole.ResetRole)
        use_common.clicked.connect(self._use_common)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(note)
        lay.addWidget(self.mixer)
        lay.addWidget(bb)

    def _listen(self, start: float) -> None:
        self.mixer.set_busy(True)
        self.job.start(self.proj, start)

    def _on_stems(self, payload, err: str, _tag) -> None:
        if err or not payload:
            self.mixer.show_error("Chưa nghe thử được: " + (err or "lỗi").strip().splitlines()[-1][:200])
            return
        self.mixer.play_stems(*payload)

    def _use_common(self) -> None:
        self.reset = True
        self.accept()

    def values(self) -> dict:
        m, s = self.mixer.values()
        return {"music": m, "source": s, "amb": self.mixer.ambient_values()}

    def done(self, r) -> None:
        self.mixer.stop(quiet=True)
        self.job.cancel()
        super().done(r)
KIND_TEXT = {"video_music": "Video có nhạc", "video_only": "Chỉ video", "music_only": "Chỉ nhạc"}
KINDS = (("video_music", "video_music", "Mỗi thư mục con → một video .mp4 có nhạc"),
         ("video_only", "film", "Mỗi thư mục con → một video .mp4 không nhạc (giữ tiếng gốc clip)"),
         ("music_only", "music", "Mỗi thư mục con → một file nhạc (playlist của thư mục đó)"))
# độ dài mỗi video / file: (giá trị, chữ hiện)
VIDEO_LEN = LENGTH  # trang Video → Độ dài tổng của video → Chế độ độ dài
MUSIC_LEN = EXPORT_MODE  # Chỉ nhạc → Độ dài file nhạc → Tính theo
QUICK_LEN = (("30p", 1800), ("1h", 3600), ("2h", 7200), ("3h", 10800), ("10h", 36000))  # giống nút nhanh ở trang chính


def human_len(sec: float) -> str:
    """3600 → '1 giờ', 5400 → '1 giờ 30 phút', 45 → '45 giây'."""
    s = int(round(sec))
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    parts = [f"{h} giờ"] * bool(h) + [f"{m} phút"] * bool(m) + [f"{x} giây"] * bool(x)
    return " ".join(parts) or "0 giây"


def _k(text: str) -> str:
    """Tên file / thư mục nổi bật trong khung hướng dẫn (QLabel hiện <code> chữ rất nhỏ)."""
    return f"<b style='color:{theme.T['accent_soft']}'>{text}</b>"


def _li(items) -> str:
    return "".join(f"<tr><td style='color:{theme.T['accent']}; padding-right:6px;'>•</td><td>{t}</td></tr>" for t in items)


def kind_card_html(kind: str, audio_ext: str = ".mp3") -> tuple[str, str]:
    """(nội dung bên trái, sơ đồ thư mục mẫu bên phải) cho khung "Mỗi thư mục con cần có gì"."""
    common = ("Thư mục con bắt đầu bằng " + _k("_") + " được bỏ qua.",
              "Cấu hình xuất, thư mục lưu, intro / outro, tiếng nền… lấy theo <b>dự án đang mở</b>.")
    if kind == "music_only":
        head = f"Mỗi thư mục con → <b>một file nhạc {audio_ext}</b>"
        items = ("Các bài nhạc trong thư mục con (kể cả thư mục bên trong) = <b>playlist</b> của file đó.",
                 "Playlist được lặp cho đủ độ dài chọn ở ô <b>Tính theo</b> bên dưới. Video / ảnh trong thư mục bị bỏ qua.",
                 *common)
        tree = ("Nhac-can-lam\\           <span style='color:" + theme.T["text_muted"] + "'>← chọn thư mục này</span>\n"
                "├─ Piano-dem\\           <span style='color:" + theme.T["success_text"] + "'>→ Piano-dem" + audio_ext + "</span>\n"
                "│    bai1.mp3  bai2.mp3\n"
                "├─ Lofi-hoc-bai\\        <span style='color:" + theme.T["success_text"] + "'>→ Lofi-hoc-bai" + audio_ext + "</span>\n"
                "│    01.mp3  02.mp3  03.mp3\n"
                "└─ _chung\\              <span style='color:" + theme.T["text_muted"] + "'>← bỏ qua</span>")
    else:
        music = kind == "video_music"
        head = "Mỗi thư mục con → <b>một video .mp4" + (" có nhạc" if music else " không nhạc") + "</b>"
        items = ["<b>Clip nền</b>: file có chữ " + _k("loop") + " trong tên (lặp suốt video).",
                 "<b>Cảnh chèn</b>: xếp theo số đầu tên " + _k("2_") + ", " + _k("3_") + "… xen giữa clip nền."]
        if music:
            items.append("<b>Nhạc</b>: file nhạc trong thư mục con (hoặc thư mục " + _k("Nhac") + " bên trong). "
                         "Không có thì dùng playlist của dự án đang mở — đổi ở ô <b>Nhạc</b>.")
        else:
            items.append("<b>Âm thanh</b>: tiếng gốc của clip (+ tiếng nền nếu dự án có). File nhạc trong thư mục "
                         "bị bỏ qua.")
        items += common
        tree = ("Video-can-lam\\          <span style='color:" + theme.T["text_muted"] + "'>← chọn thư mục này</span>\n"
                "├─ Mua-dem\\             <span style='color:" + theme.T["success_text"] + "'>→ Mua-dem.mp4</span>\n"
                "│    loop_mua.mp4  2_pho.mp4  3_cafe.mp4\n"
                + ("│    Nhac\\ bai1.mp3     <span style='color:" + theme.T["text_muted"] + "'>← không bắt buộc</span>\n" if music else "")
                + "├─ Rung-xanh\\           <span style='color:" + theme.T["success_text"] + "'>→ Rung-xanh.mp4</span>\n"
                "│    loop_rung.mp4  2_suoi.mp4\n"
                "└─ _chung\\              <span style='color:" + theme.T["text_muted"] + "'>← bỏ qua</span>")
    left = (f"<div style='font-size:11pt; margin-bottom:4px;'>{head}</div>"
            f"<table cellspacing='0' cellpadding='1'>{_li(items)}</table>")
    right = f"<pre style='font-family:Consolas,monospace; margin:0;'>{tree}</pre>"
    return left, right


class BatchDialog(QDialog):
    def __init__(self, template: Project, settings: QSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Xuất hàng loạt")
        self.setMinimumSize(1000, 640)
        # bản riêng của hộp thoại: đổi kiểu ngay tại chỗ, không đụng dự án đang mở
        self.template = copy.deepcopy(template)
        self.settings = settings
        self.kind = template.output_kind
        self._project_kind = template.output_kind
        self.result_projects: list[Project] = []
        self.jobs: list[batch.FolderJob] = []
        self._scanned_jobs: list[batch.FolderJob] = []  # đúng như quét được; `jobs` = sau khi tách tập (mẫu bảng clip)
        # thư mục → (bảng clip đã chỉnh tay, trạng thái hộp thoại để mở lại đúng như lúc bấm OK)
        self._overrides: dict[str, tuple[list, dict]] = {}
        self._unchecked: set[str] = set()
        self._vol_overrides: dict[str, dict] = {}  # thư mục → âm lượng riêng {"music", "source", "amb": [...]}
        self._row_info: list[tuple[float, list[float]]] = []  # (thời lượng, mốc đổi bài) để chọn chỗ nghe thử
        self._play_btns: dict[int, QPushButton] = {}
        self._note_tones: list = []  # (row item, colour token) so a palette change can recolour the notes
        theme.on_change(self, BatchDialog._on_theme)  # unbound: the listener list must not keep the dialog alive
        self._playing_row: int | None = None
        self._fade = None

        # ---- chọn kiểu ngay trong hộp thoại (mặc định theo dự án đang mở) ----
        kind_row = QHBoxLayout()
        kind_row.setSpacing(0)
        kl = QLabel("Kiểu xuất:")
        kl.setProperty("role", "strong")
        kind_row.addWidget(kl)
        kind_row.addSpacing(10)
        self.kind_group = QButtonGroup(self)
        self.kind_buttons: dict[str, QPushButton] = {}
        for key, ic, tip in KINDS:
            b = QPushButton(KIND_TEXT[key])
            icons.bind(b, ic, 14)
            b.setIconSize(QSize(14, 14))
            b.setCheckable(True)
            b.setChecked(key == self.kind)
            b.setToolTip(tip)
            b.setMinimumWidth(130)
            b.clicked.connect(lambda _=False, k=key: self._switch_kind(k))
            self.kind_group.addButton(b)
            self.kind_buttons[key] = b
        self.kind_bar = motion.SegmentBox(list(self.kind_buttons.values()))  # khối sáng trượt như thanh trên cùng
        kind_row.addWidget(self.kind_bar)
        kind_row.addSpacing(12)
        self.kind_hint = w.muted("")
        self.kind_hint.setWordWrap(True)
        kind_row.addWidget(self.kind_hint, 1)

        # ---- khung "mỗi thư mục con cần có gì" + sơ đồ thư mục mẫu ----
        card = QFrame()
        card.setObjectName("batchCard")
        cl = QHBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(18)
        self.card_text = QLabel()
        self.card_text.setWordWrap(True)
        self.card_text.setTextFormat(Qt.TextFormat.RichText)
        self.card_tree = QLabel()
        self.card_tree.setTextFormat(Qt.TextFormat.RichText)
        self.card_tree.setObjectName("batchTree")
        cl.addWidget(self.card_text, 1)
        cl.addWidget(self.card_tree, 0, Qt.AlignmentFlag.AlignTop)
        # khung giữ một chiều cao cho cả 3 kiểu → bấm đổi kiểu không làm cả hộp thoại nhảy lên xuống
        fmt = encoders.AUDIO_FORMATS.get(self.template.music.export_format)
        self._audio_ext = fmt.ext if fmt else ".mp3"
        tree_h = text_h = 0
        for k in KIND_TEXT:
            left, right = kind_card_html(k, self._audio_ext)
            self.card_tree.setText(right)
            self.card_text.setText(left)
            tree_h = max(tree_h, self.card_tree.sizeHint().height())
            text_h = max(text_h, self.card_text.heightForWidth(560))
        self.card_tree.setMinimumHeight(tree_h)
        # cố định (không chỉ tối thiểu): hộp thoại nằm trong vùng cuộn, thanh cuộn hiện / ẩn làm đổi bề ngang chút ít —
        # khung vẫn phải đứng yên khi đổi kiểu
        card.setFixedHeight(max(tree_h, text_h) + 20)

        self.folder = QLineEdit(settings.value("batch/folder", ""))
        self.folder.setPlaceholderText("Ví dụ: D:\\Video-can-lam\\Tuan-1")
        browse = QPushButton("Chọn…")
        browse.clicked.connect(self._browse)
        self.sample = QPushButton("Thư mục thử")
        self.sample.setObjectName("ghost")
        icons.bind(self.sample, "folder", 14)
        self.sample.setIconSize(QSize(14, 14))
        self.sample.setToolTip("Dùng thư mục mẫu Mau-Test\\Hang-loat (3 video) để thử")
        self._sample_dir = Path(ft.app_dir()) / "Mau-Test" / "Hang-loat"
        self.sample.clicked.connect(lambda: self.folder.setText(str(self._sample_dir)))
        frow = QHBoxLayout()
        frow.setSpacing(6)
        frow.addWidget(self.folder, 1)
        frow.addWidget(browse)
        frow.addWidget(self.sample)

        # cách xếp clip: cùng tên với các mục của nút Xếp clip ▾ ở trang Video, mẫu tự lưu cũng có ở đây
        self.preset = QComboBox()
        for p in all_presets(settings):
            p = dict(p, key=(USER_PREFIX if p.get("user") else "") + p["name"])
            feature = {"sequence": "Xếp lần lượt", "table": "Mẫu bảng clip"}.get(p.get("kind", ""), "Xen kẽ clip nền")
            self.preset.addItem(f"{feature}: {p['key']}", p)
        self.preset.addItem("Không xếp — phát theo thứ tự tên file", None)
        last = settings.value("batch/preset", "")
        idx = next((k for k in range(self.preset.count())
                    if (self.preset.itemData(k) or {}).get("key", self.preset.itemText(k)) == last), -1) if last else -1
        self.preset.setCurrentIndex(idx if idx >= 0 else 0)
        self.preset.setToolTip("Giống các nút ở trang Video: Xen kẽ clip nền (một clip nền xen giữa các cảnh), Xếp lần "
                               "lượt (Loop1 → Loop2 … mỗi cái lặp N lần) và Mẫu bảng clip (bảng theo tên "
                               "5_loopA / 33_4_LOOP A…). Cách xếp tự lưu cũng có ở đây.")
        # crossfade không bắt buộc: 0 = "Cắt" (nối thẳng, không hoà hình) — giống ô crossfade ở trang Video
        self.loop_xf = w.xf_spin()
        self.loop_xf.setValue(float(settings.value("batch/loop_xf", 1.0)))
        self.loop_xf.setToolTip("Hoà hình giữa các lần lặp của clip nền. Kéo về 0 (hiện “Cắt”) = nối thẳng.")
        self.next_xf = w.xf_spin()
        self.next_xf.setValue(float(settings.value("batch/next_xf", 0.5)))
        self.next_xf.setToolTip("Hoà hình khi chuyển giữa clip nền và cảnh chèn. Kéo về 0 (hiện “Cắt”) = cắt thẳng.")
        no_xf = QPushButton("Không hoà hình")
        no_xf.setObjectName("pill")
        no_xf.setToolTip("Đặt cả hai về “Cắt”: các đoạn nối thẳng với nhau, không hoà hình")
        no_xf.clicked.connect(lambda: (self.loop_xf.setValue(0), self.next_xf.setValue(0)))
        xrow = QHBoxLayout()
        xrow.setSpacing(6)
        xrow.addWidget(QLabel("Nối loop"))
        xrow.addWidget(self.loop_xf)
        xrow.addSpacing(10)
        xrow.addWidget(QLabel("Sang clip"))
        xrow.addWidget(self.next_xf)
        xrow.addSpacing(10)
        xrow.addWidget(no_xf)
        xrow.addStretch(1)
        self.xf_box = self._wrap(xrow)
        self.music = QComboBox()
        for k, t in MUSIC:
            self.music.addItem(t, k)
        w_idx = self.music.findData(settings.value("batch/music", "auto"))
        self.music.setCurrentIndex(max(0, w_idx))

        # độ dài mỗi video / file nhạc (mặc định theo dự án đang mở; danh sách lựa chọn đổi theo kiểu)
        self.len_mode = QComboBox()
        t = self.template
        self.len_target = w.DurationEdit((t.music.export_target if self.music_only else t.video.target_duration) or 3600)
        self.len_rounds = QSpinBox()
        self.len_rounds.setRange(1, 999)
        self.len_rounds.setSuffix(" lượt")
        self.len_rounds.setValue(t.music.export_rounds)
        self.len_rounds.setToolTip("Playlist phát hết bao nhiêu lượt (mỗi lượt đổi thứ tự nếu dự án để ngẫu nhiên)")
        # 2 hàng giống trang chính: [Chế độ độ dài / Tính theo] rồi [Thời lượng đích / Dài bao lâu / Số lượt playlist]
        len_row = QHBoxLayout()
        len_row.setSpacing(10)
        len_row.addWidget(self.len_mode)
        # nói rõ kết quả của lựa chọn ngay cạnh ô (ví dụ "→ mọi video dài đúng 3 giờ…")
        self.len_hint = w.muted("")
        self.len_hint.setWordWrap(True)
        len_row.addWidget(self.len_hint, 1)
        self.len_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.len_target_wrap = QWidget()
        self.len_target_wrap.setLayout(quick_buttons(self.len_target, QUICK_LEN))
        self.len_target_wrap.layout().setContentsMargins(0, 0, 0, 0)
        val_row = QHBoxLayout()
        val_row.setSpacing(10)
        val_row.addWidget(self.len_target_wrap)
        val_row.addWidget(self.len_rounds)
        val_row.addStretch(1)
        self.len_mode.currentIndexChanged.connect(self._update_len_widgets)
        self.len_target.valueChanged.connect(self._update_len_widgets)
        self.len_rounds.valueChanged.connect(self._update_len_widgets)

        # tiếng gốc của clip cho cả loạt (mặc định theo dự án khuôn; danh sách đổi theo kiểu)
        self.source = QComboBox()
        self.source.setToolTip("Áp cho mọi video trong loạt. Clip không có tiếng thì phần đó im lặng.")

        # âm lượng chung cho cả loạt (mặc định = Bảng trộn âm của dự án đang mở)
        self.vol_music = VolSlider("Nhạc", t.video.music_volume)
        self.vol_source = VolSlider("Tiếng gốc clip", t.video.source_volume)
        self.vol_amb = [VolSlider(ambient_lib.display_name(a.path), a.volume) for a in t.music.ambient]
        for k, (a, s) in enumerate(zip(t.music.ambient, self.vol_amb)):
            s.set_usable(a.enabled, "Lớp này đang tắt trong dự án đang mở")
        vol_box = QWidget()
        vfl = w.FlowLayout(vol_box, spacing=12)
        vfl.addWidget(self.vol_music)
        vfl.addWidget(self.vol_source)
        for s in self.vol_amb:
            vfl.addWidget(s)
        vol_reset = QPushButton("Theo dự án")
        vol_reset.setObjectName("ghost")
        vol_reset.setToolTip("Đặt lại theo Bảng trộn âm của dự án đang mở")
        vol_reset.clicked.connect(self._reset_volumes)
        vfl.addWidget(vol_reset)
        self.volume_btn = QPushButton("Âm lượng riêng…")
        self.volume_btn.setObjectName("ghost")
        self.volume_btn.setIcon(icons.icon("sliders", 14))
        self.volume_btn.setEnabled(False)  # bật khi bấm chọn một video trong bảng
        self.volume_btn.clicked.connect(self._volume_clicked)
        vfl.addWidget(self.volume_btn)
        for s in (self.vol_music, self.vol_source, *self.vol_amb):
            s.valueChanged.connect(lambda *_: self._volumes_changed())
        # trình phát giống màn hình chính: bấm một dòng là xem đúng video đó (hình + tiếng), Space = Phát / Dừng
        from .preview_player import PreviewPanel, SpaceToggle
        self.player_panel = PreviewPanel(settings, self, title="Video đang chọn")
        self.player_panel.setMinimumWidth(320)
        self._space = SpaceToggle(self, lambda: self.player_panel)
        self._preview_key = None
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(350)
        self._preview_timer.timeout.connect(self._load_preview)

        # mọi hàng đều dựng sẵn; đổi kiểu chỉ ẩn / hiện hàng (không đóng mở lại hộp thoại)
        self.form = form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setVerticalSpacing(8)
        form.addRow("Thư mục cha:", self._wrap(frow))
        self.len_label = QLabel()
        self.len_box = self._wrap(len_row)
        form.addRow(self.len_label, self.len_box)
        self.len_val_label = QLabel()
        self.len_val_box = self._wrap(val_row)
        form.addRow(self.len_val_label, self.len_val_box)
        form.addRow("Cách xếp clip:", self.preset)
        # mẫu bảng clip: ghi rõ 2 kiểu tên file app nhận
        self.table_hint = w.muted("Nhận 2 kiểu tên file: <b>5_loopA.mp4</b> (STT_Vai) · <b>33_4_LOOP A.mp4</b> "
                                  "(Tập_STT_Vai — <b>mỗi tập một video</b>)")
        self.table_hint.setWordWrap(False)  # một dòng: chữ tự xuống dòng làm hàng trong form giãn cao
        self.table_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.table_hint.setToolTip("STT_Vai: 5_loopB.mp4, 5_loopA.mp4 — số đầu là tình huống.\n"
                                   "Tập_STT_Vai: 33_4_LOOP B.mp4, 33_4_LOOP A.mp4 — tập 33, tình huống 4.\n"
                                   "Thư mục có nhiều tập (33_…, 34_…) tự tách thành Tập 33, Tập 34.\n"
                                   "Vai không phân biệt hoa / thường, dấu cách, _ : LOOP A = loopA = Loop_A.")
        form.addRow("", self.table_hint)
        form.addRow("Hoà hình:", self.xf_box)
        form.addRow("Tiếng gốc clip:", self.source)
        form.addRow("Nhạc:", self.music)
        form.addRow("Âm lượng:", vol_box)
        # khung xuất theo dự án đang mở (chỉ đọc: chỗ chọn duy nhất là trang Video › Khung hình)
        ex = t.export
        self.frame_line = w.muted(f"<b>{encoders.frame_label(ex.resolution)}</b> · {fit_name(t.video.fit)} · "
                                  f"{encoders.QUALITY_LABELS.get(ex.quality, ex.quality)} — theo dự án đang mở "
                                  "(đổi ở trang Video › Khung hình)")
        self.frame_line.setWordWrap(True)
        self.frame_line.setToolTip("Tỉ lệ + cỡ khung, cách lấp khung cho clip khác tỉ lệ và chất lượng hình dùng cho "
                                   "cả loạt — đóng hộp này, chỉnh ở dự án đang mở rồi mở lại")
        form.addRow("Khung xuất:", self.frame_line)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "Clip nền", "Clip", "", "Thời lượng", "Thứ tự clip", "Xem", "Ghi chú"])
        self.tree.headerItem().setToolTip(C_EDIT, "Bấm Chỉnh… để đổi thứ tự cảnh / số lần phát riêng cho video đó")
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        hdr = self.tree.header()
        hdr.setStretchLastSection(True)
        hdr.setSectionResizeMode(C_NAME, QHeaderView.ResizeMode.Stretch)
        for c in (C_BASE, C_CLIPS, C_MUSIC, C_DUR, C_EDIT, C_PLAY):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._row_menu)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._edit(self.tree.indexOfTopLevelItem(it)))
        self.tree.itemChanged.connect(lambda *_: self._update_summary())
        self.tree.currentItemChanged.connect(lambda *_: self._preview_timer.start())
        self.tree.currentItemChanged.connect(lambda *_: self._update_volume_btn())
        self.summary = QLabel("Chọn thư mục cha để xem danh sách video sẽ tạo.")
        self.summary.setWordWrap(True)
        self.run_now = QCheckBox("Chạy hàng đợi ngay sau khi thêm")
        self.run_now.setChecked(settings.value("batch/run_now", "true") in (True, "true"))

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = bb.button(QDialogButtonBox.StandardButton.Ok)
        theme.tag(self.ok_btn, variant="primary")
        self.ok_btn.setEnabled(False)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Huỷ")
        theme.tag(bb.button(QDialogButtonBox.StandardButton.Cancel), variant="ghost")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.run_now)
        bottom.addStretch(1)
        bottom.addWidget(bb)

        # phần đổi theo kiểu (khung hướng dẫn, các hàng, bảng) — mờ dần vào khi đổi kiểu
        self.body = QWidget()
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        bl.addWidget(card)
        bl.addLayout(form)
        from PySide6.QtWidgets import QSplitter
        self.list_split = QSplitter(Qt.Orientation.Horizontal)
        self.list_split.setObjectName("workSplit")
        self.list_split.setHandleWidth(3)
        self.list_split.setChildrenCollapsible(False)
        self.list_split.addWidget(self.tree)
        self.list_split.addWidget(self.player_panel)
        self.list_split.setStretchFactor(0, 3)
        self.list_split.setStretchFactor(1, 2)
        self.list_split.setSizes([700, 400])
        bl.addWidget(self.list_split, 1)
        bl.addWidget(self.summary)

        # màn hình thấp (laptop 768 px, Windows phóng to 125 %…): cuộn dọc thay vì để Qt ép dẹt các hàng
        # (trước đây hàng nút 30p / 1h / 2h… bị ép còn vài điểm ảnh, không bấm được)
        from PySide6.QtWidgets import QScrollArea
        self.body_scroll = QScrollArea()
        self.body_scroll.setWidget(self.body)
        self.body_scroll.setWidgetResizable(True)
        self.body_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addLayout(kind_row)
        lay.addWidget(self.body_scroll, 1)
        lay.addLayout(bottom)

        # quét khi gõ xong (Enter / rời ô) hoặc ngừng gõ 0,8 giây — không quét từng ký tự (gõ "E:" là quét cả ổ)
        self._scan_timer = QTimer(self)
        self._scan_timer.setSingleShot(True)
        self._scan_timer.setInterval(800)
        self._scan_timer.timeout.connect(self._rescan)
        self._scanned = None
        self.folder.editingFinished.connect(self._rescan)
        self.folder.textChanged.connect(lambda *_: self._scan_timer.start())
        self.source.currentIndexChanged.connect(self._update_music_enabled)
        self._apply_kind(initial=True)
        for sig in (self.preset.currentIndexChanged, self.music.currentIndexChanged, self.loop_xf.valueChanged,
                    self.next_xf.valueChanged, self.source.currentIndexChanged, self.len_mode.currentIndexChanged,
                    self.len_target.valueChanged, self.len_rounds.valueChanged):
            sig.connect(lambda *_: self._rebuild())
        if os.path.isdir(self.folder.text().strip()):
            self._rescan()

    @property
    def music_only(self) -> bool:
        return self.kind == "music_only"

    @property
    def _unit(self) -> str:
        return "file nhạc" if self.music_only else "video"

    @staticmethod
    def _refill(combo: QComboBox, items, want) -> None:
        """Đổi danh sách lựa chọn của ô mà không phát tín hiệu; giữ lựa chọn cũ nếu còn, không thì chọn mục đầu."""
        combo.blockSignals(True)
        combo.clear()
        for k, txt in items:
            combo.addItem(txt, k)
        combo.setCurrentIndex(max(0, combo.findData(want)))
        combo.blockSignals(False)

    def _on_theme(self, _wd=None) -> None:
        """Palette changed while the dialog is open: re-render the colour-coded card and the note column."""
        if hasattr(self, "card_text"):
            left, right = kind_card_html(self.kind, self._audio_ext)
            self.card_text.setText(left)
            self.card_tree.setText(right)
        for it, tone in self._note_tones:
            it.setForeground(C_NOTE, theme.qcolor(tone))

    def _apply_kind(self, initial: bool = False) -> None:
        """Hiện đúng những gì kiểu đang chọn cần: khung hướng dẫn, các hàng, lựa chọn trong ô, cột của bảng."""
        k, mo, t = self.kind, self.music_only, self.template
        self.kind_buttons[k].setChecked(True)
        if k == self._project_kind:
            self.kind_hint.setText("Kiểu của dự án đang mở được chọn sẵn — bấm để đổi kiểu xuất cho cả loạt.")
        else:
            self.kind_hint.setText(f"Chỉ đổi cho loạt này — dự án đang mở vẫn là <b>{KIND_TEXT[self._project_kind]}</b>.")
        left, right = kind_card_html(k, self._audio_ext)
        self.card_text.setText(left)
        self.card_tree.setText(right)
        self.sample.setVisible(self._sample_dir.is_dir() and not mo)  # thư mục mẫu là thư mục video

        # độ dài: giữ con số đang gõ khi đổi kiểu; kiểu mới không có cách tính cũ thì về "Đúng thời lượng"
        if mo:
            items = MUSIC_LEN
            want = t.music.export_mode if initial else self.len_mode.currentData()
        else:
            items = [(v, txt) for v, txt in VIDEO_LEN if not (v == "music" and k == "video_only")]
            want = t.video.length_mode if initial else self.len_mode.currentData()
        if want not in [v for v, _ in items]:
            want = "target"
        self._refill(self.len_mode, items, want)
        self.len_label.setText("Tính theo:" if mo else "Chế độ độ dài:")
        self.len_mode.setToolTip(f"Áp cho mọi {self._unit} trong loạt")
        self._update_len_widgets()

        if k == "video_only":
            src_items = [("mix", "Giữ tiếng gốc clip"), ("off", "Tắt tiếng gốc clip")]
        else:
            src_items = [("mix", "Giữ tiếng gốc clip, trộn với nhạc (mặc định)"), ("only", "Chỉ tiếng gốc clip — không dùng nhạc"),
                         ("off", "Tắt tiếng gốc clip")]
        cur = t.video.source_audio if initial or self.source.count() == 0 else self.source.currentData()
        self._refill(self.source, src_items, "mix" if (k == "video_only" and cur == "only") else cur)

        for wd in (self.preset, self.xf_box, self.source, self.frame_line):
            self.form.setRowVisible(wd, not mo)
        # Chỉ video: không có nhạc → ẩn hẳn ô Nhạc (không để mờ gây khó hiểu)
        self.form.setRowVisible(self.music, k == "video_music")
        self.vol_music.setVisible(k != "video_only")
        self.vol_source.setVisible(not mo)

        head = self.tree.headerItem()
        head.setText(C_NAME, f"Thư mục (= tên {self._unit})")
        head.setText(C_MUSIC, "Âm thanh" if k == "video_only" else "Nhạc")
        head.setToolTip(C_PLAY, f"Phát {self._unit} đó trong trình phát bên phải (bấm vào dòng cũng được)")
        for c in (C_BASE, C_CLIPS, C_EDIT):
            self.tree.setColumnHidden(c, mo)
        self._update_music_enabled()

    def _update_music_enabled(self, *_) -> None:
        """Chỉ tiếng gốc / kiểu Chỉ video: playlist không dùng → khoá ô chọn nhạc (và thanh âm lượng nhạc)."""
        no_music = self.source.currentData() == "only" or self.template.output_kind == "video_only"
        self.music.setEnabled(not no_music)
        if hasattr(self, "vol_music"):
            self.vol_music.set_usable(not no_music, "Loạt này không dùng nhạc")
            t = self.template.video
            src_on = self.source.currentData() != "off" or (bool(t.intro or t.outro) and t.bookend_audio)
            self.vol_source.set_usable(src_on, "Tiếng gốc clip đang tắt")

    def _update_len_widgets(self, *_) -> None:
        mode = self.len_mode.currentData()
        self.len_target_wrap.setVisible(mode == "target")
        self.len_rounds.setVisible(mode == "rounds")
        if hasattr(self, "form"):
            self.form.setRowVisible(self.len_val_box, mode in ("target", "rounds"))
        if mode == "rounds":
            self.len_val_label.setText("Số lượt playlist:")
        else:
            self.len_val_label.setText("Dài bao lâu:")
        unit = self._unit
        if mode == "target":
            fill = "playlist tự lặp" if self.music_only else "clip tự lặp"
            hint = f"→ mọi {unit} đều dài đúng <b>{human_len(self.len_target.seconds())}</b> ({fill} cho đủ, phần dư được cắt)."
        elif mode == "music":
            hint = "→ mỗi video dài bằng <b>một lượt playlist</b> của nó — thư mục có nhạc riêng thì theo nhạc đó, nên mỗi video một độ dài."
        elif mode == "manual":
            hint = "→ đúng số lần phát: mỗi cảnh 1 lần, clip nền theo <b>Cách xếp clip</b> — độ dài xem ở cột Thời lượng."
        else:
            hint = (f"→ playlist mỗi thư mục phát <b>{self.len_rounds.value()} lượt</b> — độ dài tuỳ số bài "
                    "(xem cột Thời lượng).")
        self.len_hint.setText(hint)

    def _apply_len(self, p: Project) -> None:
        """Độ dài chung của hộp thoại → dự án (khuôn hoặc từng video)."""
        mode = self.len_mode.currentData()
        if p.output_kind == "music_only":
            p.music.export_mode = mode if mode in ("target", "rounds") else "target"
            p.music.export_target = self.len_target.seconds()
            p.music.export_rounds = self.len_rounds.value()
        else:
            p.video.length_mode = mode if mode in ("target", "music", "manual") else "target"
            if p.video.length_mode == "music" and p.output_kind == "video_only":
                p.video.length_mode = "target"
            p.video.target_duration = self.len_target.seconds()

    def _switch_kind(self, kind: str) -> None:
        """Đổi kiểu cho cả loạt ngay tại chỗ: giữ thư mục cha, độ dài, âm lượng, dòng đã bỏ tick, chỉnh tay."""
        if kind == self.kind:
            return
        self._stop_listen()
        self.kind = kind
        self.template.output_kind = kind
        self.setUpdatesEnabled(False)  # đổi một lượt rồi mới vẽ lại — không thấy từng ô nhảy
        try:
            self._apply_kind()
            self._scanned = None  # Chỉ nhạc quét file nhạc, kiểu video quét clip → quét lại thư mục
            self._rescan()
        finally:
            self.setUpdatesEnabled(True)
        self._fade_in()

    def _fade_in(self) -> None:
        """Phần thân hộp thoại hiện dần (~0,2 giây) sau khi đổi kiểu."""
        from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        if self._fade is not None:
            self._fade.stop()
        eff = QGraphicsOpacityEffect(self.body)
        eff.setOpacity(0.2)
        self.body.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(220)
        anim.setStartValue(0.2)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def end():
            self._fade = None
            self.body.setGraphicsEffect(None)  # bỏ hiệu ứng khi xong: bảng cuộn / vẽ nhanh như thường

        anim.finished.connect(end)
        self._fade = anim
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    @staticmethod
    def _wrap(layout) -> QWidget:
        box = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        box.setLayout(layout)
        return box

    def _browse(self) -> None:
        d = w.pick_folder(self, "Chọn thư mục cha (mỗi thư mục con = một video)", self.folder.text())
        if d:
            self.folder.setText(d)

    # ---------- quét + dựng thử ----------
    def _rescan(self) -> None:
        self._scan_timer.stop()
        text = self.folder.text().strip()
        if text == self._scanned:
            return
        self._scanned = text
        if text and os.path.isdir(text) and batch.is_drive_root(text):
            self._scanned_jobs = []
            self._rebuild()
            self.summary.setText("<span style='color:" + theme.T["warn_text"] + "'>Đây là cả ổ đĩa — hãy chọn đúng <b>thư mục cha</b> chứa "
                                 "các thư mục video (ví dụ D:\\Video-can-lam\\Tuan-1).</span>")
            return
        self._scanned_jobs = batch.scan(text, self.music_only) if os.path.isdir(text) else []
        self._rebuild()

    def _out_dir(self) -> str:
        """Thư mục lưu nằm trong thư mục cha → lưu vào <cha>/_Xuat (bắt đầu bằng _ nên lần quét sau bỏ qua),
        tránh video xuất ra bị nhận nhầm thành clip / thư mục video mới."""
        out = self.template.export.output_dir
        parent = self.folder.text().strip()
        if not out or not parent:
            return out
        try:
            rel = os.path.relpath(os.path.abspath(out), os.path.abspath(parent))
        except ValueError:  # khác ổ đĩa
            return out
        if rel.startswith(".."):
            return out
        first = rel.replace("\\", "/").split("/")[0]
        # thư mục cha chứa file trực tiếp (không có thư mục con): chính nó được quét
        flat = any(os.path.normcase(os.path.abspath(j.folder)) == os.path.normcase(os.path.abspath(parent))
                   for j in self._scanned_jobs)
        if first == "." and not self.template.export.own_folder and not flat:
            return out  # file nằm thẳng trong thư mục cha: không bị quét (chỉ quét thư mục con)
        if first != "." and first.startswith(("_", ".")):
            return out
        return os.path.join(parent, "_Xuat")

    def _build(self, job: batch.FolderJob) -> Project:
        p = self.preset.currentData()
        arrange = arrange_from_preset(p) if p else None
        ov = self._overrides.get(job.folder)
        proj = batch.build_project(self.template, job, self.music.currentData() if not self.music_only else "folder",
                                   arrange, self.loop_xf.value(), self.next_xf.value(),
                                   clips_override=ov[0] if ov else None,
                                   source_audio=None if self.music_only else self.source.currentData(),
                                   base_override=ov[1].get("base") if ov else None)
        proj.export.output_dir = self._out_dir()
        self._apply_len(proj)
        return proj

    def _rebuild(self) -> None:
        p = self.preset.currentData() if not self.music_only else None
        # mẫu bảng clip + tên Tập_STT_Vai (33_4_LOOP A): thư mục có nhiều tập → mỗi tập một video
        table = (p or {}).get("kind") == "table"
        self.jobs = batch.split_episodes(self._scanned_jobs) if table else list(self._scanned_jobs)
        self.form.setRowVisible(self.table_hint, table)
        # giữ lựa chọn bỏ tick của người dùng khi dựng lại bảng
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            folder = it.toolTip(C_NAME)
            if it.flags() & Qt.ItemFlag.ItemIsEnabled:
                (self._unchecked.add if it.checkState(C_NAME) != Qt.CheckState.Checked
                 else self._unchecked.discard)(folder)
        self.tree.blockSignals(True)
        self._stop_listen()
        self.tree.clear()
        self._projects: list[Project | None] = []
        self._row_info = []
        self._play_btns = {}
        self._note_tones = []
        if not self.jobs:
            self.tree.blockSignals(False)
            self.summary.setText("<span style='color:" + theme.T["warn_text"] + "'>Không thấy thư mục con nào.</span>"
                                 if self.folder.text().strip() else "Chọn thư mục cha để xem danh sách video sẽ tạo.")
            self.ok_btn.setEnabled(False)
            return
        self.summary.setText("Đang đọc các thư mục…")
        QApplication.processEvents()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._fill_rows()
        finally:
            QApplication.restoreOverrideCursor()
        self.tree.blockSignals(False)
        self._update_summary()

    def _fill_rows(self) -> None:
        for job in self.jobs:
            it = QTreeWidgetItem([job.name, "", "", "", "", ""])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setToolTip(C_NAME, job.folder)
            proj, total, note = None, 0.0, job.error
            changes: list[float] = []
            extra: list[str] = []  # ghi chú của riêng lần dựng bảng này
            p = self.preset.currentData() if not self.music_only else None
            if not job.error and (p or {}).get("kind") == "table" and job.folder not in self._overrides:
                from ..core import table_preset as tp
                _items, missing, _used = tp.plan(p["rows"], job.clips)
                if missing:
                    extra.append("Thiếu file: " + ", ".join(tp.missing_names(p["rows"], missing, job.clips))
                                 + " — dòng đó bị bỏ")
                odd = tp.unused(p["rows"], job.clips)
                if odd:
                    extra.append("File chưa có trong mẫu (không dùng): " + ", ".join(odd[:4])
                                 + (f" (+{len(odd) - 4})" if len(odd) > 4 else ""))
            if not job.error:
                proj = self._build(job)
                tl = timeline.build_audio(proj) if self.music_only else timeline.build(proj)
                if tl.ok:
                    total = tl.total
                    changes = [m.start for m in tl.music_items[1:]]
                    # clip lỗi bị bỏ qua, crossfade tự giảm, ngắn hơn mục tiêu… (bỏ thông báo tạm "đang tạo tiếng nền")
                    extra += [x for x in tl.warnings if not x.startswith("Đang tạo tiếng nền")]
                else:
                    note = " · ".join(tl.errors)
                    proj = None
            if not self.music_only:
                it.setText(C_BASE, Path(job.base).name if job.base else "—")
                it.setText(C_CLIPS, str(len(job.clips)))
            if proj is not None:
                tracks = [t for t in proj.music.tracks if t.enabled]
                own = bool(job.music) and (self.music_only or self.music.currentData() != "template")
                src = proj.video.source_audio
                if proj.output_kind == "video_only" or src == "only":
                    music_txt = ""
                else:
                    music_txt = f"{len(tracks)} bài" + (" (riêng)" if own else " (chung)" if tracks else "")
                if not self.music_only and src in ("mix", "only"):
                    if any(on for k, on in tl.audible.items() if k >= 0):  # chỉ tính clip chính, không tính Intro/Outro
                        music_txt = (music_txt + " + tiếng gốc") if music_txt else "Tiếng gốc clip"
                    else:
                        extra.append("Clip không có tiếng gốc")
                it.setText(C_MUSIC, music_txt or "—")
                it.setText(C_DUR, w.fmt_dur(total))
            ok = proj is not None
            edited = job.folder in self._overrides
            vol_edited = job.folder in self._vol_overrides
            notes = (["Thứ tự clip đã chỉnh tay"] if edited else []) + (["Đã chỉnh âm lượng riêng"] if vol_edited
                                                                        else []) + job.notes + extra
            it.setText(C_NOTE, note or " · ".join(notes) or ("Sẵn sàng" if ok else ""))
            it.setToolTip(C_NOTE, "\n".join([note] if note else notes))
            it.setCheckState(C_NAME, Qt.CheckState.Checked if ok and job.folder not in self._unchecked
                             else Qt.CheckState.Unchecked)
            if not ok:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable & ~Qt.ItemFlag.ItemIsEnabled)
                tone = "danger_text"
            elif edited or vol_edited:
                tone = "accent_text"
            elif job.notes or extra:
                tone = "warn_text"
            else:
                tone = "success_text"
            it.setForeground(C_NOTE, theme.qcolor(tone))
            self._note_tones.append((it, tone))
            it.setData(C_NAME, Qt.ItemDataRole.UserRole, total)
            self._projects.append(proj)
            self._row_info.append((total, changes))
            self.tree.addTopLevelItem(it)
            if ok:
                pbtn = QPushButton("Xem")
                pbtn.setObjectName("pill")
                icons.bind(pbtn, "play", 12)
                pbtn.setIconSize(QSize(12, 12))
                pbtn.setToolTip(f"Phát {self._unit} này trong trình phát bên phải (hình + tiếng, đúng âm lượng đang đặt)")
                pbtn.setMinimumWidth(pbtn.sizeHint().width() + 10)
                pbtn.clicked.connect(lambda _=False, k=len(self._projects) - 1: self._watch(k))
                self.tree.setItemWidget(it, C_PLAY, pbtn)
                self._play_btns[len(self._projects) - 1] = pbtn
            if ok and not self.music_only:
                btn = QPushButton("Đã chỉnh tay" if edited else "Chỉnh…")
                btn.setObjectName("accentBtn" if edited else "pill")
                btn.setToolTip("Đổi thứ tự cảnh, số lần xuất hiện / số lần phát riêng cho video này "
                               "(kéo thả, ↑ ↓). Các video khác vẫn theo mẫu chung.")
                btn.setMinimumWidth(btn.sizeHint().width() + 14)  # chữ không bị cắt
                btn.clicked.connect(lambda _=False, k=len(self._projects) - 1: self._edit(k))
                self.tree.setItemWidget(it, C_EDIT, btn)
        self._update_volume_btn()

    # ---------- chỉnh tay từng video ----------
    def _edit(self, row: int) -> None:
        if self.music_only or not (0 <= row < len(self._projects)) or self._projects[row] is None:
            return
        job, proj = self.jobs[row], self._projects[row]
        clips = proj.video.clips
        durations = {}
        for c, info in zip(clips, probe_many([c.path for c in clips])):
            if info.ok:
                durations[os.path.normcase(c.path)] = (self.template.video.image_duration if info.is_image
                                                       else info.duration)
        ov = self._overrides.get(job.folder)
        p = self.preset.currentData() or {}
        if p.get("kind") == "table":
            QMessageBox.information(self, "Mẫu bảng clip",
                                    "Mẫu bảng clip dựng bảng theo tên file — 5_loopA.mp4 (STT_Vai) hoặc 33_4_LOOP A.mp4 "
                                    "(Tập_STT_Vai). Muốn đổi số lần phát "
                                    "hay thứ tự: sửa bảng ở trang Video rồi lưu lại mẫu (Xếp clip ▾ › Thư viện mẫu… → Sửa).")
            return
        if p.get("kind") == "sequence":  # mẫu "lần lượt từng loop": chỉnh bằng hộp thoại Xếp lần lượt
            self._edit_sequence(row, clips, durations, p, ov)
            return
        preset = None if ov else (self.preset.currentData() or {}).get("key")
        dlg = InterleaveDialog(clips, durations, self.settings, self, preset_name=preset)
        dlg.setWindowTitle(f"Chỉnh thứ tự cảnh — {job.name}")
        if ov:  # mở lại: điền đúng như lần bấm OK trước (số lần xuất hiện, số lượt, cảnh bỏ tick…)
            self._restore_state(dlg, ov[1])
        ok = bool(dlg.exec()) and bool(dlg.result_clips)
        res_clips = dlg.result_clips if ok else None
        state = self._dialog_state(dlg) if ok else None
        w.dispose(dlg)
        if ok:
            self._overrides[job.folder] = (res_clips, state)
            self._rebuild()

    def _edit_sequence(self, row: int, clips, durations: dict, preset: dict, ov) -> None:
        from .sequence_dialog import SequenceDialog
        job = self.jobs[row]
        dlg = SequenceDialog(clips, durations, self.settings, self)
        dlg.setWindowTitle(f"Chỉnh thứ tự — {job.name}")
        st = ov[1] if ov and ov[1].get("kind") == "sequence" else {
            "plays": str(preset.get("base", "60")), "pos": preset.get("content", "start"), "repeat": 1}
        dlg.plays.setText(st["plays"])
        dlg.pos.setCurrentIndex(max(0, dlg.pos.findData(st["pos"])))
        dlg.repeat.setValue(int(st.get("repeat", 1)))
        ok = bool(dlg.exec()) and bool(dlg.result_clips)
        res_clips = dlg.result_clips if ok else None
        seq_state = {"kind": "sequence", "plays": dlg.plays.text().strip(),
                     "pos": dlg.pos.currentData(), "repeat": dlg.repeat.value()} if ok else None
        w.dispose(dlg)
        if ok:
            self._overrides[job.folder] = (res_clips, seq_state)
            self._rebuild()

    @staticmethod
    def _dialog_state(dlg: InterleaveDialog) -> dict:
        base_i = dlg.base.currentData()
        return {"base": dlg.clips[base_i].path if base_i is not None else None,
                "base_text": dlg.base_plays.text(), "repeat": dlg.repeat.value(),
                "reshuffle": dlg.reshuffle.isChecked(), "start": dlg.start_base.isChecked(),
                "end": dlg.end_base.isChecked(),
                "specs": [(sp.path, sp.appear, sp.plays, sp.enabled) for sp in dlg._specs()]}

    @staticmethod
    def _restore_state(dlg: InterleaveDialog, st: dict) -> None:
        base_key = os.path.normcase(st.get("base") or "")
        for k in range(dlg.base.count()):
            i = dlg.base.itemData(k)
            if i is not None and os.path.normcase(dlg.clips[i].path) == base_key:
                dlg.base.setCurrentIndex(k)
                break
        dlg._busy = True
        dlg.base_plays.setText(st.get("base_text", "70"))
        dlg.repeat.setValue(int(st.get("repeat", 1)))
        dlg.reshuffle.setChecked(bool(st.get("reshuffle", False)))
        dlg.start_base.setChecked(bool(st.get("start", True)))
        dlg.end_base.setChecked(bool(st.get("end", True)))
        dlg._busy = False
        dlg._fill_tree("table", None)
        order = {os.path.normcase(p): (k, a, n, on) for k, (p, a, n, on) in enumerate(st.get("specs", []))}
        items = [dlg.tree.takeTopLevelItem(0) for _ in range(dlg.tree.topLevelItemCount())]
        items.sort(key=lambda it: order.get(os.path.normcase(it.data(0, Qt.ItemDataRole.UserRole)), (10 ** 6,))[0])
        dlg._busy = True
        for it in items:
            sp = order.get(os.path.normcase(it.data(0, Qt.ItemDataRole.UserRole)))
            if sp:
                it.setText(1, str(sp[1]))
                it.setText(2, str(sp[2]))
                it.setCheckState(0, Qt.CheckState.Checked if sp[3] else Qt.CheckState.Unchecked)
            dlg.tree.addTopLevelItem(it)
        dlg._busy = False
        dlg._update()

    def _reset(self, row: int) -> None:
        if 0 <= row < len(self.jobs) and self.jobs[row].folder in self._overrides:
            del self._overrides[self.jobs[row].folder]
            self._rebuild()

    def _row_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if it is None:
            return
        row = self.tree.indexOfTopLevelItem(it)
        if self._projects[row] is None:
            return
        what = "file nhạc" if self.music_only else "video"
        folder = self.jobs[row].folder
        menu = QMenu(self)
        if not self.music_only:
            menu.addAction(icons.icon("repeat", 14), "Chỉnh thứ tự clip cho video này…", lambda: self._edit(row))
            if folder in self._overrides:
                menu.addAction(icons.icon("undo", 14), "Bỏ chỉnh tay — dùng lại cách xếp chung", lambda: self._reset(row))
            menu.addSeparator()
        menu.addAction(icons.icon("sliders", 14), f"Chỉnh âm lượng {what} này…", lambda: self._edit_volume(row))
        if folder in self._vol_overrides:
            menu.addAction(icons.icon("undo", 14), "Bỏ âm lượng riêng — dùng mức chung", lambda: self._reset_volume(row))
        menu.addAction(icons.icon("play", 14), f"Xem {what} này trong trình phát", lambda: self._watch(row))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------- trình phát ----------
    def _current_row(self) -> int | None:
        it = self.tree.currentItem()
        if it is not None:
            r = self.tree.indexOfTopLevelItem(it)
            if 0 <= r < len(self._projects) and self._projects[r] is not None:
                return r
        return None

    def _load_preview(self, play: bool = False) -> None:
        """Trình phát bên phải hiện đúng video của dòng đang chọn (âm lượng chung hoặc riêng của dòng đó)."""
        from .preview_player import project_signature
        row = self._current_row()
        if row is None:
            if self._preview_key is not None or self.player_panel.player.project is not None:
                self._preview_key = None
                self.player_panel.title.setText(f"{self._unit.upper()} ĐANG CHỌN")
                self.player_panel.clear(f"Bấm một dòng để xem {self._unit} đó")
            return
        vol = self._vol_for(row)
        proj = self._apply_vol(copy.deepcopy(self._projects[row]), vol)
        key = (self.jobs[row].folder, project_signature(proj))
        if key != self._preview_key:
            self._preview_key = key
            self.player_panel.title.setText(self.jobs[row].name.upper())
            self.player_panel.open_project(proj, self._gains(vol))
        else:
            self.player_panel.player.set_gains(self._gains(vol))
        if play:
            self.player_panel.player.play()

    def _watch(self, row: int) -> None:
        """Nút Xem / chuột phải: chọn dòng đó và phát ngay."""
        if not (0 <= row < len(self._projects)) or self._projects[row] is None:
            return
        self.tree.setCurrentItem(self.tree.topLevelItem(row))
        self._preview_timer.stop()
        self._load_preview(play=True)

    def _preview_row(self, row: int) -> None:  # tên cũ (bài kiểm tra / chỗ gọi cũ)
        self._watch(row)

    # ---------- âm lượng ----------
    def _batch_vol(self) -> dict:
        return {"music": self.vol_music.value(), "source": self.vol_source.value(),
                "amb": [s.value() for s in self.vol_amb]}

    def _vol_for(self, row: int) -> dict:
        return self._vol_overrides.get(self.jobs[row].folder) or self._batch_vol()

    @staticmethod
    def _apply_vol(proj: Project, vol: dict) -> Project:
        proj.video.music_volume, proj.video.source_volume = vol["music"], vol["source"]
        for a, v in zip(proj.music.ambient, vol["amb"]):
            a.volume = v
        return proj

    @staticmethod
    def _gains(vol: dict) -> dict[str, float]:
        g = {"music": vol["music"] / 100, "source": vol["source"] / 100}
        for k, v in enumerate(vol["amb"]):
            g[f"amb:{k}"] = v / 100
        return g

    def _reset_volumes(self) -> None:
        t = self.template
        self.vol_music.setValue(t.video.music_volume)
        self.vol_source.setValue(t.video.source_volume)
        for a, s in zip(t.music.ambient, self.vol_amb):
            s.setValue(a.volume)

    def _volumes_changed(self) -> None:
        """Kéo thanh âm lượng chung: dòng đang xem (không có âm lượng riêng) nghe đổi ngay."""
        r = self._current_row()
        if r is not None and self.jobs[r].folder not in self._vol_overrides:
            self.player_panel.player.set_gains(self._gains(self._batch_vol()))

    def _update_volume_btn(self) -> None:
        r = self._current_row()
        self.volume_btn.setEnabled(r is not None)
        self.volume_btn.setToolTip("Chỉnh âm lượng riêng cho video đang chọn (không theo mức chung của cả loạt)"
                                   if r is not None else "Bấm chọn một video trong bảng rồi chỉnh âm lượng riêng cho nó")

    def _volume_clicked(self) -> None:
        r = self._current_row()
        if r is not None:
            self._edit_volume(r)

    def _edit_volume(self, row: int) -> None:
        proj = self._projects[row]
        if proj is None:
            return
        self._stop_listen()
        dlg = VolumeDialog(proj, self._vol_for(row), self._row_info[row], self.jobs[row].name, self)
        ok = bool(dlg.exec())
        reset = dlg.reset
        vals = dlg.values() if ok and not reset else None
        w.dispose(dlg)
        if ok:
            folder = self.jobs[row].folder
            if reset:
                self._vol_overrides.pop(folder, None)
            else:
                self._vol_overrides[folder] = vals
            self._rebuild()

    def _reset_volume(self, row: int) -> None:
        if self._vol_overrides.pop(self.jobs[row].folder, None) is not None:
            self._rebuild()

    def _stop_listen(self) -> None:
        """Tạm dừng trình phát (đổi kiểu, mở hộp thoại con…)."""
        if hasattr(self, "player_panel"):
            self.player_panel.player.pause()

    def done(self, r) -> None:  # đóng hộp thoại: dừng hẳn trình phát
        if hasattr(self, "_space"):
            self._space.detach()
        if hasattr(self, "player_panel"):
            self._preview_timer.stop()
            self.player_panel.shutdown()
        super().done(r)

    def _sync_preview(self) -> None:
        if self.tree.currentItem() is None:
            for r, p in enumerate(self._projects):
                if p is not None:
                    self.tree.setCurrentItem(self.tree.topLevelItem(r))
                    break
        self._preview_timer.start()

    def _update_summary(self) -> None:
        if hasattr(self, "player_panel"):
            self._sync_preview()  # trình phát bên phải: theo bảng vừa dựng lại / dòng đang chọn
        chosen = [i for i in range(self.tree.topLevelItemCount())
                  if self.tree.topLevelItem(i).checkState(C_NAME) == Qt.CheckState.Checked and self._projects[i]]
        total = sum(self.tree.topLevelItem(i).data(C_NAME, Qt.ItemDataRole.UserRole) or 0 for i in chosen)
        bad = sum(1 for p in self._projects if p is None)
        n_ver = max(1, self.template.music.versions) if self.music_only else 1
        what = "file nhạc" if self.music_only else "video"
        extra = f" × {n_ver} bản" if n_ver > 1 else ""
        out = self._out_dir()
        moved = out and os.path.normcase(out) != os.path.normcase(self.template.export.output_dir or "")
        self.summary.setText(f"Sẽ thêm <b>{len(chosen)}</b> {what}{extra} vào hàng đợi · tổng thời lượng ≈ "
                             f"<b>{w.fmt_dur(total)}</b>"
                             + (f" · <span style='color:{theme.T['danger_text']}'>{bad} thư mục bị bỏ qua (xem Ghi chú)</span>"
                                if bad else "")
                             + (f"<br><span style='color:{theme.T['warn_text']}'>Thư mục lưu nằm trong thư mục cha → file sẽ lưu vào "
                                f"<b>{out}</b> để lần quét sau không lẫn với clip.</span>" if moved else ""))
        self.ok_btn.setText(f"Thêm {len(chosen)} {what} vào hàng đợi")
        self.ok_btn.setEnabled(bool(chosen))

    def _accept(self) -> None:
        self.result_projects = [self._apply_vol(self._projects[i], self._vol_for(i))
                                for i in range(self.tree.topLevelItemCount())
                                if self.tree.topLevelItem(i).checkState(C_NAME) == Qt.CheckState.Checked
                                and self._projects[i] is not None]
        self._save_settings()
        self.accept()

    def _save_settings(self) -> None:
        s = self.settings
        s.setValue("batch/folder", self.folder.text().strip())
        s.setValue("batch/preset", (self.preset.currentData() or {}).get("key", self.preset.currentText()))
        s.setValue("batch/music", self.music.currentData())
        s.setValue("batch/loop_xf", self.loop_xf.value())
        s.setValue("batch/next_xf", self.next_xf.value())
        s.setValue("batch/run_now", "true" if self.run_now.isChecked() else "false")

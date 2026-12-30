"""Trang Hướng dẫn sử dụng (thanh bên → Hướng dẫn, hoặc phím F1).

Trực quan: mục lục chủ đề bên trái (có ô tìm, gõ không dấu cũng được), mỗi chủ đề một trang ngắn với
ảnh chụp app đánh số ①②③ (tests/make_help_images.py tạo), sơ đồ các bước, ví dụ, mẹo, và nút
"Mở …" đưa thẳng tới đúng chỗ trong app.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSplitter, QTextBrowser, QVBoxLayout,
    QWidget,
)

from ..core import ffmpeg_tools as ft
from . import branding, icons, theme
from .widgets import FlowLayout, sample_label
from .theme import APP_NAME, APP_VERSION, AUTHOR

T = theme.T  # token màu đang dùng (nội dung chỉ ghi @c:tên@, điền màu lúc hiển thị → đổi Sáng / Tối là đúng màu)

HELP_DIR = Path(__file__).resolve().parent / "assets"
ACCENT, BADGE, CARD, CARD2 = "@c:accent_text@", "@c:warn@", "@c:panel@", "@c:raised@"

CSS_TEMPLATE = """
body { color: @c:text@; font-family: 'Segoe UI'; font-size: @BODY@pt; }
h1 { font-size: @H1@pt; color: @c:text@; margin: 0 0 2px 0; }
h2 { font-size: @H2@pt; color: @c:text@; margin: 20px 0 6px 0; }
h3 { font-size: @H3@pt; color: @c:accent_soft@; margin: 14px 0 4px 0; }
p, li { line-height: 150%; }
/* đoạn chứa ảnh: giãn dòng thường — 150 % nhân cả chiều cao ảnh, để lại khoảng trống to bằng nửa ảnh bên dưới */
p.shot { line-height: 100%; margin-top: 8px; margin-bottom: 8px; }
a { color: @c:info_text@; text-decoration: none; }
code { background: @c:overlay@; color: @c:warn_text@; font-family: Consolas; }
td { vertical-align: top; }
.k { color: @c:warn_text@; font-family: Consolas; white-space: nowrap; }
.muted { color: @c:text_muted@; }
.cap { color: @c:text_muted@; font-size: @SMALL@pt; }
.big { font-size: @H3@pt; font-weight: 700; color: @c:text@; }
"""


def css() -> str:
    """CSS trang hướng dẫn theo cỡ chữ đang chọn."""
    from . import theme
    k = theme.scale()
    out = _tokens(CSS_TEMPLATE)
    for tok, pt in (("@BODY@", 10.5), ("@H1@", 17), ("@H2@", 13.5), ("@H3@", 11.5), ("@SMALL@", 9.5)):
        out = out.replace(tok, f"{pt * k:.1f}")
    return out



# ---------------- các khối trình bày ----------------
def hero(title: str, when: str, actions: tuple = ()) -> str:
    """Tiêu đề chủ đề + "dùng khi nào" + nút đi tới đúng chỗ trong app.

    Không vẽ bằng HTML nữa: trả về dấu ẩn, topic() tách ra → khung đọc hiện thanh tiêu đề thật (help_hub.TopicHeader)."""
    import json
    data = json.dumps({"title": title, "when": when, "actions": [list(x) for x in actions]}, ensure_ascii=False)
    return f"<!--HERO {data} -->"


def steps(items: list[tuple[str, str]]) -> str:
    """Sơ đồ các bước: [①  tên + mô tả] → [②  …] → [③  …]."""
    cells = []
    for k, (name, desc) in enumerate(items, 1):
        if k > 1:
            cells.append(f'<td valign="middle" align="center" width="22"><span style="color:{ACCENT}; '
                         f'font-size:16pt;">›</span></td>')
        cells.append(f'<td bgcolor="{CARD2}" width="{100 // len(items)}%"><span style="color:{BADGE}; '
                     f'font-weight:700; font-size:14pt;">{k}</span>&nbsp; <span class="big">{name}</span><br>'
                     f'<span class="muted">{desc}</span></td>')
    return f'<table width="100%" cellpadding="10" cellspacing="0"><tr>{"".join(cells)}</tr></table>'


def legend(items: list[tuple[str, str]]) -> str:
    """Chú thích các số trên ảnh: [số cam] tên — mô tả."""
    rows = "".join(
        f'<tr><td width="30" align="center" bgcolor="{BADGE}"><b><span style="color:@c:bg@;">{k}</span></b></td>'
        f'<td>&nbsp;<b>{name}</b> — {desc}</td></tr>' for k, (name, desc) in enumerate(items, 1))
    return f'<table cellpadding="5" cellspacing="4">{rows}</table>'


def img(name: str, caption: str = "") -> str:
    """Ảnh chụp app (đổi cỡ theo khung đọc khi hiển thị)."""
    caption = (caption + " " if caption else "") + "(Bấm vào ảnh để phóng to.)"
    cap = f"<br><span class='cap'>{caption}</span>"
    return f'<p align="center" class="shot">@IMG:{name}@{cap}</p>'


def box(kind: str, text: str) -> str:
    """Khung Mẹo / Lưu ý / Ví dụ."""
    tone, title = {"tip": ("info", "Mẹo"), "warn": ("warn", "Lưu ý"), "ex": ("accent", "Ví dụ")}[kind]
    color, bg = f"@c:box_{tone}_bar@", f"@c:box_{tone}_bg@"
    return (f'<table width="100%" cellpadding="10" cellspacing="0" bgcolor="{bg}"><tr>'
            f'<td width="6" bgcolor="{color}"></td><td><b>{title}:</b> {text}</td></tr></table>')


def cards(items: list[tuple[str, str, str]]) -> str:
    """Các thẻ so sánh nằm ngang: (tiêu đề, mô tả, ví dụ)."""
    cells = "".join(f'<td bgcolor="{CARD2}" width="{100 // len(items)}%"><span class="big">{t}</span><br>{d}'
                    f'<br><span class="cap">{e}</span></td>' for t, d, e in items)
    return f'<table width="100%" cellpadding="12" cellspacing="6"><tr>{cells}</tr></table>'


def examples(rows: list[tuple[str, str]], head: tuple[str, str] = ("Gõ", "Nghĩa là")) -> str:
    body = "".join(f'<tr><td bgcolor="{CARD2}"><code>{a}</code></td><td>{b}</td></tr>' for a, b in rows)
    return (f'<table cellpadding="6" cellspacing="2"><tr><td class="muted"><b>{head[0]}</b></td>'
            f'<td class="muted"><b>{head[1]}</b></td></tr>{body}</table>')


def flow_blocks(items: list[tuple[str, str]]) -> str:
    """Dải màu minh hoạ thứ tự phát (ví dụ NỀN ×70 → Cảnh 2 → NỀN ×70 …)."""
    cells = "".join(f'<td bgcolor="{c}" align="center"><b><span style="color:@c:white@;">{t}</span></b></td>'
                    for t, c in items)
    return f'<table width="100%" cellpadding="8" cellspacing="3"><tr>{cells}</tr></table>'


NEN, CANH, CANH2 = theme.FLOW_COLORS
GREY, GREY2 = theme.BOOKEND_COLOR, theme.SOURCE_COLOR  # khối xám chữ trắng: đọc rõ ở cả Sáng / Tối

# ---------------- nội dung từng chủ đề ----------------
TOPICS: list[tuple[str, str, str, str, str]] = []  # (id, nhóm, icon, tiêu đề, html)


def _tokens(html: str) -> str:
    """Thay @c:tên@ trong HTML / CSS bằng màu của bộ màu + chế độ Sáng / Tối đang dùng (gọi lúc hiển thị)."""
    cols = {"ok_bg": theme.mix(T["panel"], T["success"], 0.30)}
    for tone in ("info", "warn", "accent"):
        cols[f"box_{tone}_bar"] = theme.mix(T["panel"], T[tone], 0.55)
        cols[f"box_{tone}_bg"] = theme.mix(T["panel"], T[tone], 0.14)
    return re.sub(r"@c:(\w+)@", lambda m: cols.get(m.group(1)) or T[m.group(1)], html)


META: dict[str, dict] = {}  # tid → {"title", "when", "actions"} lấy từ hero()


def topic(tid: str, group: str, icon: str, title: str, html: str) -> None:
    import json
    m = re.search(r"<!--HERO (.*?) -->", html, re.S)
    if m:
        META[tid] = json.loads(m.group(1))
        html = html[:m.start()] + html[m.end():]
    TOPICS.append((tid, group, icon, title, html))


topic("batdau", "Bắt đầu", "home", "Bắt đầu trong 3 bước", hero(
    "Bắt đầu trong 3 bước", "Lần đầu dùng app? Đọc trang này là đủ để làm được video đầu tiên.",
    (("Mở màn hình Bắt đầu", "app:home"), ("Mở dự án mẫu", "app:sample"))) + """
<h2>Mọi video đều đi qua 3 bước</h2>""" + steps([
    ("Video", "Thêm clip, đặt mỗi clip phát bao nhiêu lần (ví dụ 70 lần)."),
    ("Nhạc", "Thêm bài nhạc — nhạc tự lặp cho đủ độ dài video. Thêm tiếng mưa nếu muốn."),
    ("Xuất", "Chọn thư mục lưu → bấm Bắt đầu xuất. Xong là có file .mp4.")]) + """
<h2>Cách nhanh nhất cho nhân viên (file đặt tên 33_4_LOOP A…)</h2>""" + steps([
    ("Thả file hoặc cả thư mục vào trang Video", "app tự nhận tập + tình huống và <b>tự áp mẫu dùng lần trước</b> "
                                                "(không đúng ý: Đổi mẫu… hoặc Ctrl+Z)."),
    ("Xem dòng “Sẵn sàng” trên bảng clip", "một dòng ghi độ dài, thứ tự, tên file (rê chuột vào để đọc đủ: tập, số dòng, "
                                           "intro / outro, nhạc, tiếng gốc). Có việc cần làm thì dòng chuyển màu cam và nói rõ."),
    ("Bấm Thêm vào hàng đợi ở cuối dòng đó", "đặt tên (Enter giữ tên gợi ý) rồi chọn <b>Video mới, bảng trống</b> cho "
                                             "tập sau, hoặc <b>Trộn bản mới</b> để trộn tiếp cùng bộ clip. Thả <b>cả mùa</b> (33_…, 34_…) thì app hỏi "
                                             "một câu: <b>Đưa cả N tập vào hàng đợi</b>.")]) + """
<h2>Thanh bên trái</h2>""" + examples([
    ("Bắt đầu", "chọn việc muốn làm (các ô lối tắt)."),
    ("Làm video dài", "<b>Video</b> · <b>Nhạc &amp; Nền</b> · <b>Xuất file</b> · <b>Hàng đợi</b> — đi từ trên xuống. "
                      "Hàng đợi có số mục đang chờ, ví dụ <i>Hàng đợi (3)</i>."),
    ("Công cụ nhanh", "<b>Tải video</b> · <b>Cắt &amp; đổi tỉ lệ</b> · <b>Lọc hình</b> · <b>Đổi tên hàng loạt</b> · "
                      "<b>Lọc tạp âm file…</b> · <b>Xuất hàng loạt…</b>"),
    ("Hệ thống", "<b>Cài đặt</b> · <b>Hướng dẫn (F1)</b>")], ("Nhóm", "Gồm")) + """
<p>Ngay dưới thanh trên cùng luôn có <b>thanh hướng dẫn</b> cho biết đang ở bước mấy và <b>việc cần làm tiếp</b> (bấm
vào số bước để chuyển nhanh).</p>
<h2>Màn hình chào</h2>""" + img("welcome", "Hiện một lần khi mới cài app. Xem lại ở Cài đặt → Giao diện hiển thị.") + legend([
    ("Cách làm 3 bước", "Video → Nhạc → Xuất — giống thanh hướng dẫn trên mỗi trang."),
    ("Mở dự án mẫu", "có sẵn clip và nhạc để bấm thử."),
    ("Bắt đầu", "đóng màn hình chào (hoặc bấm Esc / Enter).")]) + """
<h2>Màn hình Bắt đầu</h2>""" + img("home", "Dự án mới tự mở màn hình này. Bấm một thẻ là app chuyển đúng kiểu, đúng bước.") + legend([
    ("Video có nhạc", "clip loop + playlist nhạc → video YouTube dài (dùng nhiều nhất)."),
    ("Chỉ video", "chỉ loop clip, giữ tiếng gốc hoặc thêm tiếng mưa / sóng."),
    ("Chỉ nhạc", "playlist thành một file nhạc dài (MP3…), xuất được nhiều bản khác thứ tự."),
    ("Tiếng nền (ASMR)", "chỉ tiếng mưa, lửa, sóng… phối nhiều lớp, file dài hàng giờ."),
    ("Xuất hàng loạt", "làm nhiều video cùng kiểu một lần: mỗi thư mục con thành một video."),
    ("Mở dự án đã lưu", "tiếp tục một dự án .lsproj làm trước đó.")]) + """
<p>Bên dưới còn các ô công cụ: <b>Tải video</b>, <b>Đổi tỉ lệ hàng loạt</b> (nhiều video → mỗi video một bản 1:1 / 9:16
/ 4:5), <b>Đổi tốc độ hàng loạt</b> (mỗi video một bản nhanh / chậm hơn), <b>Chia video thành đoạn</b>, <b>Xuất ảnh từ video</b>, <b>Lọc tạp âm file</b>, và hàng <i>Dọn và chuẩn bị cả thư mục</i>:
<b>Lọc hình</b> (giữ bản đẹp, loại bản xấu — xem <a href='topic:lochinh'>Lọc hình</a>) · <b>Đổi tên hàng loạt</b> (đánh số
lại — xem <a href='topic:doiten'>Đổi tên hàng loạt</a>) · <b>Chuẩn hoá video</b> (cả thư mục về cùng một chuẩn trước khi
phát live — xem <a href='topic:chuanhoa'>Chuẩn hoá video</a>).</p>""" + box(
    "tip", "Trước khi xuất, bấm Phát ở <b>Trình phát</b> bên phải để xem thử cả video ngay trong app; kéo vạch "
           "trên dòng thời gian ở đáy để tua (xem chủ đề <a href='topic:xemtruoc'>Trình phát</a>).") + box(
    "tip", "Muốn thử ngay mà chưa có clip? Bấm <b>Thử: Loop 70 lần</b> hoặc <b>Thử: 3 tiếng</b> ở màn hình Bắt "
           "đầu — có sẵn clip, nhạc, tiếng nền để bấm Xuất thử.") + """
<h2>App tự lưu</h2>
<p>Đóng app lúc nào cũng được: dự án đang làm và hàng đợi được tự lưu, mở lại là còn nguyên (màn hình Bắt đầu có nút
<b>Tiếp tục dự án đang làm</b>). Muốn giữ một bản riêng thì bấm <b>Lưu</b> (Ctrl+S) thành file <code>.lsproj</code>.</p>
<ul>
<li><b>Lưu liên tục</b>: sửa gì thì khoảng 3 giây sau app tự lưu — mất điện, máy tự khởi động lại cũng không mất phần
đã chỉnh. App giữ thêm các bản lưu cũ hơn: <b>5 bản gần nhất</b>, mỗi giờ một bản trong 24 giờ qua, mỗi ngày một bản trong 7 ngày qua, và bản lúc mở app — sửa nhầm phát hiện muộn vẫn lấy lại được.</li>
<li><b>App bị tắt ngang</b>: mở lại sẽ thấy dải báo <i>“Lần trước app bị tắt đột ngột… đã khôi phục dự án lúc 15:42”</i>.
Muốn lấy bản cũ hơn: bấm <b>Bản lưu trước…</b> (tên file là ngày giờ lưu).</li>
<li><b>Ctrl+S hỏi lưu file mới</b> (Lưu thành…) sau khi mở <b>Bản lưu trước…</b>, chọn <b>Video mới, bảng trống</b> hoặc bấm
<b>Sửa mục</b> ở Hàng đợi — để không ghi đè dự án đang mở trước đó.</li>
<li><b>Hàng đợi đang chạy dở</b>: mở lại app sẽ hỏi <i>“Lần trước hàng đợi đang chạy dở — còn N video”</i>. Bấm
<b>Chạy tiếp ngay</b>, hoặc để yên <b>60 giây</b> app tự chạy tiếp (máy chạy qua đêm mà Windows tự khởi động lại thì sáng
ra vẫn xong). <b>Để sau</b>: hàng đợi giữ nguyên, chạy lúc nào cũng được. Clip đã chuẩn hoá vẫn còn trong bộ nhớ đệm nên
chạy tiếp nhanh hơn chạy từ đầu.</li>
</ul>""")

topic("kieu", "Bắt đầu", "video_music", "Chọn kiểu sản phẩm", hero(
    "Chọn kiểu sản phẩm", "3 nút ở thanh trên cùng, cạnh tên dự án. Đổi lúc nào cũng được — các trang tự đổi theo.") + cards([
    ("Video có nhạc", "Clip loop + playlist nhạc tự lặp theo độ dài video → <code>.mp4</code>",
     "Ví dụ: clip nền ×70 xen các cảnh, nhạc lofi đủ 1 giờ"),
    ("Chỉ video", "Chỉ loop clip, không dùng playlist → <code>.mp4</code>. Vẫn giữ tiếng gốc / thêm tiếng nền.",
     "Ví dụ: cảnh mưa 3 giờ có tiếng mưa"),
    ("Chỉ nhạc", "Playlist lặp đủ thời lượng → <code>.mp3 .m4a .flac .wav</code>. Không cần clip.",
     "Ví dụ: 10 bài → file 1 giờ, xuất 4 bản")]) + """
<h2>Bước nào dùng cho kiểu nào?</h2>
<table cellpadding="7" cellspacing="2">
<tr><td></td><td class="muted"><b>1. Video</b></td><td class="muted"><b>2. Nhạc &amp; Nền</b></td><td class="muted"><b>3. Xuất</b></td></tr>
<tr><td><b>Video có nhạc</b></td><td bgcolor="@c:ok_bg@">✓ clip</td><td bgcolor="@c:ok_bg@">✓ playlist + tiếng nền</td><td bgcolor="@c:ok_bg@">✓ .mp4</td></tr>
<tr><td><b>Chỉ video</b></td><td bgcolor="@c:ok_bg@">✓ clip</td><td bgcolor="@c:raised@">chỉ tiếng nền (tuỳ chọn)</td><td bgcolor="@c:ok_bg@">✓ .mp4</td></tr>
<tr><td><b>Chỉ nhạc</b></td><td bgcolor="@c:raised@">bỏ qua</td><td bgcolor="@c:ok_bg@">✓ playlist / tiếng nền + độ dài</td><td bgcolor="@c:ok_bg@">✓ file nhạc</td></tr>
</table>""" + box("tip", "Muốn video dài <b>đúng bằng</b> một lượt playlist (ví dụ playlist 30 phút → video 30 phút): kiểu "
                         "Video có nhạc → trang Video → thẻ <b>Độ dài</b> → <i>Theo độ dài nhạc</i>."))

topic("tungu", "Bắt đầu", "help", "Từ ngữ trong app", hero(
    "Từ ngữ trong app", "Mỗi việc chỉ có một tên, dùng giống nhau ở mọi trang (Video, Nhạc, Xuất, Xuất hàng loạt) — "
    "đọc một lần là hiểu cả app.") + examples([
    ('Kiểu xuất', 'Video có nhạc · Chỉ video · Chỉ nhạc — 3 nút ở thanh trên cùng (Xuất hàng loạt có đúng 3 nút này).'),
    ('Clip nền', 'clip được lặp nhiều lần và nằm xen giữa các cảnh (tên có chữ loop, nen, bg).'),
    ('Clip loop', 'mỗi clip Loop1, Loop2… khi <b>Xếp lần lượt</b>: phát hết loop này rồi tới loop kia.'),
    ('Cảnh chèn', 'clip chèn giữa các đoạn clip nền khi <b>Xen kẽ clip nền</b> (đặt tên 2_…, 3_…).'),
    ('Clip nội dung', 'clip không có chữ loop trong tên (ví dụ Content.mp4) — đặt ở đầu / cuối khi Xếp lần lượt.'),
    ('Cách xếp clip', '<b>Xen kẽ clip nền</b> (nền → cảnh → nền…) · <b>Xếp lần lượt</b> (Loop1 ×60 → Loop2 ×60…) · Không xếp.'),
    ('Số lần phát', 'clip (hoặc bài nhạc) phát mấy lần liền: 70 = 70 lần, 10p = cho đủ 10 phút, 50-80 = ngẫu nhiên.'),
    ('Lượt', 'một lần phát hết cả chuỗi clip (hoặc cả playlist). “Lặp lại cả chuỗi 3 lượt” = phát chuỗi 3 lần.'),
    ('Hoà hình', 'hai cảnh mờ chồng vào nhau ở chỗ nối (crossfade). Để 0 giây (hiện <b>Cắt</b>) = nối thẳng.'),
    ('Nối loop', 'hoà hình giữa các lần lặp của <b>cùng một clip</b> — che chỗ nối bị giật.'),
    ('Sang clip', 'hoà hình khi chuyển sang <b>clip kế tiếp</b>.'),
    ('Đoạn lấy', 'chỉ dùng phần giữa của clip (bỏ vài giây đầu / cuối); <b>Lấy toàn bộ</b> = dùng nguyên clip.'),
    ('Tốc độ', 'clip phát nhanh hay chậm: 2x = nhanh gấp đôi (thời lượng còn một nửa), 0.5x = chậm một nửa.'),
    ('Chế độ độ dài · Dài bao lâu', 'video dài theo số lần phát (Thủ công), đúng số giờ đặt ở ô <b>Dài bao lâu</b> (Thời lượng mục tiêu), hoặc bằng một lượt playlist (Theo độ dài nhạc).'),
    ('Trình phát', 'khung xem bên phải: phát thử đúng như bản xuất. <b>Space</b> = Phát / Dừng ở mọi chỗ (trừ lúc gõ chữ).'),
    ('Bảng trộn âm', 'chỉnh to / nhỏ <b>Nhạc</b>, <b>Tiếng gốc clip</b>, từng lớp <b>Tiếng nền</b> — dùng chung mọi kiểu.'),
    ('Tiếng gốc clip', 'tiếng có sẵn trong file video.'),
    ('Tiếng nền', 'mưa, sóng, lửa… phát lặp xuyên suốt dưới nhạc / video.'),
    ('Hàng đợi', 'trang riêng ở thanh bên: danh sách video chờ xuất; bấm <b>Chạy hàng đợi</b> để xuất lần lượt (ví dụ qua đêm).'),
    ('Khung xuất', 'tỉ lệ (16:9, 9:16, 1:1, 4:5) và cỡ (720, 1080, 2K, 4K) của video sẽ xuất — chọn ở trang Video › thẻ <b>Khung hình</b>.'),
    ('Cách lấp khung', 'clip khác tỉ lệ khung xuất thì lấp phần trống thế nào: Viền đen · Nền mờ · Cắt (giữ giữa / trái / phải) · Kéo giãn.'),
    ('Lọc tiếng gốc clip', 'cài đặt trong dự án (trang Video › thẻ <b>Tiếng</b>): lọc gió, ù nền trong tiếng gốc khi xuất.'),
    ('Lọc tạp âm file…', 'công cụ ở thanh bên: lọc riêng từng file video, mỗi file ra một bản đã lọc cạnh file gốc.'),
    ('Xuất hàng loạt', 'mỗi <b>thư mục con</b> trong <b>thư mục cha</b> thành một video / file nhạc, cài đặt theo dự án đang mở.'),
    ('Lọc hình', 'công cụ ở thanh bên: xem các bản render của từng cảnh, giữ bản đẹp, <b>loại</b> bản xấu (chuyển vào thư mục rác <code>.chonhinh_rac</code>, Ctrl+Z lấy lại).'),
    ('Số cảnh', 'số ở đầu tên file: <code>5_TakeA.mp4</code>, <code>05-TakeB.png</code> = cảnh 5. Lọc hình và Đổi tên hàng loạt nhóm file theo số này.'),
    ('Đổi tên hàng loạt', 'công cụ ở thanh bên: đánh số lại nhiều file một lần, xem trước tên mới, không ghi đè, hoàn tác được.'),
    ('Bật / Tắt', 'ô tick đầu dòng: chỉ dòng có tick mới dùng. File mới thêm vào chưa tick — tick dòng cần dùng hoặc bấm <b>Chọn tất cả</b> (Ctrl+Space cho các dòng đang chọn).'),
    ('Dự án (.lsproj)', 'file lưu mọi cài đặt để mở lại. Nút <b>Thử: …</b> mở dự án dùng thử có sẵn clip và nhạc.')], ("Từ", "Nghĩa là")))

topic("video", "Làm video", "film", "Trang Video: clip & số lần loop", hero(
    "Trang Video", "Thêm clip / ảnh, đặt số lần phát, xếp thứ tự. Đây là nơi quyết định video dài bao lâu.",
    (("Mở trang Video", "app:video"),)) + img("video", "Trang Video với dự án mẫu “Loop 70 lần”.") + legend([
    ("Thêm clip", "<b>Thêm file</b> / <b>Thư mục</b>, hoặc <b>kéo thả</b> video, ảnh, cả thư mục vào bảng (tick <i>Cả thư mục con</i> để lấy cả thư mục bên trong). File mới vào bảng <b>chưa được chọn</b>: tick dòng cần dùng, hoặc ô <b>Chọn tất cả</b> đầu hàng công cụ (bấm lần nữa để bỏ chọn tất cả). "
                  "Nút <b>⋯</b> cạnh ô tìm: <b>Sắp xếp A–Z</b> (clip2 trước clip10), <b>Xáo ngẫu nhiên thứ tự</b>, <b>Bật / tắt nhanh</b> (bật / tắt / đảo ngược tất cả), <b>Xoá tất cả</b> (có hỏi lại). Ô tìm tên file (Ctrl+F) — gõ không dấu cũng được."),
    ("Bảng clip", "mỗi dòng một clip, kéo lên / xuống để đổi thứ tự. <b>Bấm đúp ô</b> để sửa: Số lần phát, Đoạn lấy, Tốc độ, Nối loop, Sang clip. "
                  "Ngay sau tên clip có hai biểu tượng bấm được: <b>📌</b> ghim clip đúng chỗ khi trộn ngẫu nhiên · <b>★</b> clip mở đầu "
                  "(mỗi bản trộn mở đầu bằng một clip). Tắt thì mờ, bật thì sáng màu; bấm lần nữa để tắt, Ctrl+Z để quay lại."),
    ("Xếp clip ▾", "tự xếp bảng: <b>Xen kẽ clip nền</b> (<i>nền ×70 → cảnh 2 → nền ×70 → cảnh 3 …</i> theo tên file), "
                   "<b>Xếp lần lượt từng loop</b> (Loop1, Loop2…), <b>Thư viện mẫu</b> (xem chủ đề Xen kẽ)."),
    ("Dòng trạng thái", "một dòng, ví dụ <i>✓ Sẵn sàng · 3:00:00 · Ngẫu nhiên (mầm 1) · … → Tập 33.mp4</i> (rê chuột để đọc đủ). "
                        "Chưa xong việc gì (chưa chọn clip, chưa chọn thư mục lưu…) thì dòng chuyển màu cam và nói việc cần làm. "
                        "Nút bên phải: <b>Xem thứ tự</b> (thứ tự sẽ xuất từng lượt, <i>Dùng thứ tự này</i>, <i>Đổi mẫu…</i>) · "
                        "<b>Trộn lại</b> (khi trộn ngẫu nhiên) · <b>Thêm vào hàng đợi</b>."),
    ("Dòng đã chọn", "thanh luôn hiện dưới bảng: bôi đen một hay nhiều dòng rồi chỉnh một lượt. "
                     "<b>Số lần phát</b> [70] (nút ▾ cạnh ô: ×1, ×10, ×70, 10p, 1h) → <b>Áp dụng</b> · <b>Tốc độ</b> (0.5x–4x, giữ hoặc tắt tiếng gốc) · <b>Chọn đoạn…</b> · "
                     "<b>Nhân bản</b> · nút hoàn tác. Hàng <b>Cắt đoạn</b>: Bỏ đầu / Bỏ cuối → <b>Áp dụng cắt</b> · <b>Lấy toàn bộ</b>. "
                     "Hàng <b>Nối loop</b> / <b>Sang clip</b> → <b>Áp dụng nối</b> · <b>Bỏ nối</b> · <b>Xem thử nối</b>"
                     " (đang để tự giãn thì có thêm <b>Tự giãn: Bật / Bỏ</b>). Chưa bôi đen dòng nào thì các nút mờ."),
    ("4 thẻ cài đặt", "nằm dưới trình phát (kéo vạch chia giữa hai phần để đổi chiều cao, app nhớ cho lần sau): "
                      "<b>Độ dài</b> (tổng thời lượng, thứ tự, Intro/Outro) · <b>Khung hình</b> (khung xuất, clip khác tỉ lệ, ảnh tĩnh, mờ dần cuối) · "
                      "<b>Tiếng</b> (tiếng gốc clip, lọc tiếng gốc clip) · <b>Màu &amp; Logo</b>. Thẻ dài thì cuộn bên trong thẻ."),
    ("Dòng thời gian", "nhìn tổng thể: làn CLIP và làn NHẠC. <b>Kéo một khối clip</b> sang trái / phải để đổi thứ tự trong bảng (Ctrl+Z để quay lại); <b>kéo một khối bài nhạc</b> để đổi thứ tự playlist (đang ngẫu nhiên thì app hỏi chuyển sang theo thứ tự). "
                       "<b>Nhạc chạy từ clip nào</b>: chọn ở đầu trang Nhạc (dòng <b>♪ Nhạc chạy từ clip … tới … · bài đầu …</b>). "
                       "Ngay trên dòng thời gian: <b>chuột phải khối clip</b> → <i>Nhạc bắt đầu từ clip này</i> / <i>Nhạc dừng ở hết clip này</i>, "
                       "hoặc kéo <b>mép đầu (♪) / mép cuối</b> dải nhạc trên làn NHẠC — tự hít vào ranh giới clip. "
                       "Xem như Premiere: <b>Ctrl + lăn chuột</b> để phóng to / thu nhỏ quanh con trỏ, nút <b>− / + / Vừa khung</b>; "
                       "<b>lăn chuột</b> (hoặc Shift + lăn), kéo chỗ trống, kéo bằng <b>nút giữa chuột</b> hoặc kéo <b>thanh cuộn</b> "
                       "để trượt ngang; nhấp đúp để xem toàn bộ. Đang phát thì vạch phát tự cuộn theo."),
    ("Thanh hướng dẫn", "đang ở bước mấy + việc nên làm tiếp."),
    ("Tiếp theo", "sang bước Nhạc (hoặc Xuất nếu không dùng nhạc).")]) + """
<h2>Ô “Số lần phát” — gõ gì?</h2>""" + examples([
    ("70", "phát 70 lần liền (loop 70 lần)"), ("1", "phát 1 lần, không loop"), ("0", "bỏ qua clip này"),
    ("50-80", "ngẫu nhiên từ 50 đến 80 lần"), ("10p  hoặc  10:00", "loop cho đủ <b>10 phút</b> — app tự tính số lần"),
    ("90s · 1h · 1:30:00", "loop cho đủ 90 giây / 1 giờ / 1 giờ 30 phút"),
    ("1h30 · 3 tiếng · 2 giờ 15 phút", "cũng được — gõ tự nhiên như nói")]) + box(
    "ex", "<b>A 10 phút → B → A 10 phút</b>: đặt A = <code>10p</code>, B = <code>1</code>; chuột phải A → <i>Nhân bản dòng</i> "
          "(Ctrl+D) rồi kéo bản sao xuống dưới B. Mỗi bản sao có số lần phát, đoạn cắt, crossfade riêng.") + """
<h2>Những thao tác hay dùng</h2>
<ul>
<li><b>Ô tick</b> đầu dòng: bật / tắt clip (phím <span class="k">Ctrl+Space</span> cho các dòng đang chọn). File mới thêm chưa tick; ô <b>Chọn tất cả</b> chọn / bỏ chọn cả bảng.</li>
<li><b>Bấm đúp tên file</b> để xem clip. <b>Chuột phải</b> một dòng: Mở / Xem thử file, Hiện trong Explorer, Chọn đoạn lấy…,
Nhân bản dòng, Xen kẽ clip nền…, Tạo bản lặp xuôi–ngược…, Bật / Tắt, Đưa lên / xuống, Xoá.</li>
<li><b>Ghim / clip mở đầu</b>: bấm <b>📌</b> / <b>★</b> trên dòng (đang bôi đen nhiều dòng thì áp cho cả các dòng đó) — chuột phải vẫn có các lệnh này.</li>
<li><b>Xem thử nối</b> (thanh <i>Dòng đã chọn</i>): xuất nhanh clip đang chọn phát 2 lần rồi sang clip kế, để xem crossfade có mượt không.</li>
<li><b>Chỗ nối bị giật</b>: clip lặp nhiều lần mà khung cuối khác hẳn khung đầu thì ô <b>Nối loop</b> hiện màu cam và hiện dải <i>Lặp lại sẽ thấy giật ở chỗ nối</i> — app chỉ đề xuất, bạn chọn: <b>Hoà 1 s ở chỗ nối</b>, <b>Xuôi–ngược…</b>, <b>Xem thử</b> hoặc <b>Để sau</b>.</li>
<li><b>Lặp xuôi–ngược</b> (chuột phải → <i>Tạo bản lặp xuôi–ngược</i>): tạo file <code>…_XuoiNguoc.mp4</code> cạnh file gốc — clip chạy xuôi rồi chạy ngược nên mỗi lần lặp nối khớp từng khung (hợp với khói, nước, lửa, mây). Tiếng phần sau phát ngược: clip có lời nói thì nên tắt tiếng gốc. <span class="k">Ctrl+Z</span> quay lại file cũ.</li>
<li>Clip khác độ phân giải / fps: không sao, app tự chuẩn hoá (thông tin hiện màu cam).</li>
<li>Làm sai? <span class="k">Ctrl+Z</span> để quay lại.</li>
</ul>
<h2>Thẻ Khung hình: khung xuất ở một chỗ</h2>
<table width="100%" cellspacing="0" cellpadding="0"><tr><td width="40%" align="center">""" + img(
    "frame", "Khung xuất 1:1 với clip ngang: ô xem trước cho thấy từng cách lấp khung.") + """</td><td>""" + legend([
    ("Tỉ lệ", "<b>16:9</b> (YouTube) · <b>9:16</b> (Shorts, TikTok, Reels) · <b>1:1</b> (vuông) · <b>4:5</b> (bài đăng Facebook / "
              "Instagram) · <b>Theo clip đầu</b> (khung bằng đúng cỡ clip đầu tiên)."),
    ("Cỡ", "<b>720 · 1080 · 2K · 4K</b> = cạnh ngắn của khung. Ví dụ 1:1 + 1080 = 1080×1080, 9:16 + 1080 = 1080×1920, "
           "4:5 + 1080 = 1080×1350. Bên cạnh ghi cỡ thật. Chọn Theo clip đầu thì không cần chọn cỡ."),
    ("Dòng so với clip gốc", "ghi khung / fps sẽ xuất so với clip phát nhiều nhất; lệch thì bấm <b>Theo clip gốc</b> để đặt "
                             "bằng clip gốc (cả khung hình/giây ở trang Xuất)."),
    ("Cách lấp khung", "clip khác tỉ lệ khung xuất: <b>Viền đen</b> (giữ nguyên hình) · <b>Nền mờ</b> (đẹp cho clip dọc / ngang "
                       "trong khung khác) · <b>Cắt · giữa</b> · <b>Cắt · giữ trái/trên</b> · <b>Cắt · giữ phải/dưới</b> · "
                       "<b>Kéo giãn đầy khung</b> (hình bị méo)."),
    ("Ô xem trước", "có clip khác tỉ lệ thì hiện ngay dưới ô chọn: mỗi ô là một khung hình thật của clip đó — "
                    "<b>bấm ô để chọn</b>. Mọi clip đã đúng tỉ lệ thì chỉ ghi <i>Mọi clip đúng tỉ lệ khung — chưa cần lấp khung</i>.")]) + """</td></tr></table>""" + examples([
    ("Mỗi ảnh tĩnh hiện", "mỗi ảnh hiện bao nhiêu giây một lần phát (mặc định 8 giây)"),
    ("Mờ dần cuối video", "hình và tiếng nhỏ dần ở cuối (mặc định 3 giây)")], ("Mục", "Chọn được")) + box(
    "tip", "Trang Xuất chỉ ghi một dòng tóm tắt, ví dụ <b>Khung 1080×1080 (1:1) · Nền mờ</b>, kèm nút <b>Đổi</b> — bấm là về "
           "đúng thẻ này. Khung xuất khác tỉ lệ clip mà đang Viền đen: trên bảng clip hiện dải gợi ý có ảnh xem trước, "
           "bấm ảnh để chọn hoặc <b>Để sau</b>.") + """
<h2>Thẻ Tiếng</h2>""" + examples([
    ("Tiếng gốc clip", "<b>Giữ, trộn với nhạc</b> (mặc định) · <b>Chỉ tiếng gốc, không dùng nhạc</b> · <b>Tắt</b>"),
    ("Lọc tiếng gốc clip", "<b>Tắt</b> · <b>Nhẹ</b> (bớt ù, gió) · <b>Vừa — giống mẫu Premiere</b> · <b>Mạnh</b> (sạch hẳn) "
                           "— lọc gió, ù nền trong tiếng gốc clip khi xuất. Muốn lọc riêng một file video thì dùng "
                           "<b>Lọc tạp âm file…</b> ở thanh bên.")], ("Mục", "Chọn được")) + box(
    "tip", "Độ to của nhạc / tiếng gốc chỉnh ở <a href='topic:tron'>Bảng trộn âm</a> (nút <i>Chỉnh âm lượng ở Bảng trộn âm…</i>)."))

topic("xenke", "Làm video", "repeat", "Xen kẽ clip nền", hero(
    "Xen kẽ clip nền", "Có 1 clip nền (loop) và vài cảnh khác? App tự xếp nền nằm giữa mọi cảnh, theo tên file.",
    (("Mở Xen kẽ clip nền", "app:interleave"),)) + """
<h2>Kết quả trông như thế này</h2>""" + flow_blocks([
    ("NỀN ×70", NEN), ("Cảnh 2", CANH), ("NỀN ×70", NEN), ("Cảnh 3", CANH2), ("NỀN ×70", NEN), ("Cảnh 4", CANH), ("NỀN ×70", NEN)]) + """
<h2>Đặt tên file để app tự nhận</h2>""" + examples([
    ("loop_mua.mp4", "clip <b>nền</b> (tên có chữ <code>loop</code>, hoặc <code>nen</code>, <code>bg</code>, <code>base</code>)"),
    ("2_canh-pho.mp4", "cảnh thứ 2"), ("3_canh-cafe.mp4", "cảnh thứ 3"), ("10_canh-cuoi.mp4", "cảnh thứ 10 (xếp đúng sau 9, không bị lên trước 2)")],
    ("Tên file", "App hiểu là")) + box(
    "tip", "Kéo cả thư mục có file <code>loop…</code> vào bảng là app tự hiện gợi ý <b>Xen kẽ ngay</b>.") + """
<h2>Hộp thoại Xen kẽ</h2>""" + img("interleave") + legend([
    ("Mẫu có sẵn", "Nền ×70 xen từng cảnh · Nền 10 phút xen từng cảnh · lặp cả mẫu 4 lượt · cảnh ngẫu nhiên 6 lượt. <i>Lưu mẫu…</i> để dùng lại cách xếp của mình."),
    ("Clip nền", "app tự chọn theo tên; đổi được nếu nhận sai."),
    ("Số lần phát clip nền", "<code>70</code> = 70 lần, <code>10p</code> = 10 phút."),
    ("Lặp lại cả chuỗi", "ví dụ 2 cảnh, lặp 4 lượt → nền, cảnh A, nền, cảnh B, nền, cảnh A… Tick <i>Mỗi lượt xáo lại</i> để mỗi lượt khác thứ tự."),
    ("Cảnh chèn", "kéo thả để đổi cảnh nào trước, bỏ tick để không dùng. <b>Xuất hiện</b> = chèn mấy lần mỗi lượt, <b>Phát</b> = mỗi lần phát mấy lần liền."),
    ("Xem trước", "đúng bảng sẽ tạo + tổng thời lượng. Ô <i>Mở đầu bằng nền</i> / <i>Kết thúc bằng nền</i> chọn video bắt đầu / kết thúc bằng clip nền hay bằng cảnh."),
    ("Áp dụng vào bảng", "thay bảng clip bằng bảng mới (Ctrl+Z để quay lại).")]) + """
<h2>Nhiều clip loop: xếp lần lượt từng loop</h2>
<p>Thư mục có <b>Content.mp4</b> và <b>Loop1.mp4 … Loop6.mp4</b>, muốn phát Content rồi lần lượt từng loop, mỗi cái
lặp 60 lần? Bấm <b>Xếp clip ▾ › Xếp lần lượt từng loop…</b> — kéo cả thư mục vào bảng là app tự gợi ý.</p>""" + flow_blocks([
    ("Content", CANH2), ("Loop1 ×60", NEN), ("Loop2 ×60", CANH), ("Loop3 ×60", NEN), ("…", GREY), ("Loop6 ×60", CANH)]) + examples([
    ("Số lần phát mỗi loop", "<code>60</code> = 60 lần · <code>10p</code> = loop cho đủ 10 phút · <code>50-80</code> = ngẫu nhiên"),
    ("Clip nội dung", "file tên <b>không</b> có chữ loop (Content, Intro…): đặt ở đầu, ở cuối, hoặc cả đầu và cuối"),
    ("Lặp lại cả chuỗi", "phát hết Loop1 → Loop6 rồi lặp lại cả chuỗi N lượt"),
    ("Thứ tự loop", "theo tên: Loop2 trước Loop10 (đánh số 1, 2, 3… là được)")], ("Ô", "Nghĩa là")) + box(
    "tip", "Xuất hàng loạt cũng có mẫu này: ô <b>Cách xếp clip</b> → <i>Xếp lần lượt: từng loop ×60, clip nội dung ở đầu / ở cuối</i>. "
           "Mọi clip loop đều nhận crossfade <b>Nối loop</b> của hộp thoại.") + box(
    "tip", "Content và các loop khác fps (ví dụ content 30, loop 24)? Từ bản 1.9.3 app xuất theo <b>fps cao nhất</b> "
           "(30): content giữ đủ khung, loop 24 fps chỉ lặp khung, không mất khung nào. Muốn xuất theo loop như trước: "
           "trang Xuất → Khung hình/giây → <i>Theo clip chính</i>.") + """
<h2>Thư viện mẫu: xem mọi mẫu, tự tạo mẫu mới</h2>
<p>Bấm <b>Xếp clip ▾ › Thư viện mẫu…</b> (trên bảng clip). Mỗi mẫu có <b>dải màu ví dụ kết quả</b> — app áp thật
mẫu lên bộ tên file ví dụ, mỗi clip 10 giây — kèm tổng thời lượng. Bấm <b>Dùng mẫu này</b> để áp vào bảng.</p>""" + examples([
    ("Loop A ×57 kẹp Loop B (bảng clip)", "(STT_Content nếu có — nhận 33_1_Content, 33_Content (một lần đầu tập) hoặc Content.mp4) → (LOOP AB nếu có) → STT_loopB → STT_loopA ×57 → STT_loopB "
                                          "→ STT_loopA; 1_… đến 10_… nối thành 1 video"),
    ("Nền ×70 xen từng cảnh", "Nền ×70 → Cảnh 2 → Nền ×70 → Cảnh 3 → … → Nền ×70"),
    ("Nền 10 phút xen từng cảnh", "như trên, mỗi lần nền loop đủ 10 phút"),
    ("Nền ×70 xen cảnh — lặp cả mẫu 4 lượt", "chuỗi nền / cảnh trên lặp 4 lượt"),
    ("Nền 5 phút, cảnh ngẫu nhiên — lặp 6 lượt", "6 lượt, mỗi lượt cảnh xáo thứ tự khác"),
    ("Từng loop ×60, clip nội dung ở đầu", "Content → Loop1 ×60 → Loop2 ×60 → …"),
    ("Từng loop ×60, clip nội dung ở cuối", "Loop1 ×60 → Loop2 ×60 → … → Content")], ("7 mẫu có sẵn", "Kết quả")) + box(
    "tip", "Mẫu có sẵn nằm trong app nên <b>máy nào cài cũng có</b>. Mẫu bạn tự lưu chỉ nằm trên máy đã lưu. Muốn đổi "
            "mẫu có sẵn: bấm <b>Sửa</b> → app tạo <i>bản của bạn</i>, mẫu gốc vẫn còn.") + """
<h2>Mẫu bảng clip của bạn: dùng lại cho video khác</h2>
<p>Bảng tự xếp (ví dụ <b>5_loopB ×1 → 5_loopA ×57 → 5_loopB ×1 → 5_loopA ×1</b>) dùng lại cho video 6, 7…: trong
Thư viện mẫu bấm <b>Lưu bảng hiện tại thành mẫu…</b>, hoặc <b>Tạo mẫu mới…</b> để tự gõ từng dòng (vai + số lần phát +
nối loop). Mẫu nhớ file theo <b>tên bỏ số thứ tự ở đầu</b>, nên áp được cho bộ file khác cùng cách đặt tên.</p>""" + flow_blocks([
    ("STT_loopB ×1", CANH), ("STT_loopA ×57", NEN), ("STT_loopB ×1", CANH), ("STT_loopA ×1", NEN)]) + examples([
    ("5_loopB.mp4, 6_loopB.mp4, 12 - loopB.mov", "cùng vai <b>STT_loopB</b>"),
    ("5_loopA.mp4, 6_loopA.mp4", "cùng vai <b>STT_loopA</b>"),
    ("33_4_LOOP A.mp4, 33_10_Loop_A.mov", "<b>tập 33</b>, tình huống 4 / 10, vai <b>STT_loopA</b>"),
    ("Content.mp4 (không có số đầu)", "vai <b>Content</b> — cũng dùng được")], ("Tên file", "App hiểu là")) + box(
    "tip", "Vai không phân biệt cách viết: <b>LOOP A</b> = <b>Loop_A</b> = <b>loopA</b> (bỏ qua hoa / thường, dấu cách, "
           "_ và -).") + """
<h3>Tạo mẫu (làm một lần)</h3>""" + steps([
    ("Cách 1 — từ bảng đang có", "xếp bảng của 1 video đúng ý (số lần phát, nối loop, cắt đoạn) → <b>Thư viện mẫu…</b> → "
                                 "<b>Lưu bảng hiện tại thành mẫu…</b>."),
    ("Cách 2 — tự gõ", "<b>Thư viện mẫu…</b> → <b>Tạo mẫu mới…</b>: mỗi dòng gõ vai (loopA), số lần phát (57 · 10p · 50-80), "
                       "nối loop; ▲ ▼ đổi thứ tự. Dải màu bên dưới cho thấy kết quả ngay."),
    ("Đặt tên và Lưu mẫu", "ví dụ <i>Loop A ×57 kẹp Loop B</i>. Mẫu của bạn sửa / xoá được ngay trong Thư viện.")]) + """
<h3>Dùng mẫu (mỗi video mới)</h3>""" + steps([
    ("Thư viện mẫu… → Dùng mẫu này", "mở hộp thoại áp mẫu; bảng giữa hộp thoại là đúng bảng sẽ tạo."),
    ("Chọn file", "thêm file video mới vào bảng trước, hoặc bấm <b>Lấy file từ thư mục khác…</b> trong hộp thoại."),
    ("Xem cột Sẽ dùng file rồi Áp dụng vào bảng", "dòng tím = bắt đầu tình huống mới; chữ cam ở dưới báo file còn thiếu. "
                                                   "Không ưng thì Ctrl+Z.")]) + legend([
    ("Mẫu lưu gì", "thứ tự dòng, số lần phát (×57, 10 phút, ngẫu nhiên), nối loop, sang clip, cắt đoạn, bật / tắt từng dòng."),
    ("Áp dụng", "lấy file trong bảng hiện tại, hoặc <i>Lấy file từ thư mục khác…</i> (thư mục video 6). Cột <b>Sẽ dùng file</b> "
                "cho thấy file nào khớp; vai thiếu file thì dòng đó bị bỏ. Ctrl+Z để quay lại."),
    ("Nhiều tình huống một thư mục", "thư mục có <b>1_loopA, 1_loopB … 10_loopA, 10_loopB</b>: mẫu lặp cho từng số 1 → 10 "
                                     "(2 trước 10) rồi nối tiếp thành <b>một video</b>. File không có số ở đầu "
                                     "(Content.mp4…) dùng chung cho mọi tình huống."),
    ("Dòng “Chỉ khi có file”", "cho vai chỉ vài tình huống có, ví dụ <b>33_2_LOOP AB</b>: tình huống có file thì "
                                "dùng (mẫu có sẵn đặt <b>LOOP AB</b> ở đầu tình huống), không có thì bỏ, không báo thiếu. "
                                "Tick ở cột <b>Chỉ khi có file</b> trong trình tạo mẫu."),
    ("File chưa có trong mẫu", "file đánh số mà mẫu chưa có vai đó (ví dụ 34_5_LOOP C) không được dùng — app báo tên "
                               "file để bạn thêm dòng cho vai đó (Thư viện mẫu → Sửa)."),
    ("Tên Tập_STT_Vai", "tên có hai số ở đầu (<b>33_4_LOOP A</b>): số đầu là <b>tập</b>, số sau là <b>tình huống</b>. "
                        "Mỗi tập là <b>một video riêng</b>. Thư mục có nhiều tập thì hộp thoại có ô <b>Tập</b> để chọn."),
    ("Xuất hàng loạt", "ô <b>Cách xếp clip</b> → <i>Mẫu bảng clip: tên mẫu</i>: mỗi thư mục con (5_…, 6_…) dựng bảng theo mẫu, "
                       "giữ đúng nối loop của mẫu. Thư mục có nhiều tập (33_…, 34_…) tự tách thành <b>Tập 33</b>, "
                       "<b>Tập 34</b> — mỗi tập một video. Chọn thẳng thư mục chứa file (không có thư mục con) cũng được.")]))

topic("dodai", "Làm video", "clock", "Độ dài video", hero(
    "Độ dài video", "Trang Video → thẻ Độ dài. Mặc định video dài đúng theo bảng clip.",
    (("Mở trang Video", "app:video"),)) + cards([
    ("Thủ công", "Phát đúng một lượt theo bảng: dài bao nhiêu là do số lần phát.", "Dễ hiểu nhất, dùng cho đa số video"),
    ("Thời lượng mục tiêu", "Gõ số vào 3 ô <b>giờ · phút · giây</b> (ví dụ <code>10</code> ở ô giờ) hoặc bấm 30p / 1h / 10h → app tự lặp cho đủ.",
     "Lặp cả chuỗi, hoặc chỉ giãn các clip tick “Tự giãn”"),
    ("Theo độ dài nhạc", "Video dài đúng bằng một lượt playlist.", "Không dùng được ở kiểu Chỉ video")]) + """
<h2>Nhập thời lượng thế nào?</h2>""" + flow_blocks([("10", GREY), ("giờ", GREY2), ("30", GREY),
                                                     ("phút", GREY2), ("0", GREY), ("giây", GREY2)]) + examples([
    ("10 ở ô giờ", "10 giờ"), ("Tab", "sang ô phút / giây"), ("↑ ↓", "tăng / giảm 1 trong ô đang chọn"),
    ("90 ở ô phút", "tự đổi thành 1 giờ 30 phút")], ("Làm", "Kết quả")) + box(
    "tip", "Bấm vào ô là số được bôi đen sẵn — gõ là thay luôn. Bấm <b>Enter</b> hoặc bấm ra ngoài để áp dụng "
           "(đang gõ dở app không tính lại). Hoặc bấm nhanh các nút <b>30p · 1h · 2h · 3h · 10h</b>.") + """
<ul>
<li><b>Lặp lại cả chuỗi</b>: V1→V6 rồi lại V1→V6… Ô <i>Mỗi lượt lặp lại xáo thứ tự mới</i> bật sẵn — bỏ tick nếu muốn lượt nào cũng y hệt.</li>
<li><b>Tăng số lần phát của clip tick “Tự giãn”</b>: phát một chuỗi, chỉ các clip được tick dài ra cho đủ giờ.</li>
<li><b>Cắt chính xác đúng thời lượng đích (kèm mờ dần)</b> — bật sẵn: cắt phần dư cho tròn (ví dụ đúng 3:00:00).</li>
<li><b>Thứ tự clip</b>: theo bảng hoặc ngẫu nhiên. Chọn <b>Ngẫu nhiên</b> thì dòng trạng thái trên bảng clip ghi
<i>Ngẫu nhiên (mầm 1)</i> và có nút <b>Trộn lại</b> (ra thứ tự khác). Bấm <b>Xem thứ tự</b> để thấy <b>thứ tự sẽ xuất</b>
(1. … → 2. … → …) — xuất ra đúng thứ tự đó. Nhiều clip (40–50): bấm <b>Xem đủ thứ tự…</b> mở cửa sổ riêng, mỗi clip một dòng
có ảnh xem trước, số lần, phát lúc mấy phút. <b>Dùng thứ tự này</b>: chép thứ tự vào bảng để sửa tay
tiếp (Ctrl+Z quay lại). <b>Số mầm</b> giữ kết quả ngẫu nhiên giống hệt bản xem trước.</li>
<li><b>Ghim clip khi trộn ngẫu nhiên</b>: bấm <b>📌</b> trên dòng (hoặc chuột phải → <b>Ghim / bỏ ghim chỗ này khi trộn ngẫu
nhiên</b>). Đang để <i>Theo thứ tự trong bảng</i> vẫn ghim được, nhưng chỉ có tác dụng khi chuyển sang Ngẫu nhiên. Clip ghim
luôn phát đúng chỗ của nó trong bảng (thứ mấy trong các dòng đang bật — dòng phụ ghi <i>Ghim · vị trí 3</i>), các clip khác
xáo quanh; lượt lặp nào cũng giữ. Muốn ở <b>đầu</b>: dòng 1 · <b>cuối</b>: dòng cuối · chỗ khác: kéo dòng lên / xuống. Ghim được
nhiều dòng.</li>
<li><b>Mỗi bản một clip mở đầu riêng</b>: bấm <b>★</b> trên từng dòng (hoặc chuột phải → <b>Đánh dấu / bỏ đánh dấu clip mở
đầu</b>), ví dụ A, B, C (
thứ tự đánh dấu là thứ tự dùng; dòng phụ ghi <i>Mở đầu · 1/3</i>). Thêm vào hàng đợi → <b>Thêm nhiều bản</b>: số bản tự đặt
bằng số clip mở đầu, bản 1 mở đầu A, bản 2 mở đầu B…, phía sau (cả B, C) trộn ngẫu nhiên; nhiều bản hơn thì quay vòng.
<b>Trộn bản mới</b> cũng chuyển sang clip mở đầu kế tiếp. Hàng đợi ghi <i>mở đầu: tên clip</i>.</li>
<li><b>Xem thứ tự</b> (trên dòng trạng thái): liệt kê từng lượt phát clip nào, bao nhiêu lần.</li>
</ul>""" + box("tip", "Thanh trên cùng luôn hiện <b>Tổng</b> thời lượng. Chip vàng là có lưu ý — rê chuột lên để đọc.") + box(
    "warn", "Video / file nhạc dài tối đa <b>48 giờ</b>, mỗi clip phát tối đa <b>99.999 lần</b>. Gõ quá mức thì app tự đưa về mức tối đa."))

topic("catdoan", "Làm video", "scissors", "Cắt đoạn, tốc độ, crossfade, Intro / Outro", hero(
    "Cắt đoạn, tốc độ, crossfade, Intro / Outro", "Làm chỗ nối mượt, bỏ phần thừa đầu / cuối clip, thêm đoạn mở đầu / kết thúc cố định.",
    (("Mở trang Video", "app:video"),)) + """
<h2>Đoạn lấy — chỉ dùng phần giữa clip</h2>""" + flow_blocks([("bỏ 2s đầu", GREY), ("dùng 2s → 8s", "@c:accent@"), ("bỏ 2s cuối", GREY)]) + """
<p>Bấm đúp ô <b>Đoạn lấy</b>: hộp thoại có trình phát tự lặp đúng đoạn đã chọn. Kéo 2 tay nắm, hoặc phát tới chỗ muốn cắt
rồi bấm <i>Đặt điểm đầu tại đây</i> / <i>Đặt điểm cuối tại đây</i> (phím <span class="k">I</span> / <span class="k">O</span>,
<span class="k">Space</span> phát / dừng). Đoạn cắt áp cho <b>mọi lần</b> loop. Bấm <b>Lưu đoạn cắt</b> để áp dụng.</p>
<ul>
<li>Nút nhanh: <b>Lấy toàn bộ</b> · <b>Bỏ 0.5s / 1s / 2s mỗi đầu</b> · <b>Giữ đoạn giữa</b> (lấy đúng chính giữa clip, dài bằng số giây bên cạnh).</li>
<li><b>Lặp đoạn đã chọn</b>: trình phát lặp lại đoạn để nghe / nhìn chỗ nối. <b>Mở cửa sổ xem lớn</b> để xem toàn màn hình.</li>
<li><b>Phóng to so sánh đầu / cuối</b> (hoặc bấm vào ảnh Đầu / Cuối): xem lớn khung đầu và khung cuối của đoạn lấy —
<b>Cạnh nhau</b>, <b>Nhấp nháy đầu ↔ cuối</b> (đổi qua lại như lúc loop, chỗ nào nhảy là chỗ nối giật), <b>Chỗ khác nhau</b>
(đen = giống, sáng = khác). Kèm điểm <b>Giống nhau %</b>: từ 95% trở lên là nối gần như không thấy; thấp hơn thì chỉnh điểm
đầu / cuối hoặc đặt <b>Nối loop</b> 0.5–1 giây.</li>
<li>Đang chọn nhiều dòng: tick <b>Áp dụng cho cả N clip đang chọn</b>. Hoặc bôi đen các dòng → thanh <i>Dòng đã chọn</i>, hàng <b>Cắt đoạn</b> → <b>Áp dụng cắt</b>.</li>
</ul>
<h2>Tốc độ — phát nhanh / chậm</h2>
<p>Bôi đen một hay nhiều dòng → nút <b>Tốc độ</b> ở thanh <i>Dòng đã chọn</i> → chọn mức. Muốn cả bảng thì bấm
<span class="k">Ctrl+A</span> trước. Cần số lẻ (ví dụ 1.35x) thì chọn <b>Tốc độ khác…</b>
trong danh sách đó, hoặc bấm đúp ô <b>Tốc độ</b> và gõ, từ 0.5 đến 4. Bảng hẹp thì cột Tốc độ tự ẩn.</p>
<ul>
<li>Thời lượng, trình phát và dòng thời gian đổi theo ngay. Dòng đã đổi ghi <i>2x</i> màu cam dưới tên clip.</li>
<li><b>Giữ tiếng gốc (không đổi giọng)</b> bật sẵn: tiếng nhanh / chậm theo hình nhưng giọng không the thé hay trầm đi.
Bỏ tick thì clip đã đổi tốc độ im tiếng gốc. <b>Nhạc nền không bị nhanh / chậm theo.</b></li>
<li>Dưới 1x: clip không đủ khung hình nên app phải lặp lại khung, chuyển động có thể <b>hơi giật</b>. Clip quay 60 khung/giây
trở lên thì mượt hơn.</li>
<li>File gốc giữ nguyên. Ảnh tĩnh không có tốc độ. Muốn ra file riêng cho từng video: xem
<a href='topic:doitocdo'>Đổi tốc độ hàng loạt</a>.</li>
</ul>
<h2>Crossfade (hoà hình)</h2>""" + examples([
    ("Nối loop", "hoà hình giữa các lần loop của <b>chính clip đó</b> (che chỗ nối bị giật)"),
    ("Sang clip", "hoà hình khi chuyển sang clip kế tiếp"), ("Cắt", "nối thẳng, không hoà (để 0 giây)")], ("Cột", "Tác dụng")) + """
<h2>Intro / Outro</h2>
<p>Thẻ Độ dài → <b>Intro / Outro cố định</b>: luôn ở đầu / cuối video, không bị xáo, có crossfade riêng. Ô
<i>Giữ nguyên tiếng gốc của Intro / Outro</i> bật sẵn (giữ nhạc hiệu của intro) — bỏ tick nếu muốn intro im lặng.</p>""")

topic("mau", "Làm video", "eye", "Màu & Logo", hero(
    "Màu & Logo", "Trang Video → thẻ Màu & Logo. Có khung xem trước một khung hình đã áp, cập nhật ngay khi chỉnh.",
    (("Mở trang Video", "app:video"),)) + cards([
    ("Ấm nắng chiều", "vàng cam ấm áp", ""), ("Lạnh xanh đêm", "xanh, dịu", ""), ("Vintage phim cũ", "ngả màu, hoài cổ", ""),
    ("Đen trắng", "", ""), ("Rực rỡ", "màu tươi hơn", ""), ("Teal &amp; Orange", "kiểu điện ảnh", "")]) + """
<ul>
<li><b>Cường độ</b> 0–100%: 50% = nửa hình gốc, nửa bộ lọc.</li>
<li><b>Logo / khung PNG</b>: chọn ảnh <code>.png</code> nền trong suốt; đặt ở 4 góc, chính giữa, hoặc <b>phủ cả khung hình</b>
(khung viền, banner); chỉnh kích thước và độ rõ.</li>
<li>Mặc định <b>không</b> áp lên Intro / Outro (thường đã có thương hiệu riêng) — tick ô cuối nếu muốn áp cả.</li>
<li>Không làm chậm việc xuất: mỗi clip vẫn chỉ mã hoá một lần.</li>
</ul>""")

topic("hoso", "Làm video", "video_music", "Hồ sơ kênh", hero(
    "Hồ sơ kênh", "Làm nhiều kênh: mỗi kênh một bộ cài đặt, chọn kênh là áp cả bộ — khỏi chỉnh lại từng thứ.",
    ()) + steps([
    ("Làm đúng ý một video của kênh", "intro / outro, màu & logo, nhạc, tiếng nền, âm lượng, mẫu bảng, nơi lưu, chất lượng."),
    ("Lưu thành hồ sơ", "nút <b>Kênh</b> trên cùng → <b>Lưu cài đặt hiện tại thành hồ sơ…</b> → đặt tên kênh."),
    ("Lần sau chọn kênh", "nút <b>Kênh</b> → bấm tên kênh: áp cả bộ vào dự án đang mở, <b>bảng clip giữ nguyên</b>.")]) + legend([
    ("Hồ sơ nhớ gì", "intro / outro, màu & logo, kiểu tiếng gốc + âm lượng, <b>thư mục nhạc</b> (bài mới thêm vào thư mục "
                     "sau này cũng có), tiếng nền, mẫu bảng dùng khi thả file, nơi lưu, độ phân giải / chất lượng / bitrate."),
    ("Không nhớ", "clip trong bảng, tên file — đổi theo từng video."),
    ("Quản lý", "<b>Kênh → Quản lý hồ sơ kênh…</b>: Dùng, Cập nhật từ dự án đang mở, Đổi tên, Xoá."),
    ("Gửi máy khác", "<b>Xuất ra file…</b> (file <code>.ktls</code>, gồm cả mẫu bảng / mẫu xen kẽ của bạn) → máy kia "
                     "<b>Nhập từ file…</b> ở Hồ sơ kênh hoặc Thư viện mẫu. Trùng tên: chọn ghi đè hay giữ cả hai.")]))

topic("nhac", "Âm thanh", "music", "Trang Nhạc: playlist", hero(
    "Trang Nhạc", "Thêm bài nhạc — nhạc tự lặp cho đủ độ dài video, bài cuối nhỏ dần đúng lúc video kết thúc.",
    (("Mở trang Nhạc", "app:music"),)) + img("music") + legend([
    ("Playlist", "kéo thả bài hoặc cả thư mục nhạc. Bỏ tick bài không dùng. <b>Số lần/lượt</b> = bài đó phát mấy lần mỗi lượt playlist. Bấm đúp tên bài để nghe."),
    ("Đoạn nghe", "bài hát không phát từ đầu bài: <b>bấm đúp ô Thời lượng</b> (hoặc chuột phải bài → <i>Chọn đoạn nghe</i>) → "
                  "<b>Bỏ đầu</b> (vd 0:30 intro) / <b>Bỏ cuối</b>. Bài có đoạn nghe hiện ✂ trước thời lượng."),
    ("Nhạc chạy từ clip nào", "dòng <b>♪ Nhạc chạy từ clip … tới … · bài đầu …</b> ở đầu trang Nhạc (ví dụ bài 1 vào từ "
                              "clip 5: chọn <i>5</i> và <i>Bài 1</i>; “clip 5” là khối thứ 5 trên dòng thời gian). Nhanh hơn: chuột phải khối clip trên dòng thời gian → "
                              "<i>Nhạc bắt đầu từ clip này</i> / <i>Nhạc dừng ở hết clip này</i>, hoặc kéo mép dải nhạc."),
    ("Âm lượng %", "to / nhỏ <b>riêng từng bài</b>: bấm đúp để sửa, hoặc bôi đen nhiều bài → chuột phải → <i>Đặt âm lượng bài đang chọn…</i>. "
                   "Cột <b>Độ to gốc</b> cho biết bài nào vốn to / nhỏ hơn."),
    ("Lịch phát dự kiến", "bài nào phát lúc mấy giờ — chính là YouTube Chapters.")]) + """
<p>Kéo xuống cuối trang Nhạc là <b>Bảng trộn âm</b>: độ to của nhạc, tiếng gốc clip, từng lớp tiếng nền + <b>Nghe thử 20
giây</b> (xem chủ đề <a href='topic:tron'>Bảng trộn âm</a>).</p>
<h2>Cột phải còn có</h2>
<ul>
<li><b>Thứ tự phát</b>: theo bảng · ngẫu nhiên · <b>ngẫu nhiên không lặp bài liền nhau</b>.</li>
<li><b>Ghim bài</b>: bấm <b>📌</b> trên dòng bài (hoặc chuột phải → Ghim): bài ghim luôn có trong file, kể cả khi file ngắn hơn cả playlist.</li>
<li><b>Nâng cao ▾</b>: crossfade giữa bài (mặc định 3 giây), <b>khoảng lặng giữa bài</b>, to dần đầu (2 giây) / nhỏ dần cuối (5 giây),
<b>chuẩn hoá độ to</b> mặc định -14 LUFS (chuẩn YouTube; đổi được từ -30 đến -5) để các bài to đều nhau. Bài / clip gần như
im lặng (từ -40 LUFS trở xuống: gió, tiếng phòng) thì giữ nguyên, không kéo to tiếng ồn nền.</li>
</ul>""" + box("tip", "Playlist dài hơn video thì chỉ phát những bài kịp phát. Video dài hơn playlist thì playlist tự lặp lại.") + box(
    "warn", "Ở kiểu <b>Chỉ video</b> (hoặc chọn <i>Chỉ tiếng gốc clip</i>), playlist bị làm mờ vì không dùng — tiếng nền vẫn dùng được."))

topic("tron", "Âm thanh", "sliders", "Bảng trộn âm & nghe thử", hero(
    "Bảng trộn âm & nghe thử", "Một chỗ chỉnh to / nhỏ cho mọi nguồn âm, dùng chung cả 3 kiểu. Nghe thử 20 giây trước khi xuất.",
    (("Mở Bảng trộn âm", "app:mixer"),)) + """<table width="100%" cellspacing="0" cellpadding="0"><tr>
<td width="46%" align="center">""" + img("mixer") + """</td><td>""" + legend([
    ("Tiếng gốc clip: 3 nút", "<b>Giữ tiếng gốc + nhạc</b> · <b>Chỉ tiếng gốc</b> · <b>Tắt tiếng gốc</b> — chọn ngay ở đây (trang "
                              "Video đổi theo). Ngay dưới: <b>Lọc tiếng gốc clip</b> Tắt · Nhẹ · Vừa · Mạnh (giống thẻ Tiếng "
                              "ở trang Video), rồi dòng ghi clip nào có tiếng."),
    ("Tự cân độ to tiếng gốc", "bật sẵn: app đo độ to từng clip rồi đưa về cùng mức với nhạc, nên clip to / nhỏ khác nhau "
                               "không còn chênh và <b>100% + 100% nghe ngang nhau</b>."),
    ("Chọn nhanh", "<b>Nhạc là chính</b> (100 / 35) · <b>Cân bằng</b> (100 / 100) · <b>Tiếng gốc là chính</b> (30 / 100). Dòng "
                   "xanh dưới thanh ghi tiếng gốc to / nhỏ hơn nhạc bao nhiêu."),
    ("Nhạc", "âm lượng cả playlist."), ("Tiếng gốc clip", "tiếng có sẵn trong clip (kể cả Intro / Outro nếu giữ tiếng)."),
    ("Từng lớp tiếng nền", "mưa, sóng, lửa… mỗi lớp một thanh."),
    ("Nghe từ", "<b>Đầu</b> · <b>Giữa</b> · <b>Chỗ đổi bài</b> (nghe crossfade giữa 2 bài đầu) · <b>Cuối</b> (nghe đoạn nhỏ dần), "
                "hoặc gõ mốc vào 3 ô <b>giờ · phút · giây</b>. File ngắn dưới 25 giây thì Giữa / Cuối bị mờ."),
    ("Nghe thử 20 giây", "trộn đúng như khi xuất rồi phát ngay trong app. <b>Đang nghe mà kéo thanh là nghe đổi ngay.</b>")]) + """</td></tr></table>
<h2>Kéo thanh bao nhiêu?</h2>""" + examples([
    ("100%", "giữ nguyên (mặc định). Bấm đúp tên thanh để về 100%"), ("50%", "nhỏ đi rõ rệt (khoảng một nửa độ to nghe được)"),
    ("150 – 200%", "to hơn — nhưng đẩy quá to sẽ bị bộ chống vỡ tiếng nén lại"), ("0%", "tắt hẳn nguồn đó")], ("Mức", "Nghe thế nào")) + box(
    "ex", "Muốn <b>tiếng mưa trong clip nổi hơn nhạc</b>: bấm <b>Tiếng gốc là chính</b>. Muốn nhạc rõ, tiếng clip làm nền: "
          "<b>Nhạc là chính</b>. Loop giữ tiếng: mỗi lần loop tiếng gốc lặp lại khớp hình; clip có tiếng đều (tiếng tút, nhạc "
          "trong clip) nên đặt <b>Nối loop 0.5 s</b> cho mượt.") + box(
    "tip", "Lần đầu bấm Nghe thử hơi lâu (app đo độ to các bài). Đổi playlist hoặc âm lượng từng bài khi đang nghe thì bấm Dừng rồi nghe lại."))

topic("nen", "Âm thanh", "waves", "Tiếng nền: mưa, sóng, lửa…", hero(
    "Tiếng nền", "Phát lặp xuyên suốt dưới nhạc / video. Dùng được ở cả 3 kiểu — kể cả Chỉ video.",
    (("Mở Thư viện tiếng nền có sẵn", "app:ambient_lib"),)) + """<table width="100%" cellspacing="0" cellpadding="0"><tr>
<td width="46%" align="center">""" + img("ambient") + """</td><td>""" + legend([
    ("Bảng lớp tiếng nền", "mỗi dòng một lớp, cột Âm lượng % (hoặc kéo thanh ở Bảng trộn âm). Bỏ tick để tắt lớp."),
    ("Thư viện có sẵn…", "app tự tạo, không cần file, không cần mạng, dùng thoải mái cho YouTube: mưa rào, mưa hiên nhà, sóng biển, gió, lửa củi, white / pink / brown noise. Có nút Nghe thử.")]) + """</td></tr></table>
<ul>
<li><b>Thêm file…</b>: dùng file của bạn (mp3, wav, hoặc cả video — app lấy phần tiếng).</li>
<li>Chỗ lặp được <b>hoà mượt</b> (đuôi file hoà dần vào đầu) nên không nghe khựng.</li>
<li>Phối nhiều lớp: ví dụ <b>mưa 70% + lửa 40%</b>.</li>
</ul>""")

topic("chinhac", "Âm thanh", "queue", "Chỉ nhạc, nhiều bản, ASMR", hero(
    "Chỉ nhạc", "Ghép playlist thành một file nhạc dài, hoặc nhiều file cùng bài nhưng khác thứ tự. Không cần clip.",
    (("Chuyển sang Chỉ nhạc", "app:mode_music"),)) + """<table width="100%" cellspacing="0" cellpadding="0"><tr>
<td width="46%" align="center">""" + img("music_only") + """</td><td>""" + legend([
    ("Tính theo", "<b>thời lượng</b> (30p, 1h, 3h, 10h…) hoặc <b>số lượt playlist</b>."),
    ("Dài bao lâu", "ví dụ 10 bài dài 30 phút → chọn 1h là ra file 1 giờ."),
    ("Số bản xuất", "ví dụ 4 → 4 file, mỗi file một thứ tự phát khác nhau, mở đầu bằng bài khác nhau (nút nhanh 1 · 2 · 4 · 6). "
                    "Nhiều bản thì nút xuất đổi thành <b>Xuất N bản nhạc</b> và các bản tự vào hàng đợi.")]) + """</td></tr></table>""" + steps([
    ("Chỉ nhạc", "Bấm Chỉ nhạc ở thanh trên cùng."), ("Thêm bài", "Kéo thả nhạc, chỉnh độ dài, số bản."),
    ("Xuất", "Chọn định dạng (MP3 320, MP3 192 nhẹ, M4A, FLAC, WAV) → Xuất.")]) + """
<ul>
<li>Mỗi file kèm <code>_tracklist.txt</code> (mốc từng bài). Nhiều bản: <code>…_ban-1.mp3 … _ban-4.mp3</code> chung một thư mục.</li>
<li>Ô <b>Xem bản</b> cạnh Lịch phát để xem trước thứ tự của từng bản.</li>
<li><b>Bài ghim</b> luôn có trong mọi bản; chọn đặt ở <i>Mở đầu file</i> hoặc <i>Vị trí ngẫu nhiên</i> (thẻ Thứ tự phát).</li>
</ul>""" + box("ex", "<b>File ngủ ngon 8 tiếng</b> (ASMR): Chỉ nhạc, <b>không thêm bài nào</b>, thêm tiếng nền mưa 70% + lửa 40% từ "
                     "Thư viện có sẵn, độ dài 8h → Xuất. Thẻ <b>Tiếng nền (ASMR)</b> ở màn hình Bắt đầu mở sẵn đúng chỗ."))

topic("xemtruoc", "Xuất file", "play", "Trình phát: xem trước video", hero(
    "Trình phát (xem trước)", "Luôn hiện bên phải bước Video / Nhạc / Xuất, như CapCut / Premiere: phát thử video thành "
    "phẩm — hình, nhạc, tiếng gốc, tiếng nền, crossfade, màu & logo y như bản xuất — không phải xuất file.",
    (("Đến Trình phát", "app:preview"),)) + steps([
    ("Bấm Phát", "Nút tròn dưới khung hình, bấm vào hình, hoặc phím Space ở bất kỳ đâu (trừ lúc đang gõ chữ)."),
    ("Tua", "Kéo vạch trắng trên dòng thời gian ở đáy màn hình — hình chạy theo ngay khi kéo."),
    ("Chỉnh và xem lại", "Sửa clip, nhạc, màu… là trình phát tự cập nhật, giữ nguyên chỗ đang xem.")]) + img("preview") + legend([
    ("Khung hình", "đúng như bản xuất. <b>Bấm vào hình</b> để phát / dừng, nhấp đúp để xem <b>toàn màn hình</b> "
                   "(Esc để thoát). Chỉ nhạc: chỉ có tiếng."),
    ("Phát / Dừng", "hoặc phím <span class='k'>Space</span> — dùng được ở mọi chỗ trong cửa sổ, trừ lúc đang gõ chữ vào "
                    "ô (tên, tìm kiếm, số lần phát…). Dừng rồi phát tiếp là chạy ngay."),
    ("Lùi / tới 10 giây", "nút vòng tròn số 10 (phím <span class='k'>←</span> <span class='k'>→</span>: 5 giây, "
                          "<span class='k'>Home</span>: về đầu). Bên trái là mã thời gian giờ:phút:giây:khung."),
    ("Thanh tua", "rê chuột để xem giờ tại chỗ đó, bấm hoặc kéo để tua. Vạch mờ trên thanh là chỗ đổi bài nhạc."),
    ("Vạch phát", "trên dòng thời gian ở đáy: <b>kéo tay nắm trên thước giờ</b> để tua (đang dừng thì hình chạy theo); "
                  "bấm vào làn CLIP / NHẠC để nhảy tới đó."),
    ("Chất lượng xem", "<b>Tự động</b> (theo cỡ khung xem) · 360p mượt (máy yếu) · 540p · 720p. Không ảnh hưởng bản xuất."),
    ("Toàn màn hình", "xem cả màn hình, thanh điều khiển tự ẩn khi không rê chuột. Nút loa bên cạnh: tắt tiếng trình "
                      "phát (không đổi âm lượng của dự án).")]) + """
<ul>
<li>Kéo <b>vạch chia</b> giữa trang đang làm và trình phát để khung xem to / nhỏ (app nhớ cho lần sau).</li>
<li>Kéo thanh âm lượng ở <a href='topic:tron'>Bảng trộn âm</a> khi đang phát là nghe đổi ngay, không phải dựng lại.</li>
<li>Sang Cài đặt / Hướng dẫn thì trình phát tự dừng. Xuất hàng loạt: chuột phải một dòng → <b>Xem trước video này</b>.</li>
</ul>""" + box(
    "tip", "Lần đầu bấm Phát với một dự án mới có thể chờ vài giây (app đo độ to các bài nhạc). Những lần sau, và "
           "khi tua, chỉ khoảng nửa giây.") + box(
    "tip", "Xem trước nhanh vì không phải nén thành file: app giải mã clip và vẽ thẳng lên màn hình. Clip nền lặp nhiều "
           "lần được nhớ sẵn nên tua qua lại rất nhẹ."))

topic("xuat", "Xuất file", "export", "Trang Xuất & dung lượng", hero(
    "Trang Xuất", "Chọn chất lượng, xem trước dung lượng file, chọn nơi lưu rồi xuất (hoặc thêm vào hàng đợi).",
    (("Mở trang Xuất", "app:export"),)) + img("export") + legend([
    ("Định dạng &amp; chất lượng", "chất lượng hình, <b>Bitrate hình</b> (tự đặt số Mbps, mức YouTube, hoặc số GB tối đa — dòng gợi ý bên dưới ghi sẵn số Mbps hợp với khung xuất). "
                                    "<i>Tuỳ chọn nâng cao ▾</i>: chuẩn nén H.264 / H.265, khung hình / giây, bộ mã hoá, âm thanh AAC 192 (nhanh) / 320."),
    ("Khung xuất", "một dòng tóm tắt, ví dụ <b>Khung 1080×1080 (1:1) · Nền mờ</b>. Muốn đổi tỉ lệ, cỡ hay cách lấp khung: "
                   "bấm <b>Đổi</b> → app mở trang Video, thẻ <a href='topic:video'>Khung hình</a>."),
    ("Dự đoán dung lượng", "tự cập nhật khi đổi cấu hình — app mã hoá thử vài giây để tính, sai số thường dưới 10%."),
    ("Nơi lưu &amp; file kèm", "thư mục lưu, tên file (để trống = tên dự án + ngày giờ), mỗi video một thư mục riêng, file mốc thời gian, tracklist, bản sao dự án."),
    ("Bắt đầu xuất", "xuất ngay dự án đang mở. Đang xuất có nút <b>Huỷ xuất</b>; xong thì <b>Hiện file vừa xuất</b>. File cùng tên đã có thì app hỏi ghi đè."),
    ("Thêm vào hàng đợi", "xếp dự án này vào hàng đợi để xuất nhiều video liền nhau. Ngay cạnh nút, cùng hàng, có "
                          "dòng nhỏ <b>Hàng đợi: 3 chờ — Xem</b>: bấm để sang trang <a href='topic:hangdoi'>Hàng đợi</a>.")]) + """
<h2>Cỡ khung &amp; khung hình/giây: nên để bằng clip gốc</h2>""" + box(
    "tip", "Đổi cỡ khung / fps là <b>làm lại từng khung hình</b>, không chỉ đổi thông tin file. Ở trang Video › thẻ "
           "<b>Khung hình</b>, ngay dưới ô <b>Cỡ</b> app ghi so với clip gốc (clip phát nhiều nhất); lệch thì bấm "
           "<b>Theo clip gốc</b>.") + legend([
    ("Lớn hơn clip gốc", "ví dụ clip 1080p xuất 2K: hình to ra nhưng <b>không nét thêm</b>, file nặng gấp ~1,8 lần. "
                         "(Mẹo YouTube: bản 2K được YouTube nén tốt hơn — chỉ chọn khi cố ý, nhớ hạ Bitrate hình.)"),
    ("Nhỏ hơn clip gốc", "ví dụ 4K xuất 1080p: file nhẹ hơn, vẫn nét."),
    ("fps cao hơn clip gốc", "24 → 60 fps chỉ lặp lại khung cũ, <b>không mượt hơn</b>, file nặng hơn. Để <b>Giữ đủ khung</b> (mặc định)."),
    ("fps thấp hơn clip gốc", "bỏ bớt khung: chuyển động kém mượt hơn chút."),
    ("Chất lượng thật", "do <b>Chất lượng hình ảnh</b> và <b>Bitrate hình</b> quyết định — mỗi đoạn luôn được nén lại một lần.")]) + """
<h2>Video loop nặng? Làm nhẹ theo thứ tự hiệu quả</h2>""" + steps([
    ("Hạ cỡ khung", "trang Video › thẻ Khung hình → <b>Cỡ</b>: 2K → 1080 nhẹ hơn khoảng 2 lần, YouTube vẫn nét."),
    ("Dùng H.265", "nhẹ hơn khoảng 20–40% (Tuỳ chọn nâng cao)."),
    ("Tiết kiệm dung lượng", "mức chất lượng nhẹ nhất, vẫn đẹp khi xem YouTube."),
    ("Hạ bitrate", "ô <b>Bitrate hình</b> → <b>Tự đặt bitrate</b> rồi gõ số Mbps (ví dụ 2K: 16 → 10 Mbps). Mỗi 1 Mbps ≈ 450 MB mỗi giờ video.")]) + box(
    "tip", "File MP4 không có cách ghi “lặp lại đoạn này 70 lần”: mỗi lần lặp vẫn chiếm dung lượng, nên dung lượng ≈ bitrate × "
           "độ dài. Xem con số <b>Dự đoán dung lượng</b> đổi ngay khi chỉnh.") + box(
    "warn", "Đừng mở file đang xuất bằng trình xem khác, đừng xoá clip / nhạc gốc khi đang xuất."))

topic("hangdoi", "Xuất file", "queue", "Hàng đợi (xuất qua đêm)", hero(
    "Hàng đợi", "Xếp nhiều dự án rồi để máy xuất lần lượt, ví dụ chạy qua đêm. Thanh bên → Hàng đợi (số trong ngoặc là "
    "số mục đang chờ).", (("Mở trang Hàng đợi", "app:queue"), ("Mở trang Xuất", "app:export"))) + steps([
    ("Làm xong 1 video", "trang Video xếp bảng (Thư viện mẫu… → Dùng mẫu này). Tên file tự gợi ý <b>Tập 33</b> khi file "
                         "đặt kiểu 33_…; muốn tên khác thì gõ ở trang Xuất."),
    ("Thêm vào hàng đợi", "app hỏi <b>tên mục</b> (cũng là tên file) — điền sẵn tên tự tăng (<i>Tập 33</i>, <i>Bản trộn "
                          "2</i>…), Enter là xong. Rồi app báo đã thêm gì, lưu ở đâu và hỏi bước tiếp."),
    ("Trộn tiếp cùng bộ clip", "<b>Trộn bản mới</b>: giữ bảng clip và cài đặt, chỉ đổi số mầm và tên. "
                               "<b>Thêm nhiều bản trộn khác nhau</b>: chọn số bản, app thêm luôn."),
    ("Tập khác clip", "<b>Video mới, bảng trống</b>: bảng clip và tên file để trống, giữ intro / outro, nhạc, cài đặt xuất. "
                      "Mỗi mục giữ đúng nội dung lúc thêm, sửa bảng sau đó không ảnh hưởng."),
    ("Chạy hàng đợi", "trang Hàng đợi → <b>Chạy hàng đợi</b>, xuất lần lượt từ trên xuống.")]) + """
<h2>Trang Hàng đợi</h2>""" + img("queue", "Trang Hàng đợi khi đang chạy: mục đã xong, mục lỗi, mục đang chờ.") + legend([
    ("Hàng nút", "chọn một mục trong bảng rồi bấm: <b>Sửa mục</b> · <b>Đổi tên</b> · <b>Chạy lại</b> · <b>Mở thư mục</b> · "
                 "<b>Lên</b> · <b>Xuống</b> · <b>Xoá</b>, và <b>Xuất hàng loạt…</b> để thêm cả loạt video từ thư mục. Nút nào chưa "
                 "dùng được thì mờ — rê chuột để biết vì sao (ví dụ chưa chọn mục, mục đang xuất)."),
    ("Bảng mục", "mỗi dòng một video sẽ xuất: <b>Tên file</b>, <b>Nội dung</b> (tập, tình huống, số dòng, số mầm, độ dài), "
                 "<b>Trạng thái</b> (Đang chờ · ~5 phút, Xong, Lỗi…). Nháy đúp = Sửa mục, F2 = Đổi tên, chuột phải vẫn có các lệnh."),
    ("Chi tiết mục", "bấm vào một mục: <b>Thứ tự phát</b> của bản đó (bản trộn) hoặc vài dòng đầu của bảng, khung hình, "
                     "intro / outro, nhạc, nơi lưu; mục lỗi ghi lý do."),
    ("Đang chạy", "thanh tiến trình và việc đang làm ngay trên trang (chạy mục mới không kéo sang trang khác). "
                  "<b>Dừng ngay</b>: dừng video đang xuất và cả hàng đợi. <b>Xem nhật ký</b> mở nhật ký ở trang Xuất."),
    ("Chạy / tạm dừng", "<b>Chạy hàng đợi (N)</b> · <b>Tạm dừng sau video này</b> (xong video đang làm thì dừng, không bỏ dở) · "
                        "<b>Dọn mục đã xong</b> (bỏ mục xong / lỗi / đã huỷ khỏi danh sách).")]) + """
<h2>Việc hay làm</h2>""" + examples([
    ("Nhiều bản trộn", "<b>Trộn bản mới (giữ nguyên clip)</b>: bảng clip (cả clip ghim) và mọi cài đặt giữ nguyên, app chỉ "
                       "đổi số mầm và tên rồi báo rõ đổi gì — bấm Xem thứ tự để xem, ưng thì Thêm. <b>Thêm nhiều bản trộn "
                       "khác nhau</b>: chọn số bản (ví dụ 5), mỗi bản một thứ tự, tên tự tăng. Bảng đang để <i>Theo thứ tự "
                       "trong bảng</i> thì app hỏi chuyển sang <b>Ngẫu nhiên</b> (không thì các bản giống hệt nhau)."),
    ("Tắt máy khi xong", "Cài đặt → tick <b>Tắt máy khi chạy xong hàng đợi</b> (có 2 phút để huỷ; mỗi lần mở app phải tick lại)."),
    ("Sửa mục đã thêm", "chọn mục → <b>Sửa mục</b> (hoặc nháy đúp): mục mở lại ở trang Video, nút Thêm vào hàng đợi đổi thành "
                        "<b>Cập nhật “Tập 33”</b> — bấm là lưu vào đúng mục đó, không tạo mục mới."),
    ("Đổi tên mục", "chọn mục chưa xuất → <b>Đổi tên</b> (hoặc phím F2): đổi tên file sẽ xuất "
                    "(cả tên thư mục riêng). Trùng tên mục / file khác thì app báo."),
    ("Chạy lại", "chỉ dùng cho mục <b>Lỗi</b> hoặc <b>Đã huỷ</b>: đặt về Đang chờ để xuất lại. Mục đã xong không chạy lại "
                 "(không ghi đè file đã giao)."),
    ("Lỡ thêm trùng", "thêm một video giống hệt mục đang chờ (cùng clip, số lần phát, intro / outro, cùng số mầm khi trộn "
                      "ngẫu nhiên) thì app hỏi lại. Bản trộn khác số mầm là bản khác, không hỏi."),
    ("Thư mục lưu", "ô <b>Mỗi video một thư mục riêng</b> (trang Xuất, bật sẵn): <i>Thư mục lưu › Tập 33 › Tập 33.mp4</i> "
                    "kèm file mốc thời gian. Tắt: mọi file nằm chung một thư mục. Nút <b>Mở thư mục</b> mở đúng chỗ của mục đang chọn."),
    ("Đang Xuất ngay mà thêm mục", "được — xuất xong app hỏi <i>Chạy hàng đợi luôn?</i>."),
    ("Giờ xong", "đầu trang Hàng đợi ghi <b>Còn 3 video · ~25 phút · xong khoảng 23:40</b>; mỗi mục đang chờ ghi ước tính. App tự "
                 "đo tốc độ máy sau mỗi lần xuất nên càng dùng càng sát."),
    ("Thông báo", "hàng đợi xong thì Windows hiện thông báo ở góc màn hình — đi đâu cũng biết.")], ("Việc", "Cách làm")) + """
<ul>
<li>Máy <b>không tự ngủ</b> khi đang xuất (màn hình vẫn tắt bình thường).</li>
<li>Tên file trùng tự thêm <code>_2</code>, <code>_3</code>. Tới lúc xuất mà file cùng tên đã có sẵn thì app lưu thành tên
khác còn trống và báo tên mới — không ghi đè.</li>
<li>Đóng app giữa chừng: mục đang dở quay về <b>Chờ</b> — mở lại app và bấm
<b>Chạy hàng đợi</b> để chạy tiếp.</li>
<li>Hàng đợi trống: trang ghi <i>Thêm dự án đang làm ở trang Xuất, hoặc Xuất hàng loạt từ thư mục</i> kèm hai nút
<b>Sang trang Xuất</b> · <b>Xuất hàng loạt…</b> (xem chủ đề <a href='topic:hangloat'>Xuất hàng loạt</a>).</li>
<li>Sau khi bấm <b>Thêm vào hàng đợi</b>, hộp báo đã thêm có nút <b>Xem hàng đợi</b> (sang trang Hàng đợi) và
<b>Ở lại trang Xuất</b>.</li>
</ul>""")

topic("hangloat", "Xuất file", "folder", "Xuất hàng loạt theo thư mục", hero(
    "Xuất hàng loạt", "Làm nhiều video / file nhạc một lần: mỗi thư mục con là một file. Dùng được cho cả 3 kiểu, "
    "mọi cài đặt khác lấy theo dự án đang mở.",
    (("Mở Xuất hàng loạt", "app:batch"),)) + """
<h2>Chọn kiểu ở đầu hộp thoại (Xuất ra)</h2>""" + examples([
    ("Video có nhạc", "mỗi thư mục con → 1 video .mp4: clip trong thư mục + nhạc trong thư mục (không có thì dùng playlist của dự án)"),
    ("Chỉ video", "mỗi thư mục con → 1 video .mp4 không nhạc, giữ tiếng gốc clip (file nhạc trong thư mục bị bỏ qua)"),
    ("Chỉ nhạc", "mỗi thư mục con → 1 file nhạc: các bài trong thư mục là playlist, lặp cho đủ độ dài")],
    ("Kiểu", "Mỗi thư mục con thành")) + box(
    "tip", "Kiểu của dự án đang mở được chọn sẵn. Bấm kiểu khác là hộp thoại đổi ngay — thư mục cha, độ dài và âm lượng "
           "đã chọn được giữ nguyên. Khung phía trên luôn ghi rõ mỗi thư mục con cần có gì kèm sơ đồ mẫu.") + """
<h2>1. Chuẩn bị thư mục</h2>
<table cellpadding="10" cellspacing="0" bgcolor="@c:field@"><tr><td><pre style="font-family:Consolas;">
Video-can-lam\\                ← thư mục cha (chọn thư mục này)
├─ Video 01 - Mưa đêm\\         → video "Video 01 - Mưa đêm.mp4"
│    loop_mua.mp4    2_pho.mp4    3_cafe.mp4
├─ Video 02 - Rừng xanh\\
│    loop_rung.mp4   2_suoi.mp4
│    Nhac\\  bai1.mp3  bai2.mp3   ← nhạc riêng (nếu có)
└─ _chung\\                     ← bắt đầu bằng _ = bỏ qua
</pre></td></tr></table>
<p>Kiểu <b>Chỉ nhạc</b>: mỗi thư mục con chỉ cần các bài nhạc.</p>
<table cellpadding="10" cellspacing="0" bgcolor="@c:field@"><tr><td><pre style="font-family:Consolas;">
Nhac-can-lam\\                 ← thư mục cha
├─ Piano đêm\\                  → "Piano đêm.mp3"
│    bai1.mp3   bai2.mp3
└─ Lofi học bài\\               → "Lofi học bài.mp3"
     01.mp3   02.mp3   03.mp3
</pre></td></tr></table>
<h2>2. Mở dự án làm “khuôn”, rồi mở Xuất hàng loạt</h2>
<p>Khuôn = dự án đang mở: cấu hình xuất, thư mục lưu, Intro / Outro, tiếng nền, playlist chung… áp cho cả loạt.</p>""" + img("batch") + legend([
    ("Kiểu xuất", "Video có nhạc / Chỉ video / Chỉ nhạc — giống 3 nút ở thanh trên cùng; bấm là đổi cho cả loạt."),
    ("Thư mục cha", "chọn thư mục chứa các thư mục con (nút <i>Thư mục thử</i> để dùng thử)."),
    ("Chế độ độ dài / Tính theo", "giống hệt trang Video (<i>Thủ công · Thời lượng mục tiêu · Theo độ dài nhạc</i>) và "
                                  "Chỉ nhạc (<i>Theo thời lượng · Theo số lượt playlist</i>), rồi ô <b>Dài bao lâu</b>. Ví dụ "
                                  "Thời lượng mục tiêu 3 giờ → video nào cũng dài 3:00:00. Dòng chữ cạnh ô nói rõ kết quả."),
    ("Cách xếp clip", "giống 2 nút ở trang Video: <b>Xen kẽ clip nền</b> (một clip nền xen giữa các cảnh) hoặc "
                      "<b>Xếp lần lượt</b> (Loop1 → Loop2 … mỗi cái lặp N lần). Kiểu Chỉ nhạc không có ô này."),
    ("Âm lượng", "Nhạc / Tiếng gốc clip / từng lớp tiếng nền cho cả loạt (mặc định theo Bảng trộn âm của dự án). "
                 "Bấm chọn một video rồi bấm <b>Âm lượng riêng…</b> để video đó to / nhỏ khác cả loạt."),
    ("Danh sách", "mỗi dòng một video. Bỏ tick dòng nào thì video đó không được thêm. Chuột phải cũng có "
                  "<b>Chỉnh âm lượng video này…</b>."),
    ("Chỉnh…", "đổi thứ tự clip riêng cho video đó (dòng hiện <i>Đã chỉnh tay</i>)."),
    ("Xem", "phát video đó trong trình phát bên phải (bấm vào dòng cũng được)."),
    ("Trình phát", "giống trình phát ở màn hình chính: hình + tiếng đúng như bản xuất, Space = Phát / Dừng, kéo thanh "
                   "Âm lượng là nghe đổi ngay."),
    ("Thêm vào hàng đợi", "đưa cả loạt vào hàng đợi (tick <i>Chạy hàng đợi ngay</i> để chạy luôn).")]) + box(
    "warn", "Chọn <b>thư mục lưu</b> ở trang Xuất trước khi mở Xuất hàng loạt — cả loạt xuất vào đó.") + box(
    "tip", "Dòng <b>Khung xuất:</b> trong hộp ghi khung cả loạt sẽ dùng, ví dụ <i>1080×1080 (1:1) · Nền mờ · Cao — theo dự án đang "
           "mở</i>. Muốn đổi: đóng hộp, chỉnh ở trang Video › thẻ Khung hình rồi mở lại.") + """
<ul>
<li><b>Cách xếp clip</b> có thêm lựa chọn <i>Không xếp — phát theo thứ tự tên file</i>. <b>Không hoà hình</b> đặt cả hai ô nối về Cắt.</li>
<li><b>Nhạc</b>: nhạc trong từng thư mục (thiếu thì dùng playlist dự án) · luôn dùng playlist dự án · chỉ nhạc trong thư mục.</li>
<li>Chuột phải một dòng: <i>Chỉnh âm lượng video này…</i>, <i>Bỏ chỉnh tay</i>, <i>Bỏ âm lượng riêng</i>. Bỏ tick dòng nào thì video đó không được thêm.</li>
<li>Nút <b>Theo dự án</b> ở hàng Âm lượng: đặt lại âm lượng như Bảng trộn âm của dự án đang mở.</li>
</ul>""" + box(
    "tip", "Thư mục lưu nằm trong thư mục cha thì app tự lưu vào <code>_Xuat</code> để lần quét sau không lẫn với clip."))

topic("filekem", "Xuất file", "file_plus", "File kèm: tracklist, mốc cho editor", hero(
    "File kèm theo video", "Trang Xuất → dòng <b>File kèm</b> → <b>Chọn ▾</b>. Mặc định mỗi video một thư mục riêng chứa tất cả.") + examples([
    ("Tên-video.mp4", "video"),
    ("_tracklist.txt", "mốc thời gian từng bài nhạc — <b>dán vào mô tả YouTube</b> là có Chapters"),
    ("_moc-thoi-gian.txt / .csv", "từng đoạn <b>LOOP</b> (nền lặp) và <b>THƯỜNG</b> (cảnh chèn — chỗ nên thêm sound effect), chính xác từng khung hình; .csv mở bằng Excel"),
    ("_moc-thoi-gian.srt", "kéo vào Premiere / CapCut / DaVinci thành track chữ hiện tên từng đoạn trên timeline"),
    ("_markers-davinci.edl", "DaVinci Resolve: Timeline → Import → Timeline Markers from EDL (timeline bắt đầu 01:00:00:00). THƯỜNG đỏ, LOOP xanh dương, INTRO / OUTRO xanh lá"),
    ("_project.lsproj", "mở lại để xuất lại y hệt (chỉ kèm theo video, file nhạc không có)")], ("File", "Dùng để")))

topic("taivideo", "Công cụ", "download", "Tải video", hero(
    "Tải video", "Lưu video YouTube, TikTok, Bilibili, X, Facebook, Instagram… về máy để tham khảo hoặc đăng lại.",
    (("Mở trang Tải video", "app:download"),)) + steps([
    ("Dán link", "một hoặc nhiều link, mỗi dòng một link. Link danh sách phát / kênh cũng được. Dán xong là app <b>tự "
                 "đọc</b>; chỉ khi gõ tay mới cần bấm <b>Đọc link</b>."),
    ("Tick video muốn lấy", "danh sách hiện ảnh bìa, tên, thời lượng. Kênh hiện thành một nhóm, tick sẵn 50 video đầu "
                            "(bấm đúp <b>Hiện thêm…</b> để đọc thêm)."),
    ("Bấm Tải N video", "tải lần lượt từng video, thanh tiến độ chạy ở từng video và thanh tổng phía dưới; video lỗi báo đỏ "
                        "kèm lý do (rê chuột vào ⓘ), video khác vẫn tải tiếp. Video đã có trong thư mục được bỏ qua.")]) + legend([
    ("Định dạng & chất lượng", "cột <b>Cài đặt tải</b> bên phải: MP4 · MKV gốc · MP3 · M4A; Cao nhất / 1080p / "
                               "720p / 480p (MP3: 320 / 192 / 128 kbps). Để sẵn MP4 · 1080p. Bật <b>Luôn ra H.264</b> (mặc định): trang "
                               "chỉ có H.265 / AV1 (TikTok, Bilibili, YouTube 2K/4K) thì app tự chuyển sang H.264 "
                               "bằng card đồ hoạ — mở được Premiere, CapCut."),
    ("Lưu vào", "mặc định <code>Videos\\KT Loop Station</code>, bấm <b>Đổi</b> để chọn chỗ khác. Tên file: "
                "<i>Nền tảng – Tiêu đề [mã video]</i>."),
    ("Lưu kèm", "ảnh bìa (.jpg), tiêu đề + mô tả (.txt) cạnh video; tự mở thư mục khi xong."),
    ("Danh sách", "ô <b>Lọc</b> theo tên / kênh, lọc theo nền tảng, trạng thái (Chờ · Đang tải · Đã tải · Lỗi); "
                  "<b>Chọn tất cả</b> và <b>Chọn nhanh ▾</b> (chưa tải, lỗi, đã tải, đảo lựa chọn) áp cho các video "
                  "đang hiện; <b>Xoá đã chọn</b> bỏ khỏi danh sách (file đã tải vẫn giữ)."),
    ("Thanh dưới cùng", "<b>Chỉ tải đoạn…</b>: bôi đen một video trong danh sách rồi bấm, gõ từ phút nào tới phút nào, "
                        "ví dụ <code>1:00</code> → <code>2:30</code>; đoạn có tên file riêng, không đè bản cả video "
                        "(chưa bôi đen thì nút mờ; chuột phải video cũng có). Cạnh đó là <b>Mở thư mục</b> và nút "
                        "<b>Tải video</b>."),
    ("Douyin", "app tự mở trang bằng <b>trình duyệt riêng trong app</b> (chạy ngầm, không cần đăng nhập) để lấy video. "
               "Nếu Douyin hỏi xác minh, một cửa sổ hiện ra: kéo thanh theo hướng dẫn, xong app tải tiếp. "
               "Link trang cá nhân (/user/…) chưa hỗ trợ — dán link từng video."),
    ("Nâng cao", "phụ đề, mẫu tên file (có <b>Số thứ tự – Tiêu đề</b> cho danh sách phát), thư mục con theo kênh, "
                 "tải cùng lúc 2–3 video (mặc định 1), giới hạn tốc độ, số video mỗi lần đọc kênh, bỏ tick video quá dài. "
                 "<b>Tham số thêm cho yt-dlp</b>: cho người rành, ví dụ <code>--no-mtime</code> — gõ sai là tải lỗi, "
                 "không chắc thì để trống."),
    ("Đăng nhập", "Facebook, Instagram (đôi khi X) bắt đăng nhập; <b>Bilibili</b> chưa đăng nhập chỉ cho tới 720p "
                  "(đăng nhập: 1080p; 1080p+ / 4K cần hội viên 大会员). Bấm <b>Đăng nhập…</b> ở cột Cài đặt tải → "
                  "đăng nhập tài khoản của bạn trong trình duyệt của app → <b>Xong</b>; app tự dùng đăng nhập đó "
                  "(ô Đăng nhập: <i>Trình duyệt trong app</i>). <b>Đăng xuất tất cả</b> để xoá. Hoặc dùng Firefox / "
                  "file <code>cookies.txt</code>."),
    ("Công cụ tải", "lần đầu bấm <b>Cài công cụ tải</b> (~65 MB). App tự cập nhật mỗi ngày vì các trang hay đổi "
                    "cách chặn. Cài đặt → Giới thiệu → Công cụ tải: kiểm tra bản mới / gỡ.")]) + box(
    "warn", "Chỉ tải nội dung công ty có quyền dùng — tải video người khác để đăng lại có thể vi phạm điều khoản "
            "nền tảng và bị gậy bản quyền."))

topic("doitile", "Công cụ", "crop", "Đổi tỉ lệ hàng loạt (500 video)", hero(
    "Đổi tỉ lệ hàng loạt", "Kéo 500 video (hay cả thư mục) vào là ra 500 bản ở tỉ lệ mới: 1:1, 9:16, 4:5 hoặc 16:9. "
                           "Thanh bên → Cắt & đổi tỉ lệ → thẻ Đổi tỉ lệ.",
    (("Mở thẻ Đổi tỉ lệ", "app:reframe"),)) + steps([
    ("Kéo video vào", "kéo cả thư mục 500 video vào danh sách (hoặc bấm <b>Thêm thư mục</b>). Tick <b>Cả thư mục con</b> "
                      "nếu video nằm trong các thư mục bên trong."),
    ("Chọn tỉ lệ", "<b>Tỉ lệ</b>: 9:16 · 1:1 · 4:5 · 16:9 (mặc định 1:1). <b>Cỡ khung</b>: 1080 (mặc định) · 720 · "
                   "Theo video gốc. <b>Lấp khung</b>: bấm một ô ảnh xem trước."),
    ("Bấm Đổi tỉ lệ", "nút ghi số video, ví dụ <b>Đổi tỉ lệ 500 video</b>. Tiến độ ở từng dòng; <b>Dừng</b> giữ các file "
                      "đã xong, nút ghi số video còn lại (ví dụ <b>Đổi tỉ lệ 180 video</b>) — bấm để làm tiếp, video "
                      "đang dở làm lại từ đầu.")]) + img("reframe", "Thẻ Đổi tỉ lệ với vài video ngang, "
                                                                           "khung ra 1:1 · 1080.") + legend([
    ("Thẻ trên cùng", "<b>Chia đoạn</b> · <b>Đổi tỉ lệ</b> · <b>Đổi tốc độ</b> · <b>Xuất ảnh</b> — bốn thẻ dùng chung một danh sách video."),
    ("Danh sách video", "<b>Thêm video</b> / <b>Thêm thư mục</b> / kéo thả; ô <b>Cả thư mục con</b> lấy cả video trong thư "
                        "mục bên trong. Bôi đen một dòng là ảnh xem trước đổi theo video đó. Xong thì dòng ghi "
                        "<i>✓ 1080×1080</i>, hoặc <i>✓ Chép nguyên (đã đúng 1:1)</i>."),
    ("Tỉ lệ", "<b>9:16</b> (TikTok, Shorts, Reels) · <b>1:1</b> (vuông) · <b>4:5</b> (Facebook, Instagram) · <b>16:9</b> (YouTube)."),
    ("Cỡ khung", "<b>1080</b>: cạnh ngắn 1080 — 1080×1080, 1080×1920, 1080×1350, 1920×1080, 500 file ra đều cỡ. "
                 "<b>720</b>: file nhẹ hơn (720×720, 720×1280…). <b>Theo video gốc</b>: theo cạnh video gốc, không phóng to. "
                 "Dòng nhỏ bên dưới ghi cỡ ra của video đang chọn, ví dụ <i>a.mp4 1920×1080 → 1080×1080</i>."),
    ("Lấp khung", "5 ô ảnh xem trước làm từ video đang chọn: <b>Viền đen</b> · <b>Nền mờ</b> (mặc định, hợp TikTok / Shorts) · "
                  "<b>Cắt · giữa</b> · <b>Cắt · giữ trái</b> · <b>Cắt · giữ phải</b> (video dọc: giữ trên / giữ dưới). Bấm ô để chọn. "
                  "Video ngang và dọc lẫn nhau: <i>giữ trái/trên</i> là giữ bên trái với video ngang, giữ phía trên với video dọc."),
    ("Lưu vào", "mặc định <code>Videos\\KT Loop Station\\Đổi tỉ lệ</code>, bấm <b>Đổi</b> để chọn chỗ khác. Tất cả file ra "
                "chung một thư mục; tick <b>Mở thư mục khi xong</b> nếu muốn."),
    ("Nút chạy", "<b>Đổi tỉ lệ</b> / <b>Đổi tỉ lệ 500 video</b>; đang chạy thành <b>Dừng</b>. Mọi video đã xong thì thành "
                 "<b>Chạy lại</b> (làm lại tất cả, ra file mới).")]) + """
<h2>File ra tên gì, nằm đâu?</h2>""" + examples([
    ("a.mp4 → a 1x1.mp4", "tên gốc + tỉ lệ: <code>1x1</code>, <code>9x16</code>, <code>4x5</code>, <code>16x9</code>"),
    ("a 1x1 (2).mp4", "đã có file cùng tên thì thêm (2), (3)… — <b>không bao giờ ghi đè</b>"),
    ("D:\\Clip\\con\\a.mp4", "thêm thư mục <b>D:\\Clip</b> có tick Cả thư mục con → ra <code>Lưu vào\\Clip\\con\\a 1x1.mp4</code> "
                         "(giữ cây thư mục, không lẫn hai file trùng tên)"),
    ("Thêm file lẻ", "ra thẳng thư mục Lưu vào")], ("Ví dụ", "Ra thế nào")) + box(
    "tip", "Video <b>đã đúng cỡ và là H.264</b> (ví dụ đã là 1080×1080 H.264 khi chọn 1:1 · 1080) thì app <b>chép "
           "nguyên</b>: tức thì, giữ nguyên chất lượng. Đúng cỡ mà là HEVC / VP9 / AV1… thì vẫn mã hoá lại sang H.264 để cả "
           "loạt cùng một kiểu, mở được trong Premiere. Đúng tỉ lệ mà khác cỡ thì thu / phóng về cỡ đã chọn. Vào 500 video là "
           "ra đủ 500 file.") + box(
    "ex", "<b>500 video ngang → 500 bản vuông cho Facebook</b>: kéo cả thư mục 500 video vào thẻ <b>Đổi tỉ lệ</b> → chọn "
          "<b>1:1</b> → cỡ <b>1080</b> → bấm ô <b>Nền mờ</b> → bấm <b>Đổi tỉ lệ 500 video</b>. Để máy chạy, xong mở thư mục "
          "Lưu vào là có 500 file <i>… 1x1.mp4</i>."))

topic("doitocdo", "Công cụ", "zap", "Đổi tốc độ hàng loạt", hero(
    "Đổi tốc độ hàng loạt", "Kéo cả thư mục video vào, mỗi video ra một bản nhanh hoặc chậm hơn, từ 0.5x đến 4x. File gốc giữ "
                            "nguyên. Thanh bên → Cắt & đổi tỉ lệ → thẻ Đổi tốc độ.",
    (("Mở thẻ Đổi tốc độ", "app:speed"),)) + steps([
    ("Kéo video vào", "kéo file hoặc cả thư mục vào danh sách. Tick <b>Cả thư mục con</b> nếu video nằm trong các thư mục "
                      "bên trong. Danh sách dùng chung với thẻ Chia đoạn, Đổi tỉ lệ, Xuất ảnh."),
    ("Chọn tốc độ", "0.5x · 0.75x · 1.25x · 1.5x · 2x · 3x · 4x, hoặc <b>Khác…</b> để gõ số. Dòng nhỏ bên dưới ghi thời lượng "
                    "mới, ví dụ <i>a.mp4 1:00 → 0:30</i>."),
    ("Bấm Đổi tốc độ", "nút ghi số video, ví dụ <b>Đổi tốc độ 500 video</b>. <b>Dừng</b> giữ các file đã xong; bấm lại để làm "
                       "tiếp, video đang dở làm lại từ đầu.")]) + legend([
    ("Tiếng", "<b>Giữ tiếng gốc (không đổi giọng)</b> bật sẵn: tiếng nhanh / chậm theo hình, giọng không the thé hay trầm đi. "
              "Bỏ tick thì file ra không có tiếng."),
    ("Phát chậm", "dưới 1x phải lặp lại khung hình nên chuyển động có thể hơi giật. Video quay 60 khung/giây trở lên thì mượt hơn."),
    ("Lưu vào", "mặc định <code>Videos\\KT Loop Station\\Đổi tốc độ</code>, bấm <b>Đổi</b> để chọn chỗ khác.")]) + """
<h2>File ra tên gì?</h2>""" + examples([
    ("a.mp4 → a 2x.mp4", "tên gốc + tốc độ, cùng cỡ khung và số khung hình/giây với video gốc"),
    ("a 2x (2).mp4", "đã có file cùng tên thì thêm (2), (3)… — <b>không bao giờ ghi đè</b>"),
    ("D:\\Clip\\con\\a.mp4", "thêm thư mục <b>D:\\Clip</b> có tick Cả thư mục con → ra <code>Lưu vào\\Clip\\con\\a 2x.mp4</code>")],
    ("Ví dụ", "Ra thế nào")) + box(
    "tip", "Chỉ cần nhanh / chậm vài clip trong một video dài thì không phải tạo file mới: đổi ngay ở bảng clip, xem "
           "<a href='topic:catdoan'>Cắt đoạn, tốc độ, crossfade</a>."))

topic("catvideo", "Công cụ", "scissors", "Cắt & đổi tỉ lệ: chia đoạn, xuất ảnh", hero(
    "Cắt & đổi tỉ lệ", "Chia video dài thành nhiều đoạn ngắn để up hàng loạt (TikTok, Shorts, Reels…), đổi tỉ lệ hay tốc độ cả "
                       "loạt video, hoặc lấy ảnh từ video. Thanh bên → Cắt & đổi tỉ lệ.",
    (("Mở trang Cắt & đổi tỉ lệ", "app:cut"),)) + """
<p>Trang có bốn thẻ trên cùng, dùng chung một danh sách video: <b>Chia đoạn</b> · <b>Đổi tỉ lệ</b> (xem
<a href='topic:doitile'>Đổi tỉ lệ hàng loạt</a>) · <b>Đổi tốc độ</b> (xem <a href='topic:doitocdo'>Đổi tốc độ hàng loạt</a>)
· <b>Xuất ảnh</b>.</p>""" + steps([
    ("Thêm video", "kéo thả file hoặc cả thư mục vào danh sách (hoặc bấm <b>Thêm video</b> / <b>Thêm thư mục</b>, tick "
                   "<b>Cả thư mục con</b> để lấy cả thư mục bên trong). Một hay nhiều video đều được — app chạy lần lượt."),
    ("Chọn cách làm", "thẻ <b>Chia đoạn</b>: chia N phần · mỗi đoạn dài cố định · dài ngẫu nhiên A–B · theo mốc · "
                      "theo khoảng A-B. Thẻ <b>Xuất ảnh</b>: tổng số ảnh · mỗi N giây · mỗi N khung · theo chuyển "
                      "động. Dòng <b>Dự kiến</b> báo trước số đoạn / số ảnh; gõ sai mốc thì báo đỏ."),
    ("Bấm Bắt đầu", "tiến độ ở từng video và thanh tổng; <b>Dừng</b> giữ các đoạn đã xong; chạy lại thì video "
                    "đang dở làm lại từ đầu, ở đúng chỗ cũ (chọn thư mục lưu khác thì làm mới ở thư mục đó). File ra: "
                    "<code>Tên_01.mp4</code>, <code>Tên_0001.jpg</code>, không ghi đè file có sẵn.")]) + legend([
    ("Chế độ xuất", "<b>Chính xác</b>: cắt đúng từng giây, đổi được tỉ lệ khung. <b>Nhanh</b>: chép nguyên, gần như "
                    "tức thì, có thể lệch 1–2 giây, không đổi được tỉ lệ."),
    ("Tỉ lệ khung hình", "Giữ nguyên · 9:16 · 16:9 · 1:1 · 4:5. Chọn tỉ lệ khác thì ô <b>Khi đổi tỉ lệ</b> có 5 ô ảnh "
                         "xem trước giống thẻ Đổi tỉ lệ: Viền đen · Nền mờ · Cắt · giữa · Cắt · giữ trái/trên · Cắt · giữ phải/dưới."),
    ("Card đồ hoạ", "chế độ Chính xác mã hoá bằng card (NVIDIA / AMD / Intel), cắt 2–3 đoạn cùng lúc và "
                    "<b>giải mã bằng card</b>: NVIDIA dùng CUDA (nhanh gấp khoảng 2 lần), AMD / Intel dùng D3D11 (đỡ "
                    "việc cho CPU — lợi nhất ở máy CPU yếu, máy CPU mạnh thì gần như ngang). App "
                    "thử vài khung của từng video trước; card không đọc được (vd video DivX / Xvid cũ) thì tự dùng CPU. "
                    "Nhật ký ghi rõ đang giải mã bằng gì. Tắt ở Cài đặt → <i>Dùng card đồ hoạ giải mã khi cắt video</i>. "
                    "Máy không có card rời vẫn chạy, bằng CPU.")]))

topic("lochinh", "Công cụ", "cull", "Lọc hình: giữ bản đẹp, loại bản xấu", hero(
    "Lọc hình", "Thư mục có nhiều bản render của cùng một cảnh (1_TakeA, 1_TakeB…)? Xem các bản cạnh nhau, giữ bản đẹp, "
                "loại bản xấu — từng cảnh một, bằng phím 1, 2, 3… Thanh bên → Lọc hình.",
    (("Mở trang Lọc hình", "app:cull"),)) + steps([
    ("Mở thư mục", "kéo thả thư mục render vào trang (hoặc bấm <b>Mở thư mục…</b>). App nhóm file theo <b>số đầu tên</b>: "
                   "<code>1_TakeA.mp4</code>, <code>01_TakeB.png</code> = cảnh 1. Chỉ nhận <b>mp4, mov, avi, mkv, wmv, jpg, "
                   "jpeg, png</b>; file loại khác không hiện."),
    ("Lọc từng cảnh", "cảnh có hơn 2 bản hiện thành <b>lưới</b>: bấm số trên ô để loại ô đó. Còn 2 bản thì "
                      "<b>so 1-vs-1</b>: phím <b>1</b> giữ trái, <b>2</b> giữ phải… Còn 1 bản là xong, app tự sang cảnh sau."),
    ("Xong", "màn <b>Đã lọc xong</b> báo cảnh nào còn thiếu. Bấm <b>Xuất báo cáo</b>, <b>Chép file đã giữ…</b> hoặc "
             "<b>Sang Đổi tên</b> để đánh số lại các file đã giữ.")]) + img(
    "cull", "Cảnh 1 có 4 bản: lưới 4 ô, mỗi ô có số. Cột phải là danh sách cảnh và cài đặt.") + legend([
    ("Thẻ Lọc · Xem lại", "<b>Lọc</b>: lọc theo cảnh (ảnh này). <b>Xem lại</b>: xem lần lượt mọi file còn lại, ghi chú "
                          "từng file (xem dưới)."),
    ("Thanh công cụ", "<b>Mở thư mục…</b> · <b>Xuất báo cáo</b> (ghi <code>culling_report.txt</code> vào thư mục: file giữ, "
                      "file đã loại, cảnh thiếu) · <b>Chép file đã giữ…</b> (chép sang thư mục khác, file gốc ở nguyên chỗ) · "
                      "<b>Mở trong Explorer</b> · <b>Sang Đổi tên</b> · <b>Dọn rác tạm</b> (ghi số file và dung lượng trong rác)."),
    ("Dòng đầu cảnh", "<i>Cảnh 1 · 4 bản</i> và dòng kịch bản của cảnh đó. Nút <b>Hoàn tác</b> (Ctrl+Z) bên phải."),
    ("Lưới", "mỗi ô một bản, có <b>số 1–9</b> ở góc: bấm phím số đó (hoặc nút <b>Loại</b> trên ô) là loại ô đó. Video "
             "trong lưới phát khi rê chuột vào ô (đổi được ở cột phải)."),
    ("Thanh dưới lưới", "<b>Lượt tiếp theo</b> (khi giới hạn số ô) · <b>So 1-vs-1</b> (so hai bản đầu cạnh nhau, to hơn) · "
                        "<b>Loại N bản đang hiện</b> (hỏi trước)."),
    ("Tổng số cảnh &amp; kịch bản", "<b>Tự đoán</b> (theo kịch bản và tên file) hoặc <b>Nhập tay</b> — để biết cả cảnh cuối "
                                    "chưa có file. Dán kịch bản, mỗi dòng một cảnh: dán xong (hoặc bấm Esc) là dùng phím "
                                    "1, 2… được ngay."),
    ("Danh sách cảnh", "mỗi cảnh một dòng: <b>✓ Đã xong</b> · <b>● Đang lọc</b> · <b>3 bản chờ</b> · "
                       "<b>Thiếu</b> (chữ đỏ — không có file nào, cần quay / tạo lại) · <b>Đã loại hết</b> (chữ vàng — "
                       "file nằm trong rác). Bấm một cảnh để nhảy tới. <b>Lọc lại từ đầu</b>: quên các cảnh đã Giữ cả "
                       "hai / Bỏ qua, không đụng file."),
    ("Cài đặt lọc", "<b>Số ô lưới</b> (Tất cả · 2 · 3 · 4 · 6 · 8 · 9) · <b>Video trong lưới</b> (Rê chuột mới phát · "
                    "Phát tất cả) · <b>Tốc độ phát</b> · <b>Âm thanh</b> (Tắt · Bật). App nhớ cho lần sau."),
    ("Tiến độ", "<i>2/4 cảnh · còn 2 · 50% · Rác: 3 file (2.4 MB)</i>.")]) + """
<h2>So 1-vs-1: cảnh còn 2 bản</h2>""" + img("cull_pair", "Hai bản đặt cạnh nhau; nút có in sẵn phím.") + legend([
    ("Hai bản cạnh nhau", "video phát cùng lúc, tua cùng lúc; bên ngắn hết trước thì chờ bên kia. Ảnh: lăn chuột để "
                          "phóng to, kéo để di chuyển — hai bên theo nhau."),
    ("Giữ trái · Giữ phải", "phím <b>1</b> / <b>2</b>: giữ một bản, bản kia vào thư mục rác."),
    ("Các nút còn lại", "<b>3</b> Giữ cả hai · <b>4</b> Bỏ qua · <b>5</b> Loại cả hai · <b>Del</b> Loại cả cảnh (hỏi "
                        "trước).")]) + examples([
    ("1", "<b>Giữ trái</b> — loại bản bên phải"), ("2", "<b>Giữ phải</b> — loại bản bên trái"),
    ("3", "<b>Giữ cả hai</b>, sang cảnh sau"), ("4", "<b>Bỏ qua</b> — chưa chọn, sang cảnh sau (mở lại thư mục vẫn nhớ)"),
    ("5", "<b>Loại cả hai</b>"), ("Del", "<b>Loại cả cảnh</b> — mọi bản của cảnh, hỏi trước"),
    ("1–9 (ở lưới)", "loại ô có số đó"),
    ("Space", "phát / dừng <b>cả hai</b> video cùng lúc"), ("← →", "tua 5 giây cả hai"), ("M", "tắt / bật tiếng"),
    ("Ctrl+Z", "hoàn tác bước vừa rồi (tối đa 50 bước)"),
    ("Lăn chuột trên ảnh", "phóng to đúng chỗ con trỏ, kéo để di chuyển — hai bên theo nhau. Nút <b>Vừa khung</b> / "
                           "<b>100%</b>.")], ("Phím", "Tác dụng")) + box(
    "tip", "Đang gõ trong ô kịch bản thì phím số là chữ, không loại file. Bấm <b>Esc</b> (hoặc dán xong) là phím 1, 2… "
           "dùng được ngay.") + """
<h2>File bị loại đi đâu?</h2>
<ul>
<li><b>Không file nào bị xoá.</b> “Loại” chỉ chuyển file vào thư mục ẩn <code>.chonhinh_rac</code> ngay trong thư mục
đang lọc. Rác đã có file cùng tên thì thêm <code>_1</code>, <code>_2</code>.</li>
<li><b>Ctrl+Z</b> (hoặc nút <b>Hoàn tác</b>) trả file về đúng chỗ cũ, kèm ghi chú của file. Chỗ cũ đã có file cùng tên
thì file trả về thành <code>tên (2)</code> — không ghi đè.</li>
<li><b>Dọn rác tạm</b>: đưa mọi ảnh / video trong thư mục rác vào <b>Thùng rác Windows</b> để lấy lại dung lượng, có hỏi trước. Sau đó
không hoàn tác trong app được nữa, nhưng vẫn khôi phục được từ Thùng rác Windows. Ổ không có Thùng rác (USB, ổ mạng) thì app <b>không dọn</b>, để khỏi
xoá hẳn file — bạn mở <code>.chonhinh_rac</code> và tự xử lý.</li>
<li>File đang phát trong trang: app tự dừng và nhả file rồi mới chuyển. File đang mở ở phần mềm khác thì app báo tên
file — đóng phần mềm đó rồi thử lại.</li>
</ul>
<h2>Thẻ Xem lại: xem từng file, ghi chú</h2>""" + examples([
    ("Lưới", "10 file một trang, dòng trên ghi <i>N file · A ảnh · V video</i>. <b>← →</b> hoặc <b>Trang trước / Trang "
             "sau</b> đổi trang. Bấm một ô để xem lớn."),
    ("Xem lớn", "<b>← →</b> file trước / sau · <b>Space</b> phát / dừng · <b>M</b> tắt tiếng · <b>Esc</b> về lưới."),
    ("Ghi chú", "ô <b>Ghi chú</b> dưới file: tự lưu khi chuyển file, <b>Ctrl+S</b> lưu ngay. Đang gõ vẫn dùng được ← → "
                "và Esc. File có ghi chú hiện biểu tượng bút trên lưới."),
    ("Del", "chuyển file đang xem vào rác (hỏi trước)."),
    ("Ctrl+Z", "<b>dùng chung</b> với thẻ Lọc: hoàn tác bước nào cũng được, ở thẻ nào cũng được.")], ("Ở đâu", "Làm gì")) + box(
    "tip", "Thẻ Xem lại <b>tự làm mới</b> mỗi lần mở thẻ và sau mỗi lần lọc — luôn khớp với thẻ Lọc.") + """
<h2>Thư mục đang lọc dở ở ChonHinh</h2>
<p>Mở ở đây làm tiếp được: dùng chung thư mục rác <code>.chonhinh_rac</code>, file ghi chú
<code>.renderrefine_notes.json</code> và báo cáo <code>culling_report.txt</code>. Cảnh đã loại hết bên ChonHinh hiện
<b>Đã loại hết</b>; file trong rác của ChonHinh vẫn lấy ra được bằng tay từ <code>.chonhinh_rac</code>.</p>
<ul>
<li>Mở lại một thư mục: app nhảy tới <b>cảnh đầu tiên chưa xong</b>. Vào trang Lọc hình là tự mở lại thư mục lần trước.</li>
<li>File không có số ở đầu tên (vd <code>anh bia.png</code>): cột phải ghi <i>N file không có số cảnh — không lọc</i>,
kèm nút <b>Sang Đổi tên để đánh số</b>.</li>
</ul>""" + box(
    "ex", "<b>Lọc 40 cảnh render</b>: kéo thư mục vào trang → dán kịch bản vào ô Kịch bản → ở mỗi cảnh bấm <b>1</b> / "
          "<b>2</b> (hoặc số ô ở lưới) → hết cảnh bấm <b>Xuất báo cáo</b> → <b>Sang Đổi tên</b> → <b>Đổi tên N file</b>. "
          "Xong việc thì <b>Dọn rác tạm</b>."))

topic("doiten", "Công cụ", "rename", "Đổi tên hàng loạt", hero(
    "Đổi tên hàng loạt", "Đánh số lại nhiều file ảnh / video một lần — theo cảnh hoặc mỗi file một số. Tên mới hiện "
                         "ngay trong bảng trước khi đổi. Thanh bên → Đổi tên hàng loạt.",
    (("Mở trang Đổi tên hàng loạt", "app:rename"),)) + steps([
    ("Thêm file", "kéo thả thư mục hoặc file vào trang (hoặc <b>Thêm thư mục</b> / <b>Thêm file</b>). Tick <b>Cả thư mục "
                  "con</b> để lấy cả thư mục bên trong. Chỉ nhận <b>mp4, mov, avi, mkv, wmv, jpg, jpeg, png</b>. Từ Lọc hình: "
                  "bấm <b>Sang Đổi tên</b>."),
    ("Chọn cách đặt tên", "cột <b>Tên mới</b> đổi ngay khi gõ mẫu tên hay đổi cách đánh số. Chữ xanh = sẽ đổi, mờ = giữ "
                          "nguyên, vàng = trùng tên, đỏ = lỗi."),
    ("Bấm Đổi tên N file", "app hỏi lại một lần, kèm danh sách tên cũ → tên mới. Xong thì bảng mang tên mới; sai thì "
                           "bấm <b>Hoàn tác</b>.")]) + img(
    "rename", "Thư mục có cảnh 5, 7, 12 và một file không có số cảnh: theo cảnh, đánh số 01, 02, 03…") + legend([
    ("Thêm file", "<b>Thêm thư mục</b> · <b>Thêm file</b> · ô <b>Cả thư mục con</b>. Kéo thả cũng được."),
    ("Bảng xem trước", "<b>Tên hiện tại</b> → <b>Tên mới</b>. Bỏ tick một dòng = file đó giữ tên, không chiếm số. "
                       "<b>Nháy đúp</b> ô Tên mới để gõ tên riêng cho file đó (dòng có dấu ✎; nút <b>Bỏ tên gõ tay</b> "
                       "để quay lại theo mẫu). <b>Del</b> bỏ dòng khỏi danh sách (không xoá file). <b>Xếp</b>: Theo cảnh · "
                       "Theo tên."),
    ("Cách đánh số", "<b>Theo cảnh</b>: cùng số đầu tên = cùng số mới (5_TakeA, 5_TakeB → 01_TakeA, 01_TakeB). <b>Mỗi "
                     "file một số</b>: theo thứ tự trong bảng (→ 01_TakeA, 02_TakeB). Dòng ví dụ lấy từ file thật."),
    ("Mẫu tên", "ô gõ + nút chèn <b>[số]</b> <b>[đuôi cũ]</b> <b>[tên cũ]</b>; <b>Mặc định</b> trả về "
                "<code>{số}_{đuôi cũ}</code>. Đuôi file (.png, .mp4…) giữ nguyên."),
    ("Bắt đầu từ · Số chữ số", "số đầu tiên (mặc định 1) và cách viết số: <b>1</b> · <b>01</b> (mặc định) · <b>001</b> · "
                               "<b>0001</b>. Nhiều thư mục: mỗi thư mục đánh số lại từ đầu."),
    ("File không có số cảnh", "chỉ hiện khi có file như vậy: <b>Đánh số tiếp</b> (sau cảnh cuối) hoặc <b>Giữ nguyên "
                              "tên</b>."),
    ("Tóm tắt", "<i>N file sẽ đổi · M trùng tên · K lỗi</i>. Có lỗi thì nút Đổi tên tắt và dòng dưới nói lý do."),
    ("Hoàn tác", "nút ghi lần đổi trước (số file, giờ). Hỏi lại trước khi trả."),
    ("Đổi tên N file", "nút chạy. Bên cạnh: <b>Mở thư mục</b> và nút <b>⋯</b> (bỏ dòng, xoá danh sách, bỏ mọi tên gõ "
                       "tay).")]) + """
<h2>Mẫu tên — gõ gì?</h2>""" + examples([
    ("{số}_{đuôi cũ}", "mặc định: <code>5_TakeA</code> → <code>01_TakeA</code> — vẫn giữ số cảnh ở đầu tên"),
    ("Canh_{số}", "<code>5_TakeA</code> → <code>Canh_01</code>"),
    ("{số}_{tên cũ}", "<code>5_TakeA</code> → <code>01_5_TakeA</code>"),
    ("{số}", "số mới, có số 0 đứng trước theo <b>Số chữ số</b> (01, 02…)"),
    ("{đuôi cũ}", "phần sau số cảnh: <code>5_TakeA</code> → <code>TakeA</code>; file không có số cảnh thì là cả tên cũ"),
    ("{tên cũ}", "cả tên cũ, không có đuôi file"),
    ("{n}", "giống <code>{số}</code> (quen từ ChonHinh)")], ("Mẫu", "Ra tên")) + box(
    "warn", "Mẫu phải có <code>{số}</code> — không thì mọi file trùng tên, app báo đỏ và tắt nút Đổi tên. Tên mới "
            "không bắt đầu bằng số (vd <code>Canh_{số}</code>) thì Lọc hình và trang Video sẽ coi là file <b>không có "
            "số cảnh</b> — app nhắc bằng dòng chữ vàng dưới ô mẫu.") + """
<h2>Không ghi đè, hoàn tác được</h2>
<ul>
<li><b>Trùng tên</b>: tên mới trùng file khác trong thư mục (hoặc hai file cùng ra một tên) thì dòng hiện chữ vàng
<i>trùng tên, sẽ thêm (2)</i>. Đổi xong ra <code>01_TakeA (2).png</code> — <b>không bao giờ ghi đè</b>.</li>
<li><b>Tên không dùng được</b> (có ký tự <code>\\ / : * ? " &lt; &gt; |</code>, tên trống, CON, NUL…): chữ đỏ kèm lý do;
sửa tên hoặc bỏ tick dòng đó.</li>
<li><b>Hoàn tác</b> (nút hoặc <span class="k">Ctrl+Z</span>, có hỏi lại): trả cả lần đổi trước về tên cũ —
<b>kể cả sau khi tắt app mở lại</b> (app nhớ 20 lần đổi gần nhất). App bị tắt ngang
đúng lúc đang đổi tên thì lần mở thư mục đó sau, app trả các file về tên cũ và báo. File đã bị xoá / đổi tên ở chỗ khác thì bỏ qua và
ghi vào <b>Nhật ký</b> dưới bảng.</li>
<li>Đổi chéo tên (a thành b, b thành a) cũng được, không mất file. File đang mở ở phần mềm khác thì giữ tên cũ và báo
trong nhật ký.</li>
<li>Ghi chú của Lọc hình đi theo tên mới. Đổi tên một thư mục đang lọc dở thì số cảnh đổi, nên <b>tiến độ lọc</b> của
thư mục đó được xoá — hộp xác nhận nói trước.</li>
</ul>""" + box(
    "ex", "<b>Đánh số lại sau khi lọc</b>: cảnh 5, 7, 12 còn lại <code>5_TakeB</code>, <code>7_TakeA</code>, "
          "<code>12_TakeC</code> → Theo cảnh, mẫu mặc định, Bắt đầu từ 1, số 01 → <code>01_TakeB</code>, "
          "<code>02_TakeA</code>, <code>03_TakeC</code>."))

topic("chuanhoa", "Công cụ", "live", "Chuẩn hoá video trước khi phát live", hero(
    "Chuẩn hoá video", "Đưa cả thư mục video thô về cùng một chuẩn để Web Live phát nối nhau được. Tệp đã đúng thì chép nguyên, tệp "
                       "sai chỗ nào chỉ làm lại chỗ đó. Tệp gốc không bị sửa. Thanh bên → Chuẩn hoá video.",
    (("Mở trang Chuẩn hoá video", "app:normalize"),)) + steps([
    ("Chọn hai thư mục", "<b>Thư mục nguồn</b> có video thô (kéo thả vào trang cũng được, lấy cả thư mục con) và <b>Thư mục nhận</b>. "
                         "Hai thư mục không được nằm trong nhau."),
    ("Chọn chuẩn", "để nguyên <b>AV1_4K_ECO</b> nếu không có yêu cầu khác. Cả kho chỉ dùng <b>một chuẩn</b>: khác chuẩn thì không "
                   "ghép được vào cùng một luồng."),
    ("Bấm Bắt đầu", "app làm từng video, bảng ghi rõ việc, lý do, phần trăm và thời gian còn lại. Một video lỗi thì app ghi lý do rồi "
                    "làm tiếp. <b>Dừng</b> chỉ bỏ video đang dở.")]) + box(
    "warn", "<b>Máy không có card nén được AV1</b> (NVIDIA từ RTX 40, Intel Arc) thì phải dùng CPU: khoảng <b>2,5–3,5 giờ cho mỗi giờ "
            "video 4K</b>. Trang báo trước điều này và tổng thời gian cả kho. Cần nhanh thì bấm <b>Đổi sang HEVC_4K_ECO</b>: khoảng 1 giờ "
            "cho mỗi giờ video với card NVIDIA hoặc chip Intel. Nên bôi đen một hai video, chuột phải → <b>Chỉ làm video đang bôi "
            "đen</b> để thử trước.") + """
<h2>Trang này có gì</h2>""" + img("normalize", "Đang chạy: 3 video xong, video thứ 4 phải làm lại hình.") + legend([
    ("Thư mục nguồn · Thư mục nhận", "lấy cả thư mục con, giữ nguyên tên. Kéo thả một thư mục vào trang là chọn thư mục nguồn."),
    ("Chuẩn", "dòng dưới ghi chuẩn đó dùng khi nào, mỗi giờ nặng bao nhiêu, phát được lên đâu."),
    ("Máy đang dùng", "card hoặc CPU nào sẽ nén. Máy phải dùng CPU thì có dòng báo lâu và nút <b>Đổi sang HEVC_4K_ECO</b>."),
    ("Chỗ làm tạm", "video được làm ở đây trước, xong và đúng chuẩn mới sang thư mục nhận. App chọn sẵn ổ còn trống nhiều nhất; video 4K dài cần trống tới 20 GB."),
    ("Bảng video", "<b>Việc</b> · <b>Lý do</b> · <b>Kết quả</b>. Bỏ tick là không làm video đó. Bôi đen, chuột phải → <b>Chỉ làm video đang bôi đen</b> để làm thử."),
    ("Nhật ký", "từng video đã làm gì, nặng bao nhiêu, lỗi vì sao."),
    ("Bắt đầu / Dừng", "<b>Dừng</b> chỉ bỏ video đang dở, video đã xong giữ nguyên.")]) + """
<h2>App làm gì với từng video?</h2>""" + examples([
    ("Chép nguyên", "đã đúng chuẩn"),
    ("Đổi vỏ", "hình và tiếng đúng, chỉ khác vỏ (.mkv, .mov). Rất nhanh, không giảm chất lượng"),
    ("Làm lại tiếng", "hình đúng; tiếng thiếu, sai loại hoặc dài khác hình. Video không có tiếng được thêm tiếng im lặng"),
    ("Làm lại hình", "sai cỡ, kiểu nén, số hình mỗi giây, keyframe, bitrate quá cao… Lâu nhất")], ("Việc", "Khi nào")) + legend([
    ("Video dọc, khác tỉ lệ", "giữ nguyên hình, thêm viền đen, không kéo méo."),
    ("Video HDR", "tự đổi sang màu thường (SDR)."),
    ("Kiểm tra lại", "làm xong app đọc lại tệp mới, đủ chuẩn mới đưa vào thư mục nhận. Đang chép dở thì tệp mang đuôi "
                     "<code>.dang-chep</code>."),
    ("Chạy lại", "video đã làm rồi thì bỏ qua, chỉ làm video mới hoặc vừa đổi."),
    ("Không ghi đè", "thư mục nhận đã có tệp cùng tên không phải do lượt trước làm ra thì app lưu thành <i>Tên (2).mp4</i>."),
    ("Tệp mới có trong lúc chạy", "bấm <b>Quét lại</b> rồi <b>Bắt đầu</b> để làm tiếp.")]) + """
<h2>Dùng với Google Drive</h2>
<p>Máy đã cài <b>Google Drive cho máy tính</b> thì chọn thẳng thư mục trong ổ <b>G:</b> làm nguồn, nơi nhận, hoặc cả hai. App
không cần đăng nhập Google.</p>""" + legend([
    ("Lấy về", "app chép video về máy rồi mới xử lý, tệp trên Drive giữ nguyên."),
    ("Đưa lên", "xong app chép vào ổ G:, Google Drive tự tải lên mạng. Đợi biểu tượng Google Drive ở góc màn hình báo xong rồi mới "
                "tắt máy."),
    ("Đợi Drive tải lên bớt", "Google Drive giữ tạm video trên ổ C: tới khi tải xong. Ổ C: gần đầy thì app đợi rồi tự làm tiếp."),
    ("Không chép lên được", "video đã làm xong được giữ ở Chỗ làm tạm. Bấm <b>Bắt đầu</b> lại là app chép lên, không nén lại.")]) + """
<h2>Các chuẩn</h2>""" + examples([
    ("AV1_4K_ECO", "4K AV1, 8 Mbps, 3,7 GB mỗi giờ. Hoạt hình, cảnh tĩnh, nhạc nền"),
    ("AV1_4K", "12 Mbps, 5,5 GB mỗi giờ. Nhiều chuyển động: tuyết, lá cây, sóng nước"),
    ("AV1_4K_HIGH", "20 Mbps, 9,1 GB mỗi giờ. Cần nét nhất"),
    ("HEVC_4K_ECO · HEVC_4K", "4K H.265, 8 hoặc 12 Mbps. Máy không có card làm AV1 mà cần nhanh"),
    ("H264_4K", "16 Mbps, 7,3 GB mỗi giờ. Nơi nhận không đọc được AV1 và H.265"),
    ("AV1_1440 · AV1_1080", "video gốc chỉ có 2K hoặc 1080p"),
    ("H264_1080", "ghép với các video 1080p H.264 làm trước đây")], ("Chuẩn", "Dùng khi")) + box(
    "warn", "AV1 và H.265 chỉ phát được lên YouTube. Facebook và Twitch trong Web Live chỉ nhận H.264.") + """
<h2>Khi báo lỗi</h2>""" + examples([
    ("Video gốc nhỏ hơn chuẩn", "dùng bản gốc lớn hơn hoặc chọn chuẩn nhỏ hơn. App không phóng to vì tệp nặng thêm mà không nét hơn"),
    ("Không đọc được tệp, tệp thiếu phần sau", "tệp hỏng hoặc tải thiếu: tải hoặc xuất lại"),
    ("Tệp đang được chép vào", "đợi chép xong rồi bấm Bắt đầu lại"),
    ("Sẽ lớn hơn 20 GB", "Web Live nhận tối đa 20 GB mỗi video: cắt thành nhiều phần ở <a href='topic:catvideo'>Cắt & đổi tỉ lệ</a>"),
    ("Không mở được thư mục trên Drive", "mở Google Drive trên máy, đợi ổ G: hiện ra rồi chạy lại"),
    ("Không đủ chỗ", "dọn ổ đĩa, hoặc đổi Chỗ làm tạm sang ổ khác"),
    ("Xử lý xong vẫn chưa đúng chuẩn", "tệp không được đưa vào kho. Gửi phần Nhật ký cho người làm app")], ("App báo", "Làm gì")))

topic("caidat", "Khác", "settings", "Cài đặt & card đồ hoạ", hero(
    "Cài đặt & card đồ hoạ", "Kiểm tra máy có dùng được card đồ hoạ để xuất nhanh không, và các tuỳ chọn hệ thống.",
    (("Mở Cài đặt", "app:settings"),)) + img("settings") + legend([
    ("Thông số máy", "hệ điều hành, CPU, RAM, card đồ hoạ (driver, VRAM, nhiệt độ), CUDA, ổ đĩa."),
    ("FFmpeg &amp; tăng tốc", "✓ xanh = dùng được: NVIDIA <b>NVENC</b>, Intel <b>Quick Sync</b>, AMD <b>AMF</b>; "
                              "giải mã bằng card: <b>CUDA</b> (NVIDIA), <b>D3D11</b> (mọi hãng card, gồm AMD). Chỉ cần "
                              "<b>một</b> dòng mã hoá xanh là xuất nhanh."),
    ("Giao diện", "<b>Tối</b> / <b>Sáng</b> / <b>Theo Windows</b> — bấm là màu hoà dần sang ngay (xem dưới).")]) + """
<ul>
<li><b>Kiểm tra lại phần cứng</b>: đọc lại thông số sau khi cắm / cập nhật driver card đồ hoạ.</li>
<li><b>Đo tốc độ mã hoá</b> (khoảng 30 giây): mã hoá thử bằng từng bộ mã hoá (×10 = nhanh gấp 10 lần thời gian thực).</li>
<li>Thư mục xuất mặc định, <b>mở thư mục</b> / <b>âm báo</b> khi xuất xong, cỡ chữ.</li>
<li><b>Giao diện</b> (Giao diện hiển thị) — ba nút:
<ul>
<li><b>Tối</b> (mặc định): nền tối, chữ sáng — dịu mắt khi làm buổi tối, xem video rõ màu.</li>
<li><b>Sáng</b>: nền sáng, chữ đậm — dễ đọc ở phòng nhiều ánh sáng.</li>
<li><b>Theo Windows</b>: app sáng hay tối theo Windows (Cài đặt Windows → Cá nhân hoá → Màu sắc → <i>Chọn chế độ ứng
dụng</i>). Bên cạnh nút ghi rõ Windows đang để Sáng hay Tối; Windows đổi là app đổi theo ngay, không cần mở lại.</li>
</ul></li>
<li><b>Màu chủ đạo</b>: <i>Tím neon</i> (mặc định), <i>Đại dương</i>, <i>Hoàng hôn</i>, <i>Tím xanh</i> (như bản cũ).
Dùng được với cả Sáng lẫn Tối — ở chế độ Sáng, chữ màu nhấn tự đậm hơn cho dễ đọc trên nền trắng.</li>
<li>Đổi Giao diện hay Màu chủ đạo: màu cũ <b>hoà dần</b> sang màu mới trong khoảng nửa giây, cả trang dài, bảng nhiều
dòng lẫn hộp thoại đang mở — không nháy, không phải mở lại app. Thanh tiêu đề cửa sổ Windows cũng đổi sáng / tối theo.
Lựa chọn được nhớ <b>theo từng tài khoản Windows</b>: máy dùng chung thì mỗi người một kiểu. Màu giao diện chỉ để nhìn,
không ảnh hưởng tới video xuất ra.</li>
<li><b>Xem lại màn hình chào</b> cũng ở mục Giao diện hiển thị.</li>
<li><b>Tắt máy khi chạy xong hàng đợi</b> (có 2 phút để huỷ) — chỉ có tác dụng tới khi tắt app, lần mở sau phải tick lại.</li>
<li><b>Lưu vào Google Drive / OneDrive: xuất ra máy trước rồi tự chép lên</b> (mặc định bật) — chỉ có tác dụng khi thư mục
lưu nằm trên Drive. Tắt thì ghi thẳng lên Drive như thư mục thường (video dài dễ lỗi ở bước cuối).</li>
<li><b>Đường dẫn FFmpeg</b>: để <i>Tự động</i> (dùng bản kèm theo app); chỉ đổi khi được hướng dẫn.</li>
<li><b>Xoá bộ nhớ đệm</b>, <b>Mở thư mục dữ liệu</b> (dự án tự lưu, hàng đợi, nhật ký, file lỗi).</li>
<li><b>Nơi lưu bộ nhớ đệm</b>: mặc định ở ổ C (tới 30 GB). Ổ C hay đầy thì bấm <b>Đổi nơi lưu…</b> chọn ổ khác (D:, E:…).
Ổ chứa bộ nhớ đệm / thư mục lưu còn dưới 8 GB thì app hiện dải vàng cảnh báo kèm nút xử lý ngay.</li>
</ul>""" + box("tip", "Tốc độ xuất chủ yếu đến từ bộ mã hoá trên card (NVENC / Quick Sync / AMF) — app luôn tự dùng. "
                     "“Giải mã video nguồn bằng GPU (CUDA / D3D11)” thường <b>không</b> nhanh hơn với clip ngắn, chỉ "
                     "nên bật khi CPU yếu hoặc clip 4K dài. “Dùng card đồ hoạ giải mã khi cắt video” (mặc định bật) "
                     "làm trang Cắt & đổi tỉ lệ nhanh hơn (card NVIDIA: gấp khoảng 2 lần).") + box(
    "tip", "Bộ nhớ đệm giúp lần xuất sau nhanh hơn; app tự dọn khi quá 30 GB. Xoá tay ở đây nếu ổ C sắp đầy."))

topic("dulieu", "Khác", "folder", "Cài app, cập nhật & dữ liệu", hero(
    "Cài app, cập nhật & dữ liệu", "Cài lên máy mới, lên bản mới, và biết app lưu dữ liệu ở đâu.") + steps([
    ("Tải bộ cài", "File <code>KTLoopStation-Setup.exe</code> (~290 MB) từ trang tải của app."),
    ("Mở file", "Hiện khung xanh <i>Windows protected your PC</i>: bấm <b>More info</b> → <b>Run anyway</b>."),
    ("Next → Install → Finish", "Mở app bằng biểu tượng <b>KT Loop Station</b> trên màn hình nền hoặc menu Start.")]) + """
<ul>
<li>Cần <b>Windows 10 / 11 64-bit</b>. Không cần quyền quản trị, không cần cài thêm gì (đã kèm FFmpeg).</li>
<li><b>Lên bản mới ngay trong app</b>: có bản mới thì thanh bên hiện nút <b>Có bản mới</b> → <b>Tải &amp; cài đặt</b> (app tự đóng, cài đè rồi tự mở lại). Kiểm tra tay: <b>Cài đặt → Giới thiệu → Kiểm tra cập nhật</b>. Dự án, hàng đợi, cài đặt được giữ nguyên.</li>
<li><b>Gỡ app</b>: Windows Settings → Apps → KT Loop Station → Uninstall. Dữ liệu và video đã xuất <b>không</b> bị xoá.</li>
</ul>
<h2>App lưu gì, ở đâu?</h2>""" + examples([
    ("autosave.lsproj", "dự án đang làm (tự lưu liên tục)"), ("ban-luu\\", "các bản tự lưu cũ (Bản lưu trước…)"),
    ("queue.json", "hàng đợi xuất"),
    ("logs\\", "nhật ký từng lần xuất (nút <i>Thư mục nhật ký</i> ở đầu trang này)"),
    ("loi-ung-dung.log", "lỗi bất ngờ của app — gửi file này khi cần hỗ trợ"),
    ("cache\\", "bộ nhớ đệm giúp xuất lần sau nhanh hơn; tự dọn khi quá 30 GB")], ("File / thư mục", "Là gì")) + box(
    "tip", "Tất cả nằm trong <code>%LOCALAPPDATA%\\KTLoopStation</code> — mở nhanh bằng Cài đặt → <b>Mở thư mục dữ liệu</b>.") + box(
    "warn", "Đừng xoá <code>autosave.lsproj</code> / <code>queue.json</code> khi app đang mở. Muốn giữ dự án lâu dài thì bấm <b>Lưu</b> "
            "(Ctrl+S) thành file <code>.lsproj</code> ở thư mục của bạn."))

topic("hoi", "Khác", "help", "Câu hỏi thường gặp", hero(
    "Câu hỏi thường gặp", "Bấm Ctrl+F (hoặc ô tìm bên trái) để tìm nhanh theo từ khoá — gõ không dấu cũng được.") + "".join(
    f'<h3>{q}</h3><p>{a}</p>' for q, a in [
        ("Nhạc có tự lặp theo video không?", "Có (kiểu Video có nhạc). Nhạc nối tiếp và lặp tới hết video, bài cuối nhỏ dần đúng lúc video kết thúc."),
        ("Chỉ muốn loop video, hoặc chỉ loop nhạc?", "Chọn <b>Chỉ video</b> hoặc <b>Chỉ nhạc</b> ở thanh trên cùng (xem chủ đề Chọn kiểu sản phẩm)."),
        ("Vì sao xuất nhanh vậy?", "Mỗi clip chỉ mã hoá <b>một lần</b>, các lần loop chỉ là sao chép. Video 1 giờ thường khoảng nửa phút, 10 giờ khoảng 10 phút (tuỳ máy). Lần sau còn nhanh hơn nhờ bộ nhớ đệm."),
        ("Video loop nặng quá?", "Xem chủ đề <a href='topic:xuat'>Trang Xuất &amp; dung lượng</a>: hạ độ phân giải, H.265, Tiết kiệm dung lượng, hạ Bitrate hình."),
        ("Video có màn hình “KT Loop Station” ở đầu?", "Đó là <b>Intro / Outro mẫu</b> của bộ tập dùng (thường do làm tiếp từ "
                                                       "dự án mẫu). Ô Intro / Outro ghi <b>· MẪU</b> và app hỏi trước khi xuất — "
                                                       "bấm thùng rác cạnh ô để bỏ, hoặc Chọn… để thay bằng intro của kênh."),
        ("Ghép xong màu bị lệch, xỉn, tối hơn?", "Thường do clip <b>HDR</b> (điện thoại quay HDR — iPhone bật mặc định — hoặc HDR10). "
                                               "Từ bản 1.8.1 app tự nhận clip HDR (cột thông tin ghi <b>HDR</b>) và chuyển sang màu thường khi xem "
                                               "trước và khi xuất. Clip thường (kể cả clip AI không ghi hệ màu) không bị đổi màu khi ghép. "
                                               "Hai clip vốn khác tông thì dùng thẻ <b>Màu &amp; Logo</b> cho đều."),
        ("Ổ đĩa có đủ chỗ không?", "Trang Xuất hiện dung lượng dự đoán và báo đỏ nếu không đủ; trước khi ghép app kiểm tra lại. Video 10 tiếng 1080p thường cần 10–40 GB."),
        ("Mở app hiện “đang mở rồi”?", "App chỉ cho mở một cửa sổ để hàng đợi không bị ghi đè — xem trên thanh tác vụ. Không thấy cửa sổ nào: "
                                       "mở <b>Task Manager</b> (Ctrl+Shift+Esc), tắt <b>KT Loop Station</b> rồi mở lại."),
        ("App đứng ở màn hình khởi động, không mở lên?", "Thường do dự án tự lưu có thời lượng quá lớn (ví dụ lỡ gõ 1.000.000 phút ở bản 1.4.8). "
                                                       "Từ bản 1.4.10 app tự đưa về tối đa 48 giờ và báo khi mở. Cài bản mới nhất rồi mở lại."),
        ("Video dài tối đa bao nhiêu?", "48 giờ cho mỗi video / file nhạc, mỗi clip phát tối đa 99.999 lần. YouTube nhận video tối đa 12 giờ."),
        ("Cài đặt báo CUDA ✗?", "CUDA chỉ dùng để <b>giải mã</b> trên card NVIDIA, không bắt buộc (card AMD / Intel giải mã bằng "
                                "<b>D3D11</b>). Chỉ cần một dòng <b>NVENC / Quick Sync / AMF</b> "
                                "xanh là xuất nhanh; không có dòng nào xanh thì app dùng CPU (chậm hơn nhưng vẫn xuất được)."),
        ("Xuất lỗi “Pulse data corrupt” / “Invalid data found” / “invalid band type”?",
         "Một file nhạc / tiếng nền / tiếng gốc của clip (thường .m4a tải về, hoặc file trên Google Drive chưa tải hết "
         "về máy) có <b>đoạn dữ liệu bị hỏng</b>. App tự kiểm tra từng file, file hỏng thì tự tạo bản sạch: chỗ hỏng "
         "thành vài giây im lặng, bài giữ đúng độ dài. Từ bản 1.8.10 cả file hỏng nặng (cả một vùng dữ liệu rác) cũng "
         "xuất được — nhật ký ghi rõ file nào. Mục đã lỗi: trang Hàng đợi → chọn mục → <b>Chạy lại</b>. Muốn có bản đẹp nhất: tải lại "
         "file gốc; file trên Google Drive thì chuột phải → <i>Có sẵn khi không có mạng</i> (Available offline) rồi "
         "xuất."),
        ("Lọc tạp âm (gió, ù nền) như Premiere?",
         "Lọc bỏ <b>gió, ù nền, tiếng xì</b> trong tiếng gốc clip, giữ tiếng bước chân, nước, lửa… — giống Premiere (<i>Essential Sound → Repair → Reduce Noise</i>). Hai cách: <b>(1)</b> trong dự án — trang Video → thẻ <b>Tiếng</b> → <b>Lọc tiếng gốc clip</b>: Nhẹ · <b>Vừa — giống mẫu Premiere</b> · Mạnh (Bảng trộn âm cũng có ô này); áp khi xuất, nghe thử ở Bảng trộn âm, lưu được vào hồ sơ kênh. <b>(2)</b> lọc riêng file — thanh bên → <b>Lọc tạp âm file…</b>: chọn nhiều video, mỗi file ra một bản đã lọc <i>tên_DeNoise</i> cạnh file gốc (hình giữ nguyên, file gốc không đổi). Lần đầu mỗi clip mất vài giây (≈ 3 giây cho 1 phút tiếng), lần sau dùng lại."),
        ("Lưu thẳng vào Google Drive / OneDrive được không?",
         "Được. Thư mục lưu nằm trên Drive (ổ G:, <i>My Drive</i>, <i>Shared drives</i>…) hoặc OneDrive thì trang Xuất "
         "hiện dòng nhắc, và app <b>xuất ra máy trước rồi tự chép lên</b> khi xong — Drive chỉ tải lên file đã hoàn "
         "chỉnh (ghi thẳng lên Drive dễ lỗi ở bước cuối). Cần chỗ trống trên ổ máy bằng cỡ video. Chép lên không được "
         "(mất mạng…) thì video vẫn còn, nằm ở <code>Videos\\KT Loop Station - chưa chép lên Drive</code>. Tuỳ mỗi "
         "người: tắt / bật ở <b>Cài đặt → Tuỳ chọn xuất video</b> (mặc định bật)."),
        ("Báo lỗi khi xuất?", "Xem <b>Nhật ký</b> ở trang Xuất (đầy đủ trong <i>Thư mục nhật ký</i> ở đầu trang này). Card đồ hoạ lỗi thì app tự "
                              "chuyển sang CPU; vẫn lỗi thì trang Xuất → Tuỳ chọn nâng cao ▾ → Bộ mã hoá: CPU rồi xuất lại. Lỗi bất ngờ của app "
                              "được ghi vào <code>loi-ung-dung.log</code> (Cài đặt → <i>Mở thư mục dữ liệu</i>) — gửi file này cho người hỗ trợ."),
        ("Cập nhật bản mới thế nào?", "App tự kiểm tra khi mở; có bản mới thì thanh bên hiện nút <b>Có bản mới</b> → <b>Tải &amp; cài đặt</b>: app tải bộ cài, kiểm tra mã SHA-256, tự đóng để cài đè rồi tự mở lại. Kiểm tra tay ở <b>Cài đặt → Giới thiệu → Kiểm tra cập nhật</b>. Dự án, hàng đợi, cài đặt được giữ nguyên."),
        ("File đích đang mở trong VLC?", "App không xoá video vừa xuất: lưu thành tên <code>…_moi.mp4</code> và ghi rõ trong nhật ký."),
    ]))

topic("phim", "Khác", "zap", "Phím tắt", hero("Phím tắt", "Thao tác nhanh bằng bàn phím.") + examples([
    ("F1", "Mở trang Hướng dẫn"), ("Ctrl+N / Ctrl+O", "Dự án mới / Mở dự án"), ("Ctrl+S / Ctrl+Shift+S", "Lưu / Lưu thành…"),
    ("Ctrl+F", "Tìm tên file trong bảng (trang Video / Nhạc) · tìm trong trang Hướng dẫn"),
    ("Esc", "Xoá ô tìm · đóng màn hình chào (Enter cũng được)"),
    ("Ctrl+Z", "Hoàn tác (trang Video)"), ("Ctrl+D", "Nhân bản dòng đang chọn (bảng clip và playlist nhạc)"),
    ("Ctrl+C / Ctrl+V", "Chép các dòng đang chọn / dán ngay bên dưới dòng đang chọn (bảng clip và playlist nhạc)"),
    ("Space", "Phát / dừng trình phát (mọi chỗ, trừ khi đang gõ chữ) · trong hộp thoại Đoạn lấy: phát / dừng đoạn cắt"),
    ("Ctrl+Space", "Bật / tắt các dòng đang chọn (bảng clip, playlist)"), ("Delete", "Xoá các dòng đang chọn"),
    ("F2", "Đổi tên mục đang chọn (trang Hàng đợi)"), ("Ctrl+A", "Chọn tất cả dòng"), ("I / O", "Đặt điểm đầu / cuối (hộp thoại Đoạn lấy)"), ("Bấm đúp", "Tên file: xem / nghe · Ô số: sửa"),
    ("← → · Home", "Tua 5 giây · về đầu — khi trình phát đang được chọn: bấm vào khung hình (bấm một lần cũng là phát / dừng). Toàn màn hình: ← → luôn dùng được"),
    ("Tab · ↑ ↓", "Sang ô giờ / phút / giây kế tiếp · tăng / giảm 1"),
    ("Lăn chuột", "Chỉ cuộn trang, không bao giờ đổi số trong ô (tránh lỡ tay). Đổi số: gõ số, hoặc bấm mũi tên ▲▼ bên ô / phím ↑ ↓")], ("Phím", "Tác dụng")) + """
<h2>Trang Lọc hình</h2>""" + examples([
    ("1–9", "Lưới: loại ô có số đó · 1-vs-1: 1 Giữ trái · 2 Giữ phải · 3 Giữ cả hai · 4 Bỏ qua · 5 Loại cả hai"),
    ("Del", "Loại cả cảnh (hỏi trước) · thẻ Xem lại: chuyển file đang xem vào rác (hỏi trước)"),
    ("Space · ← → · M", "Phát / dừng cả hai video · tua 5 giây (thẻ Xem lại: file / trang trước, sau) · tắt tiếng. "
                        "Space ở trang này không điều khiển Trình phát chính"),
    ("Ctrl+Z", "Hoàn tác bước loại / giữ / bỏ qua vừa rồi (dùng chung thẻ Lọc và Xem lại)"),
    ("Ctrl+S · Esc", "Thẻ Xem lại: lưu ghi chú ngay · về lưới (đang gõ ghi chú: thôi gõ)")], ("Phím", "Tác dụng")) + """
<h2>Trang Đổi tên hàng loạt</h2>""" + examples([
    ("Ctrl+Z", "Hoàn tác lần đổi tên trước (có hỏi lại) — khi không gõ trong ô chữ"),
    ("Del", "Bỏ dòng đang chọn khỏi danh sách (không xoá file)"),
    ("Nháy đúp", "Ô Tên mới: gõ tên riêng cho file đó")], ("Phím", "Tác dụng")))

GROUPS = ["Bắt đầu", "Làm video", "Âm thanh", "Xuất file", "Công cụ", "Khác"]
HUB = "__hub"  # mục "Tổng quan" đầu mục lục


def _plain(html: str) -> str:
    return re.sub(r"<[^>]+>|&\w+;", " ", html)


# nội dung cũ (một trang dài) — giữ lại cho chỗ khác còn tham chiếu
GUIDE = "".join(h for _i, _g, _c, _t, h in TOPICS)


class _CachedBrowser(QTextBrowser):
    """QTextBrowser giữ ảnh đã nạp: dựng lại trang (đổi cỡ khung / cỡ chữ) không phải giải mã lại file PNG."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._res: dict[str, object] = {}

    def loadResource(self, rtype, url):  # noqa: N802
        if int(getattr(rtype, "value", rtype)) != 2:  # chỉ ảnh
            return super().loadResource(rtype, url)
        key = url.toString()
        if key not in self._res:
            m = re.match(r"helpimg/([\w-]+)@(\d+)x([\d.]+)\.png$", key)
            if m:  # ảnh minh hoạ thu sẵn đúng cỡ hiển thị (xem HelpPage._img_tag)
                src = QImage(str(HELP_DIR / "help" / f"{m.group(1)}.png"))
                wpx, dpr = int(m.group(2)), float(m.group(3))
                if not src.isNull():
                    hpx = max(1, round(src.height() * wpx / src.width()))
                    if wpx != src.width() or dpr != 1.0:
                        src = src.scaled(round(wpx * dpr), round(hpx * dpr), Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
                    src.setDevicePixelRatio(dpr)
                self._res[key] = src
            else:
                self._res[key] = super().loadResource(rtype, url)
        return self._res[key]


class HelpPage(QWidget):
    _stale = False
    openProjectRequested = Signal(str)
    actionRequested = Signal(str)  # "video" | "music" | "export" | "mixer" | "batch" | … → cửa sổ chính chuyển tới

    def __init__(self, parent=None):
        super().__init__(parent)
        sample_dir = Path(ft.app_dir()) / "Mau-Test"
        self._samples = sorted(sample_dir.glob("*.lsproj")) if sample_dir.is_dir() else []
        tools = []
        for proj in self._samples:
            b = QPushButton(sample_label(proj.stem))
            b.setObjectName("pill")
            b.setIcon(icons.icon("folder", 13))
            b.setToolTip(f"Mở dự án mẫu {proj.name} để thử")
            b.clicked.connect(lambda _=False, p=str(proj): self.openProjectRequested.emit(p))
            tools.append(b)
        self._sample_guide = sample_dir / "HUONG-DAN-TEST.md"
        if sample_dir.is_dir():
            g = QPushButton("Hướng dẫn test bộ mẫu")
            g.setObjectName("pill")
            g.setIcon(icons.icon("help", 13))
            g.setToolTip("Đọc hướng dẫn thử bộ mẫu ngay trong app")
            g.clicked.connect(self._show_sample_guide)
            tools.append(g)
        logs = QPushButton("Thư mục nhật ký")
        logs.setIcon(icons.icon("terminal", 13))
        logs.setObjectName("pill")
        logs.setToolTip("Nhật ký mỗi lần xuất, bộ nhớ đệm, tự lưu")
        logs.clicked.connect(self._open_data)
        tools.append(logs)

        # ----- mục lục chủ đề -----
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm trong hướng dẫn… (gõ không dấu cũng được)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        from PySide6.QtGui import QKeySequence, QShortcut
        find = QShortcut(QKeySequence.StandardKey.Find, self)
        find.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        find.activated.connect(lambda: (self.search.setFocus(), self.search.selectAll()))
        self.toc = QListWidget()
        self.toc.setObjectName("helpToc")
        self.toc.setIconSize(QSize(16, 16))
        self.toc.setSpacing(1)
        self.toc.setWordWrap(True)
        self.toc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._items: dict[str, QListWidgetItem] = {}
        self._group_items: dict[str, QListWidgetItem] = {}
        hub_item = QListWidgetItem(icons.icon("home", 16, "accent_text"), "Tổng quan")
        hub_item.setData(Qt.ItemDataRole.UserRole, HUB)
        hf = hub_item.font()
        hf.setBold(True)
        hub_item.setFont(hf)
        self.toc.addItem(hub_item)
        self._items[HUB] = hub_item
        for g in GROUPS:
            gi = QListWidgetItem(g.upper())
            gi.setFlags(Qt.ItemFlag.NoItemFlags)
            gi.setForeground(Qt.GlobalColor.gray)
            f = gi.font()
            f.setBold(True)
            f.setPointSizeF(f.pointSizeF() * 0.85)
            gi.setFont(f)
            self.toc.addItem(gi)
            self._group_items[g] = gi
            for tid, grp, ic, title, _h in TOPICS:
                if grp != g:
                    continue
                it = QListWidgetItem(icons.icon(ic, 16), title)
                it.setData(Qt.ItemDataRole.UserRole, tid)
                self.toc.addItem(it)
                self._items[tid] = it
        self.toc.currentItemChanged.connect(self._on_toc)
        self.no_hit = QLabel("Không thấy chủ đề nào khớp.")
        self.no_hit.setObjectName("muted")
        self.no_hit.hide()
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lv.addWidget(self.search)
        lv.addWidget(self.toc, 1)
        lv.addWidget(self.no_hit)
        left.setMinimumWidth(240)
        left.setMaximumWidth(330)

        self.view = _CachedBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._on_link)
        self.view.setSearchPaths([str(HELP_DIR)])
        self.view.document().setDefaultStyleSheet(css())
        self.back_btn = QPushButton("← Quay lại Hướng dẫn sử dụng")
        self.back_btn.setObjectName("ghost")
        self.back_btn.clicked.connect(self._show_guide)
        self.back_btn.hide()
        from PySide6.QtWidgets import QStackedWidget
        from .help_hub import HubPage, TopicHeader, TopicNav
        self.head = TopicHeader()
        self.head.homeRequested.connect(self.show_hub)
        self.head.linkRequested.connect(lambda h: self._on_link(QUrl(h)))
        self.nav = TopicNav()
        self.nav.topicRequested.connect(self.show_topic)
        reader = QFrame()
        reader.setObjectName("helpReader")
        rv = QVBoxLayout(reader)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        rv.addWidget(self.back_btn, 0, Qt.AlignmentFlag.AlignLeft)
        rv.addWidget(self.head)
        rv.addWidget(self.view, 1)
        nav_box = QWidget()
        nl = QVBoxLayout(nav_box)
        nl.setContentsMargins(theme.SP["lg"], theme.SP["sm"], theme.SP["lg"], theme.SP["md"])
        nl.addWidget(self.nav)
        rv.addWidget(nav_box)
        self.hub = HubPage(TOPICS, META, GROUPS, HELP_DIR, APP_VERSION, self._samples, tools)
        self.hub.topicRequested.connect(self.show_topic)
        self.hub.linkRequested.connect(lambda h: self._on_link(QUrl(h)))
        self.pages = QStackedWidget()
        self.pages.addWidget(self.hub)
        self.pages.addWidget(reader)
        right = self.pages

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([270, 1000])

        lay = QVBoxLayout(self)
        theme.page_layout(lay)
        lay.setSpacing(theme.SP['lg'])
        lay.addWidget(split, 1)

        self._img_sizes: dict[str, QSize] = {}
        self._current = HUB
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(150)
        self._resize_timer.timeout.connect(lambda: self._render(keep_pos=True))
        self._last_w = 0
        self._stale = False
        self.toc.setCurrentItem(self._items[self._current])
        # đổi bộ màu / Sáng ↔ Tối: dựng lại trang đang đọc với màu mới (nội dung chỉ ghi @c:tên@)
        theme.on_change(self, lambda pg: pg.refresh_font())

    # ---------- hiển thị ----------
    def show_topic(self, tid: str) -> None:
        if tid in self._items:
            self.toc.setCurrentItem(self._items[tid])

    def show_hub(self) -> None:
        self.show_topic(HUB)

    def _on_toc(self, cur, _prev) -> None:
        tid = cur.data(Qt.ItemDataRole.UserRole) if cur is not None else None
        if tid:
            self._current = tid
            self.back_btn.hide()
            if tid == HUB:
                self.pages.setCurrentIndex(0)
                self.hub.verticalScrollBar().setValue(0)
                return
            self.pages.setCurrentIndex(1)
            self._render()

    def _img_tag(self, m: re.Match) -> str:
        """Ảnh minh hoạ thu sẵn về ĐÚNG cỡ hiển thị (tính cả màn hình phóng to 125 / 150 %) rồi đưa thẳng vào tài
        liệu, ghi rõ rộng × cao. Trước đây để khung đọc tự co ảnh theo width: khi lăn chuột, Qt vẽ lại từng mảnh
        và hay vẽ thiếu — ảnh chỉ còn một mẩu, phần còn lại trống."""
        name = m.group(1)
        if name not in self._img_sizes:
            self._img_sizes[name] = QImageReader(str(HELP_DIR / "help" / f"{name}.png")).size()
        size = self._img_sizes[name]
        avail = max(320, self.view.viewport().width() - 48)
        if not size.isValid():
            return f'<a href="zoom:{name}"><img src="help/{name}.png" width="{avail}"></a>'
        wpx = min(size.width(), avail)
        hpx = max(1, round(size.height() * wpx / size.width()))
        dpr = max(1.0, self.view.devicePixelRatioF())
        url = f"helpimg/{name}@{wpx}x{dpr:g}.png"  # _CachedBrowser.loadResource tạo ảnh đúng cỡ này
        return f'<a href="zoom:{name}"><img src="{url}" width="{wpx}" height="{hpx}"></a>'

    def _render(self, keep_pos: bool = False) -> None:
        if self.back_btn.isVisible() or self._current == HUB:
            return
        tid, group, ic, title, html = next(t for t in TOPICS if t[0] == self._current)
        meta = META.get(tid, {})
        self.head.set_topic(group, ic, meta.get("title", title), meta.get("when", ""), meta.get("actions", ()))
        self.head.show()
        self.nav.show()
        k = [t[0] for t in TOPICS].index(tid)
        self.nav.set_neighbours((TOPICS[k - 1][0], TOPICS[k - 1][3]) if k > 0 else None,
                                (TOPICS[k + 1][0], TOPICS[k + 1][3]) if k < len(TOPICS) - 1 else None)
        html = _tokens(re.sub(r"@IMG:([\w-]+)@", self._img_tag, html))
        pos = self.view.verticalScrollBar().value()
        self.view.document().setDefaultStyleSheet(css())
        self.view.setHtml(html)
        self.view.verticalScrollBar().setValue(pos if keep_pos else 0)
        self._last_w = self.view.viewport().width()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if abs(self.view.viewport().width() - self._last_w) > 24:
            if self.isVisible():
                self._resize_timer.start()  # ảnh co giãn theo khung đọc
            else:
                self._stale = True  # trang đang ẩn: dựng lại khi hiện, không tốn công lúc kéo cửa sổ

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if self._stale:
            self._stale = False
            self._resize_timer.start()

    def _on_link(self, url: QUrl) -> None:
        s = url.toString()
        if s.startswith("topic:"):
            self.show_topic(s[6:])
        elif s.startswith("zoom:"):
            self._zoom(s[5:])
        elif s.startswith("app:"):
            act = s[4:]
            if act == "sample" and self._samples:
                first = next((p for p in self._samples if "loop" in p.stem.lower()), self._samples[0])
                self.openProjectRequested.emit(str(first))
            else:
                self.actionRequested.emit(act)
        elif s.startswith("#"):
            self.view.scrollToAnchor(s[1:])
        else:
            from . import widgets as w
            w.open_with_default_app(s)

    def _zoom(self, name: str) -> None:
        """Xem ảnh minh hoạ cỡ thật (cuộn được) trong một cửa sổ nhỏ."""
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QDialog, QScrollArea
        dlg = QDialog(self)
        dlg.setWindowTitle("Ảnh minh hoạ — bấm Esc để đóng")
        pix = QPixmap(str(HELP_DIR / "help" / f"{name}.png"))
        lab = QLabel()
        lab.setPixmap(pix)
        area = QScrollArea()
        area.setWidget(lab)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(area)
        scr = self.screen().availableGeometry() if self.screen() else None
        dlg.resize(min(pix.width() + 24, scr.width() - 80 if scr else 1400),
                   min(pix.height() + 24, scr.height() - 80 if scr else 900))
        dlg.exec()
        from . import widgets as w
        w.dispose(dlg)

    def _filter(self, text: str) -> None:
        from .widgets import fold
        words = fold(text).split()
        index = getattr(self, "_search_index", None)
        if index is None:
            index = self._search_index = {
                tid: fold(title + " " + META.get(tid, {}).get("when", "") + " " + _plain(html))
                for tid, _grp, _ic, title, html in TOPICS
            }
        shown_groups: set[str] = set()
        first = None
        for tid, grp, _ic, _title, _html in TOPICS:
            hay = index[tid]
            ok = all(wd in hay for wd in words)
            self._items[tid].setHidden(not ok)
            if ok:
                shown_groups.add(grp)
                first = first or tid
        for g, gi in self._group_items.items():
            gi.setHidden(g not in shown_groups)
        self.no_hit.setVisible(first is None)
        cur = self.toc.currentItem()
        on_hub = cur is not None and cur.data(Qt.ItemDataRole.UserRole) == HUB
        self._items[HUB].setHidden(bool(words))
        if first and (cur is None or cur.isHidden() or (on_hub and words)):
            self.show_topic(first)

    def _show_sample_guide(self) -> None:
        """Hiện file hướng dẫn test (Markdown) ngay trong khung đọc, không phải mở bằng chương trình khác."""
        try:
            text = self._sample_guide.read_text(encoding="utf-8")
        except OSError:
            text = "Không tìm thấy file hướng dẫn test trong thư mục Mau-Test."
        self.view.document().setDefaultStyleSheet(css())
        self.view.setMarkdown(text)
        self.pages.setCurrentIndex(1)
        self.head.hide()
        self.nav.hide()
        self.back_btn.show()
        self.view.verticalScrollBar().setValue(0)

    def _show_guide(self) -> None:
        self.back_btn.hide()
        if self._current == HUB:
            self.pages.setCurrentIndex(0)
        self._render()

    def refresh_font(self) -> None:
        """Đổi cỡ chữ: dựng lại trang đang xem theo cỡ mới (giữ đúng vị trí đang đọc)."""
        if self.back_btn.isVisible():
            pos = self.view.verticalScrollBar().value()
            self._show_sample_guide()
            self.view.verticalScrollBar().setValue(pos)
        else:
            self._render(keep_pos=True)

    def _open_data(self) -> None:
        d = ft.data_dir() / "logs"
        d.mkdir(exist_ok=True)
        os.startfile(str(d))  # type: ignore[attr-defined]

    def adapt(self, width: int, height: int = 0) -> None:
        pass

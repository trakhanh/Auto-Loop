<div align="center">

<img src="loopstation/ui/assets/logo-512.png" width="112" alt="Logo KT Loop Station">

# KT Loop Station

**Ứng dụng Windows ghép và loop clip, nhạc thành video YouTube dài hàng giờ.**<br>
Kèm bộ công cụ tải, cắt, đổi tỉ lệ, đổi tốc độ và chuẩn hoá video hàng loạt.

[![Phiên bản mới nhất](https://img.shields.io/github/v/release/trakhanh/Auto-Loop?label=phi%C3%AAn%20b%E1%BA%A3n&color=8b5cf6&style=flat-square)](https://github.com/trakhanh/Auto-Loop/releases/latest)
[![Lượt tải](https://img.shields.io/github/downloads/trakhanh/Auto-Loop/total?label=l%C6%B0%E1%BB%A3t%20t%E1%BA%A3i&color=3b82f6&style=flat-square)](https://github.com/trakhanh/Auto-Loop/releases)
![Windows 10 | 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=flat-square)
![Tiếng Việt](https://img.shields.io/badge/giao%20di%E1%BB%87n-Ti%E1%BA%BFng%20Vi%E1%BB%87t-da251d?style=flat-square)

<a href="https://github.com/trakhanh/Auto-Loop/releases/latest/download/KTLoopStation-Setup.exe">
  <img src="docs/download-button.svg" alt="Tải về KT Loop Station cho Windows" width="440">
</a>

[Sổ tay hướng dẫn](https://github.com/trakhanh/Auto-Loop/releases/latest/download/So-tay-KT-Loop-Station.html) · [Lịch sử phiên bản](CHANGELOG.md) · [Các bản đã phát hành](https://github.com/trakhanh/Auto-Loop/releases)

<img src="docs/screenshots/02-video.png" width="900" alt="Trang Video: bảng clip bên trái, trình phát và cài đặt bên phải, dòng thời gian ở đáy">

</div>

## Mục lục

[Tính năng](#tính-năng) · [Cài đặt](#cài-đặt) · [Bắt đầu nhanh](#bắt-đầu-nhanh) · [Công cụ nhanh](#công-cụ-nhanh) · [Ảnh màn hình](#ảnh-màn-hình) · [Câu hỏi thường gặp](#câu-hỏi-thường-gặp) · [Dành cho người phát triển](#dành-cho-người-phát-triển) · [Giấy phép](#giấy-phép)

## Tính năng

### Làm video dài

| Chức năng | Mô tả |
|---|---|
| **Loop clip** | Mỗi clip phát đúng số lần (`70`), ngẫu nhiên (`50-80`) hoặc cho đủ thời lượng (`10p`). Đặt độ dài video theo giờ, phút, giây. Cắt đoạn, hoà hình, Intro / Outro, tốc độ 0.5x–4x cho từng clip. |
| **Tự xếp clip** | Xen kẽ clip nền với các cảnh, xếp lần lượt, trộn ngẫu nhiên có ghim clip, hoặc áp mẫu theo tên file. |
| **Nhạc và tiếng nền** | Playlist tự lặp theo độ dài video, chuẩn hoá -14 LUFS, hoà tiếng giữa bài. Có sẵn tiếng mưa, sóng, gió, lửa và noise. Bảng trộn âm nghe thay đổi ngay. |
| **Xem trước** | Trình phát trong app cho xem hình, nhạc, tiếng nền, màu và logo như bản xuất mà không phải xuất file. |
| **Xuất bằng card đồ hoạ** | NVIDIA, Intel, AMD; không có card phù hợp thì dùng CPU. Dự đoán dung lượng trước khi xuất, chỉnh được bitrate hoặc số GB tối đa. |
| **Hàng đợi và hàng loạt** | Xếp nhiều video để máy xuất qua đêm, có thể tự tắt máy khi xong. Mỗi thư mục con thành một video. |
| **File kèm** | Tracklist để dán làm Chapters trên YouTube, mốc thời gian `.txt .csv .srt`, marker DaVinci `.edl`. |

### Xử lý video hàng loạt

| Chức năng | Mô tả |
|---|---|
| **Tải video** | YouTube, TikTok, Douyin, Bilibili, X, Facebook, Instagram và hơn 1.000 trang khác. Tải một video hoặc cả kênh, ra MP4, MKV, MP3, M4A. |
| **Cắt và đổi tỉ lệ** | Chia video dài thành nhiều đoạn; đổi cả thư mục sang 9:16, 1:1, 4:5 hoặc 16:9 với nền mờ, viền đen hoặc cắt. |
| **Đổi tốc độ** | 0.5x–4x cho cả thư mục, giữ giọng không đổi hoặc tắt tiếng. |
| **Xuất ảnh** | Theo tổng số ảnh, mỗi N giây, mỗi N khung hình hoặc mỗi lần đổi cảnh. |
| **Chuẩn hoá video** | Đưa cả thư mục về cùng một chuẩn (4K AV1, H.265…) trước khi phát live, rồi kiểm tra lại từng file. |
| **Lọc hình, đổi tên** | Giữ bản đẹp, loại bản xấu theo từng cảnh; đánh số lại cả thư mục, xem trước tên mới và hoàn tác được. |
| **Lọc tạp âm** | Giảm gió, ù nền, tiếng xì trong tiếng gốc của nhiều video một lần. |

## Cài đặt

1. Tải **[KTLoopStation-Setup.exe](https://github.com/trakhanh/Auto-Loop/releases/latest/download/KTLoopStation-Setup.exe)** (khoảng 295 MB).
2. Mở file vừa tải. Nếu Windows hiện *“Windows protected your PC”*, bấm **More info → Run anyway** ([vì sao?](#câu-hỏi-thường-gặp)).
3. Bấm **Next → Install → Finish**, rồi mở **KT Loop Station** từ màn hình hoặc menu Start.

| Yêu cầu | Chi tiết |
|---|---|
| Hệ điều hành | Windows 10 hoặc 11, 64-bit |
| Quyền quản trị | Không cần |
| FFmpeg | Đã kèm trong bộ cài |
| Card đồ hoạ | Không bắt buộc. NVIDIA, Intel hoặc AMD giúp xuất nhanh hơn nhiều |

## Bắt đầu nhanh

Màn hình **Bắt đầu** có sẵn dự án mẫu **Thử: Loop 70 lần** và **Thử: 3 tiếng** để bấm Phát thử ngay. Tự làm một video thì có ba bước:

1. **Video**: kéo thả clip hoặc cả thư mục vào bảng, gõ **Số lần phát**. Độ dài, khung hình, tiếng, màu và logo chỉnh ở các thẻ dưới trình phát.
2. **Nhạc & Nền**: kéo thả bài nhạc, nhạc tự lặp theo độ dài video. Thêm tiếng nền và cân âm lượng ở **Bảng trộn âm**.
3. **Xuất**: xem thử ở trình phát, chọn thư mục lưu, rồi bấm **Bắt đầu xuất** hoặc **Thêm vào hàng đợi** để làm tiếp video khác.

Kiểu xuất chọn ở thanh trên cùng: **Video có nhạc** (`.mp4`), **Chỉ video** (`.mp4`) hoặc **Chỉ nhạc** (`.mp3 .m4a .flac .wav`).

> [!TIP]
> Bấm <kbd>F1</kbd> để mở hướng dẫn có ảnh ngay trong app. Cần tài liệu để gửi hoặc in cho nhân viên thì tải [Sổ tay KT Loop Station](https://github.com/trakhanh/Auto-Loop/releases/latest/download/So-tay-KT-Loop-Station.html), mở bằng trình duyệt.

<details>
<summary><b>Phím tắt</b></summary>

<br>

| Phím | Tác dụng |
|---|---|
| <kbd>Space</kbd> | Phát / dừng Trình phát — ở mọi chỗ trong cửa sổ, trừ lúc đang gõ chữ vào ô |
| <kbd>←</kbd> <kbd>→</kbd> · <kbd>Home</kbd> | Tua 5 giây · về đầu — khi trình phát đang được chọn (bấm vào khung hình; bấm một lần cũng là phát / dừng) |
| Nhấp đúp vào hình · <kbd>Esc</kbd> | Xem toàn màn hình · thoát |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>Ctrl</kbd>+<kbd>V</kbd> / <kbd>Ctrl</kbd>+<kbd>D</kbd> | Chép / dán / nhân bản dòng (bảng clip và playlist) |
| <kbd>Ctrl</kbd>+<kbd>Space</kbd> · <kbd>Delete</kbd> | Bật / tắt dòng · xoá dòng |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> · <kbd>Ctrl</kbd>+<kbd>S</kbd> · <kbd>F1</kbd> | Hoàn tác · lưu dự án · mở Hướng dẫn |
| <kbd>Ctrl</kbd>+<kbd>F</kbd> | Tìm tên file trong bảng · tìm trong Hướng dẫn (gõ không dấu cũng được) |
| <kbd>↑</kbd> <kbd>↓</kbd> · <kbd>Tab</kbd> | Trong ô giờ / phút / giây: tăng / giảm 1 · sang ô kế tiếp |

</details>

## Công cụ nhanh

Các công cụ này nằm ở thanh bên, dùng được ngay mà không cần mở dự án.

<details>
<summary><b>Tải video</b></summary>

<br>

<img src="docs/screenshots/11-tai-video.png" width="820" alt="Trang Tải video: danh sách video, tiến độ và cột Cài đặt tải">

- Dán một hoặc nhiều link, app tự đọc ảnh bìa, tên, kênh, thời lượng. Tick video muốn lấy rồi bấm **Tải N video**.
- Link kênh hoặc danh sách phát hiện thành nhóm, tick sẵn 50 video đầu.
- Chất lượng **Cao nhất · 1080p · 720p · 480p**. Trang chỉ có H.265 / AV1 thì app tự chuyển sang H.264 để mở được trong Premiere, CapCut.
- Lưu kèm ảnh bìa, tiêu đề, mô tả, phụ đề; chỉ tải một đoạn; giới hạn tốc độ; bỏ qua video đã có.
- Video cần tài khoản: bấm **Đăng nhập…** ở cột Cài đặt tải và đăng nhập trong trình duyệt riêng của app. Douyin hỏi xác minh thì app mở cửa sổ để bạn tự xác minh.
- Lần đầu bấm **Cài công cụ tải** (yt-dlp, khoảng 65 MB); sau đó công cụ tự cập nhật.

> [!IMPORTANT]
> Chỉ tải nội dung bạn có quyền dùng. Tải video của người khác để đăng lại có thể vi phạm điều khoản nền tảng và bản quyền.

</details>

<details>
<summary><b>Cắt & đổi tỉ lệ</b> (chia đoạn, đổi tỉ lệ, đổi tốc độ, xuất ảnh)</summary>

<br>

<img src="docs/screenshots/15-doi-ti-le.png" width="820" alt="Thẻ Đổi tỉ lệ: chọn 1:1, xem trước các kiểu lấp khung">

- Thêm video hoặc cả thư mục, chọn thẻ **Chia đoạn**, **Đổi tỉ lệ**, **Đổi tốc độ** hoặc **Xuất ảnh**, chỉnh ở cột phải rồi bấm nút chạy.
- **Chia đoạn**: theo số phần, theo độ dài, ngẫu nhiên, theo mốc hoặc theo khoảng A–B. Dòng **Dự kiến** cho biết sẽ ra bao nhiêu đoạn.
- Chế độ **Chính xác** mã hoá lại; **Nhanh** giữ nguyên hình, không mã hoá lại.
- File gốc luôn giữ nguyên.

</details>

<details>
<summary><b>Chuẩn hoá video</b> (trước khi phát live)</summary>

<br>

<img src="docs/screenshots/16-chuan-hoa-video.png" width="820" alt="Trang Chuẩn hoá video: danh sách file, thư mục nguồn, thư mục nhận và chuẩn đang chọn">

- Chọn **Thư mục nguồn**, **Thư mục nhận** và chuẩn, rồi bấm **Bắt đầu**. Mặc định là `AV1_4K_ECO`: 4K AV1, 30 hình/giây, 8 Mbps.
- Video đúng chuẩn được chép nguyên, sai chỗ nào chỉ làm lại chỗ đó. File được kiểm tra lại trước khi vào thư mục nhận; chạy lại thì bỏ qua video đã làm.
- Nén AV1 bằng card cần NVIDIA RTX 40 trở lên hoặc Intel Arc. Máy khác dùng CPU, mất khoảng 2,5–3,5 giờ cho mỗi giờ video 4K; cần nhanh thì chọn `HEVC_4K_ECO`.
- Máy đã cài Google Drive cho máy tính thì chọn thẳng thư mục trong ổ `G:` làm nguồn hoặc nơi nhận. Đợi Google Drive báo tải xong rồi mới tắt máy.

</details>

<details>
<summary><b>Lọc hình và Đổi tên hàng loạt</b></summary>

<br>

- **Lọc hình**: mở thư mục có nhiều bản của từng cảnh (`1_TakeA`, `1_TakeB`…), bấm <kbd>1</kbd> / <kbd>2</kbd> để giữ bản đẹp. Bản loại vào thư mục rác, <kbd>Ctrl</kbd>+<kbd>Z</kbd> lấy lại. **Dọn rác tạm** đưa rác vào Thùng rác Windows; ổ không có Thùng rác (USB, ổ mạng) thì app không dọn.
- **Đổi tên hàng loạt**: đánh số theo cảnh hoặc từng file, xem cột **Tên mới** trước khi đổi. Không ghi đè, hoàn tác được cả sau khi tắt app.
- Cả hai nhận file `mp4, mov, avi, mkv, wmv, jpg, jpeg, png`.

</details>

<details>
<summary><b>Lọc tạp âm và Xuất hàng loạt</b></summary>

<br>

- **Lọc tạp âm file…**: ba mức Nhẹ, Vừa, Mạnh. Mỗi file ra thêm bản `_DeNoise` cạnh file gốc, hình giữ nguyên.
- **Xuất hàng loạt…**: mỗi thư mục con thành một video hoặc file nhạc. Chỉnh riêng thứ tự clip, âm lượng và xem thử từng video ngay trong hộp thoại.

</details>

## Ảnh màn hình

<table>
<tr>
<td width="50%"><img src="docs/screenshots/01-bat-dau.png" alt="Màn hình Bắt đầu"><p align="center"><sub>Bắt đầu</sub></p></td>
<td width="50%"><img src="docs/screenshots/03-nhac-bang-tron-am.png" alt="Trang Nhạc"><p align="center"><sub>Nhạc & Nền</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/04-xuat.png" alt="Trang Xuất file"><p align="center"><sub>Xuất file</sub></p></td>
<td><img src="docs/screenshots/05-hang-loat.png" alt="Hộp thoại Xuất hàng loạt"><p align="center"><sub>Xuất hàng loạt</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/10-thu-vien-mau.png" alt="Thư viện mẫu xếp clip"><p align="center"><sub>Thư viện mẫu xếp clip</sub></p></td>
<td><img src="docs/screenshots/08-huong-dan.png" alt="Trang Hướng dẫn"><p align="center"><sub>Hướng dẫn trong app (F1)</sub></p></td>
</tr>
</table>

## Câu hỏi thường gặp

<details>
<summary><b>Vì sao Windows cảnh báo khi cài?</b></summary>

<br>

Bộ cài chưa có chữ ký số nên Windows SmartScreen hiện *“Windows protected your PC”*. Chỉ tải từ trang [Releases](https://github.com/trakhanh/Auto-Loop/releases) của kho này; mã SHA-256 ghi trong ghi chú phát hành để bạn đối chiếu.

</details>

<details>
<summary><b>Cập nhật lên bản mới thế nào?</b></summary>

<br>

App tự kiểm tra khi mở. Có bản mới thì bấm **Có bản mới** ở thanh bên, hoặc vào **Cài đặt → Giới thiệu → Kiểm tra cập nhật**: app tải bộ cài, kiểm tra SHA-256, cài đè rồi mở lại. Bản cũ hơn 1.8 thì tải bộ cài mới và cài đè. Dự án, hàng đợi và cài đặt được giữ nguyên.

</details>

<details>
<summary><b>Dữ liệu lưu ở đâu? Mất điện có mất việc không?</b></summary>

<br>

Dự án tự lưu, hàng đợi và bộ nhớ đệm nằm ở `%LOCALAPPDATA%\KTLoopStation` (**Cài đặt → Mở thư mục dữ liệu**). App tự lưu sau khoảng 3 giây mỗi khi bạn sửa. Mở lại sau khi bị tắt ngang, app khôi phục dự án và hỏi có chạy tiếp hàng đợi không.

</details>

<details>
<summary><b>App có ghi đè file của tôi không?</b></summary>

<br>

Hàng đợi gặp file trùng tên thì lưu sang tên khác và báo. App không cho xuất đè lên clip hay nhạc gốc của dự án.

</details>

<details>
<summary><b>Lưu thẳng vào Google Drive hoặc OneDrive được không?</b></summary>

<br>

Được. App xuất ra máy trước, xong mới chép lên, nên Drive chỉ nhận file đã hoàn chỉnh. Tắt hoặc bật ở **Cài đặt → Tuỳ chọn xuất video**.

</details>

<details>
<summary><b>Gỡ cài đặt thế nào?</b></summary>

<br>

*Settings → Apps → KT Loop Station → Uninstall*.

</details>

## Dành cho người phát triển

Python 3.12+, PySide6 (giao diện) và FFmpeg 7+ (xử lý). Đặt `ffmpeg.exe`, `ffprobe.exe` trong `PATH` hoặc trong thư mục `bin\` cạnh `app.py`.

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

Hoặc bấm đúp `run.bat`: lần đầu tự tạo `.venv` và cài thư viện. Đặc tả chi tiết ở [SPEC.md](SPEC.md).

<details>
<summary><b>Kiểm thử</b></summary>

<br>

```bash
python -m pytest -q tests
```

Các script khác đều dùng thư mục dữ liệu riêng, không đụng dữ liệu thật. Nên chạy bằng cả Python hệ thống và `.venv\Scripts\python.exe`, vì hai bản PySide6 khác nhau có thể vẽ giao diện khác nhau.

| Lệnh | Việc |
|---|---|
| `python tests/render_check.py <thư_mục>` | Xuất thật 14 kịch bản rồi kiểm tra bằng ffprobe |
| `python tests/ui_smoke.py <thư_mục>` | Chạy khắp giao diện (không hiện cửa sổ), bắt lỗi ngầm |
| `python tests/clickable_check.py <thư_mục>` | Mọi nút / ô trên các trang và hộp thoại: đủ lớn, gõ được, không bị che, không bị cắt |
| `python tests/preview_check.py <thư_mục>` | Trình phát: đồng bộ hình / tiếng, tua, dừng, sửa dự án khi đang xem |
| `python tests/player_audit_check.py <thư_mục>` | Trình phát: không tiếng, hết video, bộ nhớ đệm, nhấp đúp |
| `python tests/keys_check.py <thư_mục>` | Phím Space / Ctrl+Space ở mọi chỗ |
| `python tests/sequence_check.py <thư_mục>` | Xếp lần lượt, fps giữ đủ khung, Ctrl+C / V / D |
| `python tests/batch_kinds_check.py <thư_mục>` · `batch_volume_check.py` | Xuất hàng loạt: 3 kiểu, độ dài, âm lượng, trình phát |
| `python tests/help_check.py <thư_mục>` · `input_check.py` | Trang Hướng dẫn · ô nhập giờ / phút / giây |
| `python tests/look_check.py <thư_mục>` | Màu chủ đạo, chuyển trang, màn hình chào |
| `python tests/make_help_images.py` · `make_screenshots.py` · `make_readme_icons.py` | Ảnh cho Hướng dẫn / README |
| `python tests/make_test_pack.py` · `make_samples.py` | Tạo lại media mẫu `Mau-Test/`, `samples/` |

</details>

<details>
<summary><b>Cấu trúc mã nguồn</b></summary>

<br>

```
app.py                  khởi động (màn hình chờ, chỉ mở 1 cửa sổ, ghi lỗi bất ngờ)
loopstation/core/       xử lý: lập kế hoạch phát, dựng khối video / âm thanh, xuất, hàng đợi, hàng loạt,
                        bộ máy xem trước (preview_engine: dựng khung hình thô, không mã hoá)
loopstation/ui/         giao diện PySide6 (các trang, Trình phát, Bảng trộn âm, hộp thoại);
                        theme.py = token màu + QSS, help_page.py + help_hub.py = Hướng dẫn
tests/                  kiểm thử + script kiểm tra / tạo ảnh / tạo mẫu
Mau-Test/, samples/     media mẫu do script tự tạo (đi kèm bộ cài)
packaging/              đóng gói app, giấy phép kèm theo bộ cài
docs/                   ảnh README, sổ tay nhân viên (So-tay-KT-Loop-Station.html)
SPEC.md                 đặc tả chi tiết
CHANGELOG.md            lịch sử phiên bản
```

</details>

## Giấy phép

Mã nguồn © Khánh Trà.

Ứng dụng dùng các thư viện sau, mỗi thư viện theo giấy phép riêng:

| Thành phần | Giấy phép |
|---|---|
| Qt / PySide6 | LGPL v3 |
| Chromium (Qt WebEngine) | BSD và giấy phép của các thành phần đi kèm |
| FFmpeg (bản dựng gyan.dev, chạy như chương trình riêng) | GPL v3, xem `bin\FFmpeg-LICENSE.txt` sau khi cài |
| numpy | BSD |

Văn bản đầy đủ của Qt và Chromium: [packaging/licenses](packaging/licenses).

<div align="center">

<img src="loopstation/ui/assets/logo-512.png" width="128" alt="Logo KT Loop Station">

# KT Loop Station

**Ghép và loop clip + nhạc thành video YouTube dài hàng giờ — tải video từ YouTube, TikTok, Douyin, Bilibili…, chia đoạn, xuất ảnh — xem trước ngay trong app, xuất nhanh bằng card đồ hoạ.**

<sub>By Khánh Trà · Ứng dụng Windows · Giao diện tiếng Việt · Bản mới nhất: <b>2.2.1</b></sub>

<br>

[![Phiên bản mới nhất](https://img.shields.io/github/v/release/trakhanh/Auto-Loop?label=phi%C3%AAn%20b%E1%BA%A3n&color=8b5cf6&style=flat-square)](https://github.com/trakhanh/Auto-Loop/releases/latest)
[![Lượt tải](https://img.shields.io/github/downloads/trakhanh/Auto-Loop/total?label=l%C6%B0%E1%BB%A3t%20t%E1%BA%A3i&color=3b82f6&style=flat-square)](https://github.com/trakhanh/Auto-Loop/releases)
![Windows 10 | 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=flat-square)
![Tiếng Việt](https://img.shields.io/badge/giao%20di%E1%BB%87n-Ti%E1%BA%BFng%20Vi%E1%BB%87t-da251d?style=flat-square)

<br>

<a href="https://github.com/trakhanh/Auto-Loop/releases/latest/download/KTLoopStation-Setup.exe">
  <img src="docs/download-button.svg" alt="Tải về KT Loop Station cho Windows" width="480">
</a>

<sub>Bấm nút để tải bộ cài · <a href="https://github.com/trakhanh/Auto-Loop/releases/latest/download/So-tay-KT-Loop-Station.html">Tải sổ tay hướng dẫn</a> · <a href="https://github.com/trakhanh/Auto-Loop/releases">Xem các phiên bản cũ</a></sub>

<br><br>

<img src="docs/screenshots/02-video.png" width="900" alt="Giao diện KT Loop Station: bảng clip bên trái, Trình phát bên phải, dòng thời gian ở đáy">

<sub>Bảng clip · <b>Trình phát</b>, các thẻ cài đặt ngay bên dưới · <b>dòng thời gian</b> ở đáy — bố cục giống CapCut / Premiere, tự cân theo màn hình</sub>

</div>

<br>

## Có gì mới ở 2.0

> **2.2.1** · Sửa lỗi <b>ô số mất chữ</b>: nháy đúp ô Tốc độ, Nối loop, Sang clip trong bảng clip (và ô Phát, Xuất hiện ở Xen kẽ clip nền) là thấy số đang gõ. Các ô giây, âm lượng, xuất ảnh rộng theo cỡ chữ, để chữ lớn không bị cắt.
>
> **2.2.0** · <b>Chuẩn hoá video</b> trước khi phát live: đưa cả thư mục video về cùng một chuẩn (4K AV1, H.265…), video đã đúng thì chép nguyên, xong app kiểm tra lại; chọn được thư mục trong ổ G: của Google Drive. <b>Đổi tốc độ</b> 0.5x–4x: từng clip trong Ghép video, hoặc hàng loạt cả thư mục ở Cắt & đổi tỉ lệ.
>
> **2.1.1** · Bản sửa lỗi, <b>giữ an toàn file của bạn</b>: hàng đợi không ghi đè video đã xuất (tự lưu tên khác và báo), không cho xuất đè clip / nhạc gốc, Ctrl+S không ghi nhầm dự án đang mở. Tải video: tải đoạn hoặc MP3 / M4A không đụng video đã tải, đăng nhập trong app dùng được ngay. Đổi tên và Lọc hình: giữ đúng thứ tự cảnh, không mất ghi chú, hoàn tác chắc hơn. Clip máy quay DV / HDV không còn bị bóp ngang.
>
> **2.1.0** · <b>Lọc hình</b> (giữ bản đẹp, loại bản xấu theo cảnh — như ChonHinh, phím in trên nút) và <b>Đổi tên hàng loạt</b> (thấy tên mới ngay khi gõ, không ghi đè, hoàn tác được) trong thanh bên → Công cụ nhanh. <b>Đổi tỉ lệ hàng loạt</b>: kéo 500 video vào là ra 500 bản 1:1 / 9:16 / 4:5. Giao diện gọn lại: Hàng đợi thành trang riêng, cài đặt Video nằm dưới trình phát, khung xuất gộp ở thẻ Khung hình.
>
> **2.0.4** · <b>Trộn nhiều bản từ cùng một bộ clip, không phải thêm lại</b>: thêm vào hàng đợi xong bấm <b>Trộn bản mới (giữ nguyên clip)</b> — chỉ đổi số mầm và tên — hoặc <b>Thêm nhiều bản trộn khác nhau</b> một lượt. <b>Ghim clip</b> khi trộn ngẫu nhiên (chuột phải → Ghim): clip luôn đứng đúng chỗ, ở đầu, cuối hay giữa. <b>Mỗi bản một clip mở đầu riêng</b>: đánh dấu các clip mở đầu, bản 1 mở đầu A, bản 2 mở đầu B… Thêm vào hàng đợi giờ <b>hỏi tên mục</b> (tên tự tăng: Tập 2, Bản trộn 3…), đổi tên ngay trong hàng đợi (F2).

> **2.0.3** · Sửa lỗi hiện hộp <b>“Có lỗi bất ngờ”</b> (Internal C++ object … QScrollBar already deleted) khi lăn chuột đúng lúc một vùng cuộn đóng lại / dựng lại: hiệu ứng cuộn mượt giờ tự dừng.

> **2.0.2** · <b>Nhạc chạy từ clip nào — gọn trong một dòng</b>: “♪ Nhạc chạy từ clip … tới … · bài đầu …” ngay trên dòng thời gian; chuột phải khối clip → <i>Nhạc bắt đầu từ clip này</i> / <i>Nhạc dừng ở hết clip này</i>, hoặc kéo mép dải nhạc (tự hít vào ranh giới clip). <b>Dòng thời gian kiểu Premiere</b>: Ctrl + lăn chuột để zoom, lăn / kéo để trượt, nút − / + / Vừa khung, vạch phát tự cuộn theo — kéo, rê hết khựng. <b>Card đồ hoạ NVIDIA + AMD</b>: Cắt video / Xuất ảnh / Tải video giải mã bằng card (NVIDIA CUDA, AMD / Intel D3D11), card không đọc được thì tự dùng CPU; card AMD từ chối nhiều đoạn cùng lúc thì cắt lần lượt, không mất đoạn nào. Tắt / bật ở Cài đặt.

> **2.0.1** · <b>Giao diện Sáng / Tối / Theo Windows</b> (Cài đặt → Giao diện hiển thị), đổi bộ màu <b>hoà dần</b> không giật. <b>Cắt video nhanh hơn</b> ở chế độ Chính xác: card NVIDIA giải mã bằng card + cắt 3 đoạn cùng lúc (nhanh gấp ~2 lần), máy không có card rời nhanh gấp ~8 lần. Tải video: ô <b>Chọn tất cả</b> hiện rõ khi chỉ chọn một phần.

### Tải video — dán link là xong

<p align="center"><img src="docs/screenshots/11-tai-video.png" width="900" alt="Trang Tải video: danh sách video có logo nền tảng, thanh tiến độ, nhóm kênh, cột Cài đặt tải"></p>

- **Mục riêng ngay dưới Bắt đầu.** Dán một hoặc nhiều link → app **tự đọc**: ảnh bìa, tên, kênh, thời lượng. Rê chuột vào dòng để xem ảnh bìa lớn, bấm đúp để mở video trên trình duyệt.
- **Nhiều nền tảng:** YouTube · TikTok · **Douyin** · Bilibili · X · Facebook · Instagram… (hơn 1.000 trang). Link **kênh / danh sách phát** hiện thành nhóm, tick sẵn 50 video đầu, có *Hiện thêm*.
- **Cài đặt tải** luôn ở cột phải: **MP4 · MKV gốc · MP3 · M4A**; chất lượng **Cao nhất · 1080p · 720p · 480p** (MP3: 320 / 192 / 128 kbps).
- **Luôn ra H.264**: trang chỉ có H.265 / AV1 (TikTok, Bilibili, YouTube 2K/4K) → tải xong app tự chuyển bằng card đồ hoạ, mở được Premiere, CapCut.
- **Lưu kèm** ảnh bìa (.jpg), tiêu đề + mô tả (.txt); phụ đề; tên file theo mẫu (có *Số thứ tự – Tiêu đề*); **chỉ tải đoạn** (chuột phải › Chỉ tải đoạn…); tải cùng lúc 2–3 video; giới hạn tốc độ.
- **Danh sách:** lọc theo tên / kênh, nền tảng, trạng thái · **Chọn tất cả** · **Chọn nhanh** (chưa tải, lỗi, đã tải) · **Xoá đã chọn**. Video đã có trong thư mục được bỏ qua, không tải trùng.
- **Đăng nhập trong app** (Bilibili, Facebook, Instagram, X…): đăng nhập tài khoản của bạn trong trình duyệt riêng của app để tải bản cao hơn (Bilibili 1080p cần đăng nhập) và video cần đăng nhập.
- **Douyin** tải qua trình duyệt riêng trong app; Douyin hỏi xác minh thì một cửa sổ hiện ra để bạn tự xác minh.
- Công cụ tải (yt-dlp) cài một lần khi mở trang lần đầu (~65 MB) và **tự cập nhật** mỗi ngày. Mất mạng giữa chừng thì tự tạm dừng, không biến cả danh sách thành lỗi.

> [!NOTE]
> Chỉ tải nội dung bạn có quyền dùng — tải video người khác để đăng lại có thể vi phạm điều khoản nền tảng và bị gậy bản quyền.

### Cắt video — chia đoạn &amp; xuất ảnh

<table>
<tr>
<td width="50%"><img src="docs/screenshots/13-cat-video.png"><p align="center"><sub><b>Chia đoạn</b> — số phần, mỗi đoạn dài, ngẫu nhiên A–B, theo mốc, theo khoảng; đổi tỉ lệ 9:16 / 1:1 (nền mờ, viền đen, cắt)</sub></p></td>
<td width="50%"><img src="docs/screenshots/14-xuat-anh.png"><p align="center"><sub><b>Xuất ảnh</b> — theo tổng số ảnh, mỗi N giây, mỗi N khung hình, theo chuyển động / đổi cảnh</sub></p></td>
</tr>
</table>

- Một video hay **hàng loạt** (kéo thả cả thư mục), mỗi video một thư mục riêng; dòng **Dự kiến** cho biết sẽ ra bao nhiêu đoạn / ảnh trước khi chạy.
- Chế độ **Chính xác** hoặc **Nhanh** (không mã hoá lại), có tiến độ, nút **Dừng** và nhật ký từng video.

<details>
<summary><b>Các bản trước</b> (1.9 · 1.8)</summary>

<br>

## Có gì mới ở 1.9

> **1.9.6** · <b>Nhạc theo clip</b>: cột <b>Nhạc</b> trong bảng clip — <i>Tiếp tục</i> · <i>Không nhạc</i> · <i>Bắt đầu bằng bài X</i> (ví dụ bài 1 vào clip 5); trang Nhạc có <b>Nhạc vào lúc</b> (mốc bất kỳ của video) và <b>Đoạn nghe</b> từng bài (bỏ đầu / bỏ cuối bài). <b>Dòng thời gian kéo thả được</b>: kéo khối clip / bài nhạc để đổi thứ tự, kéo mép đoạn nhạc, chuột phải khối clip để bật / tắt nhạc. File mới thêm vào bảng <b>không tự tick</b>, có ô <b>Chọn tất cả</b>. Giao diện gọn hơn (nút <b>Xếp clip ▾</b>, ít chữ lặp). Đo chỗ nối khi lặp, đề xuất hoà / bản <b>xuôi–ngược</b>.

> **1.9.5** · Bảng <b>Các clip khác fps</b> có thêm dòng <b>Đề xuất</b> nói rõ cái giá của từng lựa chọn: muốn giữ fps cao (vd content 30 fps) thì <b>buộc phải nâng tất cả clip còn lại</b> lên fps đó — app lặp khung, không clip nào mất khung nhưng loop cũng không mượt hơn; giữ nguyên clip fps thấp thì clip fps cao bị hạ xuống, mất bớt khung.

> **1.9.4** · <b>Clip khác fps — bạn chọn clip giữ nguyên</b>: content 30 fps xen loop 24 fps (hay clip nào khác fps) thì trang Xuất hiện bảng từng clip — fps, số lần phát, khi xuất ra sao (giữ nguyên / lặp khung, không mất khung / bỏ bớt khung). Chọn clip cần giữ nguyên, video xuất theo fps của clip đó; app đề xuất clip fps cao nhất (không clip nào mất khung). Trước đây app tự xuất theo loop 24 fps làm content 30 fps mất 1/5 số khung. Mẫu bảng nhận đủ 3 kiểu tên Content (<code>33_1_Content</code>, <code>33_Content</code> một lần đầu tập, <code>Content.mp4</code>) và tên có đuôi; bản tự lưu trùng tên mẫu có sẵn có nút <b>Khôi phục mẫu gốc</b>.

> **1.9.3** · <b>Tối ưu hiệu năng & bộ nhớ toàn diện</b>: tạo ảnh thu nhỏ nhanh hơn ~1,7 lần và giảm hơn 60% độ khựng giao diện khi thêm nhiều clip; mã hoá video từ ảnh tĩnh nhanh hơn ~14 lần; đo độ to (LUFS) và lọc tạp âm nhiều file chạy song song; playlist dài hàng giờ (> 32 lượt bài) tự tiền mã hoá và nối bằng <code>.ffconcat</code> không còn mở hàng trăm đầu vào FFmpeg cùng lúc; mở app nhanh hơn (dựng trang Hướng dẫn khi cần), dọn triệt để bộ nhớ hộp thoại con và thu gọn dung lượng bộ cài.

> **1.9.2** · <b>Lọc tạp âm như Premiere</b> (Essential Sound → Reduce Noise): bỏ <b>gió, ù nền, tiếng xì</b> trong tiếng gốc clip, giữ tiếng bước chân, nước, lửa. Ba mức Nhẹ · <b>Vừa — giống mẫu Premiere</b> · Mạnh. Bật ở trang Video (thẻ <b>Lọc tạp âm tiếng gốc</b>) hoặc Bảng trộn âm, nghe thử ngay, lưu được vào hồ sơ kênh. Lọc riêng file: trang Bắt đầu / thanh bên → <b>Lọc tạp âm…</b> — nhiều video một lần, mỗi file ra bản <code>_DeNoise</code> cạnh file gốc, hình giữ nguyên.

> **1.9.1** · Mẫu bảng <b>Loop A ×57 kẹp Loop B</b> mở đầu mỗi tình huống bằng <b>STT_Content ×1</b> (<code>33_1_Content.mp4</code>…, chỉ khi có file), rồi mới tới LOOP AB và các loop. Tình huống không có file Content thì giữ nguyên như trước.

> **1.9.0** · <b>Lưu thẳng vào Google Drive / OneDrive an toàn</b>: thư mục lưu nằm trên Drive (ổ G:, <i>My Drive</i>, <i>Shared drives</i>…) thì trang Xuất hiện dòng nhắc, app xuất ra máy trước rồi tự chép lên khi xong — Drive chỉ tải lên file đã hoàn chỉnh, không còn lỗi ở bước cuối. Chép lên không được (mất mạng…) thì video vẫn còn trong thư mục <code>Videos</code>. Chỗ trống được tính theo ổ máy (ổ G: báo dung lượng tài khoản Drive, không phải chỗ trống thật). Tuỳ mỗi người: tắt / bật ở <b>Cài đặt → Tuỳ chọn xuất video</b> (mặc định bật). File nguồn nằm trên Drive: nhật ký nhắc bật <i>Có sẵn khi không có mạng</i>.

## Có gì mới ở 1.8

> **1.8.10** · File nhạc / tiếng gốc <b>hỏng nặng</b> (cả một vùng dữ liệu rác — hay gặp ở file trên Google Drive chưa tải hết về máy) không còn làm dừng lượt xuất với lỗi <i>“invalid band type”</i> / <i>“Invalid data found”</i>: bản sạch giải mã từng đoạn, chỗ hỏng thành vài giây im lặng, bài giữ đúng độ dài; bước đo âm lượng dùng bản sạch và không bao giờ làm dừng lượt xuất. Bản sạch của file hỏng nhẹ cũng giữ đúng độ dài (trước đây có thể ngắn hơn bài gốc, nhạc phía sau bị dồn sớm).

> **1.8.9** · Bản sửa lỗi sau đợt rà soát toàn bộ app. Clip cắt sẵn bằng LosslessCut / <code>-c copy</code> không còn đứng hình ~1,5 giây mỗi vòng lặp. Mất điện giữa chừng: dự án luôn gắn đúng file (trước đây Ctrl+S có thể ghi đè nhầm dự án khác), hàng đợi chạy tiếp đúng nhóm video đang chạy và nhớ cả <b>Tắt máy khi xong</b>; tắt máy Windows bình thường không còn bị báo “tắt đột ngột”. Bản lưu cũ giữ lâu hơn: mỗi giờ một bản (24 giờ), mỗi ngày một bản (7 ngày). Thả thêm file lúc đang đọc không còn mất đợt trước; <kbd>Ctrl</kbd>+<kbd>Z</kbd> dùng được ở mọi chỗ trên trang Video; <b>Xoá tất cả</b> playlist có hỏi lại. File nhạc hỏng: chỉ thay đúng bài hỏng; bộ nhớ đệm đặt ở ổ khác được dọn đúng ổ; hồ sơ kênh giữ tiếng nền có sẵn; một lỗi card NVIDIA không còn làm cả hàng đợi chạy chậm.

> **1.8.8** · <b>Mất điện cũng không mất việc</b>: sửa gì app cũng tự lưu sau ~3 giây và giữ 5 bản lưu gần nhất (<b>Bản lưu trước…</b>). App bị tắt ngang thì mở lại báo đã khôi phục dự án; hàng đợi đang chạy dở thì hỏi <b>Chạy tiếp</b>, để yên 60 giây là tự chạy. Sửa tận gốc lỗi <i>“Pulse data corrupt”</i> vẫn còn ở 1.8.7: file nhạc có 2 luồng âm thanh (luồng hỏng không phải luồng đầu) giờ được phát hiện; tiếng nền hỏng cũng được thay bản sạch; file nào lọt bước kiểm tra mà làm lỗi lượt ghép thì app tự dùng bản sạch rồi ghép lại.

> **1.8.7** · Sửa lỗi xuất dừng giữa chừng với <i>“Pulse data corrupt”</i> / <i>“Invalid data found”</i> (mã 3199971767): file nhạc có đoạn bị hỏng giờ được app tự phát hiện và thay bằng bản sạch (bỏ đoạn hỏng) khi ghép, xuất Chỉ nhạc và Nghe thử. Hộp <b>Đoạn lấy</b> có <b>Phóng to so sánh đầu / cuối</b> (cạnh nhau · nhấp nháy · chỗ khác nhau, kèm điểm Giống nhau %) để kiểm tra chỗ nối loop.
>
> **1.8.6** · <b>Hồ sơ kênh</b> (nút <i>Kênh</i> trên cùng): mỗi kênh một bộ intro / outro, logo & màu, thư mục nhạc, tiếng nền, âm lượng, mẫu bảng, nơi lưu, chất lượng — chọn kênh là áp cả bộ. <b>Gửi mẫu & hồ sơ cho máy khác</b> bằng file <code>.ktls</code> (Xuất / Nhập ở Thư viện mẫu và Hồ sơ kênh). <b>Hàng đợi</b> báo giờ xong ("xong khoảng 23:40"), <b>Tạm dừng sau video này</b> / chạy tiếp, thông báo Windows khi xong. <b>Bộ nhớ đệm</b> chuyển được sang ổ khác, ổ sắp đầy thì app cảnh báo. Card đồ hoạ đời cũ từ chối nhiều phiên thì app tự giảm phiên, vẫn xuất bằng card (không rơi về CPU).
>
> **1.8.5** · <b>Xuất nhanh hơn ~3 lần</b> khi ghép nhiều clip (45 clip 2K, card NVIDIA: 229 s → 74 s): chuẩn hoá 3 clip cùng lúc trên card, chế độ mã hoá nhanh cho mức Cao, bước cuối không ghi lại cả file. <b>Trộn ngẫu nhiên</b> hiện ngay thứ tự sẽ xuất (cửa sổ <i>Xem đủ thứ tự</i> có ảnh từng clip), có Trộn lại / Dùng thứ tự này. Lăn chuột không còn làm đổi ô số / dropdown / thanh âm lượng; thanh tiêu đề mọi cửa sổ cùng màu theme; chữ không còn bị cắt ở cột hẹp / chữ to. <b>Ít bước hơn</b>: thả file (hoặc cả thư mục) vào trang Video là app tự nhận tập, <b>tự áp mẫu dùng lần trước</b>, hiện dải <b>Sẵn sàng</b> (tập, độ dài, intro / outro, nhạc, tiếng gốc, tên file) kèm nút <b>Thêm vào hàng đợi</b>; thả cả mùa thì một câu hỏi là đưa hết các tập vào hàng đợi. <b>Âm thanh</b>: tiếng gốc được tự cân về cùng mức với nhạc (trước đây nhỏ hơn ~11 dB), chọn Giữ / Chỉ / Tắt tiếng gốc ngay ở Bảng trộn âm, nút chọn nhanh Nhạc là chính · Cân bằng · Tiếng gốc là chính. <b>Hàng đợi dễ dùng hơn</b>: thêm xong app báo đã thêm gì, lưu ở đâu và hỏi <b>Làm video tiếp theo</b> (bảng trống, giữ cài đặt) hay <b>Chạy hàng đợi</b>; tên file tự gợi ý <b>Tập 33</b>; mỗi dòng hàng đợi ghi rõ nội dung (tập, tình huống, số dòng, độ dài), bấm vào xem chi tiết, <b>Sửa mục này</b> rồi <b>Cập nhật</b> đúng mục đó; lỡ thêm trùng thì app hỏi lại. Mẫu <b>Loop A ×57 kẹp Loop B</b> có dòng <b>LOOP AB ×1</b> ở đầu mỗi tình huống, <b>chỉ dùng khi có file</b>: thư mục có <code>33_2_LOOP AB.mp4</code> thì tình huống 2 mở đầu bằng AB, các tình huống khác giữ nguyên. Trình <b>Tạo mẫu mới…</b> có cột <b>Chỉ khi có file</b>, ghi rõ 2 kiểu tên và cho xem ví dụ theo <code>33_1_LOOP A</code> hoặc <code>5_loopA</code>. File có vai mẫu chưa có (ví dụ <code>34_5_LOOP C</code>) được báo tên thay vì bị bỏ âm thầm.
>
> **1.8.4** · Nhận thêm tên kiểu <b>Tập_STT_Vai</b>: <code>33_4_LOOP A.mp4</code> = tập 33, tình huống 4, vai loopA (<code>LOOP A</code> = <code>Loop_A</code> = <code>loopA</code>). <b>Mỗi tập ra một video riêng</b>: Xuất hàng loạt tự tách thư mục có <code>33_…</code>, <code>34_…</code> thành <b>Tập 33</b>, <b>Tập 34</b> (chọn thẳng thư mục chứa file cũng được); hộp Mẫu bảng clip có ô <b>Tập</b> để chọn. Thiếu file thì app ghi rõ, ví dụ <i>Thiếu 33_7_LOOP B</i>.
>
> **1.8.3** · Mẫu bảng <b>Loop A ×57 kẹp Loop B</b> (<code>STT_loopB ×1 → STT_loopA ×57 → STT_loopB ×1 → STT_loopA ×1</code>) giờ <b>có sẵn trong app</b>: cài trên máy nào cũng có, không cần lưu lại. Thư viện mẫu có 7 mẫu dựng sẵn. Muốn đổi mẫu có sẵn thì bấm <b>Sửa</b> — app tạo bản của bạn, mẫu gốc vẫn còn. Mẫu tự lưu vẫn chỉ nằm trên máy đã lưu.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/icons/queue.png" width="36"><br>
<b>1.8.2 · Thư viện mẫu xếp clip</b><br>
Nút <b>Thư viện mẫu…</b> ở trang Video liệt kê các mẫu có sẵn và các mẫu bạn tạo, mỗi mẫu có <b>dải màu ví dụ kết quả</b> (tính thật trên bộ file ví dụ) và tổng thời lượng. <b>Tạo mẫu mới…</b>: tự gõ từng dòng — vai (loopA), số lần phát (57 · 10p · 50-80), nối loop.
</td>
<td width="50%" valign="top">
<img src="docs/icons/repeat.png" width="36"><br>
<b>1.8.2 · Mẫu bảng clip theo tên STT_loopA / STT_loopB</b><br>
Lưu cả bảng (ví dụ <code>5_loopB ×1 → 5_loopA ×57 → 5_loopB ×1 → 5_loopA ×1</code>) thành mẫu, áp cho video khác (<code>6_loopA</code>, <code>6_loopB</code>…). Thư mục có <code>1_… → 10_…</code> thì <b>10 tình huống nối thành một video</b>. Dùng được ở Xuất hàng loạt. Ô Intro / Outro ghi <b>· MẪU</b> và app hỏi trước khi xuất nếu lỡ để intro mẫu.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/icons/palette.png" width="36"><br>
<b>1.8.1 · Sửa màu clip HDR bị lệch</b><br>
Clip quay HDR (iPhone bật mặc định, điện thoại quay HDR10, hoặc chỉnh trên CapCut / VN rồi xuất HDR) trước đây ghép ra bị <b>xỉn, tối hẳn</b>. Giờ app tự nhận ra (cột thông tin ghi <b>HDR</b>) và chuyển sang màu thường khi xem trước, khi xuất và ở ảnh thu nhỏ. Clip thường (kể cả clip AI không ghi hệ màu) vẫn giữ đúng màu như trước: đo lệch dưới 1/255.
</td>
<td width="50%" valign="top">
<img src="docs/icons/clock.png" width="36"><br>
<b>1.8.1 · Gợi ý độ phân giải / fps theo clip gốc</b><br>
Đổi độ phân giải / fps là làm lại từng khung hình: phóng to <b>không nét hơn</b> (chỉ nặng file), tăng fps <b>không mượt hơn</b> (chỉ lặp khung). Ngay dưới ô <b>Độ phân giải</b> app ghi so với clip gốc; lệch thì bấm <b>Theo clip gốc</b>.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/icons/download.png" width="36"><br>
<b>Cập nhật ngay trong app</b><br>
App tự kiểm tra bản mới khi mở. Có bản mới thì thanh bên hiện nút <b>Có bản mới</b> → <b>Tải &amp; cài đặt</b>: app tải bộ cài, kiểm tra mã <b>SHA-256</b>, tự đóng để cài đè rồi <b>tự mở lại</b>. Dự án, hàng đợi, cài đặt giữ nguyên. Kiểm tra tay ở <b>Cài đặt → Giới thiệu → Kiểm tra cập nhật</b>.
</td>
<td width="50%" valign="top">
<img src="docs/icons/sliders.png" width="36"><br>
<b>Chỉnh bitrate hình</b><br>
Trang <b>Xuất</b> có hàng <b>Bitrate hình</b>: chọn <i>Tự đặt bitrate</i> rồi gõ số Mbps. Dòng gợi ý ghi sẵn số hợp với độ phân giải đang xuất (ví dụ 2K: 16 Mbps theo YouTube · 10 vẫn đẹp · 6 nhẹ nhất) và ước tính số GB mỗi giờ video — file 2K hết nặng.
</td>
</tr>
</table>

<p align="center"><img src="docs/screenshots/10-thu-vien-mau.png" width="820" alt="Thư viện mẫu xếp clip: mẫu có sẵn và mẫu của bạn, mỗi mẫu có dải màu ví dụ kết quả"></p>
<p align="center"><sub><b>Thư viện mẫu</b> — mỗi mẫu có ví dụ kết quả thật; mẫu của bạn sửa / xoá được, dùng được ở Xuất hàng loạt</sub></p>

<p align="center"><img src="docs/screenshots/04-xuat.png" width="820" alt="Trang Xuất với hàng Bitrate hình và gợi ý độ phân giải theo clip gốc"></p>
<p align="center"><sub><b>Trang Xuất</b> — Bitrate hình (mỗi 1 Mbps ≈ 450 MB cho mỗi giờ video). Ảnh của bản cũ: từ 2.1 tỉ lệ và cỡ khung chọn ở <b>Video › Khung hình</b></sub></p>

</details>

<br>

## Làm được gì

<table>
<tr>
<td width="33%" valign="top">
<img src="docs/icons/film.png" width="36"><br>
<b>Loop clip thành video dài</b><br>
Mỗi clip phát <code>70</code> lần, ngẫu nhiên <code>50-80</code>, hoặc cho đủ <code>10p</code>. Video dài đúng số giờ đặt ở 3 ô giờ · phút · giây. Cắt đoạn, hoà hình, Intro / Outro.
</td>
<td width="33%" valign="top">
<img src="docs/icons/repeat.png" width="36"><br>
<b>Tự xếp clip theo tên file</b><br>
<b>Xen kẽ clip nền</b>: <code>loop_…</code> là clip nền, <code>2_…</code>, <code>3_…</code> là cảnh → <i>nền → cảnh → nền…</i>. <b>Xếp lần lượt</b>: <i>Content → Loop1 ×60 → Loop2 ×60 …</i>
</td>
<td width="33%" valign="top">
<img src="docs/icons/music.png" width="36"><br>
<b>Nhạc tự lặp theo video</b><br>
Playlist lặp đủ độ dài, chuẩn hoá -14 LUFS, hoà tiếng giữa bài, ghim bài. Hoặc xuất riêng file nhạc dài, nhiều bản khác thứ tự.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/icons/play.png" width="36"><br>
<b>Xem trước ngay trong app</b><br>
Trình phát cho xem đúng như bản xuất — hình, nhạc, tiếng nền, hoà hình, màu &amp; logo — không phải xuất file. <kbd>Space</kbd> phát / dừng, kéo vạch dòng thời gian để tua.
</td>
<td valign="top">
<img src="docs/icons/waves.png" width="36"><br>
<b>Tiếng nền &amp; Bảng trộn âm</b><br>
Mưa, sóng biển, gió, lửa củi, white / pink / brown noise có sẵn, lặp liền mạch. Chỉnh to / nhỏ nhạc, tiếng gốc, từng lớp nền — nghe đổi ngay. Làm được cả file ASMR 8 giờ.
</td>
<td valign="top">
<img src="docs/icons/zap.png" width="36"><br>
<b>Xuất nhanh bằng card đồ hoạ</b><br>
NVIDIA / Intel / AMD (không có card thì dùng CPU). Video 10 giờ chỉ vài phút. Dự đoán dung lượng trước khi xuất, chỉnh được bitrate (Mbps) hoặc số GB tối đa.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/icons/queue.png" width="36"><br>
<b>Hàng đợi qua đêm</b><br>
Xếp nhiều video rồi để máy xuất lần lượt; máy không tự ngủ, có thể tự tắt máy khi xong.
</td>
<td valign="top">
<img src="docs/icons/folder.png" width="36"><br>
<b>Xuất hàng loạt theo thư mục</b><br>
Mỗi thư mục con thành một video / file nhạc; 3 kiểu xuất, chỉnh riêng thứ tự clip / âm lượng từng video, xem từng video ngay trong hộp thoại.
</td>
<td valign="top">
<img src="docs/icons/file_plus.png" width="36"><br>
<b>File kèm cho YouTube &amp; editor</b><br>
Tracklist (dán làm Chapters), mốc thời gian đoạn LOOP / THƯỜNG (<code>.txt .csv .srt</code>, marker DaVinci <code>.edl</code>).
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/icons/download.png" width="36"><br>
<b>Tải video nhiều nền tảng</b><br>
YouTube, TikTok, Douyin, Bilibili, X, Facebook, Instagram… — dán link, xem trước, tải MP4 / MP3, cả kênh một lần; tự chuyển H.264 để dựng ngay.
</td>
<td valign="top">
<img src="docs/icons/scissors.png" width="36"><br>
<b>Chia video thành nhiều đoạn</b><br>
Chia đều, theo độ dài, ngẫu nhiên, theo mốc / khoảng A–B; đổi sang 9:16 nền mờ cho TikTok / Shorts; một file hay hàng loạt.
</td>
<td valign="top">
<img src="docs/icons/image.png" width="36"><br>
<b>Xuất ảnh từ video</b><br>
Lấy ảnh theo số ảnh, mỗi N giây, mỗi N khung hình hoặc mỗi lần đổi cảnh — làm thumbnail, ảnh tham khảo.
</td>
</tr>
</table>

<br>

## Cài đặt trong 3 bước

<table>
<tr>
<td width="33%" valign="top" align="center">
<h1>①</h1>
<b>Bấm nút “Tải về cho Windows”</b><br>
<sub>Trình duyệt tải file <code>KTLoopStation-Setup.exe</code> (~290 MB).</sub>
</td>
<td width="33%" valign="top" align="center">
<h1>②</h1>
<b>Mở file vừa tải</b><br>
<sub>Nếu hiện khung xanh <i>“Windows protected your PC”</i>: bấm <b>More info</b> → <b>Run anyway</b>.</sub>
</td>
<td width="33%" valign="top" align="center">
<h1>③</h1>
<b>Next → Install → Finish</b><br>
<sub>Mở app bằng biểu tượng <b>KT Loop Station</b> trên màn hình hoặc menu Start.</sub>
</td>
</tr>
</table>

> [!TIP]
> Không cần mật khẩu quản trị, không cần cài thêm gì (đã kèm sẵn FFmpeg). Lần đầu mở app có **màn hình chào** 3 bước; màn hình **Bắt đầu** có nút **Thử: Loop 70 lần** / **Thử: 3 tiếng** — dự án có sẵn clip, nhạc, tiếng nền để bấm Phát thử ngay.

<details>
<summary><b>Thông tin thêm</b> (yêu cầu máy, cập nhật, gỡ cài đặt, dữ liệu lưu ở đâu)</summary>

<br>

- Windows 10 / 11 64-bit. Cài vào tài khoản đang dùng, **không cần quyền quản trị**.
- Card đồ hoạ NVIDIA / Intel / AMD giúp xuất nhanh hơn nhiều; không có card thì app tự dùng CPU.
- Cảnh báo *“Windows protected your PC”* xuất hiện vì bộ cài chưa ký số — bấm **More info → Run anyway** để cài.
- **Lên bản mới**: từ bản 1.8, bấm nút **Có bản mới** ở thanh bên (hoặc **Cài đặt → Giới thiệu → Kiểm tra cập nhật**) — app tự tải, cài đè và mở lại. Bản cũ hơn: tải bộ cài mới, cài đè lên bản cũ. Dự án, hàng đợi, cài đặt luôn được giữ nguyên.
- Gỡ cài đặt: *Settings → Apps → KT Loop Station → Uninstall*.
- Dự án tự lưu, hàng đợi, bộ nhớ đệm nằm ở `%LOCALAPPDATA%\KTLoopStation` (Cài đặt → *Mở thư mục dữ liệu*).

</details>

<br>

## Dùng thế nào

| | Bước | Làm gì |
|:-:|---|---|
| **1** | **Video** | Kéo thả clip hoặc cả thư mục vào bảng, đặt **số lần phát**; cần nhanh / chậm thì bôi đen dòng → **Tốc độ** (0.5x–4x). Có clip `loop…` thì bấm **Xếp clip ▾ › Xen kẽ clip nền…**; có nhiều clip Loop1, Loop2… thì **Xếp clip ▾ › Xếp lần lượt từng loop…**. Cài đặt nằm dưới trình phát: thẻ **Độ dài** (thứ tự, Intro / Outro), **Khung hình** (tỉ lệ 16:9 · 9:16 · 1:1 · 4:5, cỡ), **Tiếng**, **Màu &amp; Logo**. |
| **2** | **Nhạc &amp; Nền** | Kéo thả bài nhạc — nhạc tự lặp theo độ dài video. Thêm tiếng mưa, chỉnh **Bảng trộn âm** (có nghe thử). |
| **3** | **Xuất** | Bấm Phát ở **Trình phát** để xem thử, rồi chọn thư mục lưu → **Bắt đầu xuất**, hoặc **Thêm vào hàng đợi** để xuất nhiều video liền nhau. |

**Hàng đợi** (thanh bên): **Thêm vào hàng đợi** ở trang Video / Xuất, đặt tên, làm video tiếp theo; đủ rồi thì mở trang **Hàng đợi** → **Chạy hàng đợi**, máy xuất lần lượt. Sửa, đổi tên, đổi thứ tự từng mục ngay trên trang. File cùng tên đã có sẵn thì app lưu tên khác và báo, không ghi đè.

Các công cụ dưới đây nằm ở thanh bên → **Công cụ nhanh**, không cần mở dự án:

**Tải video**: dán link → app tự đọc → tick video muốn lấy → **Tải N video**. Lần đầu bấm **Cài công cụ tải**. Cần bản cao hơn / video cần đăng nhập: **Đăng nhập…** ở cột Cài đặt tải.

**Cắt & đổi tỉ lệ**: thêm video (hoặc cả thư mục) → chọn thẻ **Chia đoạn**, **Đổi tỉ lệ**, **Đổi tốc độ** hoặc **Xuất ảnh** → chọn cách làm → bấm nút chạy (**Bắt đầu chia** / **Đổi tỉ lệ N video** / **Đổi tốc độ N video** / **Bắt đầu xuất ảnh**). Đổi tốc độ: 0.5x–4x, giữ tiếng không đổi giọng hoặc tắt tiếng, file gốc giữ nguyên.

**Lọc hình**: mở thư mục render có nhiều bản của từng cảnh (`1_TakeA`, `1_TakeB`…) → phím <kbd>1</kbd> / <kbd>2</kbd> giữ bản đẹp, bản xấu vào thư mục rác, <kbd>Ctrl</kbd>+<kbd>Z</kbd> lấy lại. **Dọn rác tạm** đưa rác vào Thùng rác Windows; ổ không có Thùng rác (USB, ổ mạng) thì app không dọn, để khỏi xoá hẳn file.

**Đổi tên hàng loạt**: thêm thư mục → chọn đánh số theo cảnh hoặc mỗi file một số → xem cột **Tên mới** → **Đổi tên N file**. Không ghi đè, hoàn tác được cả sau khi tắt app.

Lọc hình và Đổi tên hàng loạt chỉ nhận file `mp4, mov, avi, mkv, wmv, jpg, jpeg, png`.

**Chuẩn hoá video** (trước khi phát live): chọn **Thư mục nguồn** và **Thư mục nhận** → chọn chuẩn (mặc định `AV1_4K_ECO`: 4K AV1, 30 hình/giây, 8 Mbps) → **Bắt đầu**. Video đúng chuẩn thì chép nguyên, sai chỗ nào chỉ làm lại chỗ đó; làm xong app kiểm tra lại rồi mới đưa vào thư mục nhận. Tệp gốc không bị sửa, chạy lại thì bỏ qua video đã làm. Máy không có card nén được AV1 (NVIDIA từ RTX 40, Intel Arc) phải dùng CPU, khoảng 2,5–3,5 giờ cho mỗi giờ video 4K; cần nhanh thì chọn `HEVC_4K_ECO`.

Máy đã cài Google Drive cho máy tính thì chọn thẳng thư mục trong ổ `G:` làm nguồn hoặc nơi nhận, không phải đăng nhập trong app: app chép video về máy xử lý, xong chép lên, Google Drive tự tải lên mạng. Đợi Google Drive báo tải xong rồi mới tắt máy.

Chọn **kiểu xuất** ở thanh trên cùng: **Video có nhạc** (`.mp4`) · **Chỉ video** (`.mp4`, giữ tiếng gốc clip / thêm tiếng nền) · **Chỉ nhạc** (`.mp3 .m4a .flac .wav`). Thanh bước dưới thanh trên cùng luôn nói việc cần làm tiếp; hướng dẫn có ảnh minh hoạ từng bước nằm ngay trong app: **Hướng dẫn** ở thanh bên hoặc phím <kbd>F1</kbd>.

<p align="center"><img src="docs/screenshots/09-huong-dan-chu-de.png" width="760" alt="Một chủ đề trong Hướng dẫn: thanh tiêu đề, nút mở đúng chỗ trong app, ảnh đánh số"></p>
<p align="center"><sub>Mỗi chủ đề: ảnh chụp đánh số ①②③, ví dụ gõ sẵn, nút <b>Mở …</b> đưa thẳng tới chỗ làm, chuyển <b>Trước / Tiếp</b> ở cuối</sub></p>

<details>
<summary><b>Phím tắt hay dùng</b></summary>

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

> [!TIP]
> Cần tài liệu đầy đủ để gửi hoặc in cho nhân viên? Tải **[Sổ tay KT Loop Station](https://github.com/trakhanh/Auto-Loop/releases/latest/download/So-tay-KT-Loop-Station.html)** — một file, mở bằng trình duyệt (Chrome / Edge), có ảnh chụp đánh số: cài đặt, trình phát, làm video loop có nhạc, xếp lần lượt, chỉ nhạc, xuất hàng loạt, từ ngữ trong app, xử lý sự cố. Muốn in hoặc lưu PDF: mở file rồi bấm `Ctrl+P`.

<br>

## Ảnh màn hình

<table>
<tr>
<td width="50%"><img src="docs/screenshots/01-bat-dau.png"><p align="center"><sub><b>Màn hình Bắt đầu</b> — kiểu sản phẩm, Tải video · Cắt video, công cụ khác</sub></p></td>
<td width="50%"><img src="docs/screenshots/03-nhac-bang-tron-am.png"><p align="center"><sub><b>Trang Nhạc</b> — playlist, Bảng trộn âm, tiếng nền</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/12-tai-video-trong.png"><p align="center"><sub><b>Tải video</b> — dán link, 3 bước, các nền tảng hỗ trợ</sub></p></td>
<td><img src="docs/screenshots/02-video.png"><p align="center"><sub><b>Trang Video</b> — bảng clip, Trình phát, dòng thời gian</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/08-huong-dan.png"><p align="center"><sub><b>Hướng dẫn (F1)</b> — Tổng quan: có gì mới, 3 bước, mọi chủ đề</sub></p></td>
<td><img src="docs/screenshots/07-cai-dat.png"><p align="center"><sub><b>Cài đặt</b> — 2 cột: giao diện &amp; tuỳ chọn · phần cứng &amp; card đồ hoạ</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/05-hang-loat.png"><p align="center"><sub><b>Xuất hàng loạt</b> — 3 kiểu xuất, mỗi thư mục con một video, trình phát nhúng</sub></p></td>
<td><img src="docs/screenshots/00-chao-mung.png"><p align="center"><sub><b>Màn hình chào</b> — lần đầu mở app</sub></p></td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/screenshots/06-xep-lan-luot.png" width="480"><p align="center"><sub><b>Xếp lần lượt</b> — Content → Loop1 ×60 → Loop2 ×60 → …</sub></p></td>
</tr>
</table>

<details>
<summary><b>Các bản trước</b> (1.7 · 1.6 · 1.5)</summary>

<br>

- **1.7** — giao diện mới gọn và phẳng, bố cục tự cân (không còn ô bị cắt mép, Cài đặt chia 2 cột), Hướng dẫn (F1) có trang Tổng quan, đọc file chạy nền, sửa ô giờ / phút / giây không gõ được.
- **1.6** — chọn được màu chủ đạo, màn hình chào lần đầu, bảng quy chuẩn khoảng cách / cỡ chữ dùng chung mọi trang.
- **1.5** — Trình phát ngay trong app (xem thử không phải xuất), bố cục kiểu CapCut / Premiere, **Xếp lần lượt** (Content → Loop1 ×60 → …), Xuất hàng loạt có 3 kiểu xuất và trình phát nhúng, chung một bộ từ ngữ ở mọi trang, <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>V</kbd> / <kbd>D</kbd> cho bảng clip và playlist.

Ghi chú đầy đủ từng bản ở trang [Releases](https://github.com/trakhanh/Auto-Loop/releases).

</details>

<br>

<details>
<summary><b>Dành cho người phát triển</b> (chạy từ mã nguồn, kiểm thử, cấu trúc)</summary>

### Chạy từ mã nguồn

Cần **Python 3.12+** và **FFmpeg 7+** (đặt `ffmpeg.exe`, `ffprobe.exe` trong `PATH` hoặc trong thư mục `bin\` cạnh `app.py`).

Bấm đúp `run.bat` (lần đầu tự tạo `.venv` và cài PySide6), hoặc:

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

### Kiểm thử

```bash
python -m pytest -q tests
```

Các script khác (đều dùng thư mục dữ liệu riêng, không đụng dữ liệu thật). Nên chạy bằng cả Python hệ thống và `.venv\Scripts\python.exe` — hai bản PySide6 khác nhau có thể vẽ giao diện khác nhau (ví dụ PySide6 6.12 từng làm hỏng ô giờ / phút / giây).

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

### Cấu trúc

```
app.py                  khởi động (màn hình chờ, chỉ mở 1 cửa sổ, ghi lỗi bất ngờ)
loopstation/core/       xử lý: lập kế hoạch phát, dựng khối video / âm thanh, xuất, hàng đợi, hàng loạt,
                        bộ máy xem trước (preview_engine: dựng khung hình thô, không mã hoá)
loopstation/ui/         giao diện PySide6 (các trang, Trình phát, Bảng trộn âm, hộp thoại);
                        theme.py = token màu + QSS, help_page.py + help_hub.py = Hướng dẫn
tests/                  kiểm thử + script kiểm tra / tạo ảnh / tạo mẫu
Mau-Test/, samples/     media mẫu do script tự tạo (đi kèm bộ cài)
docs/                   ảnh README, sổ tay nhân viên (So-tay-KT-Loop-Station.html)
SPEC.md                 đặc tả chi tiết
```

</details>

<br>

<div align="center">
<sub>Mã nguồn © Khánh Trà · Bộ cài kèm <b>FFmpeg</b> (bản dựng gyan.dev, giấy phép GPL v3 — xem <code>bin\FFmpeg-LICENSE.txt</code> sau khi cài)</sub>
</div>

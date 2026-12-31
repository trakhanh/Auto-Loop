# Lịch sử phiên bản

Mọi thay đổi đáng chú ý của KT Loop Station. Bộ cài của từng bản nằm ở trang [Releases](https://github.com/trakhanh/Auto-Loop/releases).

## Chưa phát hành

- Bộ cài kèm đủ văn bản giấy phép của Qt / PySide6 và Chromium (thư mục `Giay-phep`), bỏ các phần Qt app không dùng và chỉ có giấy phép GPL.

## [2.2.1](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.2.1) · 30/12/2026

- Sửa lỗi **ô số mất chữ**: nháy đúp ô Tốc độ, Nối loop, Sang clip trong bảng clip (và ô Phát, Xuất hiện ở Xen kẽ clip nền) là thấy số đang gõ. Các ô giây, âm lượng, xuất ảnh rộng theo cỡ chữ, để chữ lớn không bị cắt.

## [2.2.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.2.0) · 30/12/2026

- **Chuẩn hoá video** trước khi phát live: đưa cả thư mục video về cùng một chuẩn (4K AV1, H.265…), video đã đúng thì chép nguyên, xong app kiểm tra lại; chọn được thư mục trong ổ G: của Google Drive.
- **Đổi tốc độ** 0.5x–4x: từng clip trong Ghép video, hoặc hàng loạt cả thư mục ở Cắt & đổi tỉ lệ.

## [2.1.1](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.1.1) · 22/12/2026

- Bản sửa lỗi, **giữ an toàn file của bạn**: hàng đợi không ghi đè video đã xuất (tự lưu tên khác và báo), không cho xuất đè clip / nhạc gốc, Ctrl+S không ghi nhầm dự án đang mở. Tải video: tải đoạn hoặc MP3 / M4A không đụng video đã tải, đăng nhập trong app dùng được ngay. Đổi tên và Lọc hình: giữ đúng thứ tự cảnh, không mất ghi chú, hoàn tác chắc hơn. Clip máy quay DV / HDV không còn bị bóp ngang.

## [2.1.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.1.0) · 02/12/2026

- **Lọc hình** (giữ bản đẹp, loại bản xấu theo cảnh — như ChonHinh, phím in trên nút) và **Đổi tên hàng loạt** (thấy tên mới ngay khi gõ, không ghi đè, hoàn tác được) trong thanh bên → Công cụ nhanh.
- **Đổi tỉ lệ hàng loạt**: kéo 500 video vào là ra 500 bản 1:1 / 9:16 / 4:5. Giao diện gọn lại: Hàng đợi thành trang riêng, cài đặt Video nằm dưới trình phát, khung xuất gộp ở thẻ Khung hình.

## [2.0.4](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.0.4) · 28/11/2026

- **Trộn nhiều bản từ cùng một bộ clip, không phải thêm lại**: thêm vào hàng đợi xong bấm **Trộn bản mới (giữ nguyên clip)** — chỉ đổi số mầm và tên — hoặc **Thêm nhiều bản trộn khác nhau** một lượt.
- **Ghim clip** khi trộn ngẫu nhiên (chuột phải → Ghim): clip luôn đứng đúng chỗ, ở đầu, cuối hay giữa.
- **Mỗi bản một clip mở đầu riêng**: đánh dấu các clip mở đầu, bản 1 mở đầu A, bản 2 mở đầu B… Thêm vào hàng đợi giờ **hỏi tên mục** (tên tự tăng: Tập 2, Bản trộn 3…), đổi tên ngay trong hàng đợi (F2).

## [2.0.3](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.0.3) · 23/11/2026

- Sửa lỗi hiện hộp **“Có lỗi bất ngờ”** (Internal C++ object … QScrollBar already deleted) khi lăn chuột đúng lúc một vùng cuộn đóng lại / dựng lại: hiệu ứng cuộn mượt giờ tự dừng.

## [2.0.2](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.0.2) · 22/11/2026

- **Nhạc chạy từ clip nào — gọn trong một dòng**: “♪ Nhạc chạy từ clip … tới … · bài đầu …” ngay trên dòng thời gian; chuột phải khối clip → *Nhạc bắt đầu từ clip này* / *Nhạc dừng ở hết clip này*, hoặc kéo mép dải nhạc (tự hít vào ranh giới clip).
- **Dòng thời gian kiểu Premiere**: Ctrl + lăn chuột để zoom, lăn / kéo để trượt, nút − / + / Vừa khung, vạch phát tự cuộn theo — kéo, rê hết khựng.
- **Card đồ hoạ NVIDIA + AMD**: Cắt video / Xuất ảnh / Tải video giải mã bằng card (NVIDIA CUDA, AMD / Intel D3D11), card không đọc được thì tự dùng CPU; card AMD từ chối nhiều đoạn cùng lúc thì cắt lần lượt, không mất đoạn nào. Tắt / bật ở Cài đặt.

## [2.0.1](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.0.1) · 20/11/2026

- **Giao diện Sáng / Tối / Theo Windows** (Cài đặt → Giao diện hiển thị), đổi bộ màu **hoà dần** không giật.
- **Cắt video nhanh hơn** ở chế độ Chính xác: card NVIDIA giải mã bằng card + cắt 3 đoạn cùng lúc (nhanh gấp ~2 lần), máy không có card rời nhanh gấp ~8 lần. Tải video: ô **Chọn tất cả** hiện rõ khi chỉ chọn một phần.

## [2.0.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v2.0.0) · 20/11/2026

- **Tải video**: dán link là xem trước và tải từ YouTube, TikTok, Douyin, Bilibili, X, Facebook, Instagram… ra MP4 / MKV / MP3 / M4A, cả kênh một lần, tự chuyển sang H.264.
- **Cắt video**: chia đoạn (số phần, độ dài, ngẫu nhiên, theo mốc, theo khoảng), đổi tỉ lệ 9:16 / 1:1 và xuất ảnh, một video hay cả thư mục.

## [1.9.6](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.6) · 18/11/2026

- **Nhạc theo clip**: cột **Nhạc** trong bảng clip — *Tiếp tục* · *Không nhạc* · *Bắt đầu bằng bài X* (ví dụ bài 1 vào clip 5); trang Nhạc có **Nhạc vào lúc** (mốc bất kỳ của video) và **Đoạn nghe** từng bài (bỏ đầu / bỏ cuối bài).
- **Dòng thời gian kéo thả được**: kéo khối clip / bài nhạc để đổi thứ tự, kéo mép đoạn nhạc, chuột phải khối clip để bật / tắt nhạc. File mới thêm vào bảng **không tự tick**, có ô **Chọn tất cả**. Giao diện gọn hơn (nút **Xếp clip ▾**, ít chữ lặp). Đo chỗ nối khi lặp, đề xuất hoà / bản **xuôi–ngược**.

## [1.9.5](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.5) · 14/11/2026

- Bảng **Các clip khác fps** có thêm dòng **Đề xuất** nói rõ cái giá của từng lựa chọn: muốn giữ fps cao (vd content 30 fps) thì **buộc phải nâng tất cả clip còn lại** lên fps đó — app lặp khung, không clip nào mất khung nhưng loop cũng không mượt hơn; giữ nguyên clip fps thấp thì clip fps cao bị hạ xuống, mất bớt khung.

## [1.9.4](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.4) · 14/11/2026

- **Clip khác fps — bạn chọn clip giữ nguyên**: content 30 fps xen loop 24 fps (hay clip nào khác fps) thì trang Xuất hiện bảng từng clip — fps, số lần phát, khi xuất ra sao (giữ nguyên / lặp khung, không mất khung / bỏ bớt khung). Chọn clip cần giữ nguyên, video xuất theo fps của clip đó; app đề xuất clip fps cao nhất (không clip nào mất khung). Trước đây app tự xuất theo loop 24 fps làm content 30 fps mất 1/5 số khung. Mẫu bảng nhận đủ 3 kiểu tên Content (<code>33_1_Content</code>, <code>33_Content</code> một lần đầu tập, <code>Content.mp4</code>) và tên có đuôi; bản tự lưu trùng tên mẫu có sẵn có nút **Khôi phục mẫu gốc**.

## [1.9.3](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.3) · 11/11/2026

- **Tối ưu hiệu năng & bộ nhớ toàn diện**: tạo ảnh thu nhỏ nhanh hơn ~1,7 lần và giảm hơn 60% độ khựng giao diện khi thêm nhiều clip; mã hoá video từ ảnh tĩnh nhanh hơn ~14 lần; đo độ to (LUFS) và lọc tạp âm nhiều file chạy song song; playlist dài hàng giờ (> 32 lượt bài) tự tiền mã hoá và nối bằng <code>.ffconcat</code> không còn mở hàng trăm đầu vào FFmpeg cùng lúc; mở app nhanh hơn (dựng trang Hướng dẫn khi cần), dọn triệt để bộ nhớ hộp thoại con và thu gọn dung lượng bộ cài.

## [1.9.2](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.2) · 09/11/2026

- **Lọc tạp âm như Premiere** (Essential Sound → Reduce Noise): bỏ **gió, ù nền, tiếng xì** trong tiếng gốc clip, giữ tiếng bước chân, nước, lửa. Ba mức Nhẹ · **Vừa — giống mẫu Premiere** · Mạnh. Bật ở trang Video (thẻ **Lọc tạp âm tiếng gốc**) hoặc Bảng trộn âm, nghe thử ngay, lưu được vào hồ sơ kênh. Lọc riêng file: trang Bắt đầu / thanh bên → **Lọc tạp âm…** — nhiều video một lần, mỗi file ra bản <code>_DeNoise</code> cạnh file gốc, hình giữ nguyên.

## [1.9.1](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.1) · 05/11/2026

- Mẫu bảng **Loop A ×57 kẹp Loop B** mở đầu mỗi tình huống bằng **STT_Content ×1** (<code>33_1_Content.mp4</code>…, chỉ khi có file), rồi mới tới LOOP AB và các loop. Tình huống không có file Content thì giữ nguyên như trước.

## [1.9.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.9.0) · 03/11/2026

- **Lưu thẳng vào Google Drive / OneDrive an toàn**: thư mục lưu nằm trên Drive (ổ G:, *My Drive*, *Shared drives*…) thì trang Xuất hiện dòng nhắc, app xuất ra máy trước rồi tự chép lên khi xong — Drive chỉ tải lên file đã hoàn chỉnh, không còn lỗi ở bước cuối. Chép lên không được (mất mạng…) thì video vẫn còn trong thư mục <code>Videos</code>. Chỗ trống được tính theo ổ máy (ổ G: báo dung lượng tài khoản Drive, không phải chỗ trống thật). Tuỳ mỗi người: tắt / bật ở **Cài đặt → Tuỳ chọn xuất video** (mặc định bật). File nguồn nằm trên Drive: nhật ký nhắc bật *Có sẵn khi không có mạng*.

## [1.8.10](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.10) · 03/11/2026

- File nhạc / tiếng gốc **hỏng nặng** (cả một vùng dữ liệu rác — hay gặp ở file trên Google Drive chưa tải hết về máy) không còn làm dừng lượt xuất với lỗi *“invalid band type”* / *“Invalid data found”*: bản sạch giải mã từng đoạn, chỗ hỏng thành vài giây im lặng, bài giữ đúng độ dài; bước đo âm lượng dùng bản sạch và không bao giờ làm dừng lượt xuất. Bản sạch của file hỏng nhẹ cũng giữ đúng độ dài (trước đây có thể ngắn hơn bài gốc, nhạc phía sau bị dồn sớm).

## [1.8.9](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.9) · 03/11/2026

- Bản sửa lỗi sau đợt rà soát toàn bộ app. Clip cắt sẵn bằng LosslessCut / <code>-c copy</code> không còn đứng hình ~1,5 giây mỗi vòng lặp. Mất điện giữa chừng: dự án luôn gắn đúng file (trước đây Ctrl+S có thể ghi đè nhầm dự án khác), hàng đợi chạy tiếp đúng nhóm video đang chạy và nhớ cả **Tắt máy khi xong**; tắt máy Windows bình thường không còn bị báo “tắt đột ngột”. Bản lưu cũ giữ lâu hơn: mỗi giờ một bản (24 giờ), mỗi ngày một bản (7 ngày). Thả thêm file lúc đang đọc không còn mất đợt trước; <kbd>Ctrl</kbd>+<kbd>Z</kbd> dùng được ở mọi chỗ trên trang Video; **Xoá tất cả** playlist có hỏi lại. File nhạc hỏng: chỉ thay đúng bài hỏng; bộ nhớ đệm đặt ở ổ khác được dọn đúng ổ; hồ sơ kênh giữ tiếng nền có sẵn; một lỗi card NVIDIA không còn làm cả hàng đợi chạy chậm.

## [1.8.8](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.8) · 31/10/2026

- **Mất điện cũng không mất việc**: sửa gì app cũng tự lưu sau ~3 giây và giữ 5 bản lưu gần nhất (**Bản lưu trước…**). App bị tắt ngang thì mở lại báo đã khôi phục dự án; hàng đợi đang chạy dở thì hỏi **Chạy tiếp**, để yên 60 giây là tự chạy. Sửa tận gốc lỗi *“Pulse data corrupt”* vẫn còn ở 1.8.7: file nhạc có 2 luồng âm thanh (luồng hỏng không phải luồng đầu) giờ được phát hiện; tiếng nền hỏng cũng được thay bản sạch; file nào lọt bước kiểm tra mà làm lỗi lượt ghép thì app tự dùng bản sạch rồi ghép lại.

## [1.8.7](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.7) · 31/10/2026

- Sửa lỗi xuất dừng giữa chừng với *“Pulse data corrupt”* / *“Invalid data found”* (mã 3199971767): file nhạc có đoạn bị hỏng giờ được app tự phát hiện và thay bằng bản sạch (bỏ đoạn hỏng) khi ghép, xuất Chỉ nhạc và Nghe thử. Hộp **Đoạn lấy** có **Phóng to so sánh đầu / cuối** (cạnh nhau · nhấp nháy · chỗ khác nhau, kèm điểm Giống nhau %) để kiểm tra chỗ nối loop.

## [1.8.6](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.6) · 30/10/2026

- **Hồ sơ kênh** (nút *Kênh* trên cùng): mỗi kênh một bộ intro / outro, logo & màu, thư mục nhạc, tiếng nền, âm lượng, mẫu bảng, nơi lưu, chất lượng — chọn kênh là áp cả bộ.
- **Gửi mẫu & hồ sơ cho máy khác** bằng file <code>.ktls</code> (Xuất / Nhập ở Thư viện mẫu và Hồ sơ kênh).
- **Hàng đợi** báo giờ xong ("xong khoảng 23:40"), **Tạm dừng sau video này** / chạy tiếp, thông báo Windows khi xong.
- **Bộ nhớ đệm** chuyển được sang ổ khác, ổ sắp đầy thì app cảnh báo. Card đồ hoạ đời cũ từ chối nhiều phiên thì app tự giảm phiên, vẫn xuất bằng card (không rơi về CPU).

## [1.8.5](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.5) · 29/10/2026

- **Xuất nhanh hơn ~3 lần** khi ghép nhiều clip (45 clip 2K, card NVIDIA: 229 s → 74 s): chuẩn hoá 3 clip cùng lúc trên card, chế độ mã hoá nhanh cho mức Cao, bước cuối không ghi lại cả file.
- **Trộn ngẫu nhiên** hiện ngay thứ tự sẽ xuất (cửa sổ *Xem đủ thứ tự* có ảnh từng clip), có Trộn lại / Dùng thứ tự này. Lăn chuột không còn làm đổi ô số / dropdown / thanh âm lượng; thanh tiêu đề mọi cửa sổ cùng màu theme; chữ không còn bị cắt ở cột hẹp / chữ to.
- **Ít bước hơn**: thả file (hoặc cả thư mục) vào trang Video là app tự nhận tập, **tự áp mẫu dùng lần trước**, hiện dải **Sẵn sàng** (tập, độ dài, intro / outro, nhạc, tiếng gốc, tên file) kèm nút **Thêm vào hàng đợi**; thả cả mùa thì một câu hỏi là đưa hết các tập vào hàng đợi.
- **Âm thanh**: tiếng gốc được tự cân về cùng mức với nhạc (trước đây nhỏ hơn ~11 dB), chọn Giữ / Chỉ / Tắt tiếng gốc ngay ở Bảng trộn âm, nút chọn nhanh Nhạc là chính · Cân bằng · Tiếng gốc là chính.
- **Hàng đợi dễ dùng hơn**: thêm xong app báo đã thêm gì, lưu ở đâu và hỏi **Làm video tiếp theo** (bảng trống, giữ cài đặt) hay **Chạy hàng đợi**; tên file tự gợi ý **Tập 33**; mỗi dòng hàng đợi ghi rõ nội dung (tập, tình huống, số dòng, độ dài), bấm vào xem chi tiết, **Sửa mục này** rồi **Cập nhật** đúng mục đó; lỡ thêm trùng thì app hỏi lại. Mẫu **Loop A ×57 kẹp Loop B** có dòng **LOOP AB ×1** ở đầu mỗi tình huống, **chỉ dùng khi có file**: thư mục có <code>33_2_LOOP AB.mp4</code> thì tình huống 2 mở đầu bằng AB, các tình huống khác giữ nguyên. Trình **Tạo mẫu mới…** có cột **Chỉ khi có file**, ghi rõ 2 kiểu tên và cho xem ví dụ theo <code>33_1_LOOP A</code> hoặc <code>5_loopA</code>. File có vai mẫu chưa có (ví dụ <code>34_5_LOOP C</code>) được báo tên thay vì bị bỏ âm thầm.

## [1.8.4](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.4) · 29/10/2026

- Nhận thêm tên kiểu **Tập_STT_Vai**: <code>33_4_LOOP A.mp4</code> = tập 33, tình huống 4, vai loopA (<code>LOOP A</code> = <code>Loop_A</code> = <code>loopA</code>).
- **Mỗi tập ra một video riêng**: Xuất hàng loạt tự tách thư mục có <code>33_…</code>, <code>34_…</code> thành **Tập 33**, **Tập 34** (chọn thẳng thư mục chứa file cũng được); hộp Mẫu bảng clip có ô **Tập** để chọn. Thiếu file thì app ghi rõ, ví dụ *Thiếu 33_7_LOOP B*.

## [1.8.3](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.3) · 28/10/2026

- Mẫu bảng **Loop A ×57 kẹp Loop B** (<code>STT_loopB ×1 → STT_loopA ×57 → STT_loopB ×1 → STT_loopA ×1</code>) giờ **có sẵn trong app**: cài trên máy nào cũng có, không cần lưu lại. Thư viện mẫu có 7 mẫu dựng sẵn. Muốn đổi mẫu có sẵn thì bấm **Sửa** — app tạo bản của bạn, mẫu gốc vẫn còn. Mẫu tự lưu vẫn chỉ nằm trên máy đã lưu.

## [1.8.2](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.2) · 28/10/2026

- **Thư viện mẫu xếp clip.** Nút **Thư viện mẫu…** ở trang Video liệt kê các mẫu có sẵn và các mẫu bạn tạo, mỗi mẫu có **dải màu ví dụ kết quả** (tính thật trên bộ file ví dụ) và tổng thời lượng.
- **Tạo mẫu mới…**: tự gõ từng dòng — vai (loopA), số lần phát (57 · 10p · 50-80), nối loop.
- **Mẫu bảng clip theo tên STT_loopA / STT_loopB.** Lưu cả bảng (ví dụ <code>5_loopB ×1 → 5_loopA ×57 → 5_loopB ×1 → 5_loopA ×1</code>) thành mẫu, áp cho video khác (<code>6_loopA</code>, <code>6_loopB</code>…). Thư mục có <code>1_… → 10_…</code> thì **10 tình huống nối thành một video**. Dùng được ở Xuất hàng loạt. Ô Intro / Outro ghi **· MẪU** và app hỏi trước khi xuất nếu lỡ để intro mẫu.

## [1.8.1](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.1) · 27/10/2026

- **Sửa màu clip HDR bị lệch.** Clip quay HDR (iPhone bật mặc định, điện thoại quay HDR10, hoặc chỉnh trên CapCut / VN rồi xuất HDR) trước đây ghép ra bị **xỉn, tối hẳn**. Giờ app tự nhận ra (cột thông tin ghi **HDR**) và chuyển sang màu thường khi xem trước, khi xuất và ở ảnh thu nhỏ. Clip thường (kể cả clip AI không ghi hệ màu) vẫn giữ đúng màu như trước: đo lệch dưới 1/255.
- **Gợi ý độ phân giải / fps theo clip gốc.** Đổi độ phân giải / fps là làm lại từng khung hình: phóng to **không nét hơn** (chỉ nặng file), tăng fps **không mượt hơn** (chỉ lặp khung). Ngay dưới ô **Độ phân giải** app ghi so với clip gốc; lệch thì bấm **Theo clip gốc**.

## [1.8.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.8.0) · 26/10/2026

- **Cập nhật ngay trong app.** App tự kiểm tra bản mới khi mở. Có bản mới thì thanh bên hiện nút **Có bản mới** → **Tải & cài đặt**: app tải bộ cài, kiểm tra mã **SHA-256**, tự đóng để cài đè rồi **tự mở lại**. Dự án, hàng đợi, cài đặt giữ nguyên. Kiểm tra tay ở **Cài đặt → Giới thiệu → Kiểm tra cập nhật**.
- **Chỉnh bitrate hình.** Trang **Xuất** có hàng **Bitrate hình**: chọn *Tự đặt bitrate* rồi gõ số Mbps. Dòng gợi ý ghi sẵn số hợp với độ phân giải đang xuất (ví dụ 2K: 16 Mbps theo YouTube · 10 vẫn đẹp · 6 nhẹ nhất) và ước tính số GB mỗi giờ video — file 2K hết nặng.

## [1.7.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.7.0) · 23/10/2026

- Giao diện mới gọn và phẳng, bố cục tự cân (không còn ô bị cắt mép, Cài đặt chia 2 cột), Hướng dẫn (F1) có trang Tổng quan, đọc file chạy nền, sửa ô giờ / phút / giây không gõ được.

## [1.6.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.6.0) · 22/10/2026

- Chọn được màu chủ đạo, màn hình chào lần đầu, bảng quy chuẩn khoảng cách / cỡ chữ dùng chung mọi trang.

## [1.5.0](https://github.com/trakhanh/Auto-Loop/releases/tag/v1.5.0) · 21/10/2026

- Trình phát ngay trong app (xem thử không phải xuất), bố cục kiểu CapCut / Premiere, **Xếp lần lượt** (Content → Loop1 ×60 → …), Xuất hàng loạt có 3 kiểu xuất và trình phát nhúng, chung một bộ từ ngữ ở mọi trang, <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>V</kbd> / <kbd>D</kbd> cho bảng clip và playlist.

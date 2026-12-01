# Làm lại trải nghiệm dùng app + Đổi tỉ lệ hàng loạt

Ngày: 2026-12-01 · Nhánh `ui-overhaul` · Người duyệt: anh Khánh

## Vì sao

Anh Khánh: "trải nghiệm người dùng khi dùng các chức năng chưa tốt, bố trí chưa hợp lý nên người dùng hơi khó hiểu và khó
xài", và muốn "đưa vào 500 video, nó tự tách ra 500 video được đổi tỉ lệ thành 1:1". Người dùng là nhân viên làm video
loop dài: thêm clip → xếp / trộn → nhạc → khung & tiếng → xuất / hàng đợi, kèm các công cụ Tải video, Cắt video, Lọc
tạp âm, Xuất hàng loạt.

Rà soát (ảnh chụp offscreen 1440×900 và 1920×1080) cho thấy:

- **Cài đặt quan trọng nằm khuất.** Ở 1440×900 (laptop thường), các thẻ Độ dài / Khung & Tiếng / Màu & Logo bị xếp
  xuống dưới bảng clip, phải cuộn mới thấy. Hai dải màu "Sẵn sàng" và "Thứ tự sẽ xuất" chiếm gần nửa chiều cao bảng.
- **Khung xuất bị tách đôi.** Độ phân giải / tỉ lệ ở trang Xuất; cách lấp khung ở Video › Khung & Tiếng.
- **Hàng đợi chỉ ở cuối trang Xuất**, dưới phần phải cuộn. Sửa / Đổi tên / Chạy lại mục chỉ có qua chuột phải, F2 hoặc
  nhấp đúp.
- **Chức năng chỉ có trong menu chuột phải:**
  - ghim clip và clip mở đầu (`video_tab.py:259-267`);
  - ghim bài nhạc (`music_tab.py:86`);
  - Chỉ tải đoạn (`download_page.py:1394`);
  - âm lượng riêng từng thư mục (`batch_dialog.py:960`).
- **Nhãn mơ hồ:**
  - "Đặt nhanh [70] Áp dụng" không nói 70 là gì.
  - "Lọc tạp âm" là tên của hai thứ khác nhau: công cụ xử lý file và cài đặt lọc tiếng gốc trong dự án.
  - Chú thích cột "Nhạc" đã cũ (`video_tab.py:246`).
- **Chức năng rải rác:**
  - "Nhạc chạy từ … tới … · bài đầu" nằm ở thanh dòng thời gian, không ở trang Nhạc.
  - Xuất hàng loạt có 3 lối vào.
  - "Cắt & hoà hình ▾" gập sẵn, giấu Cắt đoạn / Nhân bản / Nối loop / Xem thử nối.
  - Hộp Xuất hàng loạt lấy độ phân giải của dự án đang mở mà không cho thấy.
- **Đổi tỉ lệ hàng loạt vòng vèo.** Trang Cắt video đã có Tỉ lệ + Nền mờ / Viền đen / Cắt, nhưng bắt buộc chọn một cách
  chia, nên muốn giữ nguyên video phải đặt "Mỗi đoạn dài" thật dài.

## Mục tiêu

1. Đổi tỉ lệ hàng loạt: kéo 500 video hoặc cả thư mục vào là ra 500 bản ở tỉ lệ mới. Có ảnh xem trước cách lấp khung
   và chọn giữ phần giữa / trái / phải khi cắt.
2. Mỗi chức năng có một chỗ rõ ràng. Thứ hay dùng luôn thấy được, không cần chuột phải hay mở mục gập.
3. Ở cửa sổ 1440×900, trang Video thấy cùng lúc bảng clip, trình phát và cài đặt.
4. Nhãn nói đúng việc nó làm.

## Không làm (non-goals)

- Không đổi lõi dựng video / trộn / nhạc. Trong `core/` chỉ sửa `cutter.py`, `encoders.py` và chỗ đọc độ phân giải
  (`timeline.py:116` và các chỗ tương tự).
- Không làm lại trang Tải video, Cài đặt, Hướng dẫn ngoài các sửa nhỏ ghi dưới đây.
- Không phát hành bản mới.

## Không được làm (anti-goals)

- **Không có chế độ ẩn tính năng** (kiểu "cơ bản / nâng cao" giấu nút).
- **App không tự đổi cài đặt của người dùng.** App chỉ gợi ý (ảnh xem trước, dòng nhắc); người dùng bấm mới đổi.
- Không làm mất dữ liệu cũ:
  - dự án `.lsproj` đã lưu phải mở đúng;
  - cài đặt QSettings cũ (`cut/split/*`, `ui/work_split`…) phải đọc được, giá trị lạ thì về mặc định.
- Không thêm mã màu hex trong `loopstation/ui`; không quá 3 lần `setStyleSheet` ngoài `theme.py` (test lint kiểm).

## Ràng buộc

- PySide6. Lint màu / stylesheet như trên.
- Phiên chính đang commit phần "ô xem trước cách lấp khung + nút Khung lớn" (sửa `video_tab.py`, `aspect_hint.py`,
  `preview_player.py`, `main_window.py`, `theme.py`, `tests/test_aspect_fit.py`). Chỉ bắt đầu sửa code khi commit đó
  đã có trên `ui-overhaul`.
- Test chạy cô lập: `KTLS_DATA_DIR` riêng, `KTLS_SETTINGS_ORG=KTLoopStation-Test`, `KTLS_NO_UPDATE=1`,
  `QT_QPA_PLATFORM=offscreen`. Toàn bộ pytest và `tests/*_check.py` (bỏ `download_check.py`) phải qua trên cả `python`
  lẫn `.venv/Scripts/python.exe`.
- Cập nhật hướng dẫn trong app (`help_page.py` / `help_hub.py`) và sổ tay `docs/So-tay-KT-Loop-Station.html`.

## Các cách đã cân nhắc

### Chỗ đặt Đổi tỉ lệ hàng loạt
- **(Chọn) Thẻ riêng "Đổi tỉ lệ"** ở trang Cắt video (Chia đoạn · Đổi tỉ lệ · Xuất ảnh), kèm một ô ở trang Bắt đầu. Dễ
  thấy nhất; thẻ chỉ có những gì việc đổi tỉ lệ cần.
- Thêm cách cắt "Không chia" vào thẻ Chia đoạn: ít sửa, nhưng người mới vẫn phải biết vào Chia đoạn mới thấy.
- Cả hai: thừa một lối vào cho cùng việc.

### Bố cục trang Video ở 1440×900
- **(Chọn) Cài đặt dưới trình phát.** Bảng clip chiếm trọn cột trái. Cột phải: trình phát ở trên, các thẻ cài đặt ở dưới,
  có vạch chia kéo được. Giống Premiere / CapCut (xem và chỉnh cùng một cột).
- 3 cột với trình phát thu còn 320 px: ít sửa, nhưng bảng clip và trình phát đều hẹp.

### Chỗ đặt khung xuất (tỉ lệ / độ phân giải)
- **(Chọn) Trang Video, thẻ "Khung hình"**: tỉ lệ + cỡ + cách lấp khung có ảnh xem trước ở cùng một thẻ. Trang Xuất chỉ
  hiện dòng tóm tắt "Khung 1080×1080 · Nền mờ — Đổi", bấm là nhảy tới thẻ đó.
- Giữ ở trang Xuất và đưa cách lấp khung sang đó: lúc xếp clip lại không thấy khung sẽ ra sao.

### Cỡ file ra của Đổi tỉ lệ
- **(Chọn) Cho chọn, mặc định 1080.** "Cỡ khung" gồm 1080 · 720 · Theo video gốc. Mặc định 1080 để 500 file ra đều cỡ,
  đúng chuẩn TikTok / Reels.
- Luôn theo video gốc (như Chia đoạn hiện nay): cỡ ra không đều.

### Video đã đúng tỉ lệ đích
- **(Chọn) Vẫn ra file:** luôn 500 vào → 500 ra.
  - Đúng cả tỉ lệ lẫn cỡ → chép nguyên (tức thì, giữ chất lượng).
  - Khác cỡ → thu / phóng về cỡ đã chọn.
- Bỏ qua và ghi chú: số file ra không khớp số vào.

## Thiết kế

### 1. Thẻ "Đổi tỉ lệ" (trang Cắt video)

**Trang.**
- Đổi tên mục thanh bên "Cắt video" → **"Cắt & đổi tỉ lệ"**.
- Thẻ trên cùng: `Chia đoạn · Đổi tỉ lệ · Xuất ảnh`.
- Trang Bắt đầu thêm ô **"Đổi tỉ lệ hàng loạt"**, mô tả: "Nhiều video → mỗi video một bản 1:1 / 9:16 / 4:5, nền mờ hoặc
  cắt". Bấm ô → mở trang ở thẻ Đổi tỉ lệ.

**Danh sách video** (dùng chung cho cả 3 thẻ):
- Thêm ô tick **"Cả thư mục con"** cạnh "Thêm thư mục" (nhớ theo người dùng: `cut/recursive`).
  - Bật: thêm cả video trong thư mục con.
  - Kéo thả thư mục: theo ô này.
- Danh sách 500 dòng phải mượt: thêm theo lô, đọc thông tin video ở luồng nền như hiện nay.

**Cột cài đặt của thẻ Đổi tỉ lệ:**

1. **Tỉ lệ** (nút phân đoạn): `9:16 · 1:1 · 4:5 · 16:9`. Mặc định 1:1. Không có "Giữ nguyên" vì thẻ này là để đổi.
2. **Cỡ khung**: `1080 · 720 · Theo video gốc`. Mặc định 1080.
   - 1080 → cạnh ngắn của khung ra = 1080: 1080×1080, 1080×1920, 1080×1350, 1920×1080.
   - 720 → cạnh ngắn = 720: 720×720, 720×1280, 720×900, 1280×720.
   - Theo video gốc → `cutter.out_size` như hiện nay (không phóng to quá nguồn).
   - Dòng nhỏ dưới ô hiện cỡ ra của video đang chọn, vd "a.mp4 1920×1080 → 1080×1080".
3. **Lấp khung**: hàng ô ảnh xem trước `AspectTiles` (`aspect_hint.py`). Năm cách: Viền đen · Nền mờ · Cắt · giữa ·
   Cắt · giữ trái/trên · Cắt · giữ phải/dưới. Dựng bằng `video_build.fit_chain`, đúng bộ lọc lúc chạy thật.
   - Ảnh xem trước lấy từ video đang bôi đen trong danh sách; chưa bôi đen thì lấy video đầu tiên khác tỉ lệ đích.
   - Đổi video bôi đen → ảnh đổi theo.
   - Mặc định **Nền mờ**: hợp TikTok / Shorts, như "Khi đổi tỉ lệ" của Chia đoạn hiện nay.
   - Dòng nhắc dưới ô: "Video dọc và ngang lẫn nhau: Cắt · giữ trái/trên nghĩa là giữ trái với video ngang, giữ trên với
     video dọc."
4. **Lưu vào** + `Đổi`.
   - Mặc định `<Videos>\KT Loop Station\Đổi tỉ lệ` (`cut/reframe_folder`).
   - Tất cả file ra chung một thư mục (không có ô "Thư mục riêng mỗi video").
   - Video thêm từ thư mục con → thư mục ra có thư mục con tương ứng, để không lẫn hai file trùng tên.
   - Tên file: `<tên gốc> 1x1.mp4`, `9x16`, `4x5`, `16x9`. Có rồi thì thêm ` (2)`, ` (3)`… Không bao giờ ghi đè.
5. "Mở thư mục khi xong".

**Nút chạy:** "Đổi tỉ lệ 500 video" / "Đổi tỉ lệ". Dừng / Chạy lại / tiến độ từng dòng như Chia đoạn.

**Trạng thái từng dòng khi xong:**
- `✓ 1080×1080` khi xử lý lại hình;
- `✓ Chép nguyên (đã đúng 1:1)` khi chép nguyên.

**Lõi** (`core/cutter.py`):
- `ReframeSettings(aspect="1:1", size="1080", fit="blur", recursive=False, open_after=False)`.
- `reframe_size(w, h, aspect, size) -> (W, H)`: luôn số chẵn.
- `reframe_args(src, info, s, out, encoder, hwdec) -> list[str]`:
  - toàn bộ video;
  - `-vf fit_chain(fit, W, H)`;
  - encoder H.264 như `split_args`, kèm `-c:a aac` / `faststart`;
  - nguồn không có tiếng thì không lỗi (`-map 0:a?`).
- `reframe_video(runner, src, info, s, folder, encoder, …) -> RunResult`, với tên file / không ghi đè / Dừng giống
  `split_video`:
  - Nguồn đã đúng cỡ ra (rộng × cao trùng khớp): chép nguyên luồng hình / tiếng sang `.mp4` (`-c copy`, không mã
    hoá lại, tức thì). FFmpeg báo lỗi (vd định dạng không cho vào mp4) thì mã hoá lại.
    *(Quyết định của em: `MediaInfo` không có tên codec, nên không phân biệt mp4 / H.264 mà để FFmpeg tự thử.)*
  - Còn lại: mã hoá lại.
  - Card đồ hoạ lỗi → chạy lại bằng CPU, như `split_video`.
- Không đổi kết quả của Chia đoạn.

**Đồng bộ thẻ Chia đoạn** *(quyết định của em)*:
- "Khi đổi tỉ lệ" chuyển sang cùng bộ 5 cách + ảnh xem trước.
- Dùng `fit_chain` thay cho `aspect_filter`, để hai thẻ và trang Video cho ra cùng một hình. Nền mờ của Chia đoạn sẽ hơi
  khác trước (độ mờ theo trang Video). Test `aspect_filter` cũ sửa theo.
- Cỡ ra của Chia đoạn vẫn tính bằng `out_size` như cũ.
- Giá trị cũ đọc từ QSettings: `black` → `letterbox`, `crop` → `crop`, `blur` → `blur`.
- Câu "không đổi kết quả của Chia đoạn" ở trên chỉ có nghĩa: thêm thẻ mới không làm đổi cách chia đoạn.

**"Cả thư mục con" và thư mục ra** *(quyết định của em)*:
- Ô này chỉ quyết định thêm những file nào.
- Chỉ thẻ Đổi tỉ lệ sao lại cấu trúc thư mục, **tính từ chính thư mục đã thêm, kể cả tên của nó**. Ví dụ thêm
  `D:\Clip` → ra `<Lưu vào>\Clip\con\a 1x1.mp4`. Thêm file lẻ → ra thẳng `<Lưu vào>`.
- Chia đoạn và Xuất ảnh giữ cách đặt thư mục như cũ.

**Cài đặt đổi:** các dòng "Xong" của thẻ đó về "Chờ", như Chia đoạn hiện nay.

### 2. Thanh bên + trang Hàng đợi

Thanh bên mới, từ trên xuống:
- **Bắt đầu**
- *Làm video dài*: **Video · Nhạc & Nền · Xuất file · Hàng đợi**. Hàng đợi có số mục chờ, vd "Hàng đợi (3)".
- *Công cụ nhanh*: **Tải video · Cắt & đổi tỉ lệ · Lọc tạp âm file… · Xuất hàng loạt…**
- *Hệ thống*: **Cài đặt · Hướng dẫn (F1)**

Thanh bên mỗi chức năng chỉ một mục. Trang Bắt đầu vẫn giữ các ô lối tắt, vì đó là trang chọn việc.

**Trang "Hàng đợi"** (trang mới, không có trình phát bên cạnh):
- Khối "Hàng đợi xuất" chuyển nguyên từ trang Xuất sang: bảng mục, chi tiết mục, Chạy hàng đợi, Tạm dừng sau video này.
- Các việc đang chỉ có qua chuột phải / F2 / nhấp đúp thành **nút hiện sẵn** trên hàng công cụ: **Sửa mục · Đổi tên ·
  Chạy lại · Mở thư mục · Lên · Xuống · Xoá**, cùng **Xuất hàng loạt…**. Nút sáng / mờ theo dòng đang chọn và có chú
  thích. Chuột phải, F2, nhấp đúp vẫn dùng được.
- Hàng đợi trống: lời mời "Thêm dự án đang làm ở trang Xuất, hoặc Xuất hàng loạt từ thư mục" kèm hai nút.

**Trang Xuất:**
- Bỏ khối hàng đợi.
- Chân trang giữ "Thêm vào hàng đợi" và "Bắt đầu xuất video", thêm liên kết nhỏ "Hàng đợi: 3 chờ — Xem".
- Sau khi thêm, hộp `QueueAddedDialog` giữ nguyên; nút "Ở lại trang Xuất" giữ, thêm "Xem hàng đợi".
- Các chỗ trước đây gọi `go_to(2)` để cho xem hàng đợi (chạy hàng đợi, khôi phục hàng đợi) chuyển sang trang Hàng đợi.

**Chỉ số trang:** thêm `QUEUE_PAGE`. Không đổi số của các trang đang có (0–7), để QSettings / test cũ vẫn đúng.

### 3. Trang Video gọn lại

**Bố cục:**
- Cột phải của cửa sổ (đang chỉ có trình phát) thành **vạch chia dọc**: trình phát ở trên, **khung cài đặt của trang**
  ở dưới.
  - Trang Video đưa các thẻ cài đặt vào đó.
  - Trang Nhạc và Xuất chưa có gì → khung dưới ẩn, trình phát cao như cũ.
- Bảng clip chiếm trọn cột trái ở mọi cỡ cửa sổ. Bỏ kiểu xếp cài đặt xuống dưới bảng và nút cuộn "Cài đặt video".
- Vị trí vạch chia nhớ theo người dùng (`ui/viewer_split`). Mặc định: trình phát ~40 % chiều cao cột, không thấp hơn
  khung 16:9 vừa bề rộng cột.
- Khi "Khung lớn" (phiên chính đang làm) phóng trình phát: khung cài đặt vẫn ở dưới, chỉ cột rộng ra.

**Các thẻ cài đặt** (đổi từ 3 thẻ thành 4, chữ ngắn + biểu tượng):

| Thẻ | Gồm |
| --- | --- |
| **Độ dài** | Độ dài tổng; Thứ tự phát & mầm; Intro / Outro (+ "giữ tiếng gốc Intro/Outro") |
| **Khung hình** | *Khung xuất* (mục 4); *Clip khác tỉ lệ* (xem dưới); Mỗi ảnh tĩnh hiện; Mờ dần cuối video |
| **Tiếng** | Tiếng gốc clip; Lọc tiếng gốc clip; nút "Chỉnh âm lượng ở Bảng trộn âm…" |
| **Màu & Logo** | như hiện nay |

Chấm "●" báo khác mặc định vẫn có trên thẻ Khung hình / Tiếng.

**"Clip khác tỉ lệ"** *(quyết định của em)*:
- Luôn có một ô chọn gồm đủ 6 cách: Viền đen · Nền mờ · Cắt · giữa · Cắt · giữ trái/trên · Cắt · giữ phải/dưới ·
  Kéo giãn. Ô "Khi cắt, giữ" gộp vào ô này.
- Lưu vẫn bằng `fit` (`crop_l` / `crop_r` như phiên chính đã làm). Dự án cũ có `stretch` mở đúng.
- Khi có clip khác tỉ lệ khung xuất, hiện thêm hàng ô ảnh xem trước 5 cách ngay dưới, bấm ô = chọn.
- Mọi clip đã đúng tỉ lệ: chỉ có ô chọn, kèm dòng nhỏ "Mọi clip đúng tỉ lệ khung — chưa cần lấp khung".

**Thẻ dài hơn khung cài đặt** *(quyết định của em)*: được cuộn bên trong thẻ. Yêu cầu chỉ là thanh thẻ và phần đầu mỗi thẻ
nhìn thấy ở 1440×900, không phải cuộn cả trang.

**Hai dải màu trên bảng gộp làm một dòng trạng thái gọn** (luôn một dòng, cắt chữ bằng "…" nếu dài):
- Ví dụ: `✓ Sẵn sàng · 6 clip · 3:00:00 · Ngẫu nhiên (mầm 1)`.
- Nút bên phải dòng: **Xem thứ tự** (mở phần chi tiết thứ tự như "Chi tiết lượt phát" hiện nay) · **Trộn lại** ·
  **Thêm vào hàng đợi**.
- "Dùng thứ tự này" và "Đổi mẫu…" vào phần chi tiết.
- Khi có lỗi (chưa chọn clip…), dòng chuyển màu cảnh báo và nói việc cần làm.
- Dải gợi ý "Xen kẽ ngay…" và dải lấp khung (`AspectHintBar`) vẫn chỉ hiện khi có gợi ý, bấm "Để sau" thì ẩn.

**Ghim và clip mở đầu thành biểu tượng bấm được trên từng dòng:**
- Thêm cột hẹp ngay sau ô tick, gồm hai biểu tượng: 📌 *ghim chỗ này khi trộn ngẫu nhiên* · ★ *clip mở đầu*.
- Biểu tượng tắt vẽ mờ, bật vẽ màu nhấn. Bấm để bật / tắt, mỗi lần bấm là một bước Ctrl+Z.
- Chú thích nói rõ tác dụng. Ghim khi đang "Theo thứ tự trong bảng" thì vẫn bật được, chú thích nói "chỉ có tác dụng khi
  Thứ tự clip là Ngẫu nhiên".
- Menu chuột phải giữ nguyên.

**Thanh "Dòng đã chọn"** thay cho "Đặt nhanh 70" + "Cắt & hoà hình ▾" gập sẵn. Luôn hiện dưới bảng:
- Đầu thanh: "**N dòng đã chọn**" (chưa chọn: "Bôi đen dòng để chỉnh nhiều dòng một lúc"; các nút mờ, chú thích nói lý do).
- Hàng 1 — **Số lần phát** `[70 ▾]` (menu ×1 / ×10 / ×70 / 10p / 1h hiện bằng nút ▾ rõ ràng) `Áp dụng` · **Chọn đoạn…** ·
  **Nhân bản** · Hoàn tác.
- Hàng 2 — **Nối loop** `[1s]` **Sang clip** `[1s]` `Áp dụng nối` · **Xem thử nối** · Tự giãn `Bật / Bỏ` (chỉ khi chế
  độ độ dài là tự giãn, như hiện nay).
- Hàng 3 — **Cắt đoạn**: Bỏ đầu `[ ]` Bỏ cuối `[ ]` `Áp dụng cắt` · `Lấy toàn bộ`, giữ như hiện nay nhưng luôn hiện.
  *(Quyết định của em: giữ hàng này thay vì dồn vào hộp "Chọn đoạn…", vì hộp đó chỉ làm cho một dòng.)*

**Nút bước:** "Tiếp theo: Chọn nhạc / Xuất video" giữ logic hiện nay. Chỗ "Chi tiết lượt phát" thành "Xem thứ tự" ở
dòng trạng thái.

### 4. Khung xuất gộp một chỗ (thẻ Khung hình)

- **Tỉ lệ** (nút phân đoạn): `16:9 · 9:16 · 1:1 · 4:5 · Theo clip đầu`.
- **Cỡ**: `720 · 1080 · 2K · 4K`, là **cạnh ngắn** của khung (720 / 1080 / 1440 / 2160). Ẩn khi chọn "Theo clip đầu".
  - Ví dụ: 1:1@2K = 1440×1440, 9:16@4K = 2160×3840, 4:5@1080 = 1080×1350.
  - Mọi tổ hợp đều cho phép: cạnh dài nhất là 3840, vừa giới hạn 4096 của H.264 / NVENC.
- Lưu vào `ExportSettings.resolution`:
  - Tổ hợp trùng một khoá cũ thì **lưu bằng khoá cũ**, để bản 2.0.4 vẫn mở đúng:
    - 16:9@720/1080/2K/4K = `720p` / `1080p` / `1440p` / `4k`;
    - 9:16@1080 = `vertical`; 1:1@1080 = `square`;
    - "Theo clip đầu" = `source`.
  - Tổ hợp còn lại dùng khoá mới `"<tỉ lệ>@<cỡ>"`, vd `"4:5@1080"`, `"9:16@720"`.
  - Một hàm `encoders.resolution_size(key, …)` hiểu cả hai kiểu khoá. Mọi chỗ đang đọc thẳng `RESOLUTIONS[...]` chuyển
    sang hàm này (được sửa `core/timeline.py:116`, các chỗ đọc hồ sơ kênh và mục hàng đợi).
  - Dự án cũ mở ra hiện đúng ô.
- Dòng gợi ý theo clip gốc + nút "Theo clip gốc" (hiện ở trang Xuất) chuyển sang đây.
- Ngay dưới: **Clip khác tỉ lệ** với các ô ảnh xem trước (mục 3).
- **Trang Xuất**: bỏ ô Độ phân giải, thay bằng dòng tóm tắt `Khung 1080×1080 (1:1) · Nền mờ — Đổi`. Bấm "Đổi" → trang
  Video, thẻ Khung hình. Khung hình/giây, bitrate, chất lượng… giữ ở Xuất.
- **Hộp Xuất hàng loạt** hiện dòng "Khung xuất: 1080×1080 · Nền mờ · Cao — theo dự án đang mở (đổi ở trang Video ›
  Khung hình)".
- Kiểu "Chỉ nhạc": không có khung, các chỗ trên ẩn như hiện nay.

### 5. Sửa nhãn và chỗ rải rác

- **Lọc tạp âm:**
  - công cụ ở thanh bên và trang Bắt đầu đổi tên thành **"Lọc tạp âm file…"**; tiêu đề hộp ghi rõ "tạo bản đã lọc cạnh
    file gốc";
  - thẻ trong dự án (Video › Tiếng) và nút ở Bảng trộn âm đổi tên thành **"Lọc tiếng gốc clip"**.
- **"Nhạc chạy từ … tới … · bài đầu"** (`music_range` `range_bar`) chuyển lên đầu trang Nhạc, dưới dòng tóm tắt.
  Dòng thời gian giữ tay kéo ♪ và menu chuột phải (vẫn đồng bộ hai chiều).
- **Trang Tải video**: thêm nút **"Chỉ tải đoạn…"** trên hàng công cụ danh sách, áp cho video đang bôi đen. Mờ khi chưa
  bôi đen, chú thích nói lý do.
- **Hộp Xuất hàng loạt**:
  - thêm nút **"Âm lượng riêng…"** cạnh "Chỉnh thứ tự clip…" cho thư mục đang chọn;
  - hiện dòng khung xuất (mục 4).
- **Trang Nhạc**: ghim bài nhạc thành biểu tượng 📌 bấm được trên dòng, giống ghim clip.
- Bỏ chú thích cũ của cột "Nhạc" (`video_tab.py:246`).
- Hướng dẫn trong app và sổ tay: viết lại phần thanh bên, trang Video, Khung hình, Hàng đợi, Cắt & đổi tỉ lệ; ảnh chụp
  mới bằng `tests/make_help_images.py` / `tools/shots.py`.

## Kiểm thử

- **Lõi Đổi tỉ lệ** (`tests/test_cutter.py`, `tests/test_cutter_ffmpeg.py`):
  - `reframe_size` cho mọi tỉ lệ × cỡ;
  - `reframe_args` dùng `fit_chain`;
  - chọn chép nguyên / chép luồng / mã hoá lại;
  - tên `<gốc> 1x1.mp4` không ghi đè;
  - thư mục con giữ cấu trúc;
  - chạy thật FFmpeg với video ngang → 1:1 nền mờ và crop_l (đúng cỡ, có tiếng), video đã 1:1 → chép nguyên.
- **Trang Cắt** (`tests/test_cut_page.py`):
  - có 3 thẻ;
  - thêm thư mục có thư mục con theo ô "Cả thư mục con";
  - ảnh xem trước đổi theo dòng bôi đen;
  - nút chạy ghi số video;
  - QSettings cũ `fit=black` đọc thành `letterbox`.
- **Thanh bên / Hàng đợi**:
  - đúng nhóm và thứ tự mục;
  - trang Hàng đợi có các nút Sửa / Đổi tên / Chạy lại / Mở thư mục, sáng / mờ đúng theo dòng chọn;
  - trang Xuất không còn khối hàng đợi;
  - số mục chờ trên thanh bên;
  - `queue_flow_check.py` vẫn qua.
- **Trang Video**:
  - ở 1440×900 các thẻ cài đặt nhìn thấy, không phải cuộn (kiểm `visibleRegion` / hình chữ nhật trong cửa sổ);
  - cột ghim / mở đầu bấm được và Ctrl+Z hoàn tác;
  - thanh dòng đã chọn áp số lần phát cho nhiều dòng;
  - dòng trạng thái một dòng.
- **Khung xuất**:
  - khoá cũ ↔ mới;
  - dự án cũ mở đúng ô;
  - trang Xuất hiện dòng tóm tắt; nút "Đổi" nhảy đúng thẻ.
- **Nhãn**: tên mới của Lọc tạp âm ở đúng chỗ; khoảng nhạc ở trang Nhạc.
- **Lint màu / stylesheet** (test có sẵn), `layout_audit.py`, `clickable_check.py`, `help_check.py`.

## Để người làm tự quyết

- Biểu tượng cụ thể, khoảng cách, chữ chú thích (giữ giọng tiếng Việt ngắn gọn như hiện nay).
- Cách tách code: trang Hàng đợi là file mới hay tách từ `export_tab.py`.
- Thứ tự làm các phần, miễn mỗi phần qua test trước khi sang phần sau.

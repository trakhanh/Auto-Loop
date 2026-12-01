# Lọc hình + Đổi tên hàng loạt (mang từ ChonHinh / RenderRefine 6.0 sang)

Ngày: 2026-12-02 · Nhánh `ui-overhaul` · Người duyệt: anh Khánh

## Vì sao

Anh Khánh có app riêng **ChonHinh** (`D:\ChonHinh`, tên trong app "RenderRefine 6.0", PyQt6) với hai việc:
- **lọc** các bản render theo cảnh: giữ bản đẹp, loại bản xấu;
- **đổi tên hàng loạt**.

Anh muốn mang **cả hai** vào KT Loop Station, đặt **tách riêng**, không dính vào luồng làm video dài; nhân viên cần thì tự kéo file
đã lọc / đã đổi tên vào trang Video.

Theo anh, Lọc hình "đang ổn", còn Đổi tên "đôi khi hơi khó hiểu". Anh muốn cả hai tốt hơn.

Chi tiết hành vi ChonHinh (file:dòng) đã ghi ở ghi chú chung `chonhinh-loc-hinh-spec.md` (thư mục side-session-notes); thiết
kế này nói đâu giữ, đâu đổi.

## Mục tiêu

1. Lọc hình trong KT Loop Station làm được mọi việc ChonHinh đang làm, cùng phím tắt, cùng thư mục rác. Thư mục đang lọc dở ở
   ChonHinh mở bên này vẫn làm tiếp được.
2. Đổi tên hàng loạt dễ hiểu:
   - thấy **tên mới ngay khi gõ**;
   - nhãn bằng lời thường;
   - không có việc nào app làm ngầm.
3. Không mất dữ liệu: "loại" chỉ là chuyển vào thư mục rác ẩn; đổi tên làm theo hai bước và hoàn tác được, kể cả sau khi tắt app.

## Không làm

- Không đưa file vào bảng clip / dự án.
- Không thêm thư viện (không cv2, không send2trash): ảnh đầu video dùng FFmpeg sẵn có, Thùng rác Windows dùng
  `QFile.moveToTrash`.
- Không đổi luồng làm video dài.

## Không được làm

- Không xoá hẳn file nào.
- Không ghi đè file nào: đổi tên trùng → thêm " (2)".
- Không có chế độ ẩn tính năng.
- Không tự đổi cài đặt của người dùng.
- Không dùng mã màu hex trong `loopstation/ui`; tối đa 3 lần `setStyleSheet` ngoài `theme.py`.

## Ràng buộc

- PySide6, bộ màu / sáng–tối của `theme.py`.
- QSettings theo người dùng (khoá mới bắt đầu `cull/`, `rename/`).
- Test cô lập như các phần trước: `KTLS_DATA_DIR`, `KTLS_SETTINGS_ORG=KTLoopStation-Test`, offscreen. Toàn bộ pytest và các
  `*_check.py` (trừ `download_check.py`) qua trên cả hai Python.
- Cập nhật hướng dẫn trong app và sổ tay.

## Các cách đã cân nhắc

### Cách làm
- **(Chọn) Viết lại theo khuôn KT Loop Station.** Lõi không Qt nằm trong `core/` (nhóm cảnh, tính tên mới, đổi tên hai bước, nhật
  ký hoàn tác, thùng rác), test được. Giao diện dùng widget sẵn có (`Segmented`, `ThumbLoader`, trình phát QtMultimedia,
  `ElidedLabel`, `Mark`).
- Chép code ChonHinh rồi đổi màu: hai kiểu giao diện lệch nhau, khó test.
- Mở ChonHinh như cửa sổ con: vẫn là hai app.

### Đổi tên
- **(Chọn) Bảng xem trước tên mới** (anh chọn): Tên hiện tại → Tên mới cập nhật ngay.
- Giữ cây nhóm + Chế độ A/B như ChonHinh, chỉ sửa nhãn: vẫn phải bấm mới thấy tên mới.

### Nối hai công cụ
- **(Chọn) Có nút "Sang Đổi tên"** từ Lọc hình (anh chọn): mở trang Đổi tên với các file đã giữ, không tự đổi gì.

## Thiết kế

### 0. Chỗ đặt

- Thanh bên, nhóm *Công cụ nhanh*: Tải video · Cắt & đổi tỉ lệ · **Lọc hình** · **Đổi tên hàng loạt** · Lọc tạp âm file… ·
  Xuất hàng loạt….
- Trang mới `CULL_PAGE = 9`, `RENAME_PAGE = 10` (không đổi số trang 0–8). Không có trình phát cạnh trang (như Cài đặt).
- Trang Bắt đầu thêm hai ô:
  - "Lọc hình — Giữ bản đẹp, loại bản xấu theo từng cảnh (1-vs-1, lưới)";
  - "Đổi tên hàng loạt — Đánh số theo cảnh hoặc từng file, xem trước tên mới".
- Nhãn MỚI riêng (`new/cull_seen`, `new/rename_seen`).

### 1. Lõi

**`core/scenes.py`** (dùng chung cho cả hai công cụ):
- `MEDIA_EXTS`: jpg, jpeg, png, mp4, mov, avi, mkv, wmv, viết hoa thường đều nhận.
- `SCENE_RE = ^(\d+)([_\-])`.
- `scene_of(name) -> int | None`: `"01_a"` và `"1_a"` → 1.
- `natural_key(name)`: `"2"` xếp trước `"10"`.
- `scan(folder, recursive=False) -> list[Path]`: bỏ file tên bắt đầu bằng "."; không vào thư mục ẩn.
- `group_by_scene(paths) -> (dict[int, list[Path]], no_scene: list[Path])`: trong mỗi cảnh xếp theo `natural_key`.
- `parse_script(text) -> list[str]`: mỗi dòng không trống là một cảnh.
- `expected_scenes(script_lines, detected_max, manual: int | None) -> int`.
- `missing_scenes(scenes_present, expected) -> list[int]`.

**`core/culling.py`**:
- `TRASH_DIR = ".chonhinh_rac"`; `NOTES_FILE = ".renderrefine_notes.json"` (giữ tên ChonHinh).
- `move_to_trash(folder, files) -> list[tuple[Path, Path]]`:
  - đích trùng → `_1`, `_2`… như ChonHinh;
  - file đang mở → thử lại 10 lần × 0,1 giây;
  - lỗi → ném `OSError` có tên file.
- `restore(pairs)`: chỗ cũ đã có file → đặt tên " (2)", không ghi đè; trả lỗi rõ ràng.
- `empty_trash(folder)`: cả thư mục rác vào Thùng rác Windows bằng `QFile.moveToTrash` (gọi qua hàm truyền vào, để lõi không
  phụ thuộc Qt), rồi tạo lại thư mục rỗng.
- `trash_stats(folder) -> (số file, số byte)`.
- Tiến độ theo thư mục: `<folder>/.ktls_cull.json` chứa `{"done": [số cảnh đã xong / bỏ qua / giữ cả hai], "v": 1}`. File ẩn,
  không đụng tới ChonHinh.
- `report_text(folder, missing) -> str` và `write_report(folder)` → `culling_report.txt`, cùng định dạng ChonHinh, tiêu đề
  "… KT LOOP STATION".
- `export_kept(folder, dest, files) -> (đã chép, lỗi)`: chép (`copy2`), không chuyển; trùng tên → `_1`.
- Ghi chú:
  - `load_notes(folder) / save_notes(folder, notes)` cùng định dạng ChonHinh;
  - `rename_notes(folder, pairs)` (dùng cho Đổi tên).

**`core/renamer.py`**:
- `@dataclass RenameRule`:
  - `mode` = `"scene"` (theo cảnh) | `"each"` (mỗi file một số);
  - `template = "{số}_{đuôi cũ}"`, `start = 1`, `digits = 2`;
  - `no_scene` = `"number"` (đánh số tiếp) | `"keep"` (giữ nguyên).
- Biến trong mẫu (người dùng gõ hoặc bấm nút chèn):
  - `{số}`: số mới, có số 0 đứng trước theo `digits`;
  - `{đuôi cũ}`: phần sau số cảnh, vd `TakeA` của `5_TakeA`; file không có số cảnh thì là cả tên cũ;
  - `{tên cũ}`: tên cũ không đuôi file;
  - `{n}` cũng được hiểu là `{số}`, cho người quen ChonHinh.
  - Mẫu không có `{số}` / `{n}` ở chế độ nào cũng báo lỗi "Mẫu cần có {số}", vì nếu không mọi file sẽ trùng tên.
  - Hai dấu `_` liền nhau (do phần đuôi rỗng) gộp lại; bỏ `_` ở cuối.
- `plan(files, rule, overrides: dict[Path, str], enabled: set[Path]) -> list[Row]`:
  - `Row(path, new_name, status)`, với status `"same"` | `"rename"` | `"conflict"` | `"invalid"`;
  - đuôi file giữ nguyên;
  - chế độ scene: đánh số theo thứ tự cảnh tăng dần (cảnh 5, 7, 12 → 01, 02, 03);
  - `overrides` = tên gõ tay cho từng file (không đuôi);
  - tên có ký tự Windows cấm (`\/:*?"<>|`), tên trống hoặc tên dành riêng (CON, NUL…) → `"invalid"` kèm lý do;
  - trùng giữa các file trong lượt hoặc với file khác sẵn có trong thư mục → `"conflict"`, chạy thì thêm " (2)".
- `apply(rows, journal_dir) -> RenameResult(done: list[(old, new)], errors)`:
  - bước 1: đổi sang tên tạm `<new>.ktls_tmp`;
  - bước 2: đặt tên cuối, đích có sẵn thì " (2)";
  - lỗi giữa chừng → trả các file đã sang tên tạm về tên cũ;
  - ghi nhật ký hoàn tác vào `<KTLS_DATA_DIR>/rename_journal.json` (tối đa 20 lượt gần nhất);
  - gọi `culling.rename_notes` cho từng thư mục có ghi chú.
- `undo_last(journal_dir) -> RenameResult`: đổi ngược lượt cuối theo hai bước. File đã bị xoá / đổi khác thì bỏ qua và báo
  từng file.

### 2. Trang Đổi tên hàng loạt (`ui/rename_page.py`)

**Trái — danh sách:**
- Thêm thư mục / Thêm file, kéo thả (thư mục hoặc file), ô "Cả thư mục con" (`rename/recursive`).
- Bảng có các cột: ☐ · Tên hiện tại · → · **Tên mới** · Thư mục (ẩn khi chỉ một thư mục).
- Màu dòng theo trạng thái:
  - đổi: chữ màu thành công;
  - giữ nguyên: mờ;
  - trùng: chữ cảnh báo + "· trùng tên, sẽ thêm (2)";
  - lỗi: chữ nguy hiểm + lý do.
- Bỏ tick → giữ nguyên tên. Ô "Chọn tất cả" ba trạng thái.
- Nháy đúp ô Tên mới → gõ tay tên cho đúng file đó (ghi vào `overrides`, dòng có dấu ✎). Có nút "Bỏ tên gõ tay".
- Dòng tóm tắt dưới bảng: "N file sẽ đổi · M trùng tên · K lỗi". Có lỗi thì nút chạy tắt, chú thích nói lý do.
- Xếp: theo cảnh rồi tên (mặc định), hoặc theo tên.

**Phải — cách đặt tên:**
- **Cách đánh số** (Segmented): "Theo cảnh — cùng số đầu tên = cùng số mới" · "Mỗi file một số". Ví dụ nhỏ ngay dưới, lấy từ
  file thật đầu tiên: "5_TakeA, 5_TakeB → 01_TakeA, 01_TakeB".
- **Mẫu tên**: ô gõ + nút chèn `[số]` `[đuôi cũ]` `[tên cũ]`. Mặc định `{số}_{đuôi cũ}` (mục 6), nhớ theo người dùng.
- **Bắt đầu từ** (1–99999) · **Số chữ số**: 1 · 01 · 001 · 0001 (mặc định 01).
- **File không có số cảnh**: "Đánh số tiếp sau các cảnh" · "Giữ nguyên tên". Chỉ hiện khi có file như vậy, kèm số lượng.
- Nút chính "**Đổi tên N file**". Hỏi xác nhận một lần, kèm danh sách cuộn cũ → mới.
- Dưới nút: "**Hoàn tác lần đổi tên trước**" (chú thích ghi lần đó đổi bao nhiêu file, lúc mấy giờ) · "Mở thư mục".
- Xong: dòng thông báo trên trang. Danh sách quét lại tên mới; lỗi từng file ghi vào nhật ký nhỏ dưới bảng.

### 3. Trang Lọc hình (`ui/cull_page.py`)

**Đầu trang:**
- Thẻ "**Lọc**" · "**Xem lại**".
- Thanh công cụ: Mở thư mục… · kéo thả thư mục · Mở trong Explorer · Xuất báo cáo · Chép file đã giữ… · **Sang Đổi tên** ·
  Dọn rác tạm (ghi số file và dung lượng trong thư mục rác).

**Thẻ Lọc, cột phải — cảnh và cài đặt:**
- Tổng số cảnh: Tự đoán (kịch bản + tên file) · Nhập tay `[ ]`.
- Ô dán kịch bản. Dán hoặc Esc thì thôi gõ, để phím 1–9 dùng được ngay.
- **Danh sách cảnh**, mỗi dòng: số, dòng kịch bản, trạng thái.
  - Các trạng thái: ✓ đã xong · ● đang lọc · N bản chờ · **Thiếu** (chữ nguy hiểm).
  - Bấm một cảnh → nhảy tới cảnh đó.
  - Cuối danh sách: "N file không có số cảnh — không lọc" + nút "Sang Đổi tên để đánh số".
- Cài đặt (QSettings `cull/*`, hiện ngay, không có hộp Cài đặt):
  - Số ô lưới (Tất cả · 2 · 3 · 4 · 6 · 8 · 9);
  - Video trong lưới (Đưa chuột vào mới phát · Phát tất cả);
  - Tốc độ (0,5× … 4×);
  - Âm thanh (Tắt · Bật).

**Thẻ Lọc, giữa — vùng lọc, giữ đúng cách ChonHinh:**
- Dòng đầu cảnh: "Cảnh 5 · <dòng kịch bản> · 4 bản".
- Cảnh > 2 bản → **lưới**:
  - ô ảnh / video, số 1–9 trên ô, nút loại;
  - **1–9** loại ô đó;
  - "Loại tất cả bản đang hiện" (hỏi trước);
  - "Lượt tiếp theo" khi giới hạn số ô;
  - "So 1-vs-1".
- Cảnh còn 2 bản → **1-vs-1**, nút có phím in sẵn: "**1** Giữ trái" · "**2** Giữ phải" · "**3** Giữ cả hai" · "**4** Bỏ qua" ·
  "**5** Loại cả hai" · "**Del** Loại cả cảnh" (hỏi trước — ChonHinh không hỏi).
- Phím:
  - **Space**: phát / dừng **cả hai cùng lúc**;
  - **←/→**: tua 5 giây cả hai;
  - **M**: tắt tiếng;
  - **Ctrl+Z**: hoàn tác.
- Video: chạy cùng lúc, tua đồng bộ; bên ngắn hết thì chờ, cả hai hết thì cùng phát lại.
- Ảnh: con lăn phóng to dưới con trỏ (tối đa 32×), kéo đi đồng bộ hai bên, nút Vừa khung / 100%.
- Đổi cặp: mờ dần 250 ms.
- Cảnh còn 1 bản → xong, sang cảnh sau.
- Hết cảnh → màn "Đã lọc xong" + báo cáo cảnh thiếu + nút Xuất báo cáo / Sang Đổi tên / Chép file đã giữ.
- Dưới cùng: thanh tiến độ "C/T cảnh · còn R · P% · Rác: N file (X MB)". Thông báo "Đã loại <tên> · Ctrl+Z để hoàn tác".

**Thẻ Xem lại:**
- Lưới 10 file một trang, Trước / Sau, "N file · A ảnh · V video".
- Bấm ô → xem lớn (ảnh / video phát), Trước / Sau, ô ghi chú (tự lưu khi chuyển file; Ctrl+S lưu).
- Del xoá vào rác (hỏi trước), Ctrl+Z hoàn tác, Esc quay lại lưới.
- **Tự làm mới** mỗi lần mở thẻ hoặc sau khi lọc (ChonHinh bị cũ khi cùng thư mục).

**Hoàn tác:**
- Lọc và Xem lại **dùng chung một ngăn hoàn tác**, tối đa 50 bước.
- Hoàn tác lỗi (file đã bị xoá khỏi rác…) thì **báo rõ** tên file.
- "Dọn rác tạm" xoá ngăn hoàn tác, sau khi hỏi: "Đưa N file (X MB) vào Thùng rác Windows? Sau đó không hoàn tác được trong app,
  vẫn khôi phục được từ Thùng rác".

**Tiến độ:**
- Cảnh đã xong / bỏ qua / giữ cả hai ghi vào `.ktls_cull.json`. Mở lại thư mục thì nhảy tới cảnh đầu chưa xong. Có nút "Lọc lại
  từ đầu" (chỉ xoá tiến độ, không đụng file).
- Mở lại thư mục gần nhất khi vào trang (`cull/last_folder`), nếu thư mục còn.

**Tới Đổi tên:** "Sang Đổi tên" mở trang Đổi tên với các file media đang có trong thư mục (không tính rác), ở chế độ "Theo cảnh".

### 4. Phím tắt và tiêu điểm

- Phím 1–9 / Space / Del / ← → / M / Ctrl+Z chỉ hoạt động khi trang Lọc hình đang mở và không gõ trong ô chữ. Phím Space toàn
  cửa sổ (phát / dừng trình phát chính) không chạy trên hai trang mới.
- Trang Đổi tên: Ctrl+Z = Hoàn tác lần đổi tên trước, có hỏi lại; Del = bỏ dòng khỏi danh sách (không xoá file).

### 5. Hướng dẫn và sổ tay

- Hai chủ đề trợ giúp mới (Lọc hình, Đổi tên hàng loạt), có ảnh chú thích.
- Mục mới trong sổ tay.
- Thêm vào `WHATS_NEW_NEXT`, không đổi `WHATS_NEW` của bản 2.0.4.

### 6. Các quyết định chi tiết *(quyết định của em, sau lượt soát)*

- **Mẫu tên mặc định là `{số}_{đuôi cũ}`** (vd `5_TakeA` → `01_TakeA`), để file sau khi đổi tên vẫn có số cảnh ở đầu tên.
  - Nhờ vậy Lọc hình vẫn lọc tiếp được, và trang Video vẫn nhận đúng file đánh số.
  - Mẫu `Canh_{số}…` vẫn gõ được. Khi đó dòng gợi ý báo "Tên mới không bắt đầu bằng số cảnh — Lọc hình và trang Video sẽ coi là
    file không có số cảnh".
  - `SCENE_RE` giữ nguyên.
- **Đổi tên một thư mục đã lọc**: số cảnh đổi, nên tiến độ trong `.ktls_cull.json` của thư mục đó bị xoá. Hộp xác nhận nói trước
  điều này.
- **Đánh số theo từng thư mục**: danh sách có nhiều thư mục thì mỗi thư mục đánh số lại từ "Bắt đầu từ". Kiểm tra trùng tên trong
  từng thư mục.
- **File bỏ tick**:
  - giữ tên và không chiếm số;
  - một cảnh tick một phần thì các file được tick nhận số của cảnh, file bỏ tick giữ tên cũ;
  - cảnh không có file nào được tick thì không chiếm số, các cảnh sau dồn lên.
- **Chế độ "Mỗi file một số"** đánh số theo thứ tự đang hiện trong bảng (theo kiểu xếp người dùng chọn).
- **Mẫu tên**:
  - biến lạ (vd `{xyz}`) → lỗi "Không hiểu {xyz}";
  - `{n}` tính là `{số}`;
  - `{đuôi cũ}` bỏ dấu `_` / `-` ngay sau số (`5-TakeA` → `TakeA`);
  - đuôi file giữ nguyên chữ hoa / thường.
- **Tiến độ lọc chỉ để biết bắt đầu từ cảnh nào**:
  - cảnh còn ≤ 1 bản là xong;
  - cảnh "giữ cả hai" hoặc "bỏ qua" ghi vào `done` kèm số bản lúc đó; nếu sau này cảnh có nhiều bản hơn (thêm file) thì mở lại;
  - Ctrl+Z một bước "giữ cả hai" / "bỏ qua" thì xoá cảnh đó khỏi `done`;
  - "Lọc lại từ đầu" chỉ xoá `done`, không đụng ngăn hoàn tác.
- **Ngăn hoàn tác chung**:
  - mỗi bước gồm các cặp (chỗ cũ, chỗ trong rác), ghi chú kèm theo nếu có, và cảnh đang lọc;
  - hoàn tác thì trả file về chỗ cũ, khôi phục ghi chú, quét lại thư mục và nhảy tới cảnh của bước đó (ở thẻ Lọc), hoặc tới file
    đó (ở thẻ Xem lại);
  - không giữ bản chụp danh sách nhóm như ChonHinh: sau mỗi thao tác đều quét lại thư mục, nên Lọc và Xem lại luôn khớp nhau.
- **"Thiếu" và "Đã loại hết"**:
  - cảnh không còn file nào trong thư mục, nhưng thư mục rác có file mang số cảnh đó → "Đã loại hết" (chữ cảnh báo);
  - không có ở đâu cả → "Thiếu" (chữ nguy hiểm);
  - báo cáo cảnh thiếu chỉ tính loại "Thiếu".

## Kiểm thử

- **`tests/test_scenes.py`**:
  - `scene_of` ("01_"/"1-"/"12.jpg"/"a_1");
  - `natural_key`;
  - `scan` bỏ file chấm và thư mục rác;
  - `group_by_scene` gộp 01 / 1;
  - `parse_script`, `expected_scenes`, `missing_scenes`.
- **`tests/test_culling.py`**:
  - chuyển vào rác, tên trùng, file đang khoá (giả);
  - `restore` không ghi đè;
  - `empty_trash` gọi hàm thùng rác truyền vào rồi tạo lại thư mục;
  - tiến độ lưu / đọc;
  - báo cáo có cảnh thiếu;
  - chép file đã giữ;
  - ghi chú đổi theo tên mới.
- **`tests/test_renamer.py`**:
  - hai chế độ, `{n}` cũ, số 0 đứng trước, bắt đầu từ;
  - file không số cảnh (đánh tiếp / giữ);
  - tên gõ tay;
  - ký tự cấm, tên trống, CON;
  - trùng trong lượt và với file sẵn có;
  - hai bước khi đổi vòng (a → b, b → a);
  - lỗi giữa chừng trả lại tên cũ;
  - nhật ký lưu đĩa → hoàn tác sau khi "tắt app" (đọc lại nhật ký);
  - hoàn tác khi file đã đổi khác.
- **`tests/test_rename_page.py`**:
  - gõ mẫu → cột Tên mới đổi ngay;
  - bỏ tick;
  - nháy đúp gõ tay;
  - dòng tóm tắt;
  - nút tắt khi lỗi;
  - chạy thật trên thư mục tạm;
  - hoàn tác.
- **`tests/test_cull_page.py`**:
  - mở thư mục mẫu (ảnh png tạo sẵn + video lavfi ngắn);
  - lưới với 3 bản, phím 3 → loại ô 3;
  - 1-vs-1 với phím 1 / 2 / 3 / 4 / 5;
  - Del hỏi trước;
  - Ctrl+Z;
  - danh sách cảnh có "Thiếu";
  - tiến độ còn sau khi mở lại;
  - Xem lại tự làm mới và dùng chung hoàn tác;
  - Space không gọi trình phát chính;
  - "Sang Đổi tên" mở đúng file.
- **Thanh bên / trang Bắt đầu**: thứ tự mục mới, ô mới mở đúng trang, nhãn MỚI riêng.
- Lint màu / stylesheet, `layout_audit.py`, `clickable_check.py`, `keys_check.py`, `help_check.py`.

## Để người làm tự quyết

- Bố cục chi tiết, biểu tượng, chữ chú thích (giọng ngắn gọn như app).
- Có dùng lại `widgets.ThumbLoader` (ảnh 72×40) hay viết bộ tạo ảnh lớn hơn cho lưới (cần ~400–800 px, vẫn bằng FFmpeg, có cache).
- Cách chia file giao diện, miễn mỗi file một việc rõ ràng.

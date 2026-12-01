# Làm lại trải nghiệm + Đổi tỉ lệ hàng loạt — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thêm thẻ "Đổi tỉ lệ" hàng loạt (500 video vào → 500 bản 1:1 / 9:16 / 4:5 / 16:9), và sắp lại giao diện:
- thanh bên nhóm lại, Hàng đợi thành trang riêng;
- trang Video có cài đặt dưới trình phát;
- khung xuất gộp ở thẻ Khung hình;
- sửa nhãn và gom các chức năng đang rải rác.

**Architecture:**
- Lõi đổi tỉ lệ nằm trong `core/cutter.py` (không Qt), dùng chung `video_build.fit_chain` với trang Video.
- Khoá khung xuất mới `"<tỉ lệ>@<cỡ>"` giải mã ở một hàm `encoders.resolution_size`.
- Giao diện:
  - hàng đợi tách khỏi `export_tab.py` thành `queue_page.py`;
  - các thẻ cài đặt trang Video chuyển vào khung "inspector" dưới trình phát (vạch chia dọc trong `main_window.py`);
  - phần khung xuất thành widget `frame_panel.py`.

**Tech Stack:** Python 3, PySide6, FFmpeg (đi kèm app), pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-lam-lai-trai-nghiem-doi-ti-le-design.md`

## Global Constraints

- **Điều kiện bắt đầu.** Không sửa file code nào cho tới khi `git log ui-overhaul` có commit bắt đầu bằng "Xem trước
  cách lấp khung luôn có". Kiểm bằng `git log --oneline -5`.
- **Lint màu / stylesheet** (test có sẵn kiểm):
  - không có mã màu hex trong `loopstation/ui`, chỉ dùng token của `theme.py`;
  - tối đa 3 lần `setStyleSheet` ngoài `theme.py`.
- **App chỉ gợi ý, người dùng quyết định.** Không chế độ ẩn tính năng. Không tự đổi cài đặt người dùng.
- **Tương thích ngược:**
  - dự án `.lsproj` cũ mở đúng;
  - QSettings cũ đọc được, giá trị lạ về mặc định;
  - tổ hợp khung trùng khoá cũ thì lưu bằng khoá cũ.
- **Môi trường test, lúc nào cũng đặt:**
  - `KTLS_DATA_DIR=<thư mục tạm trên ổ E>`, `KTLS_SETTINGS_ORG=KTLoopStation-Test`, `KTLS_NO_UPDATE=1`,
    `QT_QPA_PLATFORM=offscreen`, `PYTHONIOENCODING=utf-8`;
  - TMP / TEMP và `--basetemp` trên ổ E (thư mục riêng, dọn khi xong);
  - không chạy hai lượt pytest cùng lúc với phiên khác.
- **Không đụng dữ liệu thật:** không xoá `%LOCALAPPDATA%\KTLoopStation`, `HKCU\Software\KTLoopStation`; không tắt app
  anh đang chạy.
- **Commit:**
  - không add các file `Path`, `QAbstractButton`, `5` ở gốc repo;
  - add từng file theo tên;
  - commit message tiếng Việt, kết thúc bằng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Nhãn tiếng Việt** đúng như spec ghi. Không phát hành.

**Lệnh test chuẩn** (Git Bash), dùng ở mọi task, gọi là `RUNPY`:
```bash
export KTLS_DATA_DIR='E:\ktls_ux_tmp\data' KTLS_SETTINGS_ORG=KTLoopStation-Test KTLS_NO_UPDATE=1 \
  QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 TMP='E:\ktls_ux_tmp\tmp' TEMP='E:\ktls_ux_tmp\tmp'
.venv/Scripts/python.exe -m pytest <test> -q --basetemp='E:\ktls_ux_tmp\bt'
```

## Review Focus

1. **500 dòng trong danh sách Cắt video.** Thêm thư mục 500 video không được treo giao diện. Thêm theo lô; đọc thông
   tin video ở luồng nền. Test: thêm 300 file giả (file `.mp4` rỗng → đọc lỗi), `add_files` trả về dưới 2 giây.
2. **Video dọc lẫn ngang trong một lượt Đổi tỉ lệ với "Cắt · giữ trái/trên".** Từng video phải ra đúng cỡ, không lỗi.
   Test FFmpeg thật với một video 320×180 và một 180×320 → cả hai 1080×1080 (Task 2).
3. **Tên trùng.** Hai thư mục con có `a.mp4`, hoặc chạy lại lần hai: không ghi đè, ra `a 1x1 (2).mp4`. Test ở Task 2.
4. **Dự án cũ có `resolution="vertical"` / `"square"` / `"source"` và `fit="stretch"`** mở ra hiện đúng ô; lưu lại
   không đổi khoá. Test ở Task 1 và Task 6.
5. **Cửa sổ 1440×900, phông chữ lớn (`pref/font_pt` 12).** Thanh thẻ cài đặt Video vẫn thấy, không chồng chữ. Test ở
   Task 5 chạy với cả cỡ chữ 10 và 12.

---

### Task 1: Khoá khung xuất (tỉ lệ @ cỡ)

**Files:**
- Modify: `loopstation/core/encoders.py:46-66` (cạnh `RESOLUTIONS`, `res_key`)
- Modify: `loopstation/core/timeline.py:11,116`
- Test: `tests/test_frame_keys.py` (mới)

**Interfaces — Produces:**
- `FRAME_RATIOS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5)}`
- `FRAME_SIZES = {"720": 720, "1080": 1080, "2k": 1440, "4k": 2160}` (cạnh ngắn)
- `frame_size(ratio: str, size: str) -> tuple[int, int]`
  - cạnh ngắn = `FRAME_SIZES[size]`, cạnh dài = cạnh ngắn × tỉ lệ;
  - làm tròn xuống số chẵn.
- `frame_key(ratio: str, size: str) -> str`
  - `ratio == "source"` → `"source"`;
  - trùng một mục `RESOLUTIONS` (cùng rộng × cao) → khoá cũ;
  - còn lại → `f"{ratio}@{size}"`.
- `parse_frame_key(key: str) -> tuple[str, str]`
  - hiểu khoá cũ: `1080p` → `("16:9","1080")`, `vertical` → `("9:16","1080")`, `square` → `("1:1","1080")`,
    `1440p` → `("16:9","2k")`, `4k` → `("16:9","4k")`, `720p` → `("16:9","720")`, `source` → `("source","1080")`;
  - hiểu khoá mới;
  - lạ → `("16:9","1080")`.
- `resolution_size(key: str) -> tuple[int, int]`: `(0, 0)` cho `source`.
- `frame_label(key: str) -> str`: vd `"1080×1080 (1:1)"`, `"Theo clip đầu"`.

- [ ] **Step 1: Viết test hỏng** — `tests/test_frame_keys.py`:
  - `test_frame_size_short_side`:
    - `frame_size("1:1","1080")==(1080,1080)`, `("9:16","1080")==(1080,1920)`, `("4:5","1080")==(1080,1350)`;
    - `("16:9","720")==(1280,720)`, `("9:16","4k")==(2160,3840)`, `("4:5","2k")==(1440,1800)`;
    - mọi tổ hợp đều số chẵn, cạnh dài ≤ 4096.
  - `test_frame_key_prefers_old_keys`:
    - `frame_key("16:9","1080")=="1080p"`, `("9:16","1080")=="vertical"`, `("1:1","1080")=="square"`;
    - `("16:9","4k")=="4k"`, `("source","720")=="source"`, `("4:5","1080")=="4:5@1080"`.
  - `test_parse_roundtrip`: với mọi tỉ lệ × cỡ, `parse_frame_key(frame_key(r, s)) == (r, s)`;
    `parse_frame_key("rác") == ("16:9","1080")`.
  - `test_timeline_uses_new_key`: dựng timeline của một dự án có 1 clip mẫu (theo cách `tests/test_timeline*.py` đang làm)
    với `export.resolution="4:5@1080"` → `tl.width, tl.height == (1080, 1350)`.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_frame_keys.py` → FAIL (ImportError `frame_size`).
- [ ] **Step 3: Viết các hàm trên trong `encoders.py`.** Sửa `timeline.py:116` thành
  `w, h = resolution_size(ex.resolution)`, bỏ import `RESOLUTIONS` nếu thừa.
- [ ] **Step 4: Chạy lại** `RUNPY tests/test_frame_keys.py tests/test_timeline*.py` → PASS.
- [ ] **Step 5: Commit** `encoders.py timeline.py tests/test_frame_keys.py` — "Khung xuất: khoá tỉ lệ @ cỡ, giữ khoá cũ
  khi trùng".

### Task 2: Lõi Đổi tỉ lệ (`cutter.py`)

**Files:**
- Modify: `loopstation/core/cutter.py` (thêm mục "đổi tỉ lệ" sau mục xuất ảnh; sửa `split_args` dùng `fit_chain`)
- Test: `tests/test_cutter.py`, `tests/test_cutter_ffmpeg.py`

**Interfaces:**
- Consumes: `encoders.frame_size(ratio, size)` (Task 1), `video_build.fit_chain(fit, w, h)`.
- Produces:
  - `REFRAME_ASPECTS = ("9:16", "1:1", "4:5", "16:9")`
  - `REFRAME_SIZES = ("1080", "720", "source")`
  - `FITS = ("letterbox", "blur", "crop", "crop_l", "crop_r")`, thay bộ cũ. Thêm `normalize_fit(v: str) -> str` với
    `black` → `letterbox`, giá trị lạ → `blur`.
  - `@dataclass ReframeSettings: aspect="1:1"; size="1080"; fit="blur"; open_after=False`
  - `reframe_size(w: int, h: int, aspect: str, size: str) -> tuple[int, int]`: `"source"` → `out_size(w, h, aspect)`;
    còn lại → `encoders.frame_size`.
  - `reframe_mode(info: MediaInfo, s: ReframeSettings) -> str`: `"copy"` nếu `reframe_size(...) == (info.width,
    info.height)`, ngược lại `"encode"`.
  - `reframe_suffix(aspect: str) -> str`: `"1:1"` → `"1x1"`.
  - `reframe_dir(folder: Path, src: str, root: str | None) -> Path`: `root` None → `folder`; có → `folder /
    Path(root).name / Path(src).parent.relative_to(root)`.
  - `unique_file(d: Path, stem: str, ext: str) -> Path`: `stem.ext`, có rồi thì `stem (2).ext`, …
  - `reframe_args(src: str, info: MediaInfo, s: ReframeSettings, out: Path, encoder: str, hwdec: str = "",
    mode: str = "encode") -> list[str]`:
    - `copy` → `-i src -map 0:v:0 -map 0:a? -c copy -movflags +faststart out`;
    - `encode` → như `split_args` nhưng cả video, không `-ss/-t`, `-vf fit_chain(s.fit, W, H)`.
  - `reframe_video(runner, src, info, s, folder, encoder, root=None, on_progress=None, hwdec="") -> RunResult`:
    - `RunResult.files` có 1 file, `total=1`, thêm thuộc tính `mode`;
    - `copy` lỗi FFmpeg → mã hoá lại;
    - card đồ hoạ lỗi → CPU (như `split_video`);
    - Dừng → xoá file dở, ném `CancelledError` có `files=[]`, `folder`, `stem`, `total=1`.
  - `split_args` / `aspect_filter`: `aspect_filter` trả `fit_chain(normalize_fit(fit), W, H)` với `W, H = out_size(...)`;
    chuỗi rỗng khi `keep`.

- [ ] **Step 1: Viết test hỏng** trong `tests/test_cutter.py`:
  - `test_reframe_size` gồm:
    - `(1920,1080,"1:1","1080")→(1080,1080)`;
    - `(2560,1440,"1:1","source")→(1440,1440)`;
    - `(1080,1920,"9:16","720")→(720,1280)`.
  - `test_reframe_mode`: 1080×1080 + 1:1@1080 → `"copy"`; 1440×1440 + 1:1@1080 → `"encode"`.
  - `test_reframe_args_uses_fit_chain`: `"-vf"` theo sau đúng `fit_chain("crop_l",1080,1080)`; không có `-ss`, `-t`;
    mode copy → có `"-c","copy"`, không có `-vf`.
  - `test_reframe_dir_mirrors_root`: `reframe_dir(F, "D:/Clip/con/a.mp4", "D:/Clip") == F/"Clip"/"con"`;
    `root=None` → `F`.
  - `test_unique_file_never_overwrites`: tạo `a 1x1.mp4` → được `a 1x1 (2).mp4`.
  - `test_normalize_fit`: `black→letterbox`, `crop→crop`, `xyz→blur`.
  - Sửa các test `aspect_filter` cũ cho khớp `fit_chain`.
- [ ] **Step 2: Viết test FFmpeg thật hỏng** trong `tests/test_cutter_ffmpeg.py`, theo khuôn tạo video mẫu đang có:
  - `test_reframe_mixed_orientation`: 320×180 và 180×320 có tiếng, `ReframeSettings("1:1","720","crop_l")` → hai file
    720×720 (probe), có tiếng, tên `<gốc> 1x1.mp4`.
  - `test_reframe_copy_when_already_right`: 720×720 + 1:1@720 → `res.mode=="copy"`, file ra cùng thời lượng.
  - `test_reframe_twice_no_overwrite`: chạy hai lần → `… 1x1 (2).mp4`.
- [ ] **Step 3: Chạy, thấy hỏng** — `RUNPY tests/test_cutter.py tests/test_cutter_ffmpeg.py` → FAIL.
- [ ] **Step 4: Viết code theo Interfaces.**
- [ ] **Step 5: Chạy lại** `RUNPY tests/test_cutter.py tests/test_cutter_ffmpeg.py tests/test_cut_main.py` → PASS.
- [ ] **Step 6: Commit** — "Lõi đổi tỉ lệ hàng loạt: cả video, cỡ 1080 / 720 / theo gốc, đúng cỡ thì chép nguyên".

### Task 3: Thẻ "Đổi tỉ lệ" trên trang Cắt & đổi tỉ lệ

**Files:**
- Modify: `loopstation/ui/cut_page.py`
- Modify: `loopstation/ui/home_page.py:15-50`
- Modify: `loopstation/ui/main_window.py` (nhãn nút thanh bên, ô trang Bắt đầu → thẻ)
- Test: `tests/test_cut_page.py`, `tests/test_cut_main.py`

**Interfaces:**
- Consumes: Task 2 (`ReframeSettings`, `reframe_video`, `reframe_size`, `normalize_fit`, `REFRAME_*`); `aspect_hint.AspectTiles(tile_h).show_for(out_w, out_h, (path, w, h, dur), current)` và tín hiệu `picked(str)`.
- Produces:
  - `TABS = (("split","Chia đoạn"),("reframe","Đổi tỉ lệ"),("frames","Xuất ảnh"))`;
  - `CutPage.set_tab("reframe")`;
  - QSettings `cut/reframe/*`, `cut/reframe_folder`, `cut/recursive`;
  - `CutPage.roots: dict[str, str | None]`;
  - `cut/files` lưu dạng `[[path, root], …]`, vẫn đọc được danh sách chuỗi cũ;
  - khoá ô trang Bắt đầu `"reframe"`.

- [ ] **Step 1: Viết test hỏng** trong `tests/test_cut_page.py`. Thư mục mẫu có thêm thư mục con `con/` chứa một video
  180×320.
  - `test_three_tabs`: `[page.tabs.itemData(i) for i in range(3)] == ["split","reframe","frames"]`.
  - `test_recursive_checkbox`: `page.recursive_chk` tắt → thêm thư mục được 2 video; bật → 3, `roots` của video trong
    `con/` là thư mục gốc đã thêm.
  - `test_reframe_defaults_and_button`: thẻ reframe → các ô mặc định `aspect="1:1"`, `size="1080"`, `fit="blur"`; nút
    ghi `"Đổi tỉ lệ 3 video"`.
  - `test_reframe_tiles_follow_selection`: bôi đen dòng video dọc → `page.reframe_tiles._sig` chứa đường dẫn video đó
    (đợi tối đa 10 giây).
  - `test_reframe_size_hint`: dòng gợi ý có `"→ 1080×1080"`.
  - `test_old_fit_black_reads_letterbox`: QSettings `cut/split/fit="black"` → `page.split.fit == "letterbox"`.
  - `test_run_reframe_end_to_end`: cỡ 720, chạy → mỗi dòng `"✓ 720×720"` hoặc `"✓ Chép nguyên"`; thư mục ra có
    `<gốc>/con/… 1x1.mp4`.
  - `test_add_300_files_fast` (Review Focus 1): 300 file `.mp4` rỗng → `add_files` < 2 giây.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_cut_page.py` → FAIL.
- [ ] **Step 3: Sửa `cut_page.py`:**
  - **Danh sách:**
    - thêm `self.recursive_chk = QCheckBox("Cả thư mục con")` cạnh "Thêm thư mục";
    - `add_files(paths)` thêm đệ quy khi bật, ghi `roots`;
    - thêm dòng theo lô bằng `setUpdatesEnabled(False)` / một lần `addTopLevelItems`.
  - **Thẻ thứ hai** `_build_reframe_card()` gồm:
    - Tỉ lệ (`Segmented`);
    - Cỡ khung (`Segmented`: `1080` / `720` / `Theo video gốc`) kèm `self.reframe_hint`;
    - Lấp khung (`self.reframe_tiles = AspectTiles(64)`, dưới đó là dòng nhắc video dọc / ngang);
    - Lưu vào (`_folder_row` không có "Thư mục riêng", mặc định `<default_folder()>/Đổi tỉ lệ`);
    - "Mở thư mục khi xong".
  - **Chạy:** `_work_one` thẻ `reframe` gọi `reframe_video` với `root=self.roots.get(p)`.
  - **Trạng thái dòng:** `"✓ {W}×{H}"` hoặc `"✓ Chép nguyên (đã đúng {aspect})"`. Đơn vị nhật ký "video".
  - **Thẻ Chia đoạn:** "Khi đổi tỉ lệ" thay `fit_box` bằng `self.split_tiles = AspectTiles(56)` + nhãn tên cách đang
    chọn; tiles hiện khi tỉ lệ ≠ Giữ nguyên.
  - **Ảnh xem trước:** `itemSelectionChanged` → cập nhật tiles của thẻ đang mở.
  - **Dòng mô tả:** `self.tabs` dùng mô tả "Mỗi video ra đúng một bản ở tỉ lệ mới".
- [ ] **Step 4: Sửa `home_page.py`:**
  - thêm ô `("reframe", "crop", "accent", "Đổi tỉ lệ hàng loạt", "Nhiều video → mỗi video một bản 1:1 / 9:16 / 4:5, nền
    mờ hoặc cắt", "Kéo cả thư mục 500 video vào là xong")`, theo đúng cấu trúc tuple hiện có;
  - đưa `"reframe"` vào `BIG_TOOLS`;
  - đổi tên ô `"cut"` thành "Chia video thành đoạn" (giữ nguyên).
- [ ] **Step 5: Sửa `main_window.py`:**
  - nhãn nút thanh bên "Cắt video" → "Cắt && đổi tỉ lệ";
  - chỗ xử lý `chosen("cut"/"frames")` thêm `"reframe"` → `go_to(CUT_PAGE)` + `cut_page.set_tab("reframe")`.
  - Sửa `tests/test_cut_main.py` nếu kiểm nhãn cũ.
- [ ] **Step 6: Chạy lại** `RUNPY tests/test_cut_page.py tests/test_cut_main.py tests/test_declutter.py` + lint màu
  (test lint đang có, tìm bằng `grep -l "setStyleSheet" tests/test_*.py`) → PASS.
- [ ] **Step 7: Commit** — "Cắt & đổi tỉ lệ: thẻ Đổi tỉ lệ hàng loạt có ảnh xem trước, cả thư mục con".

### Task 4: Thanh bên mới + trang Hàng đợi

**Files:**
- Create: `loopstation/ui/queue_page.py`
- Modify: `loopstation/ui/export_tab.py`:
  - bỏ khối hàng đợi `:401-568`;
  - bỏ các hàm `set_queue`…`_move` `:1033-1192`;
  - bỏ tín hiệu `queueRunRequested`, `queueEdited`, `batchRequested`, `queuePause/Edit/RenameRequested`.
- Modify: `loopstation/ui/main_window.py`:
  - thanh bên `:515-611`;
  - nối tín hiệu `:260-285`;
  - mọi `self.export_tab.set_queue*` / `q_pause_btn` → `self.queue_page`;
  - `_adapt_pages`, `go_to`.
- Modify: `loopstation/ui/queue_dialogs.py:94-208` (thêm nút "Xem hàng đợi")
- Test: `tests/test_queue_page.py` (mới); sửa `tests/queue_flow_check.py`, `tests/smart_flow_check.py`,
  `tests/tools_check.py` (đổi `win.export_tab.queue…` → `win.queue_page.…`)

**Interfaces — Produces:**
- `QUEUE_PAGE = 8` (chỉ số mới trong `self.stack`, không đổi 0–7).
- `class QueuePage(QWidget)`:
  - **Tín hiệu:** `runRequested`, `edited`, `pauseRequested`, `editRequested(int)`, `renameRequested(int)`,
    `batchRequested`, `addHereRequested` (nút ở màn hình trống → trang Xuất).
  - **Hàm chuyển từ `ExportTab`, giữ đúng chữ ký cũ:** `set_queue(items)`, `set_queue_eta(html)`,
    `set_eta_ratio(r)`, `set_paused(bool)`, `set_queue_status(i, text)`, `set_editing(item)`.
  - **Thuộc tính:** `queue` (cây), `pause_btn`.
  - **Hàng công cụ** `self.actions: dict[str, QPushButton]`, khoá `edit, rename, requeue, open, up, down, remove,
    batch`, nhãn `Sửa mục`, `Đổi tên`, `Chạy lại`, `Mở thư mục`, `Lên`, `Xuống`, `Xoá`, `Xuất hàng loạt…`.
  - `update_actions()`: bật / tắt theo dòng chọn. `requeue` chỉ bật khi có dòng đã xong / lỗi. Nút tắt có tooltip nói
    lý do.
- `ExportTab.set_queue_count(pending: int)`: dòng "Hàng đợi: N chờ — Xem" ở chân trang; tín hiệu
  `queueViewRequested`.

- [ ] **Step 1: Viết test hỏng** `tests/test_queue_page.py`. Dùng `MainWindow` với QSettings tạm, theo khuôn
  `tests/test_declutter.py`:
  - `test_sidebar_groups`: các nhãn nhóm theo thứ tự ["Làm video dài","Công cụ nhanh","Hệ thống"]; thứ tự chữ nút
    (bỏ khoảng trắng): Bắt đầu, Video, Nhạc & Nền, Xuất file, Hàng đợi, Tải video, Cắt & đổi tỉ lệ, Lọc tạp âm file…,
    Xuất hàng loạt…, Cài đặt, Hướng dẫn (F1).
  - `test_queue_page_buttons`: thêm 2 `QueueItem` giả (theo `tests/test_render_queue*.py`), chưa chọn → `edit`
    disabled; chọn 1 → `edit`, `rename`, `open`, `remove` enabled; `requeue` disabled tới khi mục đó `finished`.
  - `test_export_has_no_queue_tree`: `not hasattr(win.export_tab, "queue")`; sau khi thêm mục, nhãn chân trang Xuất
    chứa "1 chờ"; bấm "Xem" → `stack.currentIndex()==QUEUE_PAGE`.
  - `test_sidebar_count`: chữ nút Hàng đợi là "Hàng đợi (2)".
  - `test_requeue_button`: mục `finished` + bấm `requeue` → trạng thái về chờ, phát `edited`.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_queue_page.py` → FAIL.
- [ ] **Step 3: Tạo `queue_page.py`:**
  - chuyển khối giao diện và các hàm hàng đợi từ `export_tab.py` sang, giữ chú thích / F2 / nhấp đúp / chuột phải;
  - thêm hàng nút `actions`;
  - thêm màn hình trống: lời mời + hai nút "Sang trang Xuất" (`addHereRequested`) và "Xuất hàng loạt…".
- [ ] **Step 4: Sửa `main_window.py`:**
  - **Thanh bên mới**, theo spec mục 2:
    - nhãn nhóm `self.steps_label` = "Làm video dài", nhóm mới "Công cụ nhanh", `self.util_label` = "Hệ thống";
    - giữ `nav` id 0–4 cho Video / Nhạc / Xuất / Cài đặt / Hướng dẫn;
    - Hàng đợi id `QUEUE_PAGE`;
    - Tải video / Cắt vẫn là nút `nav` có id `DOWNLOAD_PAGE` / `CUT_PAGE`;
    - "Lọc tạp âm file…" và "Xuất hàng loạt…" là nút hành động như cũ.
  - Thêm `self.queue_page` vào `self.stack`. Trình phát ẩn ở trang này (như Cài đặt).
  - Cập nhật nhãn "Hàng đợi (N)" ở chỗ đang đặt "Xuất file (N chờ)" (`:1089-1113`). Nhãn Xuất file bỏ số.
  - Các chỗ trước gọi `go_to(2)` để cho xem hàng đợi (chạy hàng đợi, `ResumeQueueDialog`) → `go_to(QUEUE_PAGE)`.
- [ ] **Step 5: Sửa `queue_dialogs.QueueAddedDialog`:** thêm nút "Xem hàng đợi". Kết quả trả về theo kiểu các nút đang
  có; `main_window` xử lý bằng `go_to(QUEUE_PAGE)`.
- [ ] **Step 6: Sửa 3 file `*_check.py`** theo tên mới.
- [ ] **Step 7: Chạy lại:**
  - `RUNPY tests/test_queue_page.py tests/test_declutter.py tests/test_render_queue*.py`;
  - `.venv/Scripts/python.exe tests/queue_flow_check.py 'E:\ktls_ux_tmp\qf'`, cũng vậy cho `smart_flow_check.py`,
    `tools_check.py`;
  - tất cả PASS.
- [ ] **Step 8: Commit** — "Thanh bên nhóm lại, Hàng đợi thành trang riêng có nút Sửa / Đổi tên / Chạy lại / Mở thư mục".

### Task 5: Cài đặt dưới trình phát (khung inspector) + 4 thẻ

**Files:**
- Modify: `loopstation/ui/main_window.py:822-840` (`self.work`), `_adapt_pages`, `go_to` / chỗ ẩn hiện `viewer` `:947`
- Modify: `loopstation/ui/video_tab.py`:
  - `:633-640` (bỏ `settings_btn`);
  - `:645-835` (chia lại thẻ, trả `inspector()`);
  - `adapt` `:1609`;
  - `_fit_tabs`;
  - chấm ● `:2207-2211`.
- Modify: `loopstation/ui/widgets.py` `adapt_tab` / `adapt_split` (chỉ nếu Video còn gọi)
- Test: `tests/test_inspector_layout.py` (mới), `tests/layout_audit.py`

**Interfaces:**
- Consumes: (không phụ thuộc task trước).
- Produces:
  - `VideoTab.inspector() -> QWidget`: khung chứa `right_tabs`, trả cùng một đối tượng mỗi lần.
  - `right_tabs` 4 thẻ, thứ tự và khoá `self.TAB_KEYS = ("length","frame","audio","look")`, nhãn "Độ dài", "Khung hình",
    "Tiếng", "Màu && Logo".
  - `VideoTab.show_tab(key: str)`.
  - `MainWindow.right_split: QSplitter` (dọc: `viewer` | `self.inspector_stack`). QSettings `ui/viewer_split`.
  - Trang không có inspector → `inspector_stack` ẩn.

- [ ] **Step 1: Viết test hỏng** `tests/test_inspector_layout.py`, tham số hoá `font_pt` ∈ {10, 12} (Review Focus 5):
  - `test_settings_visible_1440`: `win.resize(1440,900)`, mở `Mau-Test/Du-an-mau - 3 tieng.lsproj`, `go_to(0)`, pump →
    với mỗi i, hình chữ nhật của `tabBar().tabRect(i)` (đổi sang toạ độ cửa sổ) nằm trọn trong `win.rect()` và
    `video_tab.right_tabs.isVisible()`.
  - `test_inspector_under_player`: `right_tabs` là con cháu của `win.right_split.widget(1)`; `viewer` là
    `right_split.widget(0)`.
  - `test_inspector_hidden_on_music_export`: `go_to(1)` / `go_to(2)` → `inspector_stack.isVisible()` False;
    `go_to(0)` → True.
  - `test_tab_contents`:
    - thẻ "frame" chứa `video_tab.fit`, `image_dur`, `fade_out`;
    - thẻ "audio" chứa `video_tab.source`, `denoise`;
    - thẻ "length" chứa `target`, `order`, `intro`.
  - `test_split_state_remembered`: đổi `right_split.setSizes`, gọi hàm lưu khi đóng → QSettings `ui/viewer_split`
    có giá trị.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_inspector_layout.py` → FAIL.
- [ ] **Step 3: Sửa `video_tab.py`:**
  - chia `tab2` thành `tab_frame` (`g_img`) và `tab_audio` (`g_audio`);
  - đặt icon cho 4 thẻ;
  - `right_panel` thôi nằm trong `split` của trang: `split` chỉ còn cột trái, hoặc bỏ `split` dùng `left` trực tiếp;
  - `inspector()` trả `right_panel`;
  - `adapt()` không còn xếp dọc;
  - bỏ `settings_btn`;
  - chấm ● tính riêng cho thẻ Khung hình (`fit != letterbox` hoặc `fade_out != 3.0`) và thẻ Tiếng (`source != mix`).
- [ ] **Step 4: Sửa `main_window.py`:**
  - `self.right_split = QSplitter(Vertical)` gồm `viewer` + `self.inspector_stack` (`QStackedWidget`, trang 0 là
    `video_tab.inspector()`);
  - `self.work.addWidget(self.right_split)` thay cho `viewer`;
  - kích thước mặc định: trình phát cao `max(40 % cột, bề rộng cột × 9/16 + phần nút của PreviewPanel)`;
  - lưu / khôi phục `ui/viewer_split`;
  - chỗ đang `viewer.setVisible(on_steps)` thì ẩn / hiện `right_split`, inspector chỉ hiện ở trang 0;
  - "Khung lớn" (`_toggle_wide_viewer`) vẫn đổi bề rộng `self.work` như cũ.
- [ ] **Step 5: Chạy lại:**
  - `RUNPY tests/test_inspector_layout.py tests/test_aspect_fit.py tests/test_declutter.py`;
  - `.venv/Scripts/python.exe tests/layout_audit.py 'E:\ktls_ux_tmp\la'`;
  - `.venv/Scripts/python.exe tests/clickable_check.py 'E:\ktls_ux_tmp\cc'`;
  - tất cả PASS.
- [ ] **Step 6: Commit** — "Trang Video: cài đặt nằm dưới trình phát, 4 thẻ Độ dài / Khung hình / Tiếng / Màu & Logo".

### Task 6: Thẻ Khung hình = khung xuất + cách lấp khung; trang Xuất còn dòng tóm tắt

**Files:**
- Create: `loopstation/ui/frame_panel.py`
- Modify: `loopstation/ui/video_tab.py` (`g_img` `:724-738`, `fit` / `crop_keep` combos, `_apply_fit_choice`, `load` /
  `collect`)
- Modify: `loopstation/ui/export_tab.py`:
  - bỏ `self.resolution`, `fmt_hint`, `match_btn` khỏi form `:58-60,:143-161,:582,:602,:625,:760-778`;
  - thêm dòng tóm tắt.
- Modify: `loopstation/ui/main_window.py` (`collect_project` `:1281`, `load_project`, chỗ gọi `export_tab.set_source`,
  tín hiệu "Đổi")
- Modify: `loopstation/ui/batch_dialog.py` (dòng "Khung xuất: …")
- Test: `tests/test_frame_panel.py` (mới), `tests/test_aspect_fit.py`

**Interfaces:**
- Consumes: Task 1 (`frame_key`, `parse_frame_key`, `frame_size`, `frame_label`, `resolution_size`,
  `output_advice`); Task 5 (`VideoTab.show_tab("frame")`).
- Produces:
  - `class FramePanel(QWidget)`, tín hiệu `changed`:
    - `key() -> str`, `set_key(key: str)`;
    - `set_source(src: tuple[int, int, float] | None, out_fps: float)`: dòng gợi ý + nút "Theo clip gốc", chuyển từ
      `ExportTab.set_source` / `_match_source`.
    - Gồm `self.ratio` (`Segmented`: 16:9 · 9:16 · 1:1 · 4:5 · Theo clip đầu) và `self.size` (`Segmented`: 720 · 1080 ·
      2K · 4K, ẩn khi Theo clip đầu).
  - Trong `VideoTab`:
    - `self.frame = FramePanel(...)`, đầu thẻ Khung hình;
    - `self.fit` là combo 6 mục `letterbox, blur, crop, crop_l, crop_r, stretch`, nhãn như `aspect_hint.choices` +
      "Kéo giãn đầy khung";
    - bỏ `crop_keep`;
    - tiles `fit_tiles` hiện khi có clip khác tỉ lệ, khi không có thì hiện `fit_note` "Mọi clip đúng tỉ lệ khung —
      chưa cần lấp khung".
  - `ExportTab`:
    - `set_frame_summary(text: str)`, tín hiệu `frameEditRequested`;
    - `collect()` giữ `resolution` = giá trị nhận qua `set_resolution_key(key)`.
  - `main_window`:
    - `collect_project` đặt `export.resolution = video_tab.frame.key()`;
    - `load_project` gọi `video_tab.frame.set_key(proj.export.resolution)`;
    - `frameEditRequested` → `go_to(0)` + `video_tab.show_tab("frame")`.
  - `BatchDialog` hiện `frame_label(template.export.resolution)` + tên cách lấp khung + chất lượng, kèm "đổi ở trang
    Video › Khung hình".

- [ ] **Step 1: Viết test hỏng** `tests/test_frame_panel.py`:
  - `test_roundtrip_old_keys` (Review Focus 4): với `key` ∈ {`1080p`,`vertical`,`square`,`source`,`4k`,`4:5@1080`},
    `p.set_key(key); p.key() == key`.
  - `test_size_hidden_for_source`: chọn "Theo clip đầu" → `p.size.isHidden()`.
  - `test_pick_emits_changed_and_new_key`: chọn 4:5 + 1080 → `changed` phát một lần, `key()=="4:5@1080"`.
  - `test_project_roundtrip`: `MainWindow`, dự án có `export.resolution="vertical"`, `video.fit="stretch"` →
    `load_project`, `collect_project()` → `resolution=="vertical"`, `fit=="stretch"`; ô `fit` hiện "Kéo giãn".
  - `test_export_summary_and_jump`: nhãn tóm tắt của trang Xuất chứa "1080×1920"; phát `frameEditRequested` →
    `stack.currentIndex()==0`, `right_tabs.currentIndex()==1`.
  - `test_fit_note_when_all_match`: dự án chỉ có clip 16:9, khung 1080p → `fit_note` hiện chữ "Mọi clip đúng tỉ lệ";
    `fit_tiles` ẩn.
  - `test_batch_dialog_shows_frame`: `BatchDialog(template, settings)` có nhãn chứa `frame_label(...)`.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_frame_panel.py` → FAIL.
- [ ] **Step 3: Viết `frame_panel.py`** và sửa `video_tab.py`. `crop_keep` gộp vào `fit`; đọc dự án cũ có
  `fit="crop"` + giá trị giữ cũ theo đúng cách `ae4ffe9` đang lưu (`crop_l` / `crop_r` là giá trị `fit`).
- [ ] **Step 4: Sửa `export_tab.py`** (dòng tóm tắt `Khung 1080×1080 (1:1) · Nền mờ — Đổi`), `main_window.py` và
  `batch_dialog.py`. `main_window` cập nhật tóm tắt mỗi lần `recompute` / đổi khung.
- [ ] **Step 5: Chạy lại** `RUNPY tests/test_frame_panel.py tests/test_aspect_fit.py tests/test_cloud_export.py
  tests/test_batch.py` + lint → PASS.
- [ ] **Step 6: Commit** — "Khung xuất gộp ở thẻ Khung hình: tỉ lệ + cỡ + cách lấp khung; trang Xuất còn dòng tóm tắt".

### Task 7: Bảng clip — biểu tượng ghim / mở đầu, thanh "Dòng đã chọn", dòng trạng thái một dòng

**Files:**
- Modify: `loopstation/ui/widgets.py` (lớp bảng dùng chung cho clip + playlist)
- Modify: `loopstation/ui/video_tab.py`:
  - cột `:28`;
  - hàng công cụ `:271-464`;
  - dải `:551-613`;
  - `_toggle_pin` `:1203`, `_toggle_opener` `:1178`;
  - `_toggle_preview` `:899`.
- Modify: `loopstation/ui/music_tab.py:86,678` (biểu tượng ghim bài)
- Test: `tests/test_row_marks.py` (mới)

**Interfaces:**
- Consumes: Task 5 (bố cục cột trái).
- Produces:
  - `widgets` thêm `@dataclass Mark: key: str; icon: str; tip: str; is_on: Callable[[QTreeWidgetItem], bool];
    toggle: Callable[[QTreeWidgetItem], None]`.
  - Lớp bảng thêm `set_marks(col: int, marks: list[Mark])`:
    - vẽ các biểu tượng trong cột `col` bằng delegate: bật = token `accent_text`, tắt = `text_muted` mờ;
    - bấm trúng biểu tượng gọi `toggle(item)`;
    - tooltip theo biểu tượng dưới chuột.
  - `VideoTab`:
    - `COL_MARK = 9` (thêm cuối, `header().moveSection` về ngay sau ô tick);
    - marks `pin` + `opener`;
    - tooltip pin khi thứ tự ≠ Ngẫu nhiên: "chỉ có tác dụng khi Thứ tự clip là Ngẫu nhiên".
  - `MusicTab`: mark `pin`.
  - `VideoTab.sel_bar` (luôn hiện):
    - `sel_label`: "N dòng đã chọn" / "Bôi đen dòng để chỉnh nhiều dòng một lúc";
    - hàng Lặp: `bulk` với menu ▾ thành nút riêng, `Áp dụng`, `Chọn đoạn…`, `Nhân bản`, Hoàn tác;
    - hàng Cắt: Bỏ đầu / Bỏ cuối / Áp dụng cắt / Lấy toàn bộ;
    - hàng Nối: Nối loop / Sang clip / Áp dụng nối / Xem thử nối / Tự giãn;
    - các nút cần dòng chọn bị tắt khi chưa chọn, tooltip nói lý do;
    - bỏ `more_tools` ("Cắt & hoà hình ▾").
  - `VideoTab.status_line`:
    - một `QLabel` cắt chữ `ElidedLabel` + nút `Xem thứ tự` (thay `preview_toggle`), `Trộn lại`, `Thêm vào hàng đợi`;
    - "Dùng thứ tự này", "Đổi mẫu…", "Xem đủ thứ tự…" chuyển vào khối chi tiết (`self.preview`);
    - lỗi thì `theme.tag(..., tone="warn")`.

- [ ] **Step 1: Viết test hỏng** `tests/test_row_marks.py`. Dùng `VideoTab` thật, 3 clip mẫu từ `Mau-Test`:
  - `test_pin_click_toggles_and_undo`: gọi hàm bấm của delegate tại biểu tượng pin dòng 0 (dùng `QTest.mouseClick` vào
    `visualRect` của ô `COL_MARK`, phần nửa trái) → `collect().clips[0]` có ghim; Ctrl+Z → hết ghim.
  - `test_opener_click`: phần nửa phải → dòng 0 thành clip mở đầu.
  - `test_mark_column_position`: `header().visualIndex(COL_MARK) == 1`.
  - `test_sel_bar_states`: chưa chọn → `sel_label` có "Bôi đen", nút Áp dụng tắt; chọn 2 dòng → "2 dòng đã chọn";
    bulk=5, Áp dụng → hai dòng số lần phát 5.
  - `test_no_collapsed_tools`: `not hasattr(tab, "more_tools")`; ô Bỏ đầu nhìn thấy (`isVisibleTo(tab)`).
  - `test_status_line_single_line`: chiều cao `status_line` ≤ 2 × `fontMetrics().height()` + 16; chứa "Sẵn sàng".
  - `test_music_pin_icon`: `MusicTab` có mark `pin`; bấm → bài ghim.
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_row_marks.py` → FAIL.
- [ ] **Step 3: Viết `Mark` + `set_marks`** trong `widgets.py`.
- [ ] **Step 4: Sửa `video_tab.py`, `music_tab.py`** theo Interfaces. Chuột phải và phím tắt giữ nguyên.
- [ ] **Step 5: Chạy lại** `RUNPY tests/test_row_marks.py tests/test_declutter.py tests/test_audit_189_edit.py` +
  `tests/sequence_check.py`, `tests/keys_check.py`, `tests/input_check.py` (đối số thư mục tạm) → PASS.
- [ ] **Step 6: Commit** — "Bảng clip: ghim / clip mở đầu bấm được trên dòng, thanh Dòng đã chọn luôn hiện, dòng trạng
  thái gọn".

### Task 8: Sửa nhãn và gom chỗ rải rác

**Files:**
- Modify: `loopstation/ui/main_window.py` (nhãn "Lọc tạp âm file…"; bỏ `range_bar` khỏi dock dòng thời gian `:817`)
- Modify: `loopstation/ui/home_page.py:31` (ô Lọc tạp âm → "Lọc tạp âm file")
- Modify: `loopstation/ui/denoise_dialog.py` (tiêu đề hộp)
- Modify: `loopstation/ui/video_tab.py:1017-1046` ("Lọc tiếng gốc clip"), `:246` (bỏ tooltip cột Nhạc)
- Modify: `loopstation/ui/mixer_panel.py:118-137` ("Lọc tiếng gốc clip:")
- Modify: `loopstation/ui/music_tab.py` (đặt `range_bar` đầu trang, dưới dòng tóm tắt)
- Modify: `loopstation/ui/download_page.py` (nút "Chỉ tải đoạn…")
- Modify: `loopstation/ui/batch_dialog.py` (nút "Âm lượng riêng…")
- Test: `tests/test_labels_tidy.py` (mới); sửa test kiểm nhãn cũ (`grep -rn "Lọc tạp âm" tests`)

**Interfaces:**
- Consumes: `DownloadPage._ask_section(entry)`, `BatchDialog._edit_volume(row)` / `_reset_volume(row)`.
- Produces:
  - `DownloadPage.section_btn`: bật khi đúng 1 dòng `pending` / `error` được bôi đen.
  - `BatchDialog.volume_btn`: bật khi chọn một thư mục.
  - `MusicTab.range_bar` là con cháu của `music_tab`.

- [ ] **Step 1: Viết test hỏng** `tests/test_labels_tidy.py`:
  - `test_denoise_names`: nút thanh bên có "Lọc tạp âm file…"; tiêu đề thẻ Video có "Lọc tiếng gốc clip"; mixer có
    "Lọc tiếng gốc clip"; trang Bắt đầu có "Lọc tạp âm file".
  - `test_range_bar_on_music_page`: `win.music_tab.isAncestorOf(win.music_tab.range_bar)`; dock dòng thời gian không
    chứa nó; đổi "Nhạc chạy từ" vẫn đồng bộ tay kéo ♪ (`timeline` đọc cùng giá trị như test hiện có của `music_range`).
  - `test_section_button`: `DownloadPage` với một entry `pending` giả, chưa chọn → `section_btn` tắt; chọn → bật; bấm
    (monkeypatch `_ask_section`) → được gọi với đúng entry.
  - `test_batch_volume_button`: `BatchDialog` với thư mục mẫu, chọn dòng 0 → `volume_btn` bật; bấm (monkeypatch
    `_edit_volume`) → gọi với 0.
  - `test_no_stale_music_tooltip`: không tooltip header nào của bảng clip chứa "Bấm ô để chọn nhạc".
- [ ] **Step 2: Chạy, thấy hỏng** — `RUNPY tests/test_labels_tidy.py` → FAIL.
- [ ] **Step 3: Sửa các file** theo Interfaces. Chuột phải giữ nguyên.
- [ ] **Step 4: Chạy lại** `RUNPY tests/test_labels_tidy.py tests/test_download_page.py tests/test_batch.py
  tests/test_denoise.py` + `tests/batch_kinds_check.py`, `tests/batch_volume_check.py` → PASS.
- [ ] **Step 5: Commit** — "Nhãn rõ hơn: Lọc tạp âm file / Lọc tiếng gốc clip, khoảng nhạc ở trang Nhạc, nút Chỉ tải
  đoạn, Âm lượng riêng".

### Task 9: Hướng dẫn, sổ tay, ảnh, chạy toàn bộ test

**Files:**
- Modify: `loopstation/ui/help_page.py` / `help_hub.py`: chủ đề thanh bên, trang Video, Khung hình, Hàng đợi, Cắt & đổi
  tỉ lệ. Màu viết dạng `@c:token@`.
- Modify: `docs/So-tay-KT-Loop-Station.html`: các mục tương ứng, thêm "Đổi tỉ lệ hàng loạt 500 video".
- Modify: `tests/make_help_images.py` / `tools/shots.py` nếu tên trang hoặc chỉ số đổi; `assets/help/*.png` chụp lại.
- Test: `tests/help_check.py`

- [ ] **Step 1: Viết lại nội dung hướng dẫn và sổ tay.** Dùng đúng nhãn mới, nói bằng việc làm: "Kéo cả thư mục 500
  video vào thẻ Đổi tỉ lệ → chọn 1:1 → bấm Đổi tỉ lệ".
- [ ] **Step 2: Chụp lại ảnh** bằng `.venv/Scripts/python.exe tests/make_help_images.py` và
  `tools/shots.py --out E:\ktls_ux_tmp\after`. Xem lại từng ảnh, không có chữ bị cắt.
- [ ] **Step 3: Chạy toàn bộ test trên cả hai Python:**
  - `RUNPY tests -q` với `.venv/Scripts/python.exe` rồi với `python`;
  - mọi `tests/*_check.py` trừ `download_check.py`, mỗi cái với một thư mục tạm riêng trên ổ E, trên cả hai Python;
  - tất cả PASS. Lỗi nào thì sửa tận gốc (`superpowers:systematic-debugging`) rồi chạy lại.
- [ ] **Step 4: Commit** — "Hướng dẫn + sổ tay: thanh bên mới, Hàng đợi, Khung hình, Đổi tỉ lệ hàng loạt". Dọn
  `E:\ktls_ux_tmp`.

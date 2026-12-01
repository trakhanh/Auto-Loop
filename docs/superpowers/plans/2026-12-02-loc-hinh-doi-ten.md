# Lọc hình + Đổi tên hàng loạt — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mang hai chức năng của app ChonHinh (lọc bản render theo cảnh, đổi tên hàng loạt) vào KT Loop Station. Hai công cụ đặt
thành hai trang riêng, và làm dễ hiểu hơn bản cũ.

**Architecture:**
- Lõi không dùng Qt, gồm ba file:
  - `core/scenes.py`: nhóm theo số cảnh, kịch bản;
  - `core/culling.py`: thùng rác, tiến độ, báo cáo, ghi chú;
  - `core/renamer.py`: tính tên mới, đổi hai bước, nhật ký hoàn tác lưu đĩa.
- Giao diện gồm hai trang mới `ui/rename_page.py`, `ui/cull_page.py` (và file con cho phần media / xem lại).
- Cắm vào thanh bên nhóm "Công cụ nhanh", và thêm ô ở trang Bắt đầu.

**Tech Stack:** Python 3, PySide6 (kể cả QtMultimedia), FFmpeg đi kèm app, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-loc-hinh-doi-ten-design.md` (mục 6 là các quyết định chi tiết, ràng buộc như phần
còn lại). Hành vi gốc ChonHinh (file:dòng):
`C:\Users\sunme\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc\side-session-notes\local_e892b0b6-247a-47d5-ad58-c0adffadfefd\chonhinh-loc-hinh-spec.md`.
Mã gốc: `D:\ChonHinh` (chỉ đọc).

## Global Constraints

- Không xoá hẳn file nào. "Loại" = chuyển vào `<thư mục>/.chonhinh_rac`. "Dọn rác tạm" = `QFile.moveToTrash` (Thùng rác
  Windows).
- Không ghi đè file nào. Đổi tên trùng → " (2)". Rác trùng → `_1`, `_2`.
- Không thêm thư viện (không cv2, không send2trash). Ảnh đầu video dùng FFmpeg (`core.ffmpeg_tools`).
- Giữ tương thích file của ChonHinh: `.chonhinh_rac`, `.renderrefine_notes.json` (`{basename: text}`, UTF-8,
  `ensure_ascii=False`, indent 2), `culling_report.txt`.
- Lint (có test kiểm):
  - không mã màu hex trong `loopstation/ui`;
  - tối đa 3 lần `setStyleSheet` ngoài `theme.py`;
  - nhãn QLabel dùng một "&", chỉ nút / QAction dùng "&&".
- Không chế độ ẩn tính năng. Không tự đổi cài đặt người dùng. Cài đặt theo người dùng nằm trong QSettings `cull/*`, `rename/*`.
- Test luôn cô lập:
  - `KTLS_DATA_DIR=<thư mục tạm trên ổ E>`, `KTLS_SETTINGS_ORG=KTLoopStation-Test`, `KTLS_NO_UPDATE=1`,
    `QT_QPA_PLATFORM=offscreen`, `PYTHONIOENCODING=utf-8`;
  - TMP / TEMP / `--basetemp` trên ổ E, mỗi task một thư mục riêng `E:\ktls_ux_tmp\<task>`, xoá khi xong;
  - không chạy pytest toàn bộ khi phiên khác đang chạy pytest.
- Không xoá / dọn `%LOCALAPPDATA%\KTLoopStation`, `HKCU\Software\KTLoopStation`. Không tắt app anh đang chạy.
- Commit:
  - add từng file theo tên; không add các file rác ở gốc repo (`5`, `Path`, `QAbstractButton`, `int`, `30`, `None`,
    `QTreeWidgetItem`);
  - message tiếng Việt kết thúc `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`;
  - không push, không phát hành.
- Chỉ số trang mới: `CULL_PAGE = 9`, `RENAME_PAGE = 10`. Không đổi các số 0–8.

**Lệnh test chuẩn** (Git Bash, từ `E:\LoopStation`):
```bash
export KTLS_DATA_DIR='E:\ktls_ux_tmp\<task>\data' KTLS_SETTINGS_ORG=KTLoopStation-Test KTLS_NO_UPDATE=1 \
  QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 TMP='E:\ktls_ux_tmp\<task>\tmp' TEMP='E:\ktls_ux_tmp\<task>\tmp'
.venv/Scripts/python.exe -m pytest <test> -q --basetemp='E:\ktls_ux_tmp\<task>\bt'
```

## Review Focus

1. **Đổi vòng tên** (a → b, b → a cùng lượt) và **đổi khi một file đang mở** bởi trình phát của chính trang. Không mất file,
   không ghi đè; lỗi trả lại tên cũ. Test ở Task 3; trang Đổi tên dừng trình xem trước trước khi chạy (Task 4).
2. **Thư mục 300+ file / tên tiếng Việt có dấu / tên có `%`, `&`, dấu cách đôi.** Bảng và lưới vẫn mượt, tên không vỡ khi hiện
   (rich text phải `html.escape`). Test ở Task 4 và 5.
3. **Loại file đang được trình phát của trang giữ** (Windows khoá file). Trang phải dừng và nhả nguồn (`setSource(QUrl())`)
   trước khi chuyển, sau đó thử lại. Test giả lập khoá ở Task 2; trang dừng player trước khi gọi ở Task 5.
4. **Thư mục rác hoặc ghi chú của ChonHinh có sẵn** (mở thư mục đã lọc dở ở app cũ). Đếm rác đúng, ghi chú đọc được, "Đã loại
   hết" đúng. Test ở Task 2 và 5 với thư mục mẫu dựng sẵn kiểu ChonHinh.
5. **Phím tắt khi đang gõ trong ô kịch bản / ghi chú / tên.** Phím 1–9, Space, Del không được kích hoạt; Space toàn cửa sổ không
   điều khiển trình phát chính trên hai trang mới. Test ở Task 5, 6.

---

### Task 1: `core/scenes.py` — nhóm theo cảnh, kịch bản

**Files:**
- Create: `loopstation/core/scenes.py`
- Test: `tests/test_scenes.py`

**Interfaces — Produces:**
- `MEDIA_EXTS = frozenset({".jpg", ".jpeg", ".png", ".mp4", ".mov", ".avi", ".mkv", ".wmv"})`
- `VIDEO_EXTS`, `IMAGE_EXTS`; `is_media(p)`, `is_video(p)`
- `SCENE_RE = re.compile(r"^(\d+)([_\-])")`
- `scene_of(name: str) -> int | None`
- `split_scene(stem: str) -> tuple[int | None, str]`: (số cảnh, phần đuôi sau dấu `_` / `-`).
  - `"5-TakeA"` → `(5, "TakeA")`;
  - `"5_"` → `(5, "")`;
  - `"abc"` → `(None, "abc")`.
- `natural_key(name: str) -> tuple`: phân biệt hoa thường thì không; số so theo giá trị.
- `scan(folder: Path, recursive: bool = False) -> list[Path]`:
  - chỉ file media;
  - bỏ tên bắt đầu "." và mọi thư mục bắt đầu "." (gồm `.chonhinh_rac`);
  - xếp theo `natural_key`.
- `group_by_scene(paths) -> tuple[dict[int, list[Path]], list[Path]]`: dict xếp theo số cảnh; mỗi cảnh xếp `natural_key`; list
  thứ hai là file không có số cảnh.
- `parse_script(text: str) -> list[str]`: mỗi dòng không trống (đã strip).
- `expected_scenes(script_count: int, detected_max: int, manual: int | None) -> int`:
  - `max(script_count, detected_max)` khi `manual is None`;
  - `max(manual, detected_max)` khi có `manual`.
- `missing_scenes(present: set[int], expected: int) -> list[int]`: các số 1..expected không có trong present.

- [ ] **Step 1: Viết test hỏng** `tests/test_scenes.py`:
  - `test_scene_of`: `"01_a.mp4"→1`, `"1-a.png"→1`, `"12.jpg"→None`, `"12 a.jpg"→None`, `"a_1.mp4"→None`.
  - `test_split_scene`: các ví dụ ở Interfaces.
  - `test_natural_key_orders_numbers`: `["10_a","2_a","1_b"]` → `["1_b","2_a","10_a"]`.
  - `test_scan_skips_dot_and_trash`: thư mục tạm có `.chonhinh_rac/5_x.mp4`, `.an.png`, `ghi.txt`, `5_a.mp4`, `con/6_b.png`.
    - `recursive=False` → chỉ `5_a.mp4`;
    - `recursive=True` → thêm `con/6_b.png`, không có file trong `.chonhinh_rac`.
  - `test_group_by_scene_merges_leading_zero`: `01_a`, `1_b`, `2_c`, `x.png` → `{1: [01_a, 1_b], 2: [2_c]}`, `[x.png]`.
  - `test_script_and_missing`:
    - `parse_script("Mở đầu\n\n  Cảnh hai \n")` → `["Mở đầu","Cảnh hai"]`;
    - `expected_scenes(2, 5, None)==5`; `expected_scenes(2, 5, 8)==8`;
    - `missing_scenes({1,3}, 4)==[2,4]`.
- [ ] **Step 2: Chạy, thấy hỏng** → ImportError.
- [ ] **Step 3: Viết `scenes.py`.**
- [ ] **Step 4: Chạy lại** `tests/test_scenes.py` → PASS.
- [ ] **Step 5: Commit** — "Lõi nhóm theo số cảnh + kịch bản cho Lọc hình / Đổi tên".

### Task 2: `core/culling.py` — thùng rác, hoàn tác, tiến độ, báo cáo, ghi chú

**Files:**
- Create: `loopstation/core/culling.py`
- Test: `tests/test_culling.py`

**Interfaces:**
- Consumes: Task 1 (`scan`, `group_by_scene`, `scene_of`, `missing_scenes`, `is_media`).
- Produces:
  - `TRASH_DIR = ".chonhinh_rac"`, `NOTES_FILE = ".renderrefine_notes.json"`, `PROGRESS_FILE = ".ktls_cull.json"`,
    `REPORT_FILE = "culling_report.txt"`.
  - `trash_dir(folder) -> Path`.
  - `move_to_trash(folder: Path, files: list[Path], retries: int = 10, delay: float = 0.1) -> list[tuple[Path, Path]]`:
    - file không còn thì bỏ qua;
    - đích trùng → `name_1.ext`…;
    - `PermissionError` thì thử lại;
    - vẫn lỗi → `OSError` nói tên file, sau khi trả lại các file đã chuyển của lượt đó.
  - `restore(pairs) -> tuple[list[Path], list[str]]`: (đã trả, lỗi). Chỗ cũ đã có file → `name (2).ext`.
  - `@dataclass UndoStep: pairs: list[tuple[Path, Path]]; notes: dict[str, str]; scene: int | None; kind: str` (`"trash"` |
    `"keep"` | `"skip"`).
  - `class UndoStack(max_steps=50)`: `push(step)`, `pop() -> UndoStep | None`, `clear()`, `__len__`.
  - `trash_stats(folder) -> tuple[int, int]`: số file, tổng byte.
  - `trashed_scenes(folder) -> set[int]`: số cảnh của các file trong rác (để phân biệt "Đã loại hết" với "Thiếu").
  - `empty_trash(folder, to_os_trash: Callable[[Path], bool]) -> int`:
    - đưa từng file / thư mục con trong rác qua `to_os_trash`;
    - tạo lại thư mục rỗng;
    - trả số mục đã đưa;
    - lỗi → `OSError`.
  - `load_progress(folder) -> dict[int, int]` / `save_progress(folder, done: dict[int, int])` / `clear_progress(folder)`:
    - `done` = {số cảnh: số bản lúc đánh dấu};
    - file JSON `{"v": 1, "done": {"5": 3}}`;
    - file hỏng → `{}`.
  - `scene_open(n_files: int, mark: int | None) -> bool`: True nếu `n_files > 1` và (`mark is None` hoặc `n_files > mark`).
  - `report_text(folder, kept: list[Path], trashed: list[Path], missing: list[int], expected: int, now: datetime) -> str`:
    - cùng khuôn ChonHinh (dòng "=" × 60);
    - tiêu đề "BÁO CÁO KẾT QUẢ CHỌN LỌC MEDIA - KT LOOP STATION";
    - mục "FILE GIỮ LẠI (n)" / "FILE ĐÃ LOẠI (n)" kèm MB;
    - cuối là "CẢNH BÁO THIẾU CẢNH … Cảnh số a, b" hoặc "Đã kiểm tra Cảnh 1–N".
  - `write_report(folder, text) -> Path`.
  - `export_kept(files: list[Path], dest: Path) -> tuple[int, list[str]]`: `copy2`, trùng → `_1`, `dest` = thư mục nguồn →
    `ValueError`.
  - `load_notes(folder) -> dict[str, str]` / `save_notes(folder, notes)`:
    - định dạng như ChonHinh;
    - ghi chú rỗng bỏ đi;
    - không còn ghi chú nào thì xoá file.
  - `rename_notes(folder, pairs: list[tuple[str, str]])`: đổi khoá theo basename.

- [ ] **Step 1: Viết test hỏng** `tests/test_culling.py`:
  - `test_move_and_restore_roundtrip`: chuyển 2 file → có trong `.chonhinh_rac`. `restore` → về chỗ cũ.
  - `test_trash_name_clash`: rác đã có `5_a.mp4` → file mới vào thành `5_a_1.mp4`.
  - `test_locked_file_retries_then_fails`: monkeypatch `shutil.move` ném `PermissionError` 3 lần rồi được → thành công.
    Luôn ném → `OSError` chứa tên file, và file đã chuyển trước đó trong lượt được trả lại.
  - `test_restore_never_overwrites`: chỗ cũ có file mới cùng tên → trả về thành `name (2).ext`.
  - `test_undo_stack_cap`: push 55 bước → `len==50`, `pop` trả bước mới nhất.
  - `test_trashed_scenes_and_stats`.
  - `test_empty_trash_uses_callback`: callback ghi lại đường dẫn và trả True → thư mục rác rỗng nhưng vẫn tồn tại.
  - `test_progress_roundtrip_and_corrupt`; `test_scene_open`: `(1,None)=False`, `(3,None)=True`, `(3,3)=False`, `(4,3)=True`.
  - `test_report_text_missing`: có "Cảnh số 2, 4" khi `missing=[2,4]`; có "Đã kiểm tra Cảnh 1–3" khi rỗng.
  - `test_export_kept_copies`: chép, nguồn vẫn còn, trùng → `_1`, cùng thư mục → `ValueError`.
  - `test_notes_compat_and_rename`:
    - ghi bằng `json.dumps(..., ensure_ascii=False, indent=2)` như ChonHinh → `load_notes` đọc đúng;
    - `rename_notes` đổi khoá;
    - lưu rỗng → file bị xoá.
- [ ] **Step 2: Chạy, thấy hỏng.**
- [ ] **Step 3: Viết `culling.py`.**
- [ ] **Step 4: Chạy lại** `tests/test_culling.py tests/test_scenes.py` → PASS.
- [ ] **Step 5: Commit** — "Lõi Lọc hình: thùng rác .chonhinh_rac, hoàn tác, tiến độ, báo cáo, ghi chú (tương thích ChonHinh)".

### Task 3: `core/renamer.py` — tính tên mới, đổi hai bước, hoàn tác lưu đĩa

**Files:**
- Create: `loopstation/core/renamer.py`
- Test: `tests/test_renamer.py`

**Interfaces:**
- Consumes: Task 1 (`split_scene`, `natural_key`), Task 2 (`rename_notes`, `PROGRESS_FILE` / `clear_progress`).
- Produces:
  - `@dataclass RenameRule: mode: str = "scene"` (`"scene"` | `"each"`)`; template: str = "{số}_{đuôi cũ}"; start: int = 1;
    digits: int = 2; no_scene: str = "number"` (`"number"` | `"keep"`).
  - `VARS = {"{số}", "{n}", "{đuôi cũ}", "{tên cũ}"}`.
  - `template_error(template: str) -> str`:
    - "" khi hợp lệ;
    - không có `{số}` / `{n}` → "Mẫu cần có {số}";
    - biến lạ → f"Không hiểu {xyz}".
  - `@dataclass Row: path: Path; new_name: str; status: str; reason: str = ""`.
    - status: `"same"` | `"rename"` | `"conflict"` | `"invalid"` | `"off"`;
    - `new_name` gồm đuôi file.
  - `plan(files: list[Path], rule: RenameRule, enabled: set[Path], overrides: dict[Path, str] | None = None) -> list[Row]`:
    - **Đánh số:**
      - theo từng thư mục cha, thứ tự `files` (người gọi đã xếp);
      - chế độ scene: các cảnh có ít nhất một file được bật, xếp theo số cảnh tăng dần, nhận `start`, `start+1`…; file không
        số cảnh theo `no_scene` (`number` → mỗi file một số tiếp sau cảnh cuối; `keep` → `same`);
      - chế độ each: mỗi file được bật một số, theo thứ tự `files`;
      - file không được bật → `"off"`, không chiếm số.
    - **Tên mới:**
      - `{số}` = `str(n).zfill(digits)`;
      - `{đuôi cũ}` = phần đuôi từ `split_scene`; file không số cảnh thì là cả tên cũ;
      - `{tên cũ}` = tên không đuôi file;
      - gộp `__` thành `_`, bỏ `_` / `-` / dấu cách ở hai đầu;
      - đuôi file giữ nguyên chữ hoa / thường;
      - `overrides[path]` (tên không đuôi) thay cho mẫu.
    - **Kiểm tra:**
      - ký tự `\/:*?"<>|`, tên trống, tên dành riêng Windows (CON, PRN, AUX, NUL, COM1–9, LPT1–9; không phân biệt hoa
        thường), tên kết thúc bằng "." hoặc dấu cách → `invalid` + lý do;
      - trùng tên mới (không phân biệt hoa thường) giữa các dòng cùng thư mục, hoặc với file khác sẵn có trong thư mục (không
        nằm trong lượt đổi) → `conflict`, `reason="trùng tên, sẽ thêm (2)"`;
      - tên mới giống tên cũ → `same`.
  - `summary(rows) -> tuple[int, int, int]`: (sẽ đổi = rename + conflict, trùng, lỗi).
  - `@dataclass RenameResult: done: list[tuple[Path, Path]]; errors: list[str]`.
  - `apply(rows, journal: Path) -> RenameResult`:
    - chỉ đổi các dòng `rename` / `conflict`;
    - bước 1 sang `<tên>.ktls_tmp` (cùng thư mục);
    - bước 2 sang tên cuối; đích có sẵn → " (2)", " (3)"…;
    - lỗi ở bước 1 → trả mọi file đã sang tên tạm về tên cũ và báo lỗi;
    - lỗi ở bước 2 với một file → file đó về tên cũ, các file khác vẫn xong;
    - ghi nhật ký `journal` (JSON, mới nhất trước, tối đa 20 lượt, mỗi lượt `{time, pairs:[[old,new]...]}`);
    - với mỗi thư mục có đổi: `rename_notes`, và `clear_progress` nếu có `PROGRESS_FILE`.
  - `journal_path() -> Path` = `ffmpeg_tools.data_dir() / "rename_journal.json"`.
  - `last_batch(journal) -> dict | None`: để giao diện ghi "lần trước đổi N file lúc HH:MM".
  - `undo_last(journal) -> RenameResult`:
    - đổi ngược lượt mới nhất theo hai bước;
    - file mới không còn → bỏ qua kèm lỗi "<tên> không còn";
    - tên cũ đã bị file khác chiếm → " (2)";
    - xong thì bỏ lượt đó khỏi nhật ký;
    - đổi lại ghi chú.

- [ ] **Step 1: Viết test hỏng** `tests/test_renamer.py` (file thật trong `tmp_path`):
  - `test_scene_mode_numbers_scenes`: `5_TakeA.mp4, 5_TakeB.mp4, 7_fly.mp4, 12_mua.MP4` → `01_TakeA.mp4, 01_TakeB.mp4,
    02_fly.mp4, 03_mua.MP4`.
  - `test_each_mode_and_start_digits`: each, start=9, digits=3, template `Canh_{số}` → `Canh_009`, `Canh_010`…
  - `test_legacy_n_and_template_errors`:
    - `"Canh_{n}"` hợp lệ;
    - `template_error("Canh")=="Mẫu cần có {số}"`;
    - `template_error("{số}_{xyz}")=="Không hiểu {xyz}"`.
  - `test_no_scene_number_or_keep`: `x.png` cuối danh sách → `number` thành `04_x.png`, `keep` thành `same`.
  - `test_unticked_keep_name_and_no_number`: bỏ tick cả cảnh 7 → cảnh 12 thành `02`; bỏ tick một file của cảnh 5 → file đó
    `off`.
  - `test_overrides`: override `"mo_dau"` → `mo_dau.mp4`.
  - `test_invalid_names`: override `"a:b"`, `""`, `"con"`, `"x."` → `invalid` kèm lý do.
  - `test_conflict_with_existing_file`: thư mục có sẵn `01_TakeA.mp4` không trong lượt → `conflict`. `apply` → `01_TakeA
    (2).mp4`, file cũ còn nguyên.
  - `test_swap_names_two_phase`: `a.mp4 → b.mp4` và `b.mp4 → a.mp4` (overrides) → nội dung đổi chỗ đúng, không mất file.
  - `test_phase1_failure_rolls_back`: monkeypatch `os.rename` lỗi ở file thứ 2 → mọi file về tên cũ, không còn `.ktls_tmp`.
  - `test_undo_after_restart`: `apply` → tạo lại đối tượng / đọc lại journal → `undo_last` → tên cũ, nhật ký bớt một lượt.
  - `test_undo_when_file_gone`: xoá một file mới → `undo_last` trả các file còn lại, `errors` có tên file đã mất.
  - `test_notes_follow_rename_and_progress_cleared`: có `.renderrefine_notes.json` và `.ktls_cull.json` → sau `apply` ghi chú
    mang tên mới, tiến độ bị xoá.
  - `test_per_folder_numbering`: hai thư mục, mỗi thư mục bắt đầu lại từ `01`.
- [ ] **Step 2: Chạy, thấy hỏng.**
- [ ] **Step 3: Viết `renamer.py`.**
- [ ] **Step 4: Chạy lại** `tests/test_renamer.py tests/test_culling.py tests/test_scenes.py` → PASS.
- [ ] **Step 5: Commit** — "Lõi Đổi tên hàng loạt: theo cảnh / từng file, số 01, báo trùng / lỗi trước, đổi hai bước, hoàn tác
  sau khi tắt app".

### Task 4: Trang Đổi tên hàng loạt + chỗ đặt trên thanh bên / trang Bắt đầu

**Files:**
- Create: `loopstation/ui/rename_page.py`
- Modify:
  - `loopstation/ui/main_window.py` (thanh bên nhóm Công cụ nhanh, `RENAME_PAGE = 10`, `go_to`, `TOOL_PAGES` / ẩn trình phát
    như trang Cài đặt, nhãn MỚI `new/rename_seen`);
  - `loopstation/ui/home_page.py` (ô `"rename"`);
  - `loopstation/ui/icons.py` (biểu tượng nếu thiếu).
- Test: `tests/test_rename_page.py`; sửa test thứ tự thanh bên có sẵn (`tests/test_queue_page.py::test_sidebar_groups`).

**Interfaces:**
- Consumes: Task 3 (`RenameRule`, `plan`, `summary`, `apply`, `undo_last`, `last_batch`, `journal_path`, `template_error`),
  Task 1 (`scan`, `natural_key`, `scene_of`).
- Produces:
  - `class RenamePage(QWidget)`, tín hiệu `notice(str, str)`, `busyChanged(bool)`.
  - `add_paths(paths: list[str])` (thư mục theo ô "Cả thư mục con", file lẻ).
  - `set_files(paths: list[Path], mode: str = "scene")` cho Lọc hình gọi ("Sang Đổi tên").
  - `rows() -> list[Row]`, `run()`, `undo()`, `save()`.
  - Các widget test dùng: `table` (QTreeWidget, cột 0 tick + tên cũ, cột 1 tên mới, cột 2 thư mục), `mode_box` (`Segmented`,
    data `"scene"` / `"each"`), `template_edit`, `start_spin`, `digits_box` (`Segmented` 1 / 2 / 3 / 4), `no_scene_box`,
    `summary_label`, `run_btn`, `undo_btn`, `recursive_chk`.
  - QSettings: `rename/mode`, `rename/template`, `rename/start`, `rename/digits`, `rename/no_scene`, `rename/recursive`,
    `rename/sort` (`"scene"` | `"name"`).
- Theo spec mục 2:
  - nút chèn `[số]` `[đuôi cũ]` `[tên cũ]`;
  - dòng ví dụ lấy từ file thật;
  - cảnh báo khi tên mới không bắt đầu bằng số cảnh;
  - hộp xác nhận có danh sách cũ → mới, và nói trước nếu tiến độ lọc của thư mục sẽ bị xoá;
  - dòng tóm tắt; nút chạy tắt khi có lỗi, có chú thích lý do;
  - Ctrl+Z = Hoàn tác (hỏi lại); Del = bỏ dòng khỏi danh sách.
- Thanh bên, nhóm Công cụ nhanh: Tải video · Cắt & đổi tỉ lệ · **Lọc hình** (để chỗ cho Task 5; nút có thể thêm ở Task 5) ·
  **Đổi tên hàng loạt** · Lọc tạp âm file… · Xuất hàng loạt…
- Trang Bắt đầu: ô `("rename", …, "Đổi tên hàng loạt", "Đánh số theo cảnh hoặc từng file, xem trước tên mới", "5_TakeA →
  01_TakeA, không ghi đè, hoàn tác được")`.

- [ ] **Step 1: Viết test hỏng** `tests/test_rename_page.py`. Thư mục mẫu gồm `5_TakeA.mp4`, `5_TakeB.mp4`, `7_fly.png`,
  `x.png`, `Tên & %có dấu.png` (file rỗng là đủ).
  - `test_live_preview_updates`: gõ mẫu `Canh_{số}` → cột 1 dòng đầu thành `Canh_01.mp4` ngay, không cần bấm. Đổi
    `digits_box` 3 → `Canh_001.mp4`.
  - `test_modes_and_example_line`: chuyển `each` → các file nhận số khác nhau. Dòng ví dụ có `5_TakeA` và `→`.
  - `test_untick_and_summary`: bỏ tick một dòng → dòng tóm tắt giảm 1, dòng đó hiện giữ nguyên.
  - `test_invalid_template_disables_run`: mẫu `Canh` → `run_btn` tắt, chú thích có "Mẫu cần có {số}".
  - `test_override_by_double_click`: nháy đúp cột 1 rồi gõ `mo_dau` → tên mới `mo_dau.mp4`, dòng có dấu ✎.
  - `test_run_and_undo`:
    - monkeypatch hộp xác nhận = Yes;
    - `run()` → file trên đĩa mang tên mới, bảng quét lại;
    - `undo()` → tên cũ;
    - `undo_btn` chú thích có số file.
  - `test_special_names_render`: dòng `Tên & %có dấu.png` hiện đúng chữ.
  - `test_sidebar_and_home`: nút thanh bên "Đổi tên hàng loạt" mở `RENAME_PAGE`. Ô `"rename"` ở trang Bắt đầu mở trang. Nhãn
    MỚI dùng `new/rename_seen`. Trình phát chính bị ẩn trên trang.
- [ ] **Step 2: Chạy, thấy hỏng.**
- [ ] **Step 3: Viết `rename_page.py`** và sửa `main_window.py`, `home_page.py`.
- [ ] **Step 4: Chạy lại:**
  - `tests/test_rename_page.py tests/test_queue_page.py tests/test_cut_main.py tests/test_declutter.py` + test lint;
  - `tests/clickable_check.py`, `tests/layout_audit.py` (đối số thư mục tạm);
  - tất cả PASS.
- [ ] **Step 5:** Chụp offscreen 1440×900 trang Đổi tên với thư mục mẫu → `E:\ktls_ux_tmp\shots\r4-*.png`, tự xem lại.
- [ ] **Step 6: Commit** — "Đổi tên hàng loạt: trang riêng, xem trước tên mới ngay, báo trùng / lỗi, hoàn tác".

### Task 5: Trang Lọc hình — thẻ Lọc (lưới, 1-vs-1, phím, rác, tiến độ, danh sách cảnh)

**Files:**
- Create:
  - `loopstation/ui/cull_page.py` (trang + thẻ Lọc);
  - `loopstation/ui/cull_media.py` (ô media: ảnh phóng / kéo đồng bộ, video QtMultimedia, ảnh đầu video bằng FFmpeg có cache,
    ô lưới).
- Modify: `loopstation/ui/main_window.py` (`CULL_PAGE = 9`, nút thanh bên "Lọc hình", `new/cull_seen`, chặn Space toàn cửa
  sổ trên trang 9 / 10), `loopstation/ui/home_page.py` (ô `"cull"`).
- Test: `tests/test_cull_page.py`

**Interfaces:**
- Consumes:
  - Task 1 (`scan`, `group_by_scene`, `parse_script`, `expected_scenes`, `missing_scenes`);
  - Task 2 (`move_to_trash`, `restore`, `UndoStack`, `UndoStep`, `trash_stats`, `trashed_scenes`, `empty_trash`,
    `load_progress`, `save_progress`, `clear_progress`, `scene_open`, `load_notes`, `save_notes`);
  - Task 4 (`RenamePage.set_files`, `RENAME_PAGE`).
- Produces:
  - `class CullPage(QWidget)`, tín hiệu `notice(str, str)`, `renameRequested(list)` (danh sách Path).
  - `open_folder(path: str)`, `folder() -> Path | None`, `scenes() -> list[int]`, `current_scene() -> int | None`,
    `view() -> str` (`"grid"` | `"pair"` | `"done"` | `"empty"`).
  - Hành động (cũng gọi được từ test): `keep_left()`, `keep_right()`, `keep_both()`, `skip()`, `trash_both()`,
    `trash_scene()` (hỏi trước), `grid_trash(i: int)`, `grid_trash_all()`, `next_batch()`, `force_pair()`, `undo()`,
    `empty_trash()`, `restart_progress()`, `jump_to(scene: int)`.
  - `undo_stack: UndoStack` (Task 6 dùng chung).
  - `rescan()`: quét lại thư mục, nhảy tới cảnh mở đầu tiên theo `scene_open` + `load_progress`.
  - `scene_status(n) -> str`: `"done"` | `"active"` | `"pending"` | `"missing"` | `"discarded"`.
  - QSettings: `cull/last_folder`, `cull/script`, `cull/count_mode` (`"auto"` | `"manual"`), `cull/count`, `cull/grid_max`,
    `cull/grid_play` (`"hover"` | `"all"`), `cull/speed`, `cull/sound`.
- Bám spec mục 3 + 4 + 6 và hành vi gốc trong ghi chú `chonhinh-loc-hinh-spec.md` §1–§3, §5 (phím, lưới 2 / 3 / 4 cột, tua 5
  giây, phát lại cùng nhau, phóng ảnh 1,25× tối đa 32×, mờ dần 250 ms, thông báo).
- Khác ChonHinh (theo spec):
  - Del hỏi trước;
  - Space phát / dừng cả hai cùng lúc;
  - hoàn tác lỗi thì báo;
  - nhớ tiến độ;
  - "Đã loại hết" / "Thiếu";
  - file không số cảnh + "Sang Đổi tên để đánh số";
  - cài đặt hiện ngay trên trang;
  - nút ghi sẵn phím.
- Trước khi chuyển một file vào rác: dừng mọi player đang mở file đó, `setSource(QUrl())`, đợi ~100 ms (Review Focus 3).

- [ ] **Step 1: Viết test hỏng** `tests/test_cull_page.py`. Thư mục mẫu dựng bằng PNG (QImage tô màu) và 2 video lavfi 2 giây:
  - cảnh 1: 3 ảnh;
  - cảnh 2: 2 ảnh;
  - cảnh 3: 2 video;
  - cảnh 4: không có;
  - `x.png` không số cảnh;
  - kịch bản 4 dòng;
  - thêm một thư mục kiểu ChonHinh có sẵn `.chonhinh_rac/4_old.png` và `.renderrefine_notes.json`.
  - Các test:
    - `test_open_shows_grid_for_3`: `view()=="grid"`, cảnh 1.
    - `test_grid_key_3_trashes_third`: `QTest.keyClick(page, Key_3)` → file thứ 3 trong `.chonhinh_rac`, cảnh 1 còn 2 →
      `view()=="pair"`.
    - `test_pair_keys`: phím 1 (cảnh 1) → giữ trái, sang cảnh 2. Phím 3 → giữ cả hai, cảnh 2 ghi vào tiến độ. Phím 4 trên cảnh
      3 → bỏ qua. Kiểm tra file trên đĩa sau mỗi phím.
    - `test_del_asks_first`: monkeypatch hỏi = No → không chuyển gì; = Yes → cả cảnh vào rác.
    - `test_undo_restores_and_jumps`: loại rồi Ctrl+Z → file về chỗ cũ, `current_scene()` về cảnh đó. Undo lỗi (xoá file khỏi
      rác trước) → `notice` có tên file.
    - `test_scene_list_statuses`: cảnh 4 = `"discarded"` ở thư mục ChonHinh (rác có `4_old.png`), `"missing"` ở thư mục không
      có rác. Dòng "1 file không có số cảnh" có nút sang Đổi tên.
    - `test_progress_persists`: giữ cả hai cảnh 2, đóng / mở lại trang → bắt đầu ở cảnh chưa xong. `restart_progress()` → bắt
      đầu lại cảnh 1, không file nào bị chuyển.
    - `test_keys_ignored_while_typing`: tiêu điểm ở ô kịch bản, gõ "3" → không loại file nào.
    - `test_space_not_main_player`: trên trang 9, Space không gọi trình phát chính (monkeypatch `viewer.player.toggle`).
    - `test_empty_trash_confirms_and_uses_os_trash`: monkeypatch hỏi = Yes và `QFile.moveToTrash` → rác rỗng, ngăn hoàn tác
      rỗng.
    - `test_rename_handoff`: phát `renameRequested` → `RENAME_PAGE` đang mở với đúng các file media còn trong thư mục (không
      có file rác).
    - `test_sidebar_home`: nút "Lọc hình" mở `CULL_PAGE`; ô `"cull"` mở trang; `new/cull_seen`.
- [ ] **Step 2: Chạy, thấy hỏng.**
- [ ] **Step 3: Viết `cull_media.py`, `cull_page.py`** và sửa `main_window.py`, `home_page.py`.
- [ ] **Step 4: Chạy lại:**
  - `tests/test_cull_page.py tests/test_rename_page.py tests/test_queue_page.py tests/test_declutter.py` + lint;
  - `tests/keys_check.py`, `tests/clickable_check.py`, `tests/layout_audit.py`;
  - tất cả PASS.
- [ ] **Step 5:** Chụp offscreen 1440×900: lưới, 1-vs-1 ảnh, 1-vs-1 video, màn "Đã lọc xong" → `E:\ktls_ux_tmp\shots\c5-*.png`,
  tự xem lại.
- [ ] **Step 6: Commit** — "Lọc hình: lưới / 1-vs-1 như ChonHinh, phím in trên nút, cảnh Thiếu / Đã loại hết, nhớ tiến độ".

### Task 6: Thẻ Xem lại + Xuất báo cáo / Chép file đã giữ

**Files:**
- Create: `loopstation/ui/cull_review.py`
- Modify: `loopstation/ui/cull_page.py` (thẻ Lọc · Xem lại, nút Xuất báo cáo / Chép file đã giữ / Dọn rác tạm dùng chung)
- Test: `tests/test_cull_review.py`

**Interfaces:**
- Consumes: Task 2 (`load_notes`, `save_notes`, `move_to_trash`, `restore`, `UndoStep`, `report_text`, `write_report`,
  `export_kept`), Task 5 (`CullPage.undo_stack`, `rescan`, `folder`, cách dừng player trước khi chuyển file).
- Produces:
  - `class ReviewView(QWidget)`: `refresh()`, `open_index(i)`, `delete_current()`, `save_note()`, `page_size = 10`.
  - `CullPage.export_report() -> Path`, `CullPage.export_kept(dest: str) -> tuple[int, list[str]]`.
- Theo spec mục 3 "Thẻ Xem lại" + ChonHinh §6:
  - lưới 10 file / trang, 2 / 3 / 5 cột;
  - xem lớn có Trước / Sau;
  - ghi chú tự lưu khi chuyển file, Ctrl+S lưu;
  - Del hỏi rồi chuyển vào rác (kèm ghi chú trong bước hoàn tác);
  - Esc quay lại lưới;
  - phím ←/→ / Esc / Ctrl+S vẫn dùng được khi đang gõ ghi chú; Del / Space thì không.
- Mỗi lần mở thẻ, hoặc sau thao tác ở thẻ Lọc → `refresh()`. Ctrl+Z ở thẻ Xem lại dùng chung `undo_stack`: bước mới nhất là
  của thẻ Lọc thì vẫn hoàn tác bước đó và báo "Đã hoàn tác ở thẻ Lọc: <tên>".

- [ ] **Step 1: Viết test hỏng** `tests/test_cull_review.py`:
  - `test_paging_and_stats`: 23 ảnh → 3 trang, dòng "23 file · 23 ảnh · 0 video".
  - `test_note_autosave_and_compat`: gõ ghi chú, chuyển file → `.renderrefine_notes.json` có khoá basename.
  - `test_delete_and_shared_undo`: Del (hỏi = Yes) → file vào rác. Thẻ Lọc `rescan` không còn file đó. Ctrl+Z ở thẻ Lọc → file
    về và ghi chú về.
  - `test_refresh_after_cull`: loại ở thẻ Lọc rồi mở thẻ Xem lại → số file giảm.
  - `test_keys_in_note`: tiêu điểm ở ô ghi chú, Del không xoá, → sang file sau.
  - `test_export_report_and_kept`: `culling_report.txt` có "FILE GIỮ LẠI" và cảnh thiếu. Chép sang thư mục khác → file nguồn
    còn.
- [ ] **Step 2: Chạy, thấy hỏng.**
- [ ] **Step 3: Viết `cull_review.py`** và sửa `cull_page.py`.
- [ ] **Step 4: Chạy lại** `tests/test_cull_review.py tests/test_cull_page.py` + lint + `tests/keys_check.py` → PASS.
- [ ] **Step 5:** Chụp offscreen lưới Xem lại + xem lớn có ghi chú → `E:\ktls_ux_tmp\shots\c6-*.png`, tự xem lại.
- [ ] **Step 6: Commit** — "Lọc hình: thẻ Xem lại dùng chung hoàn tác, ghi chú tương thích ChonHinh, xuất báo cáo / chép file
  đã giữ".

### Task 7: Hướng dẫn, sổ tay, ảnh, chạy toàn bộ test

**Files:**
- Modify:
  - `loopstation/ui/help_page.py` / `help_hub.py`: hai chủ đề "Lọc hình" và "Đổi tên hàng loạt", liên kết `app:cull` /
    `app:rename`, thêm vào `WHATS_NEW_NEXT` (không đụng `WHATS_NEW`);
  - `tests/help_check.py` (kiểm 2 liên kết mới);
  - `tests/make_help_images.py` + `assets/help/cull.png`, `rename.png`;
  - `tools/shots.py`;
  - `docs/So-tay-KT-Loop-Station.html` (mục mới, ảnh nhúng như cách làm hiện có).
- Test: `tests/help_check.py`

- [ ] **Step 1: Viết hướng dẫn và mục sổ tay.** Giọng ngắn, nói việc làm. Ghi đủ: phím tắt; an toàn dữ liệu (rác ẩn, Dọn rác →
  Thùng rác Windows, Ctrl+Z); tương thích thư mục ChonHinh; mẫu `{số}` / `{đuôi cũ}` / `{tên cũ}`; số 01; trùng tên → (2);
  hoàn tác cả sau khi tắt app.
- [ ] **Step 2: Chụp ảnh hướng dẫn mới**, đánh số chú thích không che chữ, tự xem lại từng ảnh.
- [ ] **Step 3: Chạy toàn bộ test trên cả hai Python:**
  - `pytest tests -q` với `.venv/Scripts/python.exe` và với `python`;
  - mọi `tests/*_check.py` trừ `download_check.py`, mỗi cái một thư mục tạm riêng, trên cả hai;
  - tất cả PASS. Lỗi thì tìm gốc rồi sửa.
- [ ] **Step 4: Commit** — "Hướng dẫn + sổ tay: Lọc hình và Đổi tên hàng loạt". Dọn thư mục tạm của task.

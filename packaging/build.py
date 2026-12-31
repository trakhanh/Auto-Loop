"""Tạo bản cài đặt KT Loop Station.

    .venv\\Scripts\\python.exe packaging\\build.py            # app + bộ cài
    .venv\\Scripts\\python.exe packaging\\build.py --no-setup # chỉ thư mục app (dist\\KTLoopStation)

Máy đóng gói cần thêm PyInstaller: .venv\\Scripts\\python.exe -m pip install -r packaging\\requirements-build.txt

Các bước: kiểm tra phiên bản PySide6, FFmpeg và giấy phép (thiếu / cũ thì dừng, chưa tạo gì) → đóng gói bằng PyInstaller
→ chép FFmpeg (ffmpeg.exe, ffprobe.exe) vào bin\\, giấy phép các thư viện vào Giay-phep\\ → chuẩn bị bộ mẫu test (đường
dẫn tương đối, thư mục Xuat trống) → Inno Setup tạo dist\\KTLoopStation-Setup-<phiên bản>.exe.
FFmpeg lấy từ biến môi trường FFMPEG_DIR, nếu không có thì tìm trên PATH.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "packaging"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
# đóng gói vào buildpp (không đụng bản đang chạy), xong mới chép sang dist\KTLoopStation nếu không bị khoá
APP_DIR = BUILD / "app" / "KTLoopStation"
DIST_APP = DIST / "KTLoopStation"
STAGE = BUILD / "stage"

# FFmpeg kèm bộ cài phải từ bản này: 8.1.2 vá CVE-2026-8461 và CVE-2026-30999 (ffmpeg.org/security.html)
FFMPEG_MIN = (8, 1, 2)
# bản dựng từ git không có số: xét theo ngày. Nhánh 9.0 tách ra ngày 26/06/2026 đã có đủ hai bản vá trên.
FFMPEG_GIT_MIN = "2026-06-27"
FFMPEG_NEEDS = ("libx264", "libx265", "libsvtav1", "libzimg")  # trang Chuẩn hoá video: AV1 / H.265 bằng CPU, đổi HDR
# gói Python → nhóm giấy phép kèm theo app (thư mục con trong Giay-phep\\)
QT_PACKAGES = ("PySide6", "PySide6_Essentials", "PySide6_Addons", "PySide6_WebEngine", "shiboken6")
LICENSE_GROUPS = {"Qt-PySide6": "Qt / PySide6 (LGPL)", "Chromium": "Chromium (QtWebEngine)", "numpy": "numpy"}
# văn bản giấy phép không có trong các gói đã cài (packaging\update_licenses.py tải lại từ nguồn chính thức)
LICENSES = PKG / "licenses"
# phần của Qt chỉ có GPL, không có LGPL (doc.qt.io/qt-6/licensing.html; thêm Charts, Data Visualization): app không dùng
QT_GPL_ONLY = re.compile(
    r"(^|/)qt6?(charts|datavisualization|graphs|quick3d|quicktimeline|virtualkeyboard|canvaspainter|lottie|grpc|protobuf"
    r"|httpserver|coap|mqtt|networkauth|qmlcompiler)|/qtquick/(timeline|virtualkeyboard)(/|$)|/qmldbg_quick3dprofiler")


for _stream in (sys.stdout, sys.stderr):  # cửa sổ lệnh tiếng Anh (cp1252) vẫn in được tiếng Việt
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def log(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def app_version() -> str:
    text = (ROOT / "loopstation" / "ui" / "theme.py").read_text(encoding="utf-8")
    return re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text).group(1)


def _nums(ver: str) -> tuple[int, ...]:
    """"6.12.1" → (6, 12, 1); thiếu số thì thêm 0 cho đủ ba."""
    n = [int(x) for x in re.findall(r"\d+", ver)]
    return tuple(n + [0] * (3 - len(n)))


# ---------- kiểm tra PySide6 / PyInstaller ----------
def required_version(requirements: str, name: str) -> str:
    """Bản thấp nhất của gói `name` ghi trong requirements.txt ("" = không ghi)."""
    m = re.search(rf"^{re.escape(name)}\s*>=\s*([\d.]+)", requirements, re.M | re.I)
    return m.group(1) if m else ""


def pyside_problem(have: str, need: str) -> str:
    """Câu báo khi PySide6 cũ hơn mức cần ("" = dùng được)."""
    if _nums(have) >= _nums(need):
        return ""
    return (f"PySide6 đang là bản {have}, cần từ {need}. Cập nhật bằng: "
            "python -m pip install -U -r requirements.txt rồi chạy lại.")


def check_packages() -> None:
    """In phiên bản PySide6 / PyInstaller dùng để đóng gói; thiếu hoặc PySide6 cũ thì dừng."""
    vers = {}
    for name in ("PySide6", "PyInstaller"):
        try:
            vers[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            sys.exit(f"Chưa cài {name} cho {sys.executable}. Cài bằng: "
                     "python -m pip install -r packaging\\requirements-build.txt rồi chạy lại.")
        log(f"{name} {vers[name]}")
    need = required_version((ROOT / "requirements.txt").read_text(encoding="utf-8"), "PySide6")
    problem = pyside_problem(vers["PySide6"], need)
    if problem:
        sys.exit(problem)


# ---------- kiểm tra FFmpeg ----------
def version_output(exe: Path) -> str:
    """Chữ in ra của `<exe> -version` ("" khi không chạy được)."""
    try:
        r = subprocess.run([str(exe), "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def parse_ffmpeg_version(text: str, tool: str) -> tuple[str, tuple[int, int, int] | None, str]:
    """(nhãn phiên bản, số bản phát hành, ngày của bản git "2026-11-30"); không đọc được → ("", None, "").

    Bản phát hành: "8.1.1-full_build-www.gyan.dev", "n8.1.2-3-g0123abc". Bản git (không có số): "2026-11-30-git-…" của
    gyan.dev, "N-12345-g0123abc-20261130" (đuôi ngày có thể không có), "n9.2-dev-…"."""
    m = re.match(rf"{tool} version (\S+)", text)
    if not m:
        return "", None, ""
    label = m.group(1)
    rel = re.match(r"n?(\d{1,3})\.(\d+)(?:\.(\d+))?(?![\d.])", label)
    if rel and "-dev" not in label:
        return label, (int(rel[1]), int(rel[2]), int(rel[3] or 0)), ""
    day = re.match(r"(\d{4})-(\d\d)-(\d\d)-git", label) or re.search(r"-(20\d\d)(\d\d)(\d\d)$", label)
    return label, None, "-".join(day.groups()) if day else ""


def ffmpeg_problem(tool: str, text: str) -> str:
    """Câu báo khi FFmpeg này không được kèm vào bộ cài ("" = dùng được). `text`: chữ in ra của `-version`."""
    label, nums, day = parse_ffmpeg_version(text, tool)
    need = ".".join(map(str, FFMPEG_MIN))
    get = (f"Cần từ {need} (vá CVE-2026-8461, CVE-2026-30999). Tải bản phát hành mới ở gyan.dev/ffmpeg/builds, giải nén "
           "rồi đặt biến FFMPEG_DIR trỏ tới thư mục bin của nó.")
    if not label:
        return f"Không đọc được phiên bản của {tool}.exe (file hỏng hoặc không phải FFmpeg). {get}"
    if nums:
        return "" if nums >= FFMPEG_MIN else f"{tool} đang là bản {label}, quá cũ. {get}"
    if not day:
        return f"{tool} là bản dựng từ git ({label}), không biết ngày nên không biết đã có bản vá chưa. {get}"
    return "" if day >= FFMPEG_GIT_MIN else f"{tool} là bản dựng từ git ngày {day} ({label}), quá cũ. {get}"


def check_ffmpeg(src: Path) -> str:
    """In phiên bản ffmpeg / ffprobe sẽ kèm; cũ hoặc không đọc được thì dừng. Trả nhãn phiên bản của ffmpeg."""
    labels = []
    for tool in ("ffmpeg", "ffprobe"):
        text = version_output(src / f"{tool}.exe")
        labels.append(parse_ffmpeg_version(text, tool)[0])
        log(f"{tool} {labels[-1] or '(không đọc được phiên bản)'} — {src}")
        problem = ffmpeg_problem(tool, text)
        if problem:
            sys.exit(problem)
        # dòng "configuration:" ghi các thư viện có trong bản dựng
        lost = [x for x in FFMPEG_NEEDS if tool == "ffmpeg" and "configuration:" in text and f"--enable-{x}" not in text]
        if lost:
            sys.exit(f"Bản FFmpeg {labels[-1]} thiếu {', '.join(lost)} nên không kèm được. Dùng bản full (ffmpeg-…-full_build) "
                     "của gyan.dev rồi đặt biến FFMPEG_DIR trỏ tới thư mục bin của nó.")
    return labels[0]


def ffmpeg_license(src: Path) -> Path:
    """File giấy phép đi cùng bản FFmpeg này; không có thì dừng (GPL buộc phải kèm)."""
    for lic in (src.parent / "LICENSE", src.parent / "LICENSE.txt", src / "LICENSE", src / "LICENSE.txt"):
        if lic.is_file() and "GENERAL PUBLIC LICENSE" in lic.read_text(encoding="utf-8", errors="replace"):
            return lic
    sys.exit(f"Không thấy file giấy phép của FFmpeg (LICENSE) cạnh {src}. Bộ cài phải kèm giấy phép GPL: giải nén lại cả "
             "gói FFmpeg (đừng chép riêng file .exe) rồi đặt biến FFMPEG_DIR trỏ tới thư mục bin trong đó.")


def write_version_info(ver: str) -> None:
    nums = [int(x) for x in re.findall(r"\d+", ver)][:4]
    nums += [0] * (4 - len(nums))
    t = tuple(nums)
    (PKG / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('042a04b0', [
      StringStruct('CompanyName', 'Khánh Trà'),
      StringStruct('FileDescription', 'KT Loop Station — ghép và loop video, nhạc'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', 'KTLoopStation'),
      StringStruct('LegalCopyright', 'By Khánh Trà'),
      StringStruct('OriginalFilename', 'KTLoopStation.exe'),
      StringStruct('ProductName', 'KT Loop Station'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [0x042a, 1200])])
  ]
)
""", encoding="utf-8")


def pyinstaller() -> None:
    log("Đóng gói bằng PyInstaller…")
    subprocess.run([sys.executable, "-m", "PyInstaller", str(PKG / "KTLoopStation.spec"), "--noconfirm", "--clean",
                    "--distpath", str(APP_DIR.parent), "--workpath", str(BUILD / "pyinstaller")], check=True, cwd=ROOT)


def publish_app_dir() -> None:
    """Chép bản app ra dist/KTLoopStation để chạy thử không cần cài. Đang mở app từ đó thì bỏ qua, không xoá gì.

    Đổi tên cả thư mục trước: Windows không cho đổi tên thư mục có file đang chạy, nên không bao giờ xoá dở
    bản app đang mở."""
    if DIST_APP.exists():
        old = DIST_APP.with_name(DIST_APP.name + "_cu")
        shutil.rmtree(old, ignore_errors=True)
        try:
            os.rename(DIST_APP, old)
        except OSError:
            log(f"Bỏ qua cập nhật {DIST_APP} vì app đang mở từ thư mục đó (bộ cài vẫn là bản mới).")
            return
        shutil.rmtree(old, ignore_errors=True)
    shutil.copytree(APP_DIR, DIST_APP)
    log(f"Bản chạy thử (không cần cài): {DIST_APP}")


def find_ffmpeg_dir() -> Path:
    env = os.environ.get("FFMPEG_DIR")
    if env:
        if (Path(env) / "ffmpeg.exe").is_file():
            return Path(env)
        sys.exit(f"FFMPEG_DIR đang trỏ tới {env} nhưng ở đó không có ffmpeg.exe — sửa lại hoặc bỏ biến này.")
    found = shutil.which("ffmpeg")
    if not found:
        sys.exit("Không tìm thấy ffmpeg.exe — đặt biến FFMPEG_DIR trỏ tới thư mục chứa ffmpeg.exe/ffprobe.exe.")
    return Path(found).resolve().parent


def copy_ffmpeg(src: Path, version: str, lic: Path) -> None:
    log(f"Chép FFmpeg {version} từ {src}")
    dst = APP_DIR / "bin"
    dst.mkdir(parents=True, exist_ok=True)
    for exe in ("ffmpeg.exe", "ffprobe.exe"):  # ffplay không cần: trình xem đã có sẵn trong app
        shutil.copy2(src / exe, dst / exe)
    # Hỗ trợ cả bản FFmpeg full-shared (dùng chung avcodec/avformat/avfilter/*.dll → bộ cài nhẹ hơn ~130–160 MB)
    dlls = sorted(src.glob("*.dll"))
    for dll in dlls:
        shutil.copy2(dll, dst / dll.name)
    if dlls:
        log(f"Đã chép kèm {len(dlls)} thư viện .dll của FFmpeg (bản shared).")
    shutil.copy2(lic, dst / "FFmpeg-LICENSE.txt")
    by = "Bản dựng của gyan.dev, g" if "gyan.dev" in version else "G"
    (dst / "README.txt").write_text(
        "FFmpeg (https://ffmpeg.org) được dùng để mã hoá video/âm thanh.\n"
        f"Phiên bản: {version}\n"
        f"{by}iấy phép xem FFmpeg-LICENSE.txt. Có thể thay bằng bản FFmpeg khác trong Cài đặt của app.\n",
        encoding="utf-8")


# ---------- giấy phép Qt / Chromium / numpy ----------
def package_files(name: str) -> list[tuple[str, Path]]:
    """Mọi file của gói Python đã cài: [(đường dẫn trong gói, file thật)]; chưa cài → []."""
    try:
        files = metadata.files(name) or []
    except metadata.PackageNotFoundError:
        return []
    return [(f.as_posix(), Path(f.locate())) for f in files]


def license_group(package: str, rel: str) -> str:
    """File `rel` của gói là văn bản giấy phép thuộc nhóm nào trong LICENSE_GROUPS ("" = không phải)."""
    p = Path(rel)
    name = p.name.lower()
    if p.suffix.lower() not in ("", ".txt", ".md", ".html", ".chromium") or "commercial" in name:
        return ""  # LicenseRef-Qt-Commercial: chỉ cho người đã mua Qt, app này dùng Qt theo LGPL
    if package not in QT_PACKAGES:
        return package if re.search(r"licen[sc]e|copying|notice", name) else ""
    if re.search(r"chromium|credits", name):
        return "Chromium"
    return "Qt-PySide6" if re.search(r"licen[sc]e|copying|notice|gpl", name) else ""


def gpl_only(rel: str) -> bool:
    """File `rel` (tính từ thư mục _internal) thuộc phần Qt chỉ có giấy phép GPL?"""
    return QT_GPL_ONLY.search(rel.replace("\\", "/").lower()) is not None


def check_gpl_only() -> None:
    """KTLoopStation.spec đã bỏ các phần chỉ có GPL; vẫn còn thì dừng, không tạo bộ cài."""
    base = APP_DIR / "_internal"
    left = [p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()]
    left = sorted(r for r in left if gpl_only(r))
    if left:
        sys.exit("Bản đóng gói còn phần Qt chỉ có giấy phép GPL (sửa KTLoopStation.spec):\n  " + "\n  ".join(left[:20]))


def collect_licenses() -> None:
    """Chép giấy phép vào Giay-phep\\<nhóm>: từ packaging\\licenses và từ các gói đã cài; nhóm nào thiếu thì cảnh báo."""
    found: dict[str, set[Path]] = {g: set() for g in LICENSE_GROUPS}
    for path in sorted(p for p in LICENSES.rglob("*") if p.is_file() and p.name != "VERSION.txt"):
        rel = path.relative_to(LICENSES)
        dst = APP_DIR / "Giay-phep" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dst)
        if rel.parts[0] in found:
            found[rel.parts[0]].add(dst)
    stamp = LICENSES / "VERSION.txt"
    if stamp.is_file():
        have, text = metadata.version("PySide6"), stamp.read_text(encoding="utf-8").strip()
        if _nums(have)[:2] != _nums(text)[:2]:
            log(f"CẢNH BÁO: Giấy phép trong packaging\\licenses là của Qt {text}, đang đóng gói Qt {have} — "
                "chạy packaging\\update_licenses.py.")
    for package in (*QT_PACKAGES, "numpy"):
        for rel, path in package_files(package):
            group = license_group(package, rel)
            if not group or not path.is_file():
                continue
            # "numpy-2.5.4.dist-info/licenses/numpy/ma/LICENSE" → "numpy/ma/LICENSE"
            dst = APP_DIR / "Giay-phep" / group / re.sub(r"^[^/]+\.dist-info/(licenses/)?", "", rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst)
            found[group].add(dst)
    for group, label in LICENSE_GROUPS.items():
        if found[group]:
            log(f"Đã kèm giấy phép {label}: {len(found[group])} file")
        else:
            log(f"CẢNH BÁO: Không thấy giấy phép {label} — bộ cài chưa kèm văn bản này.")


def stage_samples() -> None:
    log("Chuẩn bị bộ mẫu test…")
    sys.path.insert(0, str(ROOT))
    from loopstation.core.project import Project

    dst = STAGE / "Mau-Test"
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(ROOT / "Mau-Test", dst, ignore=shutil.ignore_patterns("*.dang-xuat.*", "__pycache__"))
    out = dst / "Xuat"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    for proj in dst.glob("*.lsproj"):
        p = Project.load(str(proj))
        p.export.output_dir = str(out)  # → lưu tương đối "Xuat", đúng trên mọi máy
        p.save(str(proj))


def find_iscc() -> Path | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            c = Path(base) / "Inno Setup 6" / "ISCC.exe"
            if c.is_file():
                return c
    found = shutil.which("ISCC")
    return Path(found) if found else None


def make_setup(ver: str) -> Path:
    iscc = find_iscc()
    if iscc is None:
        sys.exit("Chưa có Inno Setup 6 (ISCC.exe). Cài từ https://jrsoftware.org/isdl.php rồi chạy lại.")
    log("Tạo bộ cài bằng Inno Setup…")
    subprocess.run([str(iscc), f"/DAppVersion={ver}", f"/DAppDir={APP_DIR}", f"/DStageDir={STAGE}",
                    f"/DOutDir={DIST}", str(PKG / "installer.iss")], check=True, cwd=PKG)
    return DIST / f"KTLoopStation-Setup-{ver}.exe"


def main() -> None:
    ver = app_version()
    log(f"KT Loop Station {ver}")
    check_packages()  # mọi điều kiện xét trước: thiếu gì thì dừng khi chưa ghi file nào
    ff = find_ffmpeg_dir()
    ff_version, ff_license = check_ffmpeg(ff), ffmpeg_license(ff)
    write_version_info(ver)
    pyinstaller()
    check_gpl_only()
    copy_ffmpeg(ff, ff_version, ff_license)
    collect_licenses()
    publish_app_dir()
    if "--no-setup" in sys.argv:
        log(f"Xong: {APP_DIR}")
        return
    stage_samples()
    setup = make_setup(ver)
    log(f"Xong: {setup} ({setup.stat().st_size / 1024 ** 2:.0f} MB)")


if __name__ == "__main__":
    main()

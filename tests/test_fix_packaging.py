"""packaging/build.py: đọc phiên bản FFmpeg, các chỗ phải dừng, giấy phép kèm theo (không tạo bản cài thật)."""
import importlib.metadata
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ktls_build", ROOT / "packaging" / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

GPL = "                    GNU GENERAL PUBLIC LICENSE\n                       Version 3, 29 June 2007\n"


def out(ver: str, tool: str = "ffmpeg") -> str:
    return f"{tool} version {ver} Copyright (c) 2000-2026 the FFmpeg developers\nbuilt with gcc 15.2.0\n"


# ---------- phiên bản FFmpeg ----------
@pytest.mark.parametrize("label, nums, day", [
    ("8.1.1-full_build-www.gyan.dev", (8, 1, 1), ""),
    ("8.1.4-essentials_build-www.gyan.dev", (8, 1, 4), ""),
    ("9.1", (9, 1, 0), ""),
    ("n8.1.2-3-g0123abc-20260901", (8, 1, 2), ""),
    ("10.0.1", (10, 0, 1), ""),
    ("2026-11-30-git-0123abcdef-full_build-www.gyan.dev", None, "2026-11-30"),
    ("N-121938-g0123abcdef-20261130", None, "2026-11-30"),
    ("N-12345-g0123abc", None, ""),
    ("n9.2-dev-812-g0123abc", None, ""),  # nhánh phát triển: số 9.2 không phải bản phát hành
])
def test_parse_ffmpeg_version(label, nums, day):
    assert build.parse_ffmpeg_version(out(label), "ffmpeg") == (label, nums, day)


@pytest.mark.parametrize("text", ["", "không phải ffmpeg", out("8.1.4", "ffprobe")])
def test_parse_ffmpeg_version_unreadable(text):
    assert build.parse_ffmpeg_version(text, "ffmpeg") == ("", None, "")


@pytest.mark.parametrize("label", ["8.1.2-full_build-www.gyan.dev", "8.1.10", "8.2", "9.0.3", "n9.1",
                                   "2026-11-30-git-0123abc-full_build-www.gyan.dev", "N-121938-g0123abc-20261130"])
def test_ffmpeg_new_enough(label):
    assert build.ffmpeg_problem("ffmpeg", out(label)) == ""


@pytest.mark.parametrize("label", ["8.1.1-full_build-www.gyan.dev", "8.1", "8.0.4", "7.1.6",
                                   "2026-05-01-git-0123abc-full_build-www.gyan.dev", "N-119000-g0123abc-20260501"])
def test_ffmpeg_too_old_is_refused(label):
    msg = build.ffmpeg_problem("ffprobe", out(label, "ffprobe"))
    assert "ffprobe" in msg and label in msg and "8.1.2" in msg


@pytest.mark.parametrize("label", ["N-12345-g0123abc", "n9.2-dev-812-g0123abc"])
def test_git_build_without_date_is_refused(label):
    msg = build.ffmpeg_problem("ffmpeg", out(label))
    assert label in msg and "không biết" in msg


def test_unreadable_version_is_refused():
    assert "Không đọc được phiên bản" in build.ffmpeg_problem("ffmpeg", "")


def ffmpeg_folder(tmp_path, lic: str | None = GPL) -> Path:
    d = tmp_path / "ff" / "bin"
    d.mkdir(parents=True)
    for n in ("ffmpeg.exe", "ffprobe.exe"):
        (d / n).write_bytes(b"MZ")
    if lic is not None:
        (d.parent / "LICENSE").write_text(lic, encoding="utf-8")
    return d


def fake_versions(monkeypatch, **labels):
    monkeypatch.setattr(build, "version_output", lambda exe: out(labels[exe.stem], exe.stem) if labels[exe.stem] else "")


def test_check_ffmpeg_prints_and_returns_version(tmp_path, monkeypatch, capsys):
    d = ffmpeg_folder(tmp_path)
    fake_versions(monkeypatch, ffmpeg="8.1.4-full_build-www.gyan.dev", ffprobe="8.1.4-full_build-www.gyan.dev")
    assert build.check_ffmpeg(d) == "8.1.4-full_build-www.gyan.dev"
    printed = capsys.readouterr().out
    assert "ffmpeg 8.1.4-full" in printed and "ffprobe 8.1.4-full" in printed


@pytest.mark.parametrize("bad", ["ffmpeg", "ffprobe"])
@pytest.mark.parametrize("label", ["8.1.1-full_build-www.gyan.dev", ""])
def test_check_ffmpeg_stops_when_either_tool_is_old_or_unreadable(tmp_path, monkeypatch, bad, label):
    d = ffmpeg_folder(tmp_path)
    fake_versions(monkeypatch, **{"ffmpeg": "8.1.4", "ffprobe": "8.1.4", bad: label})
    with pytest.raises(SystemExit) as e:
        build.check_ffmpeg(d)
    assert bad in str(e.value)


def test_check_ffmpeg_stops_without_the_av1_encoder(tmp_path, monkeypatch):
    """Bản "essentials" đủ mới nhưng không có libsvtav1: trang Chuẩn hoá video không nén được AV1 bằng CPU."""
    line = "configuration: --enable-gpl --enable-libx264 --enable-libx265 --enable-libzimg"
    text = {"ffmpeg": out("8.1.2-essentials_build-www.gyan.dev", "ffmpeg") + "\n" + line, "ffprobe": out("8.1.2", "ffprobe")}
    monkeypatch.setattr(build, "version_output", lambda exe: text[exe.stem])
    with pytest.raises(SystemExit) as e:
        build.check_ffmpeg(ffmpeg_folder(tmp_path))
    assert "libsvtav1" in str(e.value) and "full" in str(e.value)
    text["ffmpeg"] += " --enable-libsvtav1"
    assert build.check_ffmpeg(tmp_path / "ff" / "bin") == "8.1.2-essentials_build-www.gyan.dev"


def test_version_output_of_a_broken_file_is_empty(tmp_path):
    (tmp_path / "ffmpeg.exe").write_bytes(b"hong")
    assert build.version_output(tmp_path / "ffmpeg.exe") == ""
    assert build.version_output(tmp_path / "khong-co.exe") == ""


def test_wrong_ffmpeg_dir_stops_instead_of_using_another_one(tmp_path, monkeypatch):
    monkeypatch.setenv("FFMPEG_DIR", str(tmp_path))
    with pytest.raises(SystemExit) as e:
        build.find_ffmpeg_dir()
    assert str(tmp_path) in str(e.value)


# ---------- giấy phép FFmpeg ----------
def test_missing_ffmpeg_licence_stops(tmp_path):
    with pytest.raises(SystemExit) as e:
        build.ffmpeg_license(ffmpeg_folder(tmp_path, None))
    assert "giấy phép" in str(e.value)


def test_unrelated_licence_next_to_ffmpeg_is_not_used(tmp_path):
    d = ffmpeg_folder(tmp_path, "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2")
    with pytest.raises(SystemExit):
        build.ffmpeg_license(d)


def test_copy_ffmpeg_writes_licence_and_version(tmp_path, monkeypatch):
    d = ffmpeg_folder(tmp_path)
    monkeypatch.setattr(build, "APP_DIR", tmp_path / "app")
    build.copy_ffmpeg(d, "8.1.4-full_build-www.gyan.dev", build.ffmpeg_license(d))
    dst = tmp_path / "app" / "bin"
    assert (dst / "ffmpeg.exe").is_file() and (dst / "ffprobe.exe").is_file()
    assert (dst / "FFmpeg-LICENSE.txt").read_text(encoding="utf-8") == GPL
    assert "8.1.4-full_build-www.gyan.dev" in (dst / "README.txt").read_text(encoding="utf-8")


# ---------- PySide6 / PyInstaller ----------
def test_required_pyside_comes_from_requirements():
    assert build.required_version((ROOT / "requirements.txt").read_text(encoding="utf-8"), "PySide6") == "6.12.1"
    assert build.required_version("numpy>=1.26\n", "PySide6") == ""


@pytest.mark.parametrize("have, ok", [("6.12.1", True), ("6.12.1.1", True), ("6.13.0", True), ("7.0", True),
                                      ("6.12.0", False), ("6.9.3", False)])
def test_pyside_minimum(have, ok):
    msg = build.pyside_problem(have, "6.12.1")
    assert (msg == "") is ok
    if not ok:
        assert have in msg and "6.12.1" in msg


def test_check_packages_stops(monkeypatch, capsys):
    vers = {"PySide6": "6.12.0", "PyInstaller": "6.22.3"}

    def version(name):
        if name not in vers:
            raise importlib.metadata.PackageNotFoundError(name)
        return vers[name]
    monkeypatch.setattr(build.metadata, "version", version)
    with pytest.raises(SystemExit) as e:
        build.check_packages()
    assert "6.12.0" in str(e.value)
    printed = capsys.readouterr().out
    assert "PySide6 6.12.0" in printed and "PyInstaller 6.22.3" in printed
    vers["PySide6"] = "6.12.1"
    build.check_packages()
    del vers["PyInstaller"]
    with pytest.raises(SystemExit) as e:
        build.check_packages()
    assert "requirements-build.txt" in str(e.value)


def test_main_checks_before_building(monkeypatch):
    """Thiếu điều kiện thì dừng trước khi ghi file / chạy PyInstaller."""
    ran = []
    for name in ("write_version_info", "pyinstaller", "copy_ffmpeg", "collect_licenses", "publish_app_dir"):
        monkeypatch.setattr(build, name, lambda *a, n=name: ran.append(n))
    monkeypatch.setattr(build, "check_packages", lambda: None)
    monkeypatch.setattr(build, "find_ffmpeg_dir", lambda: Path("x"))

    def stop(_d):
        raise SystemExit("cũ")
    monkeypatch.setattr(build, "check_ffmpeg", stop)
    with pytest.raises(SystemExit):
        build.main()
    assert ran == []


# ---------- giấy phép Qt / Chromium / numpy ----------
def test_license_group():
    g = build.license_group
    assert g("numpy", "numpy-2.5.4.dist-info/licenses/LICENSE.txt") == "numpy"
    assert g("numpy", "numpy/random/LICENSE.md") == "numpy"
    assert g("PySide6", "pyside6-6.12.1.dist-info/licenses/LGPL-3.0-only.txt") == "Qt-PySide6"
    assert g("PySide6_WebEngine", "PySide6/resources/LICENSE.chromium") == "Chromium"
    assert g("PySide6_WebEngine", "PySide6/resources/credits.html") == "Chromium"
    # giấy phép thương mại của Qt: chỉ cho người đã mua, app này không dùng
    assert g("PySide6", "pyside6-6.12.0.dist-info/licenses/LicenseRef-Qt-Commercial.txt") == ""
    # file mã / dữ liệu có chữ license trong tên không phải văn bản giấy phép
    assert g("numpy", "numpy/licenses.py") == "" and g("PySide6", "PySide6/Qt6Core.dll") == ""


def test_collect_licenses_copies_and_warns(tmp_path, monkeypatch, capsys):
    src = tmp_path / "site"
    files = {"numpy": ["numpy-1.dist-info/licenses/LICENSE.txt", "numpy-1.dist-info/licenses/numpy/ma/LICENSE"],
             "PySide6": ["pyside6-1.dist-info/licenses/LicenseRef-Qt-Commercial.txt"]}
    for rels in files.values():
        for r in rels:
            (src / r).parent.mkdir(parents=True, exist_ok=True)
            (src / r).write_text(r, encoding="utf-8")
    monkeypatch.setattr(build, "package_files", lambda name: [(r, src / r) for r in files.get(name, [])])
    monkeypatch.setattr(build, "APP_DIR", tmp_path / "app")
    monkeypatch.setattr(build, "LICENSES", tmp_path / "khong-co")
    build.collect_licenses()
    got = sorted(p.relative_to(tmp_path / "app").as_posix() for p in (tmp_path / "app").rglob("*") if p.is_file())
    assert got == ["Giay-phep/numpy/LICENSE.txt", "Giay-phep/numpy/numpy/ma/LICENSE"]
    printed = capsys.readouterr().out
    assert "Không thấy giấy phép Qt" in printed and "Không thấy giấy phép Chromium" in printed
    assert "Không thấy giấy phép numpy" not in printed


def test_package_files_reads_the_installed_numpy():
    names = [r for r, p in build.package_files("numpy") if build.license_group("numpy", r) and p.is_file()]
    assert any(n.endswith("LICENSE.txt") for n in names)
    assert build.package_files("goi-khong-co") == []


# ---------- danh sách gói ----------
def test_running_the_app_does_not_need_pyinstaller():
    lines = [x.split("#")[0].strip().lower() for x in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    assert not any(x.startswith("pyinstaller") for x in lines)
    assert "pyinstaller>=" in (ROOT / "packaging" / "requirements-build.txt").read_text(encoding="utf-8").lower()


def test_repo_licences_go_into_the_app(tmp_path, monkeypatch, capsys):
    """Gói PySide6 không kèm LGPL / danh sách Chromium: lấy từ packaging\\licenses, đủ nhóm thì không còn cảnh báo."""
    monkeypatch.setattr(build, "APP_DIR", tmp_path / "app")
    # bản dùng để đóng gói (requirements.txt), không phải bản của Python đang chạy test
    need = build.required_version((ROOT / "requirements.txt").read_text(encoding="utf-8"), "PySide6")
    monkeypatch.setattr(build.metadata, "version", lambda _n: need)
    build.collect_licenses()
    d = tmp_path / "app" / "Giay-phep"
    lgpl = (d / "Qt-PySide6" / "LGPL-3.0-only.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in lgpl
    assert "GNU GENERAL PUBLIC LICENSE" in (d / "Qt-PySide6" / "GPL-3.0-only.txt").read_text(encoding="utf-8")
    chromium = (d / "Chromium" / "THIRD-PARTY.txt").read_text(encoding="utf-8")
    assert all(x in chromium for x in ("Chromium License", "BoringSSL", "harfbuzz", "The Chromium Authors"))
    assert "LGPL" in (d / "DOC-TRUOC.txt").read_text(encoding="utf-8")
    assert "CẢNH BÁO" not in capsys.readouterr().out


def test_warns_when_licences_are_for_another_qt(tmp_path, monkeypatch, capsys):
    lic = tmp_path / "lic"
    for g in ("Qt-PySide6", "Chromium"):
        (lic / g).mkdir(parents=True)
        (lic / g / "a.txt").write_text("x", encoding="utf-8")
    (lic / "VERSION.txt").write_text("6.12.1\n", encoding="utf-8")
    monkeypatch.setattr(build, "LICENSES", lic)
    monkeypatch.setattr(build, "APP_DIR", tmp_path / "app")
    for have, warned in (("6.12.4", False), ("6.13.0", True)):
        monkeypatch.setattr(build.metadata, "version", lambda _n, v=have: v)
        build.collect_licenses()
        assert ("update_licenses.py" in capsys.readouterr().out) is warned


def test_gpl_only_qt_parts_are_refused(tmp_path, monkeypatch):
    """Graphs, Quick 3D, Timeline… của Qt chỉ có GPL (không có LGPL): lọt vào bản đóng gói thì dừng."""
    qt = tmp_path / "app" / "_internal" / "PySide6"
    for rel in ("Qt6Core.dll", "Qt6Quick.dll", "Qt6WebEngineCore.dll", "qml/QtQuick/Controls/qmldir",
                "Qt6QuickTemplates2.dll"):
        (qt / rel).parent.mkdir(parents=True, exist_ok=True)
        (qt / rel).write_text("", encoding="utf-8")
    monkeypatch.setattr(build, "APP_DIR", tmp_path / "app")
    build.check_gpl_only()
    for rel in ("Qt6Quick3DPhysics.dll", "Qt6Graphs.dll", "qml/QtQuick3D/qmldir", "qml/QtQuick/Timeline/qmldir",
                "Qt6QuickTimeline.dll", "Qt6Charts.dll", "qml/QtQuick/VirtualKeyboard/qmldir"):
        assert build.gpl_only(f"PySide6/{rel}"), rel
        (qt / rel).parent.mkdir(parents=True, exist_ok=True)
        (qt / rel).write_text("", encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            build.check_gpl_only()
        assert Path(rel).name in str(e.value)
        (qt / rel).unlink()

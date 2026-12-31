"""Tải lại văn bản giấy phép kèm bộ cài vào packaging\\licenses (chạy khi nâng PySide6 lên bản phụ mới, ví dụ 6.12 → 6.13).

    .venv\\Scripts\\python.exe packaging\\update_licenses.py

Các gói PySide6 trên PyPI chỉ kèm giấy phép thương mại, không kèm LGPL / GPL và danh sách thành phần bên thứ ba, nên lấy
từ nguồn chính thức: kho pyside-setup (đúng bản đang cài) và tài liệu Qt (doc.qt.io).
"""
from __future__ import annotations

import html
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path

OUT = Path(__file__).resolve().parent / "licenses"
DOC = "https://doc.qt.io/qt-6/"
SPDX = ("LGPL-3.0-only", "GPL-3.0-only", "GPL-2.0-only", "Qt-GPL-exception-1.0")


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "license-fetch"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def title(page: str) -> str:
    return html.unescape(html.unescape(re.search(r'<h1 class="title">(.*?)</h1>', page, re.S).group(1))).strip()


def body(page: str) -> str:
    """Chữ của phần nội dung trang tài liệu (giữ nguyên xuống dòng trong văn bản giấy phép)."""
    start = page.index("</h1>", page.index('<h1 class="title">')) + 5
    end = page.find("<!-- @@@", start)
    text = re.sub(r'<a href="(https?://[^"]+)"[^>]*>(.*?)</a>', r"\2 (\1)", page[start:end if end > 0 else None], flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"</(p|h\d|li|div|tr)>", "\n", text)
    # doc.qt.io mã hoá hai lần dấu ngoặc kép trong khối giấy phép (&amp;quot;)
    text = html.unescape(html.unescape(re.sub(r"<[^>]+>", "", text)))
    return re.sub(r"\n[ \t]*(\n[ \t]*)+\n", "\n\n", text).strip()


def third_party(index: str, pattern: str, head: str) -> tuple[str, int]:
    """Gộp mọi trang thành phần bên thứ ba mà trang `index` dẫn tới thành một văn bản."""
    links = sorted(set(re.findall(pattern, get(DOC + index))))
    with ThreadPoolExecutor(6) as pool:
        pages = list(pool.map(lambda x: get(DOC + x), links))
    parts = sorted(((title(p), body(p), x) for p, x in zip(pages, links)), key=lambda t: t[0].lower())
    toc = "\n".join(f"  - {t}" for t, _b, _x in parts)
    bar = "=" * 100
    return (f"{head}\nNguồn: {DOC}{index}\n\n{len(parts)} thành phần:\n{toc}\n"
            + "".join(f"\n{bar}\n{t}\n{DOC}{x}\n{bar}\n\n{b}\n" for t, b, x in parts)), len(parts)


def main() -> None:
    ver = metadata.version("PySide6")
    doc = re.search(r"\| Qt (\d+\.\d+)", get(DOC + "licenses-used-in-qt.html")).group(1)
    if ver.split(".")[:2] != doc.split("."):
        sys.exit(f"doc.qt.io đang là Qt {doc}, máy này cài PySide6 {ver} — đừng trộn hai bản.")
    qt, web = OUT / "Qt-PySide6", OUT / "Chromium"
    files = {qt / f"{s}.txt": get(f"https://raw.githubusercontent.com/pyside/pyside-setup/v{ver}/LICENSES/{s}.txt")
             for s in SPDX}
    files[qt / "THIRD-PARTY.txt"], n = third_party(
        "licenses-used-in-qt.html", r'href="([\w-]+-attribution-[\w-]+\.html)"',
        f"Thành phần của bên thứ ba trong Qt {doc}")
    files[web / "THIRD-PARTY.txt"], m = third_party(
        "qtwebengine-licensing.html", r'href="(qtwebengine-3rdparty-[\w-]+\.html)"',
        f"Thành phần của bên thứ ba trong Chromium (Qt WebEngine của Qt {doc})")
    files[web / "LICENSING.txt"] = "Qt WebEngine Licensing\n" + body(get(DOC + "qtwebengine-licensing.html")) + "\n"
    files[OUT / "VERSION.txt"] = ver + "\n"
    for path, text in files.items():  # tải đủ hết rồi mới ghi
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        print(f"{path.relative_to(OUT)}  {path.stat().st_size:,} byte")
    print(f"Qt {ver}: {n} thành phần · Chromium: {m} thành phần")


if __name__ == "__main__":
    main()

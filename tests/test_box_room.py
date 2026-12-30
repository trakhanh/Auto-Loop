"""Ô số phải còn chỗ cho chữ: ô sửa ngay trong bảng (cột chỉ rộng vài chục px) và ô bị cố định bề rộng.
Lỗi đã gặp: nháy đúp ô Tốc độ trong bảng clip chỉ thấy hai mũi tên, không thấy số."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, QSize, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractSpinBox, QApplication, QDoubleSpinBox, QHeaderView, QSpinBox, QTreeWidget, QTreeWidgetItem,
)

from loopstation.ui import theme  # noqa: E402
from loopstation.ui import widgets as w  # noqa: E402

_KEEP: list = []


@pytest.fixture(params=[9, 10, 13])
def app(request):
    a = QApplication.instance() or QApplication([])
    theme.apply(a, request.param)
    yield a
    theme.apply(a, 10)


def _settings(tmp_path):
    return QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)


def _widest(sb) -> str:
    texts = [sb.prefix() + sb.textFromValue(v) + sb.suffix() for v in (sb.minimum(), sb.maximum())]
    return max([*texts, sb.specialValueText()], key=sb.lineEdit().fontMetrics().horizontalAdvance)


def _short(sb) -> str:
    """'' nếu số dài nhất của ô hiện đủ, không thì mô tả chỗ thiếu."""
    text = _widest(sb)
    need = sb.lineEdit().fontMetrics().horizontalAdvance(text) + 4  # QLineEdit chừa 2 px mỗi bên
    return "" if sb.lineEdit().width() >= need else f"{text!r} cần {need} px, có {sb.lineEdit().width()} px"


@pytest.mark.parametrize("make, text", [
    (lambda p: w.SpeedDelegate(p), "1.25x"),
    (lambda p: w.XfadeDelegate(p), "0.5s"),
    (lambda p: w.SpinDelegate(0, 9999, p), "70"),
    (lambda p: w.PlaysDelegate(p), "100-200"),
])
@pytest.mark.parametrize("column", [0, 1])  # 1 = cột cuối, sát mép phải bảng
def test_editor_in_a_narrow_cell_shows_the_number(app, make, text, column):
    tree = QTreeWidget()
    _KEEP.append(tree)
    tree.setHeaderHidden(True)
    tree.setRootIsDecorated(False)
    tree.setColumnCount(2)
    tree.header().setStretchLastSection(False)
    tree.header().setMinimumSectionSize(20)
    tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    tree.setItemDelegateForColumn(column, make(tree))
    it = QTreeWidgetItem([text, text])
    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
    it.setSizeHint(0, QSize(36, 32))
    tree.addTopLevelItem(it)
    tree.setColumnWidth(0, 200 if column else 36)
    tree.setColumnWidth(1, 36)
    tree.setFixedWidth(200 + 36 + 2 * tree.frameWidth())
    tree.show()
    app.processEvents()
    tree.editItem(it, column)
    app.processEvents()
    ed = tree.indexWidget(tree.indexFromItem(it, column))
    assert ed is not None
    if isinstance(ed, QAbstractSpinBox):
        assert not _short(ed), _short(ed)
        assert ed.lineEdit().height() >= ed.fontMetrics().height()
    else:
        assert ed.cursorRect().height() > 0
        assert ed.width() >= ed.fontMetrics().horizontalAdvance(text) + 16
    assert tree.viewport().rect().contains(ed.geometry())  # không thò ra ngoài bảng


def test_cell_editor_keeps_a_wide_cell(app):
    """Cột đủ rộng: ô sửa nằm gọn trong ô của bảng."""
    tree = QTreeWidget()
    _KEEP.append(tree)
    tree.setItemDelegateForColumn(0, w.SpeedDelegate(tree))
    it = QTreeWidgetItem(["2x"])
    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
    tree.addTopLevelItem(it)
    tree.resize(400, 200)
    tree.show()
    app.processEvents()
    tree.editItem(it, 0)
    app.processEvents()
    index = tree.indexFromItem(it)
    assert tree.visualRect(index).contains(tree.indexWidget(index).geometry())


def test_typing_in_the_speed_cell(app, tmp_path):
    """Nháy đúp, gõ số, Enter: số thấy được lúc gõ và ghi vào bảng."""
    tree = QTreeWidget()
    _KEEP.append(tree)
    tree.setItemDelegateForColumn(0, w.SpeedDelegate(tree))
    it = QTreeWidgetItem(["1x"])
    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
    tree.addTopLevelItem(it)
    tree.show()
    tree.editItem(it, 0)
    QTest.qWait(20)
    ed = tree.indexWidget(tree.indexFromItem(it))
    ed.lineEdit().selectAll()
    QTest.keyClicks(ed.lineEdit(), "1.75")
    QTest.keyClick(ed.lineEdit(), Qt.Key.Key_Return)
    app.processEvents()
    assert it.text(0) == "1.75x"


def _pages(tmp_path):
    from loopstation.ui.batch_dialog import VolSlider
    from loopstation.ui.cut_page import CutPage
    from loopstation.ui.music_tab import MusicTab
    from loopstation.ui.preset_library import PresetEditor
    from loopstation.ui.video_tab import VideoTab
    st = _settings(tmp_path)
    rows = [{"role": "loopA", "label": "LOOP A", "count": 70, "loop_xfade": 10, "next_xfade": 10}]
    return [VideoTab(st), MusicTab(st), CutPage(st), VolSlider("Nhạc", 200), PresetEditor(st, {"name": "Mẫu", "rows": rows})]


def test_number_boxes_fit_their_longest_number(app, tmp_path):
    """Mọi ô số ở các trang: bề rộng tối đa cho phép vẫn hiện đủ số dài nhất, ở cỡ chữ nhỏ lẫn lớn."""
    bad, seen = [], 0
    for page in _pages(tmp_path):
        _KEEP.append(page)
        page.resize(1500, 900)
        page.show()
        app.processEvents()
        for sb in page.findChildren(QAbstractSpinBox):
            if not isinstance(sb, (QSpinBox, QDoubleSpinBox)) or sb.objectName() == "timeBox":
                continue  # ô giờ / phút / giây tự quy đổi, không bao giờ hiện số dài nhất
            seen += 1
            sb.ensurePolished()
            if not sb.isVisible():
                sb.resize(min(sb.sizeHint().width(), sb.maximumWidth()), sb.sizeHint().height())
            if _short(sb):
                bad.append(f"{type(page).__name__}: {_short(sb)}")
        page.hide()
    assert seen > 20 and not bad, "\n".join(bad)

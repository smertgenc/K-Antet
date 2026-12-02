"""Faz 4 · Görev 2: bileşen kitaplığı (antet/ui_bilesen.py)."""
import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem


@pytest.fixture(scope="module")
def ub():
    QApplication.instance() or QApplication([])
    from antet import ui_bilesen, ui_theme
    ui_theme.load_fonts()
    ui_theme.set_theme("acik")
    return ui_bilesen


def _color_pixels(widget, hexcolor, tol=40):
    img = widget.grab().toImage()
    q = QColor(hexcolor)
    n = 0
    for x in range(img.width()):
        for y in range(img.height()):
            c = img.pixelColor(x, y)
            if abs(c.red() - q.red()) <= tol and abs(c.green() - q.green()) <= tol and abs(c.blue() - q.blue()) <= tol:
                n += 1
    return n


def test_codelabel_uses_slashed_zero(ub):
    from antet.ui_theme import font_pt
    plain = font_pt(10)
    plain.setFamily("Fira Mono")
    lay_plain = ub.code_layout("0", plain)[0]
    lay_zero = ub.code_layout("0", font_pt(10, mono=True))[0]
    g_plain = [list(r.glyphIndexes()) for r in lay_plain.glyphRuns()]
    g_zero = [list(r.glyphIndexes()) for r in lay_zero.glyphRuns()]
    assert g_plain != g_zero                                            # çizgili sıfır gerçekten uygulanıyor
    assert ub.CodeLabel("TR002-P00-00400RA").sizeHint().width() > 50


def test_badge_every_key_has_symbol_and_text(ub):
    from antet.ui_theme import sev_colors
    for key in ("KRİTİK", "MAJOR", "MINOR", "VERIFY", "OK", "NA"):
        b = ub.Badge(key)
        assert b.text().strip()
        b.resize(b.sizeHint())
        assert _color_pixels(b, sev_colors(key)[0]) > 12, key            # simge ve yazı seviye renginde


def test_severity_key_mapping(ub):
    m = {"KRİTİK": "KRİTİK", "Hatalı": "KRİTİK", "MAJOR": "MAJOR", "MINOR": "MINOR", "Doğrulanması gerekiyor": "VERIFY",
         "Uygun": "OK", "Uygulanamaz": "NA", "Kapsam dışı": "NA", "İncelenemedi": "NA"}
    assert {k: ub.severity_key(k) for k in m} == m


def test_dimsteps_text_format(ub):
    assert ub.DimSteps(["A", "B", "C"], 1).text() == "✓ 1 A › ● 2 B › ○ 3 C"


def test_cloud_encloses_rect(ub):
    r = QRectF(10, 10, 100, 40)
    path = ub.cloud(r)
    assert path.boundingRect().contains(r) and path.elementCount() > 16


def test_titleblock_set_cells_repaints(ub):
    tb = ub.TitleBlock([("TOPLAM PDF", "48", "61 sayfa", None, 1.0)])
    tb.resize(400, 90)
    tb.set_cells([("TOPLAM PDF", "7", "", None, 1.0), ("KRİTİK", "2", "", "KRİTİK", 1.0)])
    assert [c[1] for c in tb.cells] == ["7", "2"]
    from antet.ui_theme import sev_colors
    assert _color_pixels(tb, sev_colors("KRİTİK")[0]) > 10


def test_codelabel_copy(ub):
    lbl = ub.CodeLabel("TR002-P00-00400RA")
    lbl.resize(lbl.sizeHint())
    lbl.show()
    QTest.mouseDClick(lbl, Qt.LeftButton)
    QTest.keyClick(lbl, Qt.Key_C, Qt.ControlModifier)
    assert QApplication.clipboard().text() == "TR002-P00-00400RA"


def test_delegates_render_in_table(ub):
    t = QTableWidget(1, 2)
    t.setItem(0, 0, QTableWidgetItem("TR002-P00-00400RA"))
    t.setItem(0, 1, QTableWidgetItem("Hatalı"))
    t.setItemDelegateForColumn(0, ub.CodeDelegate(t))
    t.setItemDelegateForColumn(1, ub.BadgeDelegate(t))
    t.resize(500, 120)
    from antet.ui_theme import sev_colors
    assert _color_pixels(t, sev_colors("KRİTİK")[0]) > 10


def test_fieldcell_value_is_code_and_updates(ub):
    c = ub.FieldCell("PARÇA NO", "TR002-P00-00222RA")
    assert c.value_widget.text() == "TR002-P00-00222RA"
    c.set_value("TR002-P00-00400RA")
    assert c.value_widget.text() == "TR002-P00-00400RA"

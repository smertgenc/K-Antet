"""Faz 4 · Görev 6: Raporlar ve Düzeltme sekmesi görünümü (Çizim masası)."""
import time

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from tests import synth


@pytest.fixture(scope="module")
def win(work):
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    g = work / "rapor_gorunum" / "girdi"
    synth.drawing(g / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S355J"})
    synth.drawing(g / "TR002-P00-00410RA.pdf", values={"PARCA_NO": "TR002-P00-00410RA"})
    w = gui.MainWindow()
    w.resize(1366, 728)
    w.show()
    w.start_audit([str(g)])
    t0 = time.time()
    while w._thread is not None and time.time() - t0 < 300:
        app.processEvents()
        time.sleep(0.02)
    w.navigate("reports")
    w.fill_reports()
    app.processEvents()
    yield w, app, gui
    w.close()


def test_report_tables_use_code_and_badge_delegates(win):
    w, _app, _gui = win
    from antet.ui_bilesen import BadgeDelegate, CodeDelegate
    for key, t in w.rt.items():
        heads = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        c = heads.index("PDF Dosya Adı")
        assert isinstance(t.itemDelegateForColumn(c), CodeDelegate), key
        if "Hata Seviyesi" in heads:
            assert isinstance(t.itemDelegateForColumn(heads.index("Hata Seviyesi")), BadgeDelegate), key
    assert isinstance(w.tbl_ver.itemDelegateForColumn(0), CodeDelegate)


def test_report_titleblock_matches_summary(win):
    w, _app, _gui = win
    cells = {c[0]: str(c[1]) for c in w.rep_tb.cells}
    assert cells["TOPLAM PDF"] == "2" and int(cells["KRİTİK"]) >= 1
    assert w.rep_tb.isVisible() and not w.rep_empty.isVisible()


def test_page_headers_do_not_repeat_topbar_title(win):
    w, app, gui = win
    for key in ("reports", "refs", "rules", "help", "conv"):
        w.navigate(key)
        app.processEvents()
        page = w.stack.currentWidget()
        def title_like(lb):                                            # başlık boyutu (kısayol listesi gibi içerik değil)
            f = lb.font()
            return (f.pointSizeF() if f.pointSizeF() > 0 else f.pixelSize() * 0.75) >= 13
        dup = [lb for lb in page.findChildren(QLabel) if lb.isVisible() and lb.text() == gui.PAGES[key] and title_like(lb)]
        assert not dup, key                                            # başlık yalnız üst bantta


def test_fields_table_value_columns_use_code_delegate(win):
    w, _app, _gui = win
    from antet.ui_bilesen import CodeDelegate
    for c in (2, 3):                                                   # Mevcut değer, Öneri
        assert isinstance(w.tbl_fields.itemDelegateForColumn(c), CodeDelegate)

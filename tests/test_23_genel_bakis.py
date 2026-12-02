"""Faz 4 · Görev 4: Genel bakış — antet biçimli özet, sonuç dağılımı, en sık hatalar, düzeltme önceliği, ilerleme."""
import time

import pytest
from PySide6.QtWidgets import QApplication

from tests import synth


@pytest.fixture(scope="module")
def win(work):
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    g = work / "genel_bakis" / "girdi"
    synth.drawing(g / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA"})
    synth.drawing(g / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S355J"})
    synth.drawing(g / "TR002-P00-00410RA.pdf", values={"PARCA_NO": "TR002-P00-00410RA"})
    w = gui.MainWindow()
    w.resize(1600, 960)
    w.show()
    w.start_audit([str(g)])
    t0 = time.time()
    while w._thread is not None and time.time() - t0 < 300:
        app.processEvents()
        time.sleep(0.02)
    w.navigate("dash")
    app.processEvents()
    yield w, app
    w.close()


def test_titleblock_matches_run_counts(win):
    w, _app = win
    from antet.model import SEV_KRITIK, SEV_MAJOR, SEV_MINOR
    from antet.report import build_report
    s = build_report(w.run, w.cat).summary
    cells = {c[0]: str(c[1]) for c in w.dash_tb.cells}
    assert cells["TOPLAM PDF"] == str(s["toplam_pdf"]) == "3"
    assert cells["DOĞRULANACAK"] == str(s["dogrulama_sayisi"])
    sv = s["seviye"]
    assert (cells["KRİTİK"], cells["MAJOR"], cells["MINOR"]) == (str(sv[SEV_KRITIK]), str(sv[SEV_MAJOR]), str(sv[SEV_MINOR]))
    assert int(cells["KRİTİK"]) >= 1                                   # 00400RA: antetteki parça no dosya adından farklı
    assert w.dash_tb.isVisible() and not w.empty_card.isVisible()


def test_priority_row_opens_document(win):
    w, app = win
    t = w.tbl_dash_prio
    assert t.rowCount() >= 1 and t.item(0, 0).text() == "TR002-P00-00400RA"    # en ağır bulgu en üstte, parça no tam
    t.cellClicked.emit(0, 0)
    app.processEvents()
    assert w.cur_res.doc_key.endswith("TR002-P00-00400RA.pdf") and w.stack.currentWidget() is w.pages["inspect"]
    w.navigate("dash")


def test_progress_shows_file_counter_during_audit(win):
    w, _app = win
    w.on_progress({"discovered": 48, "pending": 36, "pages_total": 61, "pages_inspected": 12, "failed": 0,
                   "current": "girdi/alt/TR002-P00-00400RA.pdf"})
    txt = w.lbl_progress.text()
    assert "12 / 48" in txt and "TR002-P00-00400RA" in txt

"""Ek prompt A.5: taşma katmanı ve belgeye özel elle çerçeve düzeltmesi (gerçek arayüz yolu)."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog  # noqa: E402

from antet import audit as audit_mod  # noqa: E402
from tests import synth  # noqa: E402
from tests.test_10_overflow import CASE_T2  # noqa: E402


def test_overlay_and_manual_frame_correction(work, monkeypatch):
    from antet import gui
    root = work / "tasma_arayuz"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", **CASE_T2)
    store = work / "bolge_duzeltmeleri.json"
    monkeypatch.setattr(audit_mod, "_overrides_path", lambda: store)
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    w = gui.MainWindow()
    w.show()
    w.start_audit([str(root / "girdi")])
    t0 = time.time()
    while w._thread is not None and time.time() - t0 < 300:
        app.processEvents()
        time.sleep(0.03)
    app.processEvents()
    d = w.run.docs[0]
    assert [e for e in d.pages[0].overflow if "T2" in e.types]
    # Raporlar sayfasında Tablo 5 sekmesi
    from antet.report import T5_HEADERS, T5_TITLE
    w.navigate("reports")
    w.fill_reports()
    t5 = w.rt["t5"]
    assert t5.rowCount() == len(w._rep.t5) >= 1
    assert [t5.horizontalHeaderItem(j).text() for j in range(t5.columnCount())] == T5_HEADERS
    i5 = w.rtabs.indexOf(t5)
    assert w.rtabs.tabText(i5) == "Tablo 5 · Taşma" and w.rtabs.tabToolTip(i5) == T5_TITLE
    assert any(t5.item(i, 4).text().startswith("T2") for i in range(t5.rowCount()))
    w.navigate("inspect")
    w.select_doc(d, 1)
    w.btn_overlay.setChecked(True)
    app.processEvents()
    labels = [it.toPlainText() for it in w.view.overlay if hasattr(it, "toPlainText")]
    assert any("Çerçeve iç sınırı" in t for t in labels)
    assert any("Ayrılmış: Antet" in t for t in labels)
    assert any(t.strip().startswith("T2") for t in labels)
    # kullanıcı çerçeveyi elle düzeltir (geniş çerçeve): T2 kalkar, düzeltme yalnız bu belgeye kaydedilir
    monkeypatch.setattr(QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: ("Taşma denetimi: çizim çerçevesi iç sınırı", True)))
    w.on_region((40.0, 20.0, 1185.0, 820.0))
    app.processEvents()
    assert not [e for e in d.pages[0].overflow if "T2" in e.types]
    assert not [f for f in d.findings if f.rule_id == "R-OV-02"]
    assert d.sha256 in store.read_text(encoding="utf-8")
    assert audit_mod.load_region_overrides(d.sha256)[1]["frame"] == (40.0, 20.0, 1185.0, 820.0)
    w.close()

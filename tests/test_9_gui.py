"""Gerçek arayüz akışı (ekran dışı): klasör seç → bulgu → hücre → düzelt → PDF → rapor."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog  # noqa: E402

from tests import synth  # noqa: E402


def test_gui_flow(work, monkeypatch):
    from antet import gui
    root = work / "arayuz"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "TR002-P00-00222", "TARIH": "7.03.2026"})
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    w = gui.MainWindow()
    w.settings.clear()
    w.show()
    modals = []

    def close_modals():
        m = app.activeModalWidget()
        if m is not None:
            modals.append(m.windowTitle())
            m.done(0)

    tm = QTimer()
    tm.timeout.connect(close_modals)
    tm.start(150)

    def wait():
        t0 = time.time()
        while w._thread is not None and time.time() - t0 < 600:
            app.processEvents()
            time.sleep(0.03)
        app.processEvents()

    w.start_audit([str(root / "girdi")])
    wait()
    assert w.run and w.run.docs[0].status == "Hatalı"
    assert "FRM" not in w.windowTitle()
    w.tbl_find.selectRow(0)
    app.processEvents()
    assert "KRİTİK" in w.lbl_badge.text()
    assert w.view.marks                                           # hücre çizimde işaretlendi
    w.fix_selected()
    app.processEvents()
    assert w.ed_new.text() == "TR002-P00-00222RA"
    w.add_to_draft()
    for r in range(w.tbl_fields.rowCount()):
        if w.tbl_fields.item(r, 1).text().startswith("TARIH"):
            w.tbl_fields.selectRow(r)
            app.processEvents()
            w.use_suggestion()
            w.add_to_draft()
    assert w.lst_draft.count() == 2
    w.draft_undo()
    assert w.lst_draft.count() == 1
    w.use_suggestion()
    w.add_to_draft()
    assert w.lst_draft.count() == 2
    w.create_corrected()
    wait()
    tm.stop()
    assert "Düzeltilmiş PDF oluşturuldu" in modals, (modals, w.lbl_progress.text())
    assert (root / "cikti" / "girdi" / "TR002-P00-00222RA.pdf").exists()
    w.cb_runsel.setCurrentIndex(1)
    app.processEvents()
    assert w.rt["t1"].item(0, 5).text() == "Uygun"
    w.close()

"""Faz 4 · Görev 11: uçtan uca akışlar — gerçek fare tıklaması ve klavye (QTest), sentetik çizimler.

(a) klasör seç → çizim → bulgu → hücre vurgusu → Düzelt → yeni değer + Enter → Düzeltilmiş PDF oluştur → yeniden denetim
(b) Excel yükle → eşle → Doğrula ve önizle → satır seç → Seçili satırları uygula → rapor tabloları
"""
import hashlib
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton  # noqa: E402

from tests import synth  # noqa: E402


def _wait(app, cond, limit=600):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    for _ in range(5):
        app.processEvents()


def _click(app, widget):
    assert widget.isVisible() and widget.isEnabled(), widget.text() if hasattr(widget, "text") else widget
    QTest.mouseClick(widget, Qt.LeftButton)
    app.processEvents()


def _button(root, text):
    """Görünür düğme (metni boşluksuz eşleşir) — kullanıcının gördüğü düğmeye tıklanır."""
    for b in root.findChildren(QPushButton):
        if b.text().strip() == text and b.isVisible():
            return b
    raise AssertionError(f"görünür düğme yok: {text}")


def _click_row(app, table, row, col=0):
    table.scrollToItem(table.item(row, col))
    rect = table.visualItemRect(table.item(row, col))
    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    app.processEvents()


@pytest.fixture()
def env(work, monkeypatch):
    modals = []
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: modals.append(a[1:3]) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    app = QApplication.instance() or QApplication([])

    def close_modals():                                                  # exec() ile açılan sonuç pencereleri
        m = app.activeModalWidget()
        if m is not None:
            modals.append((m.windowTitle(),))
            m.done(0)

    tm = QTimer()
    tm.timeout.connect(close_modals)
    tm.start(150)
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1500, 950)
    w.show()
    app.processEvents()
    yield w, app, modals
    tm.stop()
    w.close()


def test_flow_audit_fix_write_reaudit(env, work, monkeypatch):
    w, app, modals = env
    root = work / "akis_a"
    src = synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "---"})
    sha0 = hashlib.sha256(src.read_bytes()).hexdigest()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "girdi")))
    _click(app, _button(w.stack.currentWidget(), "Klasör seç"))            # Genel bakış → Klasör seç
    _wait(app, lambda: w._thread is None and w.run is not None)
    assert len(w.run.docs) == 1
    _click(app, w.nav["inspect"])
    it = w.tree.topLevelItem(0)
    while it.childCount():
        it = it.child(0)
    w.tree.scrollToItem(it)
    QTest.mouseClick(w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, w.tree.visualItemRect(it).center())
    _wait(app, lambda: w.cur_res is not None and w.tbl_find.rowCount() > 0, 60)
    row = next(r for r in range(w.tbl_find.rowCount())
               if any("PARCA" in (w.tbl_find.item(r, c).text() if w.tbl_find.item(r, c) else "") for c in range(6)))
    _click_row(app, w.tbl_find, row, 1)
    assert w.view.marks                                                  # hücre çizimde vurgulandı
    _click(app, w.btn_fix)
    assert w.tabs.currentIndex() == 1
    _wait(app, lambda: not getattr(w, "_pv_busy", False), 120)
    w.ed_new.clear()
    QTest.keyClicks(w.ed_new, "TR002-P00-00222RA")
    QTest.keyClick(w.ed_new, Qt.Key_Return)                              # Enter = değişikliği onayla
    app.processEvents()
    assert len(w.draft.for_doc(w.cur_res.doc_key)) == 1
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    _click(app, _button(w.tabs.currentWidget(), "Düzeltilmiş PDF oluştur"))
    _wait(app, lambda: w._thread is None and w.out_run is not None, 600)
    outs = list((root / "cikti").rglob("*.pdf"))
    assert len(outs) == 1, modals
    assert w.out_run.docs and w.cb_runsel.findText("Düzeltilmiş kopya denetimi") >= 0   # çıktı yeniden denetlendi
    import fitz
    with fitz.open(outs[0]) as d:
        assert "TR002-P00-00222RA" in d[0].get_text()                    # yeni değer çıktıya yazıldı
    assert hashlib.sha256(src.read_bytes()).hexdigest() == sha0          # kaynak değişmedi


def test_flow_excel_conversion_to_report(env, work, monkeypatch):
    from openpyxl import Workbook
    from antet import kodexcel as kx
    w, app, modals = env
    root = work / "akis_b"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S235JR"})
    wb = Workbook()
    ws = wb.active
    ws.append(["Alan Adı", "Old Part No", "New Part No"])
    ws.append(["MALZEME", "S235JR", "S355J2"])
    xl = root / "liste.xlsx"
    wb.save(xl)
    monkeypatch.setattr(kx, "_profiles_path", lambda: root / "profiller.json")
    w.start_audit([str(root / "girdi")])
    _wait(app, lambda: w._thread is None and w.run is not None)
    _click(app, w.nav["conv"])
    page = w.stack.currentWidget()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(xl), "")))
    _click(app, _button(page, "Excel yükle…"))
    assert w.cb_map["eski"].currentText() == "Old Part No" and w.cb_map["yeni"].currentText() == "New Part No"
    _click(app, _button(page, "Doğrula ve önizle"))
    _wait(app, lambda: w._thread is None and w._conv_pv is not None, 300)
    assert w.tbl_conv_preview.rowCount() >= 1
    _click_row(app, w.tbl_conv_preview, 0, 1)
    assert w.view.marks                                                  # satır çizimde vurgulandı
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    _click(app, _button(w.stack.currentWidget(), "Seçili satırları uygula…"))
    _wait(app, lambda: w._thread is None and w._conv_br is not None, 600)
    br = w._conv_br
    assert br is not None, modals
    assert any(r.result == "Uygulandı ve doğrulandı" for r in br.results)
    assert w.rt_conv["t6"].rowCount() == len(br.results)                # rapor tablosu dolu

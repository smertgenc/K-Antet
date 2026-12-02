"""Kullanıcı geri bildirimi (2026-11-24): Raporlar ve Kod dönüşümü sayfaları daha anlaşılır olsun."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from antet import kodexcel as kx  # noqa: E402
from tests import synth  # noqa: E402


def _wait(app, cond, limit=300):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


def test_reports_and_conversion_pages_guide_the_user(work, monkeypatch):
    from antet import gui
    root = work / "duzen"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf")
    synth.drawing(root / "girdi" / "TR002-P00-00300RA.pdf", values={"PARCA_NO": "TR002-P00-00300", "MALZEME": "S235JR"})
    wb = Workbook()
    ws = wb.active
    ws.append(["Alan", "Eski Değer", "Yeni Değer"])
    ws.append(["MALZEME", "S235JR", "S355J2"])
    ws.append(["MALZEME", "X5CrNi18-10", "X2CrNi18-9"])
    xl = root / "liste.xlsx"
    wb.save(xl)
    monkeypatch.setattr(kx, "_profiles_path", lambda: root / "profiller.json")
    modals = []
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: modals.append(a[1:3]) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    app = QApplication.instance() or QApplication([])

    def close_modals():
        m = app.activeModalWidget()
        if m is not None:
            m.done(0)

    tm = QTimer()
    tm.timeout.connect(close_modals)
    tm.start(150)
    w = gui.MainWindow()
    w.resize(1500, 950)
    w.show()
    # --- Raporlar: boş durum
    w.navigate("reports")
    w.fill_reports()
    assert "Henüz denetim yapılmadı" in w.lbl_rep_stats.text()
    # --- Kod dönüşümü: ön koşul ve adım göstergesi
    w.navigate("conv")
    assert "Önce" in w.lbl_conv_prereq.text()
    assert "● 1" in w.lbl_conv_steps.text()
    w.start_audit([str(root / "girdi")])
    _wait(app, lambda: w._thread is None)
    # --- Raporlar: özet satırı, açıklayıcı sekmeler, sekmeye göre açıklama
    w.navigate("reports")
    w.fill_reports()
    st = w.lbl_rep_stats.text()
    assert "2 PDF" in st and "kesin hata" in st and "doğrulanacak" in st
    names = [w.rtabs.tabText(i) for i in range(w.rtabs.count())]
    assert "Tablo 2 · Hatalar" in names and "Tablo 5 · Taşma" in names
    w.rtabs.setCurrentWidget(w.rt["t2"])
    app.processEvents()
    assert "çift tıklayınca" in w.lbl_rep_help.text()
    w.rtabs.setCurrentWidget(w.rt["t5"])
    app.processEvents()
    assert "taşma" in w.lbl_rep_help.text().lower()
    # --- Kod dönüşümü: adımlar ilerler, sayaçlar ve açıklamalar
    w.navigate("conv")
    assert "denetlenmiş PDF" in w.lbl_conv_prereq.text()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(xl), "")))
    w.conv_load()
    assert "✓ 1" in w.lbl_conv_steps.text() and "● 2" in w.lbl_conv_steps.text()
    w.conv_preview()
    _wait(app, lambda: w._thread is None)
    pv = w._conv_pv
    assert "● 4" in w.lbl_conv_steps.text()
    c = w.lbl_conv_counts.text()
    n_sel = sum(1 for m in pv.matches if m.selected)
    assert f"{len(pv.matches)} eşleşme" in c and f"{n_sel} seçili" in c and "eşleşmeyen satır" in c
    assert "Kısmi" in w.lbl_conv_legend.text() and "İşlem" in w.lbl_conv_legend.text()
    w.conv_set_selected(0, False)
    assert f"{n_sel - 1} seçili" in w.lbl_conv_counts.text()
    w.conv_set_selected(0, True)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    w.conv_apply()
    _wait(app, lambda: w._thread is None)
    assert w._conv_br is not None
    assert "● 5" in w.lbl_conv_steps.text()
    assert "Uygulanan" in w.lbl_conv_out.text() and "Üretilen PDF" in w.lbl_conv_out.text()
    assert w.btn_conv_open.isEnabled()
    tm.stop()
    w.close()

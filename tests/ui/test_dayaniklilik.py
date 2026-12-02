"""Faz 4 · Görev 11: dayanıklılık — 200 sentetik PDF taranırken arayüz takılmaz, İptal çalışır.

Ölçüm: 50 ms'lik bir zamanlayıcının ardışık tetiklenmeleri arasındaki en uzun boşluk (olay döngüsü takılması) ≤ 1,5 sn.
Tarama 200 PDF'in tamamı bitene kadar beklenmez (emülasyonlu makinede dakikalar sürer): envanter + ilk belgeler sırasında
ölçülür, sonra arayüzdeki İptal düğmesine basılır ve iptalin kısa sürede sonuçlandığı doğrulanır.
"""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QElapsedTimer, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from tests import synth  # noqa: E402

N_PDF, WATCH_S, STALL_MAX, CANCEL_MAX = 200, 45, 1.5, 60


def test_200_pdf_scan_stays_responsive_and_cancels(work, monkeypatch):
    root = work / "dayaniklilik" / "girdi"
    if len(list(root.glob("*.pdf"))) < N_PDF:
        for i in range(N_PDF):
            no = f"TR002-P00-{10000 + i:05d}RA"
            p = root / f"{no}.pdf"
            if not p.exists():
                synth.drawing(p, values={"PARCA_NO": no})
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1366, 728)
    w.show()
    app.processEvents()

    clock, gaps = QElapsedTimer(), []
    clock.start()
    last = [clock.elapsed()]

    def tick():
        now = clock.elapsed()
        gaps.append((now - last[0]) / 1000.0)
        last[0] = now
    tm = QTimer()
    tm.timeout.connect(tick)
    tm.start(50)
    w.start_audit([str(root)])
    t0 = time.time()
    while time.time() - t0 < WATCH_S and w._thread is not None:
        app.processEvents()
        time.sleep(0.005)
    assert w._thread is not None, "tarama ölçüm süresinden önce bitti; ölçüm anlamlı değil"
    assert w.btn_cancel.isVisible() and w.btn_cancel.isEnabled()
    QTest.mouseClick(w.btn_cancel, Qt.LeftButton)                        # kullanıcı İptal'e basar
    t1 = time.time()
    while w._thread is not None and time.time() - t1 < CANCEL_MAX:
        app.processEvents()
        time.sleep(0.005)
    took = time.time() - t1
    tm.stop()
    w.close()
    assert w._thread is None, f"iptal {CANCEL_MAX} sn içinde sonuçlanmadı"
    assert w.run is not None and w.run.cancelled and len(w.run.docs) < N_PDF
    worst = max(gaps)
    assert worst <= STALL_MAX, f"olay döngüsü {worst:.2f} sn takıldı (eşik {STALL_MAX}); iptal {took:.1f} sn"

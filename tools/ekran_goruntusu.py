"""Sentetik verilerle arayüz ekran görüntüleri (ekransız; gerçek çizim kullanılmaz).

Kullanım: .venv\\Scripts\\python.exe tools\\ekran_goruntusu.py <çıktı klasörü>
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "logs" / "ekran"
OUT.mkdir(parents=True, exist_ok=True)

from openpyxl import Workbook  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from tests import synth  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="ekran_"))
synth.drawing(tmp / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "---"})
synth.drawing(tmp / "girdi" / "TR002-P00-00300RA.pdf", values={"PARCA_NO": "TR002-P00-00300RA", "MALZEME": "S235JR"})
synth.drawing(tmp / "girdi" / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00400RA", "MALZEME": "EN 10025-2 S235JR"})
wb = Workbook()
ws = wb.active
ws.append(["Alan", "Eski Değer", "Yeni Değer"])
ws.append(["MALZEME", "S235JR", "S355J2"])
ws.append(["MALZEME", "X5CrNi18-10", "X2CrNi18-9"])
wb.save(tmp / "liste.xlsx")

app = QApplication.instance() or QApplication([])
for name in ("information", "warning", "critical"):
    setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(tmp / "liste.xlsx"), ""))
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(tmp / "cikti"))
tm = QTimer()
tm.timeout.connect(lambda: app.activeModalWidget() and app.activeModalWidget().done(0))
tm.start(150)

from antet import gui, kodexcel  # noqa: E402
from antet.ui_theme import apply_theme  # noqa: E402

apply_theme(app)                                   # uygulamanın açılıştaki teması
kodexcel._profiles_path = lambda: tmp / "profiller.json"


def wait(cond, limit=300):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


w = gui.MainWindow()
w.resize(1600, 980)
w.show()
w.start_audit([str(tmp / "girdi")])
wait(lambda: w._thread is None)
d = next(x for x in w.run.docs if "00222RA" in x.doc_key)
w.select_doc(d, 1)
w.navigate("fix")
row = next(r for r in range(w.tbl_fields.rowCount()) if w.tbl_fields.item(r, 1).text().startswith("PARCA NO"))
w.tbl_fields.selectRow(row)
w.ed_new.setText("TR002-P00-00222RA")
w._preview_timer.stop()
w.update_preview()
wait(lambda: not w._pv_busy)
w.edit_scroll.verticalScrollBar().setValue(w.btn_add.y() - 420)
app.processEvents()
w.grab().save(str(OUT / "1_duzeltme_paneli.png"))
w.ed_new.setText("TR002-P00-00777RA")
w._preview_timer.stop()
w.add_to_draft()                                   # onaylanan değişiklik ana çizimde (taslak görünümü)
wait(lambda: not w._dv_busy and not w._pv_busy)
w.view.mark(w.cur_res.pages[0].fields["PARCA_NO"].cell, color="#059669", dashed=True, width=3, zoom=True)
app.processEvents()
w.grab().save(str(OUT / "1b_taslak_ana_cizimde.png"))
w.navigate("reports")
w.fill_reports()
w.rtabs.setCurrentWidget(w.rt["t2"])
app.processEvents()
w.grab().save(str(OUT / "2_raporlar.png"))
w.navigate("conv")
w.conv_load()
app.processEvents()
w.grab().save(str(OUT / "3_kod_donusumu_esleme.png"))
w.conv_preview()
wait(lambda: w._thread is None)
w.grab().save(str(OUT / "4_kod_donusumu_onizleme.png"))
w.conv_apply()
wait(lambda: w._thread is None)
w.grab().save(str(OUT / "5_kod_donusumu_sonuc.png"))
tm.stop()
w.close()
print("kaydedildi:", OUT)

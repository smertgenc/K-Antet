"""Ek prompt Bölüm D: Excel sütun eşleme ekranı ve uçtan uca teslim (b) — Excel yükle → eşle → doğrula → önizle →
uygula → yeni PDF'ler → çıktı klasörünü yeniden denetle → Tablo 6–8 ve Excel kopyası (gerçek arayüz yolu)."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402

from antet import kodexcel as kx  # noqa: E402
from tests import synth  # noqa: E402

HDR = ["Alan Adı", "Old Part No", "New Part No", "Açıklama"]


def _wait(w, app, limit=600):
    t0 = time.time()
    while w._thread is not None and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.03)
    app.processEvents()


def test_conversion_page_mapping_preview_apply_export(work, monkeypatch):
    from antet import gui
    root = work / "kod_arayuz"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf")
    synth.drawing(root / "girdi" / "TR002-P00-00223RA.pdf", values={"PARCA_NO": "TR002-P00-00223RA", "MALZEME": "S235JR"})
    wb = Workbook()
    ws = wb.active
    ws.append(["Kod dönüşüm listesi"])
    ws.append(HDR)
    ws.append(["MALZEME", "S235JR", "S355J2", ""])                       # 3
    ws.append(["PARCA NO", "TR002-P00-00222RA", "TR002-P00-00522RA", ""])  # 4
    ws.append(["MALZEME", "X5CrNi18-10", "X2CrNi18-9", "yok"])           # 5: hiçbir PDF'de yok
    xl = root / "liste.xlsx"
    wb.save(xl)
    xl_bytes = xl.read_bytes()
    monkeypatch.setattr(kx, "_profiles_path", lambda: root / "profiller.json")
    modals = []
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: modals.append(a[1:3]) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    app = QApplication.instance() or QApplication([])
    w = gui.MainWindow()
    w.show()
    w.start_audit([str(root / "girdi")])
    _wait(w, app)
    w.navigate("conv")
    assert w.nav["conv"].isChecked()
    # sütun eşleme ekranı: farklı başlık adları önerilir, kullanıcı onaylar ve değiştirebilir
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(xl), "")))
    w.conv_load()
    assert w.sp_conv_header.value() == 2
    assert w.cb_map["alan"].currentText() == "Alan Adı"
    assert w.cb_map["eski"].currentText() == "Old Part No" and w.cb_map["yeni"].currentText() == "New Part No"
    w.cb_map["not"].setCurrentText("—")
    assert not w.chk_conv_bom.isChecked() and not w.chk_conv_revblock.isChecked()
    w.conv_preview()                                                     # arka planda çalışır
    _wait(w, app)
    pv = w._conv_pv
    assert pv is not None and w.tbl_conv_preview.rowCount() == len(pv.matches) >= 2
    assert any(w.tbl_conv_issues.item(r, 0).text() == "5" for r in range(w.tbl_conv_issues.rowCount()))
    assert kx.find_profile(HDR) is not None and "not" not in kx.find_profile(HDR)[1]
    # satıra tıklayınca hücre çizimde vurgulanır
    i = next(k for k, m in enumerate(pv.matches) if m.field == "PARCA_NO")
    w.conv_row_clicked(i, 0)
    assert w.cur_res.doc_key == pv.matches[i].doc_key and w.view.marks
    # satır satır seçim, geri alma, filtreyle seçim
    w.conv_set_selected(i, False)
    assert not pv.matches[i].selected and w.tbl_conv_preview.item(i, 10).text() == "Atla"
    w.conv_undo()
    assert pv.matches[i].selected
    w.ed_conv_filter.setText("S235JR")
    vis = [r for r in range(w.tbl_conv_preview.rowCount()) if not w.tbl_conv_preview.isRowHidden(r)]
    assert vis and all("S235JR" in pv.matches[r].current for r in vis)
    w.conv_select_visible(False)
    assert all(not pv.matches[r].selected for r in vis) and pv.matches[i].selected
    w.conv_select_visible(True)
    w.ed_conv_filter.setText("")
    w.conv_set_selected(i, False)                                        # PARCA NO değişikliği atlanır
    # uygula: ayrı çıktı klasörü, sonra çıktı klasörü ayrı rapor olarak yeniden denetlenir
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    w.conv_apply()
    _wait(w, app)
    br = w._conv_br
    assert br is not None, modals
    assert w.rt_conv["t6"].rowCount() == len(br.results)
    assert any(r.result == "Uygulandı ve doğrulandı" for r in br.results)
    assert not any(r.match.field == "PARCA_NO" and r.output for r in br.results)
    assert w.rt_conv["t7"].rowCount() >= 1
    k = w.cb_runsel.findText("Kod dönüşümü çıktısı denetimi")
    assert k >= 0
    w.cb_runsel.setCurrentIndex(k)
    app.processEvents()
    assert w.rt["t1"].rowCount() == len({r.output for r in br.results if r.output})
    from antet.report import check_totals
    assert w.rt["t5"].rowCount() >= 1 and check_totals(w._rep) == []      # çıktı raporu Tablo 5 ile, toplamlar tutar
    w.cb_runsel.setCurrentIndex(0)                                       # kaynak raporu ayrı kalır
    app.processEvents()
    assert w.rt["t1"].rowCount() == 2
    # Excel kopyası durum sütunlarıyla; özgün Excel değişmedi
    wc = load_workbook(br.excel_copy).active
    hdr = [c.value for c in wc[2]]
    col = hdr.index("Durum") + 1
    assert [wc.cell(row=r, column=col).value for r in (3, 4, 5)] == ["Uygulandı", "Atlandı (kullanıcı)", "Eşleşmedi"]
    assert xl.read_bytes() == xl_bytes
    # dışa aktarma ve şablon
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(root / "rapor" / "donusum.xlsx"), "")))
    w.conv_export("xlsx")
    assert load_workbook(root / "rapor" / "donusum.xlsx").sheetnames[0] == "Dönüşüm Özeti"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(root / "rapor" / "donusum.pdf"), "")))
    w.conv_export("pdf")
    import fitz
    from antet.report import T6_TITLE, T7_TITLE, T8_TITLE
    with fitz.open(root / "rapor" / "donusum.pdf") as doc:
        text = " ".join(" ".join(pg.get_text() for pg in doc).split())
    assert all(t in text for t in (T6_TITLE, T7_TITLE, T8_TITLE)) and "FRM" not in text
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(root / "Kod_Donusum_Sablonu.xlsx"), "")))
    w.conv_template()
    assert (root / "Kod_Donusum_Sablonu.xlsx").exists()
    # yarım kalan dönüşüm aynı Excel ve ayarlarla sürdürülür
    from antet import kodtoplu as kt
    br0 = kt.run_batch(w._conv_pv, root / "yarim", table=w._conv_tbl, mapping=w._conv_mapping(), cancel=lambda: True)
    assert br0.cancelled and not list(br0.out_dir.rglob("*.pdf"))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(br0.out_dir)))
    w.conv_resume()
    _wait(w, app)
    assert w._conv_br.out_dir == br0.out_dir and not w._conv_br.cancelled
    assert any(r.output for r in w._conv_br.results)
    w.conv_stop()                                                        # çalışan iş yokken etkisiz
    w.close()

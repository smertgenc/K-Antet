"""Son dal incelemesi (Faz 4): önemli bulguların regresyon testleri.

1. Tanılama metni klasör/sunucu/şirket adı, ZIP iç klasörü ve parça numarası sızdırmaz.
2. Animasyonlar açıkken tanılama ekran görüntüleri boş değildir.
3. CodeDelegate uzun kodu hücre dışına taşırmaz (kırpar/kısaltır).
4. Koyu temada durum metinleri (sayfa bilgisi, sığma sonucu, görünüm durumu, rapor özeti) ≥ 4,5:1 kontrastlıdır,
   tema canlı değiştirildiğinde de.
"""
import re
import time
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QTableWidget, QTableWidgetItem

from tests import synth


def _app():
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ 1. maskeleme
@pytest.mark.parametrize("raw,secrets", [
    (str(Path.home()) + r"\Desktop\MusteriA_Projesi\Hat3\TR002.pdf", ["MusteriA_Projesi", "Hat3"]),
    (str(Path.home()) + r"\OneDrive - Sirket AS\Belgeler\x.pdf", ["Sirket AS", "Belgeler"]),
    (r"\\dosyasunucu\Projeler\MusteriA_Hat3\x.pdf", ["dosyasunucu", "Projeler", "MusteriA_Hat3"]),
    ("C:/Users/biri/Desktop/MusteriA Projesi/x.pdf", ["MusteriA Projesi", "biri"]),
    (r"Yol: D:\Projeler\Musteri A\cizim.pdf bitti", ["Projeler", "Musteri A"]),
    ("Belge a.zip!klasor/x.pdf açılamadı", ["klasor"]),
    ("KeyError: 'TR002-P00-00400RA'", ["TR002-P00-00400RA"]),
])
def test_sanitize_masks_folders_unc_spaces_zip_and_part_numbers(raw, secrets):
    from antet.tanilama import sanitize
    out = sanitize(raw)
    for s in secrets:
        assert s.lower() not in out.lower(), (raw, out)


def test_sanitize_keeps_install_paths_and_rule_ids():
    from antet.tanilama import sanitize
    t = r"Tesseract: C:\Program Files\Tesseract-OCR\tesseract.exe · Denetim: KRİTİK R-ID-02, MINOR R-DT-01"
    assert sanitize(t) == t


# ------------------------------------------------------------------ 2. ekran görüntüleri animasyon açıkken
def test_diagnostic_screens_not_blank_with_animations(tmp_path, monkeypatch):
    app = _app()
    from antet import config, gui, tanilama
    monkeypatch.setattr(config, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "animations_enabled", lambda: True)       # Windows varsayılanı: açık
    from antet import ui_bilesen
    slow = ui_bilesen.fade_in
    monkeypatch.setattr(ui_bilesen, "fade_in", lambda wdg, ms=180: slow(wdg, 60000))   # hızlı makine: solma sürüyor
    gui.setup_app(app)
    z = tanilama.build_zip(tmp_path / "t.zip", None, "SONUÇ: BAŞARILI")
    with zipfile.ZipFile(z) as zf:
        for name in ("ekran/help.png", "ekran/reports.png"):
            im = QImage.fromData(zf.read(name))
            x0, y0 = im.width() // 4, im.height() // 6               # yalnız sayfa alanı (menü ve üst bant dışı)
            cols = {im.pixel(x, y) for x in range(x0, im.width(), 5) for y in range(y0, im.height(), 5)}
            assert len(cols) > 60, (name, len(cols))                    # boş masa (~20 renk) değil, sayfa içeriği var (>150)


# ------------------------------------------------------------------ 3. kod hücresi taşmaz
def test_code_delegate_clips_long_text_to_cell():
    app = _app()
    from antet import gui
    from antet.ui_bilesen import CodeDelegate
    gui.setup_app(app)
    t = QTableWidget(1, 2)
    t.setItemDelegateForColumn(0, CodeDelegate(t))
    t.setColumnWidth(0, 80)
    t.setColumnWidth(1, 160)
    t.setItem(0, 0, QTableWidgetItem("a.zip!klasor/TR002-P00-00400RA.pdf"))
    t.setItem(0, 1, QTableWidgetItem(""))
    t.resize(320, 120)
    t.show()
    app.processEvents()
    r = t.visualItemRect(t.item(0, 1)).adjusted(3, 3, -3, -3)
    img = t.viewport().grab().toImage()
    dark = sum(1 for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom())
               if QColor(img.pixel(x, y)).lightness() < 140)
    t.close()
    assert dark == 0, f"komşu hücreye {dark} koyu piksel taştı"


# ------------------------------------------------------------------ 4. koyu tema kontrastı
def _lum(hexc):
    c = QColor(hexc)

    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _colors(lab):
    txt = lab.text() + " " + lab.styleSheet()
    return set(re.findall(r"color\s*:\s*(#[0-9A-Fa-f]{6})", txt))


def _wait(app, cond, limit=300):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


def test_dark_theme_status_texts_meet_contrast(work, monkeypatch):
    app = _app()
    from antet import gui, ui_theme
    root = work / "kontrast"
    if not (root / "girdi" / "TR002-P00-00222RA.pdf").exists():
        synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "---"})
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1500, 950)
    w.show()
    try:
        w.start_audit([str(root / "girdi")])
        _wait(app, lambda: w._thread is None and w.run is not None)
        w.select_doc(w.run.docs[0], 1)
        w.navigate("fix")
        row = next(r for r in range(w.tbl_fields.rowCount()) if w.tbl_fields.item(r, 1).text().startswith("PARCA NO"))
        w.tbl_fields.selectRow(row)
        w.ed_new.setText("TR002-P00-00222RA")
        _wait(app, lambda: not w._pv_busy and w.lbl_fit.text() and "hazırlanıyor" not in w.lbl_fit.text(), 120)
        w.lbl_view_state.setText("Düzeltilmiş önizleme")
        w.fill_reports()
        w.apply_theme_live("koyu")                                     # canlı değişim: eski renk kalmamalı
        app.processEvents()
        sheet = ui_theme.T["sheet"]
        bad = []
        for lab in (w.lbl_page, w.lbl_fit, w.lbl_view_state, w.lbl_rep_stats):
            for c in _colors(lab):
                if _ratio(c, sheet) < 4.5:
                    bad.append(f"{lab.objectName() or lab.text()[:30]}: {c} → {_ratio(c, sheet):.2f}")
        w.view.show_message("Deneme")
        msg = next(it for it in w.view.scene().items() if hasattr(it, "defaultTextColor"))
        if _ratio(msg.defaultTextColor().name(), ui_theme.T["board"]) < 4.5:
            bad.append(f"show_message {msg.defaultTextColor().name()}")
        assert not bad, "\n".join(bad)
    finally:
        w.apply_theme_live("acik")
        w.close()

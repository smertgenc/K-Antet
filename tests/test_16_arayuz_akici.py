"""Kullanıcı geri bildirimi (2026-11-24): donma ve düzeltme onayı. Gerçek arayüz yolu, sentetik çizim."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from tests import synth  # noqa: E402



def _is_primary(c) -> bool:
    """Piksel temanın ana eylem rengi mi (tasarım değişse de testin amacı aynı: ana düğme beyaz üstüne beyaz değil)."""
    from PySide6.QtGui import QColor
    from antet.ui_theme import T
    q = QColor(T["primary"])
    return abs(c.red() - q.red()) <= 40 and abs(c.green() - q.green()) <= 40 and abs(c.blue() - q.blue()) <= 40

def _wait(app, cond, limit=300):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


@pytest.fixture()
def win(work, monkeypatch):
    from antet import gui
    root = work / "akici"
    if not (root / "girdi" / "TR002-P00-00222RA.pdf").exists():
        synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "---"})
    modals = []
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: modals.append(a[1:3]) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: modals.append(a[1:3]) or QMessageBox.Yes))
    app = QApplication.instance() or QApplication([])

    def close_modals():                                                  # exec() ile açılan sonuç pencereleri
        m = app.activeModalWidget()
        if m is not None:
            modals.append((m.windowTitle(), m.text() if hasattr(m, "text") else ""))
            m.done(0)

    tm = QTimer()
    tm.timeout.connect(close_modals)
    tm.start(150)
    w = gui.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.start_audit([str(root / "girdi")])
    _wait(app, lambda: w._thread is None)
    w.select_doc(w.run.docs[0], 1)
    w.navigate("fix")
    app.processEvents()
    row = next(r for r in range(w.tbl_fields.rowCount()) if w.tbl_fields.item(r, 1).text().startswith("PARCA NO"))
    w.tbl_fields.selectRow(row)
    _wait(app, lambda: not w._pv_busy)
    yield w, app, root, modals
    tm.stop()
    w.close()


def test_confirm_button_is_visible_under_preview_and_enter_adds(win):
    w, app, _root, _m = win
    vp = w.edit_scroll.viewport()
    assert w.edit_scroll.widget().width() <= vp.width() + 1             # yatay taşma yok
    pos = w.btn_add.mapTo(vp, QPoint(0, 0))
    assert pos.x() >= 0 and pos.x() + w.btn_add.width() <= vp.width()
    assert "onayla" in w.btn_add.text().lower()
    assert w.img_after.y() < w.btn_add.y() < w.lst_draft.y()
    w.ed_new.setText("TR002-P00-00500RA")
    w.ed_new.returnPressed.emit()                                         # Enter ile onay
    assert w.lst_draft.count() == 1


def test_create_corrected_offers_unconfirmed_value(win, monkeypatch):
    w, app, root, modals = win
    w.ed_new.setText("TR002-P00-00500RA")                                 # onaylanmadı
    assert w.lst_draft.count() == 0
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(root / "cikti")))
    w.create_corrected()
    _wait(app, lambda: w._thread is None)
    _wait(app, lambda: any("Düzeltilmiş PDF oluşturuldu" in str(m) for m in modals), limit=60)
    assert any("taslakta değil" in str(m) for m in modals), modals
    assert any("Düzeltilmiş PDF oluşturuldu" in str(m) for m in modals), modals
    outs = list((root / "cikti").rglob("*.pdf"))
    assert outs, modals
    import fitz
    with fitz.open(outs[0]) as o:
        assert "TR002-P00-00500RA" in o[0].get_text()                   # onaylanmamış değer sorulup yazıldı
    assert w.lst_draft.count() == 0                                      # yazılan düzeltme taslaktan çıkar


def test_preview_runs_in_background(win):
    w, app, _root, _m = win
    w.ed_new.setText("TR002-P00-00501RA")
    w._preview_timer.stop()                                               # yazma gecikmesi zamanlayıcısı yarışmasın
    w.update_preview()
    assert w._pv_busy and "hazırlanıyor" in w.lbl_fit.text()            # ana iş parçacığı beklemez
    _wait(app, lambda: not w._pv_busy and not w._preview_timer.isActive())
    assert w.img_after.pixmap() is not None and not w.img_after.pixmap().isNull()
    assert w.lbl_fit.text().startswith("✓")


def test_finding_crop_without_page_analysis(win, monkeypatch):
    from antet import gui
    w, app, _root, _m = win

    def boom(*a, **k):
        raise AssertionError("PageAnalysis ana iş parçacığında kurulmamalı")

    monkeypatch.setattr(gui, "PageAnalysis", boom)
    w.navigate("inspect")
    w.tabs.setCurrentIndex(0)
    w.tbl_find.selectRow(0)
    app.processEvents()
    assert w.img_crop.pixmap() is not None and not w.img_crop.pixmap().isNull()


def test_primary_buttons_visible_with_theme(win):
    """Düzeltme panelindeki ana düğmeler temada beyaz üstüne beyaz olmamalı (kullanıcı ekran görüntüsündeki hata)."""
    from PySide6.QtWidgets import QPushButton
    from antet.ui_theme import apply_theme
    w, app, _root, _m = win
    saved = (app.styleSheet(), app.palette(), app.font())
    try:
        apply_theme(app)
        app.processEvents()
        prim = [b for b in w.edit_scroll.widget().findChildren(QPushButton) if b.objectName() == "Primary"]
        assert w.btn_add in prim and len(prim) >= 2
        for b in prim:
            img = b.grab().toImage()
            pts = [(x, y) for x in range(2, img.width() - 2, 4) for y in range(2, img.height() - 2, 4)]
            blue = sum(1 for x, y in pts if _is_primary(img.pixelColor(x, y)))
            assert blue / len(pts) > 0.3, (b.text(), blue, len(pts))
    finally:
        app.setStyleSheet(saved[0])
        app.setPalette(saved[1])
        app.setFont(saved[2])


def test_all_visible_primary_buttons_render_blue(win):
    """Bütün sayfa ve sekmelerde görünen ana düğmeler temada okunur olmalı (seçicisiz stil sızıntısına karşı)."""
    from PySide6.QtWidgets import QPushButton, QTabWidget
    from antet.ui_theme import apply_theme
    w, app, _root, _m = win
    saved = (app.styleSheet(), app.palette(), app.font())
    bad, seen = [], 0
    try:
        apply_theme(app)
        for key in ("dash", "inspect", "fix", "reports", "conv", "refs", "rules", "help"):
            w.navigate(key)
            app.processEvents()
            page = w.stack.currentWidget()
            tabsets = [t for t in page.findChildren(QTabWidget) if t.isVisible()] or [None]
            for tw in tabsets:
                for i in range(tw.count() if tw else 1):
                    if tw:
                        tw.setCurrentIndex(i)
                    app.processEvents()
                    for b in page.findChildren(QPushButton):
                        if b.objectName() != "Primary" or not b.isVisible() or b.width() < 20:
                            continue
                        img = b.grab().toImage()
                        pts = [(x, y) for x in range(2, img.width() - 2, 4) for y in range(2, img.height() - 2, 4)]
                        blue = sum(1 for x, y in pts if _is_primary(img.pixelColor(x, y)))
                        seen += 1
                        if blue / max(1, len(pts)) <= 0.3:
                            bad.append((key, b.text().strip()))
    finally:
        app.setStyleSheet(saved[0])
        app.setPalette(saved[1])
        app.setFont(saved[2])
    assert seen >= 5 and not bad, (seen, bad)


def _gray(img):
    import numpy as np
    from PySide6.QtGui import QImage
    g = img.convertToFormat(QImage.Format_Grayscale8)
    a = np.frombuffer(g.constBits(), dtype=np.uint8, count=g.bytesPerLine() * g.height()).reshape(g.height(), g.bytesPerLine())
    return a[:, :g.width()].copy()


def test_confirmed_edit_appears_on_main_drawing(win):
    """Kullanıcı isteği (2026-11-25): onaylanan değişiklik ortadaki ana çizimde hemen görünür; kaynak PDF değişmez."""
    import numpy as np
    w, app, _root, _m = win
    before = _gray(w.view.pix_item.pixmap().toImage())
    pg, key = w._edit_target
    cell = w.cur_res.pages[pg - 1].fields[key].cell
    w.ed_new.setText("TR002-P00-00777RA")
    w._preview_timer.stop()
    w.add_to_draft()
    assert w.lst_draft.count() == 1
    _wait(app, lambda: not w._dv_busy and not w._pv_busy)
    after = _gray(w.view.pix_item.pixmap().toImage())
    assert after.shape == before.shape
    ys, xs = np.nonzero(np.abs(after.astype(int) - before.astype(int)) > 60)
    assert len(xs) > 30                                                  # değişiklik ana çizimde görünüyor
    s = w.view.scale_pt
    assert cell[0] - 3 <= xs.min() / s and xs.max() / s <= cell[2] + 3   # yalnız düzenlenen hücrede
    assert cell[1] - 3 <= ys.min() / s and ys.max() / s <= cell[3] + 3
    assert "Taslak görünümü" in w.lbl_view_state.text()
    w.draft_cancel()                                                      # taslak iptal → özgün çizim geri gelir
    _wait(app, lambda: not w._dv_busy)
    assert np.array_equal(_gray(w.view.pix_item.pixmap().toImage()), before)
    assert "Taslak görünümü" not in w.lbl_view_state.text()

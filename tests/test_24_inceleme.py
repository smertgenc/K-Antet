"""Faz 4 · Görev 5: Çizim inceleme — revizyon bulutu + delta, sığdırma kipleri, kısayollar, dosya listesi, ayırıcı,
araç çubuğu taşması."""
import time
import zipfile

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsPathItem, QGraphicsSimpleTextItem, QPushButton

from tests import synth


def _wait(app, w, limit=300):
    t0 = time.time()
    while w._thread is not None and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    for _ in range(5):
        app.processEvents()


@pytest.fixture(scope="module")
def win(work):
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    g = work / "inceleme" / "girdi"
    synth.drawing(g / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S355J"})
    synth.drawing(g / "TR002-P00-00410RA.pdf", values={"PARCA_NO": "TR002-P00-00410RA"})
    inner = synth.drawing(work / "inceleme" / "tmp" / "TR002-P00-00420RA.pdf", values={"PARCA_NO": "TR002-P00-00420RA"})
    with zipfile.ZipFile(g / "paket.zip", "w") as z:
        z.write(inner, "alt/TR002-P00-00420RA.pdf")
    w = gui.MainWindow()
    w.resize(1600, 960)
    w.show()
    w.start_audit([str(g)])
    _wait(app, w)
    w.navigate("inspect")
    crit = next(d for d in w.run.docs if d.doc_key.endswith("00400RA.pdf"))
    w.select_doc(crit, 1)
    app.processEvents()
    yield w, app, gui, crit
    w.close()


def test_finding_mark_is_cloud_with_delta_number(win):
    w, app, _gui, _crit = win
    w.tbl_find.selectRow(0)
    app.processEvents()
    clouds = [m for m in w.view.marks if isinstance(m, QGraphicsPathItem) and m.data(0) == "bulut"]
    nums = [m.text() for m in w.view.marks if isinstance(m, QGraphicsSimpleTextItem)]
    assert clouds and "1" in nums


def test_dark_theme_marks_use_paper_colors(win):
    w, app, _gui, crit = win
    from antet import ui_theme
    try:
        ui_theme.set_theme("koyu")
        w.goto_page(1)
        app.processEvents()
        pens = {m.pen().color().name().upper() for m in w.view.marks
                if isinstance(m, QGraphicsPathItem) and m.data(0) == "bulut"}
        assert pens and pens <= {c.upper() for c in ui_theme.PAPER_SEV.values()}
    finally:
        ui_theme.set_theme("acik")
        w.goto_page(1)


def test_fit_width_and_100_percent(win):
    w, app, _gui, _crit = win
    v = w.view
    v.fit_width()
    app.processEvents()
    want = v.viewport().width() / v.scene().sceneRect().width()
    assert abs(v.transform().m11() - want) / want < 0.03
    v.zoom_100()
    assert abs(v.transform().m11() - 96 / v.dpi) < 1e-6
    v.fit()


def test_manual_zoom_survives_resize(win):
    w, app, _gui, crit = win
    v = w.view
    v.fit()
    v.scale(1.25, 1.25)
    m = v.transform().m11()
    w.resize(1500, 900)
    app.processEvents()
    assert abs(v.transform().m11() - m) < 1e-9                  # kullanıcı ölçeği korunur
    w.select_doc(crit, 1)                                       # belge yeniden açılınca sığdırılır
    app.processEvents()
    vis = v.mapToScene(v.viewport().rect()).boundingRect()
    assert vis.adjusted(-3, -3, 3, 3).contains(v.scene().sceneRect())
    w.resize(1600, 960)


def test_shortcuts_next_previous_finding(win):
    w, app, _gui, _crit = win
    assert w.tbl_find.rowCount() >= 2
    w.tbl_find.selectRow(0)
    w.activateWindow()
    w.view.setFocus()
    QTest.keyClick(w, Qt.Key_F8)
    app.processEvents()
    assert w.tbl_find.currentRow() == 1
    QTest.keyClick(w, Qt.Key_F8, Qt.ShiftModifier)
    app.processEvents()
    assert w.tbl_find.currentRow() == 0


def test_file_list_shows_full_part_number_for_zip_member(win):
    w, _app, _gui, _crit = win
    items = [w.tree.topLevelItem(i) for i in range(w.tree.topLevelItemCount())]
    z = [it for it in items if "00420RA" in it.text(0)]
    assert z and z[0].text(0) == "TR002-P00-00420RA" and ".zip" in z[0].toolTip(0).lower()


def test_splitter_positions_persist(win):
    w, app, gui, _crit = win
    w.split_inspect.setSizes([260, 700, 600])
    w.split_inspect.splitterMoved.emit(260, 1)
    saved = [int(x) for x in w.settings.value("inceleme/ayirici")]
    w2 = gui.MainWindow()
    try:
        assert [int(x) for x in w2.settings.value("inceleme/ayirici")] == saved
        assert w2._restored_split == saved
    finally:
        w2.close()


def test_files_panel_toggle(win):
    w, app, _gui, _crit = win
    w.btn_files.setChecked(False)
    app.processEvents()
    assert not w.inspect_left.isVisible()
    w.btn_files.setChecked(True)
    app.processEvents()
    assert w.inspect_left.isVisible()


def test_toolbar_overflow_moves_actions_to_more_menu(win):
    _w, app, _gui, _crit = win
    from antet.ui_bilesen import OverflowBar
    bar = OverflowBar()
    hits = []
    for t in ("Sığdır", "Genişliğe", "%100", "Taşma katmanı"):
        b = QPushButton(t)
        b.clicked.connect(lambda _=False, t=t: hits.append(t))
        bar.add(b)
    bar.resize(1000, 40)
    bar.show()
    app.processEvents()
    assert all(b.isVisible() for b in bar.items) and not bar.more.isVisible()
    bar.resize(170, 40)
    app.processEvents()
    hidden = [b for b in bar.items if not b.isVisible()]
    assert hidden and bar.more.isVisible()
    names = [a.text() for a in bar.more.menu().actions()]
    assert names == [b.text() for b in hidden]
    bar.more.menu().actions()[-1].trigger()
    assert hits[-1] == hidden[-1].text()


def test_narrow_window_hides_files_panel_for_drawing(win):
    w, app, _gui, _crit = win
    w._files_manual = False
    w.resize(1100, 700)
    app.processEvents()
    assert not w.btn_files.isChecked() and not w.inspect_left.isVisible()
    w.resize(1600, 960)
    app.processEvents()
    assert w.btn_files.isChecked() and w.inspect_left.isVisible()

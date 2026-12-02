"""Faz 4 · Görev 8: Kullanım rehberi, Referanslar, Kural kapsamı (Çizim masası görünümü)."""
import pytest
from PySide6.QtWidgets import QApplication, QLabel


@pytest.fixture()
def win():
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1366, 728)
    w.show()
    app.processEvents()
    yield w, app, gui
    w.close()


def test_help_steps_render_in_order(win):
    w, app, gui = win
    w.navigate("help")
    app.processEvents()
    page = w.stack.currentWidget()
    titles = [t for _no, t, _x in gui.HELP_STEPS]
    found = {lb.text(): lb for lb in page.findChildren(QLabel) if lb.text() in titles}
    assert set(found) == set(titles)
    pos = [(found[t].mapTo(page, found[t].rect().topLeft()).y(), found[t].mapTo(page, found[t].rect().topLeft()).x())
           for t in titles]
    assert pos == sorted(pos)                                           # okuma sırası adım sırasıyla aynı


def test_shortcuts_listed_in_help(win):
    w, app, gui = win
    keys = [k for k, _t in gui.SHORTCUTS]
    for k in ("F8", "Shift+F8", "Ctrl+0", "Ctrl+=", "Ctrl+-"):
        assert k in keys, k
    w.navigate("help")
    app.processEvents()
    shown = {lb.text() for lb in w.stack.currentWidget().findChildren(QLabel)}
    assert "F8" in shown


def test_step_numbers_are_title_block_cells(win):
    w, app, _gui = win
    w.navigate("help")
    app.processEvents()
    nums = [lb for lb in w.stack.currentWidget().findChildren(QLabel) if lb.objectName() == "StepNo"]
    assert len(nums) >= 8 and all(lb.text().isdigit() for lb in nums)

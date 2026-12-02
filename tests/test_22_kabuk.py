"""Faz 4 · Görev 3: kabuk — kenar şeridi, üst bant, masa zemini, boş durumlar, Hakkında."""
import pytest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget


@pytest.fixture()
def win(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    from antet import gui, kodexcel
    gui.setup_app(app)
    kodexcel._profiles_path = lambda: tmp_path / "profiller.json"
    w = gui.MainWindow()
    w.show()
    app.processEvents()
    yield w, app, gui
    w.close()


def _settle(app, n=6):
    for _ in range(n):
        app.processEvents()


def test_rail_collapses_below_1500_and_keeps_accessible_names(win):
    w, app, _gui = win
    w.resize(1366, 728)
    _settle(app)
    assert w.rail.width() <= 70
    for b in w.nav.values():
        assert b.accessibleName() and b.toolTip()                       # simge kipinde de adı var
    w.resize(1600, 900)
    _settle(app)
    assert w.rail.width() >= 200


def test_topbar_title_follows_page(win):
    w, app, gui = win
    for key in ("dash", "reports", "conv"):
        w.navigate(key)
        _settle(app, 2)
        assert w.lbl_page_title.text() == gui.PAGES[key]
    assert w.crumb_page.text().strip()


def test_about_dialog_shows_logo_and_version(win):
    w, app, _gui = win
    from antet import APP_VERSION
    d = w.show_about(modal=False)
    _settle(app, 2)
    assert isinstance(d, QDialog) and d.isVisible()
    texts = " ".join(lbl.text() for lbl in d.findChildren(QLabel))
    assert APP_VERSION in texts and "K-Antet" in texts
    assert any(not lbl.pixmap().isNull() for lbl in d.findChildren(QLabel))
    d.close()


def test_avatar_menu_has_user_and_about(win):
    w, _app, _gui = win
    names = [a.text() for a in w.btn_avatar.menu().actions() if a.text()]
    assert any("Kullanıcı adı" in n for n in names) and any("Hakkında" in n for n in names)


def test_empty_states_every_page(win):
    w, app, _gui = win
    for key in ("dash", "inspect", "reports", "conv"):
        w.navigate(key)
        _settle(app, 3)
        page = w.stack.currentWidget()
        empties = [e for e in page.findChildren(QWidget, "EmptyState") if e.isVisible()]
        assert empties, key
        e = empties[0]
        assert any(lbl.text().strip() for lbl in e.findChildren(QLabel)), key
        assert [b for b in e.findChildren(QPushButton) if b.isVisible() and b.text().strip()], key


def test_board_shows_behind_pages(win):
    w, app, _gui = win
    from antet.ui_bilesen import Board
    assert w.findChild(Board, "PageBoard") is not None

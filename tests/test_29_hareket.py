"""Faz 4 · Görev 10: Hareket — sayfa geçişi 180 ms solma, bulguya yakınlaşma 220 ms; kapalıyken anında."""
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture()
def win():
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1366, 728)
    w.show()
    app.processEvents()
    yield w, app
    w.close()


def _anim(monkeypatch, on: bool):
    from antet import config
    monkeypatch.setattr(config, "animations_enabled", lambda: on)


def test_page_switch_fades_when_enabled_and_is_instant_when_disabled(win, monkeypatch):
    w, app = win
    _anim(monkeypatch, True)
    w.navigate("help")
    assert w._page_anim is not None and w._page_anim.duration() == 180
    _anim(monkeypatch, False)
    w.navigate("dash")
    assert w._page_anim is None
    assert w.stack.currentWidget().graphicsEffect() is None             # kapalıyken sayfada efekt kalmaz


def test_fade_leaves_no_effect_after_finishing(win, monkeypatch):
    w, app = win
    _anim(monkeypatch, True)
    w.navigate("refs")
    anim = w._page_anim
    anim.setCurrentTime(anim.duration())                                 # sonuna sar
    app.processEvents()
    assert w.stack.currentWidget().graphicsEffect() is None             # bitince efekt kaldırılır (çizim hızı)


def _view_with_page(w, app):
    import fitz
    doc = fitz.open()
    doc.new_page(width=1190, height=842)                                 # sentetik boş A3 yatay sayfa
    w.navigate("inspect")
    w.view.show_page(doc, 1)
    app.processEvents()
    return w.view


def test_zoom_to_finding_animates_220ms(win, monkeypatch):
    w, app = win
    v = _view_with_page(w, app)
    _anim(monkeypatch, True)
    v.fit()
    app.processEvents()
    v.zoom_to((100, 100, 200, 130))
    assert v.zoom_anim is not None and v.zoom_anim.duration() == 220
    v.zoom_anim.setCurrentTime(220)
    app.processEvents()
    k_anim = v.transform().m11()
    _anim(monkeypatch, False)
    v.fit()                                                              # aynı başlangıç durumu
    app.processEvents()
    v.zoom_to((100, 100, 200, 130))
    assert v.zoom_anim is None
    assert abs(v.transform().m11() - k_anim) < 1e-6                      # animasyonlu ve anında aynı hedefe varır


def test_test_runs_disable_animations_by_env(monkeypatch):
    from antet import config
    monkeypatch.setenv("K_ANTET_ANIMASYON", "0")
    assert config.animations_enabled() is False                         # ekran görüntüsü testleri kararlı kalır

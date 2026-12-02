"""Faz 4 · Görev 9: Ayarlar — tema (açık/koyu, yeniden başlatmadan), animasyonlar (Windows varsayılanı), kullanıcı adı."""
import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


@pytest.fixture()
def prefs(tmp_path, monkeypatch):
    from antet import config
    monkeypatch.setattr(config, "_prefs_path", lambda: tmp_path / "ayarlar.json")
    return config


@pytest.fixture()
def win(prefs):
    app = QApplication.instance() or QApplication([])
    from antet import gui, ui_theme
    gui.setup_app(app)
    w = gui.MainWindow()
    w.resize(1600, 960)
    w.show()
    app.processEvents()
    yield w, app, gui, ui_theme
    w.apply_theme_live("acik")
    w.close()


def test_theme_switch_repaints_without_restart(win):
    w, app, _gui, ui_theme = win
    from antet.ui_theme import TEXT_SOFT, label
    probe = label("deneme", 13, 400, TEXT_SOFT)                       # açık tema rengiyle oluşturulmuş etiket
    w.apply_theme_live("koyu")
    app.processEvents()
    assert ui_theme.current_theme() == "koyu"
    assert ui_theme.TOKENS["koyu"]["board"] in app.styleSheet()
    assert ui_theme.TOKENS["koyu"]["ink2"] in probe.styleSheet()        # etiket yeni temaya geçti
    nav = w.nav["dash"]
    assert ui_theme.TOKENS["koyu"]["select_text"] in nav.tx.styleSheet()  # seçili gezinme öğesi
    from antet.ui_bilesen import Board
    board = w.findChild(Board, "PageBoard")
    c = board.grab().toImage().pixelColor(3, 3)
    q = QColor(ui_theme.TOKENS["koyu"]["board"])
    assert abs(c.red() - q.red()) < 25 and abs(c.blue() - q.blue()) < 25


def test_theme_choice_persists(prefs):
    prefs.set_pref("tema", "koyu")
    assert prefs.get_pref("tema", "acik") == "koyu"


def test_animation_setting_respects_windows_default(prefs, monkeypatch):
    monkeypatch.delenv("K_ANTET_ANIMASYON", raising=False)              # test ortamının kapatma değişkeni olmadan
    monkeypatch.setattr(prefs, "windows_animations_enabled", lambda: False)
    assert prefs.animations_enabled() is False                          # ayar yok: Windows "Animasyon efektleri" kapalı
    prefs.set_pref("animasyon", True)
    assert prefs.animations_enabled() is True                           # kullanıcı açıkça açtı


def test_user_name_from_settings_in_history(prefs):
    from antet.editor import Draft, Edit
    prefs.set_user_name("Deneme Kullanıcı")
    d = Draft()
    e = Edit("x.pdf", 1, "PARCA_NO", "PARCA NO", (0, 0, 1, 1), None, "a", "b", "test")
    d.add(e)
    assert e.user == "Deneme Kullanıcı"


def test_settings_dialog_applies_choices(win, prefs, monkeypatch):
    w, app, _gui, ui_theme = win
    from antet.gui_ayarlar import AyarlarDialog
    dlg = AyarlarDialog(w)
    dlg.cb_theme.setCurrentIndex(1)                                    # Koyu (mavi kopya)
    dlg.chk_anim.setChecked(False)
    dlg.ed_user.setText("Ayar Deneme")
    dlg.accept()
    app.processEvents()
    assert prefs.get_pref("tema") == "koyu" and ui_theme.current_theme() == "koyu"
    assert prefs.get_pref("animasyon") is False and prefs.user_name() == "Ayar Deneme"
    assert any("Ayarlar" in a.text() for a in w.btn_avatar.menu().actions())


def test_inline_token_styles_follow_theme(win):
    w, app, _gui, ui_theme = win
    from PySide6.QtWidgets import QLabel
    w.navigate("help")
    app.processEvents()
    step = next(lb for lb in w.stack.currentWidget().findChildren(QLabel) if lb.objectName() == "StepNo")
    w.apply_theme_live("koyu")
    app.processEvents()
    assert ui_theme.TOKENS["koyu"]["sheet"] in step.styleSheet()        # adım hücresi koyu kâğıda geçti
    w.apply_theme_live("acik")
    app.processEvents()
    assert ui_theme.TOKENS["acik"]["sheet"] in step.styleSheet()


def test_secondary_button_icons_follow_theme(win):
    w, app, _gui, ui_theme = win
    from antet.ui_theme import button
    b = button("İndir", "Secondary", "download")
    def ink_px():
        img = b.icon().pixmap(16, 16).toImage()
        px = [img.pixelColor(x, y) for x in range(16) for y in range(16)]
        px = [c for c in px if c.alpha() > 200]
        return sum(c.lightness() for c in px) / max(1, len(px))
    dark_ink = ink_px()
    w.apply_theme_live("koyu")
    app.processEvents()
    assert ink_px() > dark_ink + 60                                     # simge açık mürekkebe geçti

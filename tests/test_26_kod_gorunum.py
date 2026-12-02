"""Faz 4 · Görev 7: Kod dönüşümü görünümü — ölçü zinciri adımlar, antet hücreli eşleme, rozetli önizleme, boş durum."""
import pytest
from PySide6.QtWidgets import QApplication, QLabel


@pytest.fixture()
def win(tmp_path):
    app = QApplication.instance() or QApplication([])
    from antet import gui, kodexcel
    gui.setup_app(app)
    kodexcel._profiles_path = lambda: tmp_path / "profiller.json"
    w = gui.MainWindow()
    w.resize(1366, 728)
    w.show()
    w.navigate("conv")
    app.processEvents()
    yield w, app
    w.close()


def test_conv_steps_is_dimension_chain(win):
    w, _app = win
    from antet.ui_bilesen import DimSteps
    assert isinstance(w.lbl_conv_steps, DimSteps) and "● 1 Excel yükle" in w.lbl_conv_steps.text()


def test_conv_empty_state_has_go_to_audit_button(win):
    w, app = win
    assert w.conv_empty.isVisible() and w.conv_empty.btn.text() == "Denetime git"
    w.conv_empty.btn.click()
    app.processEvents()
    assert w.stack.currentWidget() is w.pages["dash"]


def test_conv_mapping_every_combo_has_visible_label(win):
    w, _app = win
    w.conv_tabs.setCurrentIndex(0) if hasattr(w, "conv_tabs") else None
    for role, cb in w.cb_map.items():
        cell = cb.parentWidget()
        labels = [lb for lb in cell.findChildren(QLabel) if lb.text().strip()]
        assert cell.objectName() == "Cell" and labels, role


def test_conv_preview_uses_badge_and_code_delegates(win):
    w, _app = win
    from antet.koddonusum import PREVIEW_HEADERS
    from antet.ui_bilesen import BadgeDelegate, CodeDelegate
    t = w.tbl_conv_preview
    for name in ("PDF Dosya Adı", "Mevcut Değer (ham)", "Yeni Değer", "Çıktı Dosya Adı"):
        assert isinstance(t.itemDelegateForColumn(PREVIEW_HEADERS.index(name)), CodeDelegate), name
    assert isinstance(t.itemDelegateForColumn(PREVIEW_HEADERS.index("İşlem")), BadgeDelegate)


def test_severity_key_conversion_actions():
    from antet.ui_bilesen import severity_key
    assert [severity_key(x) for x in ("Uygula", "Uygulanabilir", "Atla", "Ayar gerekli", "Sığmadı", "Yazılamaz")] == \
        ["OK", "OK", "NA", "MAJOR", "NA", "NA"]

"""Ayarlar penceresi: tema, animasyonlar, kullanıcı adı (ayarlar.json; kaynak dosyalara dokunmaz)."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QVBoxLayout)

from . import config
from .ui_theme import current_theme, font_pt

THEMES = [("acik", "Açık (kâğıt)"), ("koyu", "Koyu (mavi kopya)")]


class AyarlarDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Ayarlar")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 16)
        v.setSpacing(12)
        f = QFormLayout()
        f.setSpacing(10)
        self.cb_theme = QComboBox()
        for _k, name in THEMES:
            self.cb_theme.addItem(name)
        self.cb_theme.setCurrentIndex([k for k, _n in THEMES].index(current_theme()))
        f.addRow("Tema", self.cb_theme)
        self.chk_anim = QCheckBox("Geçiş ve yakınlaşma animasyonları")
        self.chk_anim.setChecked(config.animations_enabled())
        f.addRow("Hareket", self.chk_anim)
        self.ed_user = QLineEdit(config.user_name())
        self.ed_user.setPlaceholderText("Boş bırakılırsa Windows kullanıcı adı")
        f.addRow("Kullanıcı adı", self.ed_user)
        v.addLayout(f)
        note = QLabel("Kullanıcı adı işlem geçmişine yazılır. Windows'ta animasyon efektleri kapalıysa uygulamada da "
                      "varsayılan olarak kapalıdır.")
        note.setWordWrap(True)
        note.setFont(font_pt(8.75))
        v.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Kaydet")
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(460, 260)

    def accept(self):
        theme = THEMES[self.cb_theme.currentIndex()][0]
        config.set_pref("tema", theme)
        config.set_pref("animasyon", self.chk_anim.isChecked())
        config.set_user_name(self.ed_user.text())
        self.win.apply_theme_live(theme)
        self.win._update_avatar()
        super().accept()

"""Arayüz teması: renkler (referans tasarımdan ölçüldü), QSS, ikonlar ve ortak bileşenler."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QBrush, QIcon, QGuiApplication
from PySide6.QtWidgets import (QFrame, QLabel, QHBoxLayout, QVBoxLayout, QWidget, QPushButton, QSizePolicy,
                               QGraphicsDropShadowEffect)

# ------------------------------------------------------------------ token'lar ("Çizim masası", docs/tasarim_sistemi.md)
TOKENS: dict[str, dict[str, str]] = {
    "acik": dict(board="#E3EAE4", grid_minor="#DAE2DC", grid_major="#CDD7D0", rail="#F6F8F6", sheet="#FFFFFF",
                 sheet_line="#CAD2CD", frame="#26313F", ink="#17212E", ink2="#4A5563", ink3="#636D78",
                 primary="#1E3F8F", primary_hover="#163272", select="#DCEFF6", select_line="#86C6DE",
                 select_text="#1E3F8F", disabled="#9AA3AD", tooltip="#17212E"),
    "koyu": dict(board="#0F2A44", grid_minor="#15355A", grid_major="#1C426D", rail="#0C2339", sheet="#132F4D",
                 sheet_line="#2B5079", frame="#A9C8EA", ink="#E8F1FA", ink2="#B3C9E0", ink3="#86A2BF",
                 primary="#2F6BE0", primary_hover="#2558BC", select="#1E4A74", select_line="#5B92C9",
                 select_text="#FFFFFF", disabled="#5E7A97", tooltip="#E8F1FA"),
}
# seviye → (yazı, zemin); simge ve metin her yerde renkle birlikte (renk körlüğü)
SEV_TOKENS: dict[str, dict[str, tuple[str, str]]] = {
    "acik": {"KRİTİK": ("#B8322A", "#FBE7E4"), "MAJOR": ("#8A5600", "#FBEFD8"), "MINOR": ("#38566E", "#E5EDF3"),
             "VERIFY": ("#6A3FA0", "#F0EAF8"), "OK": ("#2B7649", "#E2F2E8"), "NA": ("#5A6470", "#ECEFEE")},
    "koyu": {"KRİTİK": ("#FF8F84", "#3B1F2A"), "MAJOR": ("#F2B864", "#3A301C"), "MINOR": ("#A3C8EA", "#1B3756"),
             "VERIFY": ("#CBAEF7", "#2E2548"), "OK": ("#86D9A8", "#173B2D"), "NA": ("#B3BFCC", "#22384F")},
}
# çizim kâğıdı her temada beyaz: üstündeki işaretler (revizyon bulutu, delta) hep açık tema renkleriyle
PAPER_SEV: dict[str, str] = {k: v[0] for k, v in SEV_TOKENS["acik"].items()}
T: dict[str, str] = dict(TOKENS["acik"])
_THEME = ["acik"]


def set_theme(name: str) -> None:
    """Geçerli temayı değiştirir (`T` yerinde güncellenir; boyalı bileşenler çizim anında okur)."""
    if name not in TOKENS:
        raise ValueError(name)
    _THEME[0] = name
    T.clear()
    T.update(TOKENS[name])


def current_theme() -> str:
    return _THEME[0]


def sev_colors(key: str) -> tuple[str, str]:
    return SEV_TOKENS[_THEME[0]][key]


UI_FAMILY, MONO_FAMILY = "FiraGO", "Fira Mono"
_FONTS_LOADED: list = []


def load_fonts() -> tuple[str, str]:
    """FiraGO ve Fira Mono'yu (OFL, pymupdf-fonts içinden) uygulamaya yükler; sistem yazı tipine bağımlılık yok."""
    if not _FONTS_LOADED:
        from PySide6.QtGui import QFontDatabase
        import pymupdf  # noqa: F401  (pymupdf_fonts tanımlayıcılarına yükleyicileri ekler)
        import pymupdf_fonts as pf
        for key in ("figo", "figbo", "figit", "fimo", "fimbo"):
            QFontDatabase.addApplicationFontFromData(pf.fontdescriptors[key]["loader"]())
        _FONTS_LOADED.append(True)
    return UI_FAMILY, MONO_FAMILY


def font_pt(pt: float, bold: bool = False, mono: bool = False) -> QFont:
    """Yeni yazı tipi yardımcısı: boyut pt (Windows ölçeğiyle büyür); eş aralıklıda çizgili sıfır açık."""
    f = QFont(MONO_FAMILY if mono else UI_FAMILY)
    f.setPointSizeF(pt)
    f.setBold(bold)
    if mono:
        f.setFeature(QFont.Tag("zero"), 1)
    return f


# eski adlar (gui.py içe aktarır): değerler açık temadan; tema değişince boyalı bileşenler T'yi okur
SIDEBAR = "#071744"            # Görev 3'te kenar şeridi yenilenene kadar eski koyu menü
SIDEBAR_LINE = "#2B3C7A"
SIDEBAR_ACTIVE = "#13265F"
SIDEBAR_TEXT = "#DCE4FF"
SIDEBAR_MUTED = "#9AAAD8"
ACCENT_LINE = "#7C97FF"
LOGO_TILE = "#D6E4FF"
WS_TILE = "#172D86"
BADGE = "#273B92"
APP_BG = T["board"]
TOPBAR = T["sheet"]
TOPBAR_LINE = T["sheet_line"]
CARD = T["sheet"]
CARD_LINE = T["sheet_line"]
HERO = T["sheet"]
HERO_LINE = T["sheet_line"]
PRIMARY = T["primary"]
PRIMARY_HOVER = T["primary_hover"]
SECONDARY_LINE = T["sheet_line"]
INPUT_LINE = T["sheet_line"]
TITLE = T["ink"]
TEXT = T["ink"]
TEXT_SOFT = T["ink2"]
MUTED = T["ink3"]
MUTED_2 = T["ink3"]
EYEBROW = T["ink2"]
BAR_DARK = T["frame"]
BAR_MID = SEV_TOKENS["acik"]["MINOR"][0]
BAR_LIGHT = T["sheet_line"]
TRACK = T["board"]
CHIP_BG = T["board"]
TILE_BG = T["select"]
STATUS_DOT = SEV_TOKENS["acik"]["OK"][0]
AVATAR_BG = T["select"]

_SA = SEV_TOKENS["acik"]
SEV = {
    "KRİTİK": _SA["KRİTİK"], "MAJOR": _SA["MAJOR"], "MINOR": _SA["MINOR"],
    "Doğrulanması gerekiyor": _SA["VERIFY"], "Uygun": _SA["OK"], "Hatalı": _SA["KRİTİK"],
    "İncelenemedi": _SA["NA"], "Kapsam dışı": _SA["NA"],
}

SERIF = UI_FAMILY              # Georgia kaldırıldı: eski stil rakamları 0/O karıştırıyordu
SANS = UI_FAMILY


def font(size: float, weight: int = 400, family: str = SANS, spacing: float = 0.0) -> QFont:
    """Eski yardımcı (boyut piksel cinsinden verilir): pt'ye çevrilir ve gömülü FiraGO kullanılır."""
    mono = family == MONO_FAMILY
    f = font_pt(size * 0.75, weight >= 600, mono)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def build_qss() -> str:
    """Bütün stil kuralları geçerli token'lardan (T) üretilir; yazı boyutları pt."""
    t = T
    return f"""
QMainWindow, QWidget#Root {{ background: {t['board']}; }}
QWidget#Main {{ background: {t['board']}; }}
QWidget#PageBody {{ background: transparent; }}
QScrollArea#PageScroll, QScrollArea#PageScroll > QWidget {{ background: transparent; }}
QFrame#Rail {{ border: none; }}
QFrame#Rail QLabel {{ background: transparent; }}
QPushButton#Avatar {{ background: {t['select']}; color: {t['select_text']}; border: 1px solid {t['select_line']};
    border-radius: 16px; font-size: 8.5pt; font-weight: 600; padding: 0; min-height: 0; }}
QPushButton#Avatar::menu-indicator {{ image: none; width: 0; }}
QFrame#Sidebar {{ background: {SIDEBAR}; border: none; }}
QFrame#Sidebar QLabel {{ background: transparent; }}
QFrame#TopBar {{ background: {t['sheet']}; border: none; border-bottom: 1px solid {t['sheet_line']}; }}
QFrame#Card {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; border-radius: 0px; }}
QFrame#Card QLabel {{ background: transparent; border: none; }}
QFrame#Hero {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; border-radius: 0px; }}
QFrame#Hero QLabel {{ background: transparent; }}
QFrame#DropZone {{ background: {t['sheet']}; border: 1px dashed {t['ink3']}; border-radius: 0px; }}
QFrame#DropZone QLabel {{ background: transparent; border: none; }}
QFrame#WorkspaceCard {{ background: transparent; border: 1px solid {SIDEBAR_LINE}; border-radius: 12px; }}
QFrame#Divider {{ background: {t['sheet_line']}; border: none; max-height: 1px; min-height: 1px; }}

QPushButton#NavButton {{ background: transparent; border: none; border-radius: 5px; text-align: left; }}
QPushButton#NavButton:hover {{ background: {t['board']}; }}
QPushButton#NavButton:checked {{ background: {t['select']}; }}
QPushButton#NavButton:focus {{ border: 2px solid {t['primary']}; }}
QLabel#NavBadge {{ background: transparent; color: {SEV_TOKENS[_THEME[0]]['KRİTİK'][0]}; padding: 0 2px; font-size: 8.5pt;
    font-weight: 700; }}
QPushButton#Collapse {{ background: transparent; border: 1px solid {t['sheet_line']}; border-radius: 5px; color: {t['ink2']};
    padding: 6px 10px; font-size: 9pt; }}
QPushButton#Collapse:hover {{ border-color: {t['ink3']}; color: {t['ink']}; }}

QPushButton {{ font-size: 9.75pt; color: {t['ink']}; }}
QPushButton#Primary {{ background: {t['primary']}; color: white; border: 1px solid {t['primary']}; border-radius: 6px;
    padding: 8px 16px; font-size: 9.75pt; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {t['primary_hover']}; }}
QPushButton#Primary:focus {{ border: 2px solid {t['select_line']}; }}
QPushButton#Primary:disabled {{ background: {t['disabled']}; border-color: {t['disabled']}; }}
QPushButton#Secondary {{ background: {t['sheet']}; color: {t['ink']}; border: 1px solid {t['sheet_line']}; border-radius: 6px;
    padding: 7px 14px; font-size: 9.75pt; font-weight: 600; }}
QPushButton#Secondary:hover {{ border-color: {t['ink3']}; }}
QPushButton#Secondary:focus {{ border: 2px solid {t['primary']}; }}
QPushButton#Secondary:checked {{ background: {t['select']}; border-color: {t['select_line']}; color: {t['select_text']}; }}
QPushButton#Secondary:disabled {{ color: {t['disabled']}; }}
QPushButton#Secondary::menu-indicator {{ image: none; width: 0; }}
QPushButton#Ghost {{ background: transparent; color: {t['primary']}; border: none; padding: 6px 8px; font-size: 9.75pt; font-weight: 600; }}
QPushButton#Ghost:hover {{ text-decoration: underline; }}
QPushButton#Icon {{ background: {t['sheet']}; color: {t['ink']}; border: 1px solid {t['sheet_line']}; border-radius: 6px;
    min-width: 34px; min-height: 30px; font-size: 11pt; font-weight: 600; }}
QPushButton#Icon:hover {{ border-color: {t['ink3']}; }}
QPushButton#Icon:focus {{ border: 2px solid {t['primary']}; }}

QLineEdit, QComboBox, QSpinBox {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; border-radius: 4px;
    padding: 6px 9px; font-size: 9.75pt; color: {t['ink']}; selection-background-color: {t['select']};
    selection-color: {t['ink']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 2px solid {t['primary']}; padding: 5px 8px; }}
QLineEdit:disabled {{ background: {t['board']}; color: {t['disabled']}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; border: none; width: 28px; }}
QComboBox QAbstractItemView {{ background: {t['sheet']}; color: {t['ink']}; border: 1px solid {t['sheet_line']};
    selection-background-color: {t['select']}; selection-color: {t['ink']}; outline: 0; padding: 4px; }}
QCheckBox {{ color: {t['ink2']}; font-size: 9.75pt; spacing: 8px; }}

QTableWidget, QTreeWidget, QListWidget {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; border-radius: 0px;
    gridline-color: {t['sheet_line']}; color: {t['ink']}; font-size: 9.75pt; selection-background-color: {t['select']};
    selection-color: {t['ink']}; alternate-background-color: {t['sheet']}; outline: 0; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {t['sheet_line']}; }}
QTreeWidget::item {{ min-height: 26px; }}
QHeaderView::section {{ background: {t['sheet']}; color: {t['ink2']}; border: none; border-bottom: 1px solid {t['frame']};
    padding: 7px 8px; font-size: 8.5pt; font-weight: 600; }}
QTableCornerButton::section {{ background: {t['sheet']}; border: none; }}
QTextBrowser {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; border-radius: 0px; color: {t['ink']};
    font-size: 9.75pt; padding: 8px; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t['ink2']}; padding: 8px 14px; margin-right: 4px; border: none;
    border-bottom: 2px solid transparent; font-size: 9.75pt; font-weight: 600; }}
QTabBar::tab:selected {{ color: {t['ink']}; border-bottom: 2px solid {t['primary']}; }}
QTabBar::tab:hover {{ color: {t['ink']}; }}

QProgressBar {{ background: {t['board']}; border: none; border-radius: 0px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t['primary']}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['sheet_line']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['ink3']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['sheet_line']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QWidget#EditBody, QWidget#FindBody {{ background: {t['sheet']}; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QStatusBar {{ background: {t['sheet']}; color: {t['ink2']}; border-top: 1px solid {t['sheet_line']}; font-size: 9pt; }}
QStatusBar QLabel {{ color: {t['ink2']}; }}
QToolTip {{ background: {t['tooltip']}; color: {t['sheet']}; border: none; padding: 6px 8px; font-size: 9pt; }}
QMenu {{ background: {t['sheet']}; border: 1px solid {t['sheet_line']}; padding: 6px; }}
QMenu::item {{ padding: 8px 22px 8px 14px; border-radius: 4px; color: {t['ink']}; font-size: 9.75pt; }}
QMenu::item:selected {{ background: {t['select']}; color: {t['select_text']}; }}
QDialog, QMessageBox, QInputDialog {{ background: {t['sheet']}; }}
QMessageBox QLabel {{ color: {t['ink']}; font-size: 9.75pt; }}
QDialog QPushButton, QMessageBox QPushButton {{ background: {t['sheet']}; color: {t['ink']}; border: 1px solid {t['sheet_line']};
    border-radius: 6px; padding: 7px 16px; min-width: 72px; font-weight: 600; }}
QDialog QPushButton:default, QMessageBox QPushButton:default {{ background: {t['primary']}; color: white; border: none; }}
"""


QSS = build_qss()
# açık temadaki renk → token adı (label() eski sabitlerle çağrılsa da tema değişimine uyar)
_TOKEN_OF_LIGHT = {}
for _k in ("ink2", "ink3", "ink"):                # ink en son: TEXT/TITLE ink'e eşlenir
    _TOKEN_OF_LIGHT[TOKENS["acik"][_k].upper()] = _k


# ------------------------------------------------------------------ ikonlar

def _pen(color, w):
    p = QPen(QColor(color), w)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def icon_pixmap(kind: str, color: str = "#FFFFFF", size: int = 20, width: float = 1.7) -> QPixmap:
    """Basit, tutarlı çizgi ikonları (dış kaynak yok)."""
    app = QGuiApplication.instance()
    dpr = app.devicePixelRatio() if app else 1.0
    dpr = max(dpr, 2.0)
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(_pen(color, width))
    s = size
    m = s * 0.14
    if kind == "grid":
        r = QRectF(m, m, s - 2 * m, s - 2 * m)
        p.drawRoundedRect(r, 1.5, 1.5)
        for i in (1, 2):
            x = r.left() + r.width() * i / 3
            y = r.top() + r.height() * i / 3
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
    elif kind == "list":
        r = QRectF(m, m, s - 2 * m, s - 2 * m)
        p.drawRoundedRect(r, 1.5, 1.5)
        for i in (1, 2, 3):
            y = r.top() + r.height() * i / 4
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
    elif kind == "drawing":
        r = QRectF(m, m * 1.2, s - 2 * m, s - 2.4 * m)
        p.drawRoundedRect(r, 1.5, 1.5)
        tb = QRectF(r.center().x(), r.top() + r.height() * 0.58, r.right() - r.center().x(), r.bottom() - (r.top() + r.height() * 0.58))
        p.drawRect(tb)
        p.drawLine(QPointF(tb.left(), tb.center().y()), QPointF(tb.right(), tb.center().y()))
        p.drawLine(QPointF(r.left() + r.width() * 0.16, r.top() + r.height() * 0.30), QPointF(r.left() + r.width() * 0.46, r.top() + r.height() * 0.30))
    elif kind == "edit":
        path = QPainterPath()
        path.moveTo(s * 0.22, s * 0.78)
        path.lineTo(s * 0.26, s * 0.62)
        path.lineTo(s * 0.66, s * 0.22)
        path.lineTo(s * 0.80, s * 0.36)
        path.lineTo(s * 0.40, s * 0.76)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.58, s * 0.30), QPointF(s * 0.72, s * 0.44))
        p.drawLine(QPointF(s * 0.20, s * 0.86), QPointF(s * 0.82, s * 0.86))
    elif kind == "report":
        p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))
        for i, h in enumerate((0.40, 0.62, 0.84)):
            x = m + (s - 2 * m) * (0.18 + i * 0.30)
            p.drawLine(QPointF(x, s - m - 2), QPointF(x, s - m - 2 - (s - 2 * m) * h))
    elif kind == "book":
        r = QRectF(s * 0.22, m, s * 0.56, s - 2 * m)
        path = QPainterPath()
        path.moveTo(r.left(), r.top())
        path.lineTo(r.right() - s * 0.16, r.top())
        path.lineTo(r.right(), r.top() + s * 0.16)
        path.lineTo(r.right(), r.bottom())
        path.lineTo(r.left(), r.bottom())
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(r.left() + s * 0.1, r.top() + s * 0.34), QPointF(r.right() - s * 0.1, r.top() + s * 0.34))
        p.drawLine(QPointF(r.left() + s * 0.1, r.top() + s * 0.50), QPointF(r.right() - s * 0.1, r.top() + s * 0.50))
        p.drawLine(QPointF(r.left() + s * 0.1, r.top() + s * 0.66), QPointF(r.right() - s * 0.22, r.top() + s * 0.66))
    elif kind == "rules":
        for i, y in enumerate((0.28, 0.52, 0.76)):
            yy = s * y
            p.drawLine(QPointF(s * 0.16, yy), QPointF(s * 0.24, yy + s * 0.06))
            p.drawLine(QPointF(s * 0.24, yy + s * 0.06), QPointF(s * 0.36, yy - s * 0.07))
            p.drawLine(QPointF(s * 0.46, yy), QPointF(s * 0.84, yy))
    elif kind == "help":
        p.drawEllipse(QRectF(m, m, s - 2 * m, s - 2 * m))
        p.drawLine(QPointF(s / 2, s * 0.46), QPointF(s / 2, s * 0.70))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(s / 2, s * 0.32), 0.9, 0.9)
    elif kind == "folder":
        path = QPainterPath()
        path.moveTo(m, s * 0.28)
        path.lineTo(s * 0.40, s * 0.28)
        path.lineTo(s * 0.48, s * 0.38)
        path.lineTo(s - m, s * 0.38)
        path.lineTo(s - m, s - m * 1.2)
        path.lineTo(m, s - m * 1.2)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "file":
        r = QRectF(s * 0.24, m, s * 0.52, s - 2 * m)
        path = QPainterPath()
        path.moveTo(r.left(), r.top())
        path.lineTo(r.right() - s * 0.14, r.top())
        path.lineTo(r.right(), r.top() + s * 0.14)
        path.lineTo(r.right(), r.bottom())
        path.lineTo(r.left(), r.bottom())
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "download":
        p.drawLine(QPointF(s / 2, m), QPointF(s / 2, s * 0.66))
        p.drawLine(QPointF(s * 0.32, s * 0.48), QPointF(s / 2, s * 0.66))
        p.drawLine(QPointF(s * 0.68, s * 0.48), QPointF(s / 2, s * 0.66))
        p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))
    elif kind == "plus":
        p.drawLine(QPointF(s / 2, m * 1.4), QPointF(s / 2, s - m * 1.4))
        p.drawLine(QPointF(m * 1.4, s / 2), QPointF(s - m * 1.4, s / 2))
    elif kind == "check":
        p.drawLine(QPointF(s * 0.20, s * 0.54), QPointF(s * 0.42, s * 0.76))
        p.drawLine(QPointF(s * 0.42, s * 0.76), QPointF(s * 0.82, s * 0.26))
    elif kind == "alert":
        path = QPainterPath()
        path.moveTo(s / 2, m)
        path.lineTo(s - m, s - m * 1.3)
        path.lineTo(m, s - m * 1.3)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s / 2, s * 0.40), QPointF(s / 2, s * 0.60))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(s / 2, s * 0.71), 0.8, 0.8)
    elif kind == "clock":
        p.drawEllipse(QRectF(m, m, s - 2 * m, s - 2 * m))
        p.drawLine(QPointF(s / 2, s / 2), QPointF(s / 2, s * 0.30))
        p.drawLine(QPointF(s / 2, s / 2), QPointF(s * 0.66, s * 0.58))
    elif kind == "chevron_left":
        p.drawLine(QPointF(s * 0.60, s * 0.25), QPointF(s * 0.38, s / 2))
        p.drawLine(QPointF(s * 0.38, s / 2), QPointF(s * 0.60, s * 0.75))
    elif kind == "chevron_right":
        p.drawLine(QPointF(s * 0.40, s * 0.25), QPointF(s * 0.62, s / 2))
        p.drawLine(QPointF(s * 0.62, s / 2), QPointF(s * 0.40, s * 0.75))
    elif kind == "select":
        pen = _pen(color, width)
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRect(QRectF(m, m, s - 2 * m, s - 2 * m))
    elif kind == "arrow":
        p.drawLine(QPointF(s * 0.26, s * 0.74), QPointF(s * 0.74, s * 0.26))
        p.drawLine(QPointF(s * 0.42, s * 0.26), QPointF(s * 0.74, s * 0.26))
        p.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.74, s * 0.58))
    p.end()
    return pm


def icon(kind: str, color: str = TEXT, size: int = 18) -> QIcon:
    return QIcon(icon_pixmap(kind, color, size))


LOGO_TILE, LOGO_LINE, LOGO_CHECK, LOGO_MONO = "#1E3F8F", "#FFFFFF", "#1E9E5A", "#17212E"


def logo_geometry(s: float) -> dict:
    """Logo A · Antet köşesi (kullanıcı kararı 2026-11-29): paftanın sağ alt köşesi (çerçevenin iki kenarı), köşeye
    oturan antet bloğu ve bloğun içinde onay işareti. 32 px altında hücre çizgileri çizilmez (küçük boyda okunurluk)."""
    m = 0.17 * s
    x0, y0, x1, y1 = 0.32 * s, 0.47 * s, s - m, s - m
    w, h = x1 - x0, y1 - y0
    detail = s >= 32
    cx0 = x0 + (0.28 * w if detail else 0.0)
    cw = x1 - cx0
    return {
        "radius": 0.2 * s,
        "frame": [(m, s - m), (s - m, s - m), (s - m, m)],            # alt kenar → köşe → sağ kenar
        "frame_w": max(1.0, 0.075 * s),
        "block": (x0, y0, x1, y1),
        "divider": ((cx0, y0), (cx0, y1)) if detail else None,
        "subcell": ((x0, y0 + h / 2), (cx0, y0 + h / 2)) if s >= 64 else None,
        "div_w": max(1.0, 0.022 * s),
        # paftanın karşı (sol üst) köşesi: ince köşe işareti; logo iki köşeden bir pafta olarak okunur
        "corner": [(m, m + 0.13 * s), (m, m), (m + 0.13 * s, m)] if detail else None,
        "corner_w": max(1.0, 0.045 * s),
        "check": [(cx0 + 0.2 * cw, y0 + 0.55 * h), (cx0 + 0.42 * cw, y0 + 0.8 * h), (cx0 + 0.82 * cw, y0 + 0.24 * h)],
        "check_w": max(1.3, 0.07 * s),
    }


def draw_logo(p: QPainter, size: float, mono: bool = False, ink: str = LOGO_MONO) -> None:
    """K-Antet simgesi (A · Antet köşesi). Renkli: mürekkep mavisi karo, beyaz çerçeve ve antet, yeşil onay.
    Tek renk (mono): zeminsiz, bütün çizgiler `ink` renginde, antet bloğu yalnız dış çizgi."""
    s = float(size)
    g = logo_geometry(s)
    p.setRenderHint(QPainter.Antialiasing)
    line = ink if mono else LOGO_LINE
    if not mono:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(LOGO_TILE))
        p.drawRoundedRect(QRectF(0, 0, s, s), g["radius"], g["radius"])
    fp = QPen(QColor(line), g["frame_w"])
    fp.setCapStyle(Qt.SquareCap)
    fp.setJoinStyle(Qt.MiterJoin)
    p.setPen(fp)
    p.setBrush(Qt.NoBrush)
    p.drawPolyline([QPointF(*pt) for pt in g["frame"]])
    if g["corner"]:
        cp = QPen(QColor(line), g["corner_w"])
        cp.setCapStyle(Qt.SquareCap)
        cp.setJoinStyle(Qt.MiterJoin)
        p.setPen(cp)
        p.drawPolyline([QPointF(*pt) for pt in g["corner"]])
    x0, y0, x1, y1 = g["block"]
    if mono:
        bp = QPen(QColor(ink), g["div_w"] * 1.4)
        bp.setJoinStyle(Qt.MiterJoin)
        p.setPen(bp)
        p.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(LOGO_LINE))
        p.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
    cell = QPen(QColor(ink if mono else LOGO_TILE), g["div_w"])
    cell.setCapStyle(Qt.FlatCap)
    p.setPen(cell)
    for seg in (g["divider"], g["subcell"]):
        if seg:
            p.drawLine(QPointF(*seg[0]), QPointF(*seg[1]))
    ck = QPen(QColor(ink if mono else LOGO_CHECK), g["check_w"])
    ck.setCapStyle(Qt.RoundCap)
    ck.setJoinStyle(Qt.RoundJoin)
    p.setPen(ck)
    p.setBrush(Qt.NoBrush)
    p.drawPolyline([QPointF(*pt) for pt in g["check"]])


def logo_svg(mono: bool = False, size: int = 256) -> str:
    """Logonun SVG ana dosyası (draw_logo ile aynı geometri)."""
    g = logo_geometry(size)
    f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")  # noqa: E731
    line = LOGO_MONO if mono else LOGO_LINE
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}">',
           "  <title>K-Antet</title>"]
    if not mono:
        out.append(f'  <rect width="{size}" height="{size}" rx="{f(g["radius"])}" fill="{LOGO_TILE}"/>')
    pts = " ".join(f"{f(x)},{f(y)}" for x, y in g["frame"])
    out.append(f'  <polyline points="{pts}" fill="none" stroke="{line}" stroke-width="{f(g["frame_w"])}" '
               'stroke-linecap="square" stroke-linejoin="miter"/>')
    if g["corner"]:
        pts = " ".join(f"{f(x)},{f(y)}" for x, y in g["corner"])
        out.append(f'  <polyline points="{pts}" fill="none" stroke="{line}" stroke-width="{f(g["corner_w"])}" '
                   'stroke-linecap="square" stroke-linejoin="miter"/>')
    x0, y0, x1, y1 = g["block"]
    if mono:
        out.append(f'  <rect x="{f(x0)}" y="{f(y0)}" width="{f(x1 - x0)}" height="{f(y1 - y0)}" fill="none" '
                   f'stroke="{LOGO_MONO}" stroke-width="{f(g["div_w"] * 1.4)}"/>')
    else:
        out.append(f'  <rect x="{f(x0)}" y="{f(y0)}" width="{f(x1 - x0)}" height="{f(y1 - y0)}" fill="{LOGO_LINE}"/>')
    for seg in (g["divider"], g["subcell"]):
        if seg:
            out.append(f'  <line x1="{f(seg[0][0])}" y1="{f(seg[0][1])}" x2="{f(seg[1][0])}" y2="{f(seg[1][1])}" '
                       f'stroke="{LOGO_MONO if mono else LOGO_TILE}" stroke-width="{f(g["div_w"])}"/>')
    pts = " ".join(f"{f(x)},{f(y)}" for x, y in g["check"])
    out.append(f'  <polyline points="{pts}" fill="none" stroke="{LOGO_MONO if mono else LOGO_CHECK}" '
               f'stroke-width="{f(g["check_w"])}" stroke-linecap="round" stroke-linejoin="round"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def logo_pixmap(size: int = 56) -> QPixmap:
    """Uygulama logosu (pencere, kenar çubuğu): draw_logo ile çizilir."""
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    draw_logo(p, size)
    p.end()
    return pm


# ------------------------------------------------------------------ yardımcılar

def label(text: str = "", size: float = 13, weight: int = 400, color: str = TEXT, family: str = SANS,
          spacing: float = 0.0, wrap: bool = False, name: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setFont(font(size, weight, family, spacing))
    tok = _TOKEN_OF_LIGHT.get((color or "").upper())
    if tok:                                       # tema değişince restyle_labels yeniden boyar
        lab.setProperty("ink_token", tok)
        color = T[tok]
    lab.setStyleSheet(f"color: {color}; background: transparent;")
    lab.setWordWrap(wrap)
    if name:
        lab.setObjectName(name)
    return lab


def theme_vars() -> dict:
    """Şablon değişkenleri: token'lar ({ink2}, {sheet} …) ve seviye yazı renkleri ({sev_OK}, {sev_KRİTİK} …)."""
    return {**T, **{f"sev_{k}": v[0] for k, v in SEV_TOKENS[_THEME[0]].items()}}


def themed(w, tpl: str):
    """Stil şablonunu (theme_vars adlarıyla) uygular ve saklar; tema değişince yeniden uygulanır."""
    w.setProperty("qss_tpl", tpl)
    w.setStyleSheet(tpl.format(**theme_vars()))
    return w


def restyle_labels(root=None) -> None:
    """Token'lı etiketleri (label() ile oluşturulan) geçerli temanın rengine çevirir.

    root verilmezse uygulamadaki bütün bileşenler (açık diyaloglar dahil) taranır."""
    from PySide6.QtWidgets import QApplication
    labs = root.findChildren(QLabel) if root is not None else         [w for w in QApplication.allWidgets() if isinstance(w, QLabel)]
    for w in (root.findChildren(QWidget) if root is not None else QApplication.allWidgets()):
        tpl = w.property("qss_tpl")
        if tpl:
            w.setStyleSheet(tpl.format(**theme_vars()))
    from PySide6.QtWidgets import QAbstractButton
    for btn in (root.findChildren(QAbstractButton) if root is not None else
                [w for w in QApplication.allWidgets() if isinstance(w, QAbstractButton)]):
        k = btn.property("icon_kind")
        if k:
            btn.setIcon(icon(k, T["ink"], btn.iconSize().width() or 16))
    for lab in labs:
        tok = lab.property("ink_token")
        if tok:
            lab.setStyleSheet(f"color: {T[tok]}; background: transparent;")


def button(text: str, kind: str = "Secondary", icon_kind: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)  # fareyle tıklamada kalıcı odak çerçevesi kalmaz; Tab ile erişilir
    if icon_kind:
        b.setIcon(icon(icon_kind, "#FFFFFF" if kind == "Primary" else T["ink"], 16))
        b.setIconSize(QSize(16, 16))
        if kind != "Primary":                              # tema değişince simge rengi yenilenir
            b.setProperty("icon_kind", icon_kind)
    if tip:
        b.setToolTip(tip)
    b.setAccessibleName(text or tip)
    return b


def chip(text: str, fg: str, bg: str, size: float = 12, weight: int = 600) -> QLabel:
    lab = QLabel(text)
    lab.setFont(font(size, weight))
    lab.setStyleSheet(f"color: {fg}; background: {bg}; border-radius: 6px; padding: 3px 9px;")
    return lab


def status_chip(status: str) -> QLabel:
    fg, bg = SEV.get(status, (TEXT_SOFT, CHIP_BG))
    return chip(status, fg, bg)


class Card(QFrame):
    def __init__(self, parent=None, padding: int = 22, spacing: int = 12):
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(spacing)


def card_header(title: str, subtitle: str = "", right: QWidget | None = None) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    v = QVBoxLayout()
    v.setSpacing(3)
    v.addWidget(label(title, 19, 600, TITLE))
    if subtitle:
        v.addWidget(label(subtitle, 12.5, 400, MUTED_2))
    h.addLayout(v, 1)
    if right is not None:
        h.addWidget(right, 0, Qt.AlignTop)
    return w


def divider() -> QFrame:
    d = QFrame()
    d.setObjectName("Divider")
    return d


class KpiCard(Card):
    def __init__(self, title: str, icon_kind: str):
        super().__init__(padding=22, spacing=6)
        top = QHBoxLayout()
        self.title = label(title, 14, 400, MUTED)
        ic = QLabel()
        ic.setPixmap(icon_pixmap(icon_kind, "#7D8597", 18, 1.5))
        top.addWidget(self.title, 1)
        top.addWidget(ic, 0, Qt.AlignTop)
        self.lay.addLayout(top)
        self.lay.addSpacing(10)
        self.value = label("00", 38, 700, "#142548")
        self.sub = label("", 12, 400, MUTED_2, wrap=True)
        self.lay.addWidget(self.value)
        self.lay.addWidget(self.sub)
        self.setMinimumHeight(156)

    def set(self, value: int | str, sub: str, sub_color: str | None = None, bold_sub: bool = False):
        self.value.setText(f"{value:02d}" if isinstance(value, int) else str(value))
        self.sub.setText(sub)
        self.sub.setFont(font(12, 600 if bold_sub else 400))
        self.sub.setStyleSheet(f"color: {sub_color or MUTED_2}; background: transparent;")


class DonutChart(QWidget):
    """Halka grafik: parçalar (etiket, değer, renk); ortada toplam."""

    def __init__(self, caption: str = ""):
        super().__init__()
        self.parts: list = []
        self.caption = caption
        self.setMinimumSize(190, 190)

    def set_parts(self, parts, caption: str | None = None):
        self.parts = parts
        if caption is not None:
            self.caption = caption
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 6
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        w = side * 0.15
        r = rect.adjusted(w / 2, w / 2, -w / 2, -w / 2)
        total = sum(v for _l, v, _c in self.parts)
        if total <= 0:
            pen = QPen(QColor(TRACK), w)
            pen.setCapStyle(Qt.FlatCap)
            p.setPen(pen)
            p.drawArc(r, 0, 360 * 16)
        else:
            start = 90 * 16
            for _l, v, c in self.parts:
                if v <= 0:
                    continue
                span = -int(round(360 * 16 * v / total))
                pen = QPen(QColor(c), w)
                pen.setCapStyle(Qt.FlatCap)
                p.setPen(pen)
                p.drawArc(r, start, span)
                start += span
        p.setPen(QColor("#142548"))
        p.setFont(font(side * 0.20, 700))
        p.drawText(QRectF(rect.left(), rect.top() + side * 0.30, side, side * 0.26), Qt.AlignCenter, str(total))
        p.setPen(QColor(MUTED_2))
        p.setFont(font(max(10.5, side * 0.065)))
        p.drawText(QRectF(rect.left() + w, rect.top() + side * 0.55, side - 2 * w, side * 0.16), Qt.AlignCenter, self.caption)
        p.end()


class StackedBar(QWidget):
    """Yatay, yuvarlatılmış yığılmış çubuk."""

    def __init__(self):
        super().__init__()
        self.parts: list = []
        self.maximum = 1
        self.setFixedHeight(16)
        self.setMinimumWidth(120)

    def set_parts(self, parts, maximum):
        self.parts = parts
        self.maximum = max(1, maximum)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        rect = QRectF(0, (h - 14) / 2, self.width(), 14)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(TRACK))
        p.drawRoundedRect(rect, 4, 4)
        x = rect.left()
        total_w = rect.width()
        path = QPainterPath()
        path.addRoundedRect(rect, 4, 4)
        p.setClipPath(path)
        for v, c in self.parts:
            if v <= 0:
                continue
            ww = total_w * v / self.maximum
            p.setBrush(QColor(c))
            p.drawRect(QRectF(x, rect.top(), ww, rect.height()))
            x += ww
        p.end()


class ClickableFrame(QFrame):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class Emblem(QWidget):
    """Tanıtım kartındaki amblem: yörüngeler, eğik karo ve 'Çevrimdışı çalışır' etiketi."""

    def __init__(self, pill: str = "Çevrimdışı çalışır"):
        super().__init__()
        self.pill = pill
        self.setMinimumSize(250, 170)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() * 0.48, self.height() * 0.55
        rr = min(self.width(), self.height() * 1.4) * 0.30
        pen = QPen(QColor(110, 132, 190, 150), 1.1)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for ang, sx, sy in ((-25, 1.0, 0.72), (35, 0.95, 0.70), (80, 0.9, 0.62)):
            p.save()
            p.translate(cx, cy)
            p.rotate(ang)
            p.drawEllipse(QPointF(0, 0), rr * sx, rr * sy)
            p.restore()
        p.save()
        p.translate(cx, cy)
        p.rotate(-8)
        tile = rr * 0.78
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2D4069"))
        p.drawRoundedRect(QRectF(-tile / 2, -tile / 2, tile, tile), tile * 0.2, tile * 0.2)
        p.setPen(_pen("#DCE4FF", tile * 0.06))
        q = tile * 0.22
        p.drawLine(QPointF(-q, q), QPointF(q, -q))
        p.drawLine(QPointF(-q * 0.1, -q), QPointF(q, -q))
        p.drawLine(QPointF(q, -q), QPointF(q, q * 0.1))
        p.restore()
        # etiket
        p.setFont(font(12, 400))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(self.pill) + 22
        pr = QRectF(self.width() - tw - 6, 6, tw, 26)
        p.setPen(QPen(QColor("#C9D2EA"), 1))
        p.setBrush(QColor("#ECEEF9"))
        p.drawRoundedRect(pr, 13, 13)
        p.setPen(QColor("#4A5A85"))
        p.drawText(pr, Qt.AlignCenter, self.pill)
        p.end()


def shadow(widget: QWidget, blur: int = 18, alpha: int = 18):
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, 2)
    eff.setColor(QColor(13, 36, 65, alpha))
    widget.setGraphicsEffect(eff)


def apply_theme(app) -> None:
    """Uygulama stilini kurar; açılır liste okunu yerel geçici bir PNG olarak üretir."""
    import tempfile
    from pathlib import Path
    extra = ""
    try:
        d = Path(tempfile.gettempdir()) / "antet_kontrol_ui"
        d.mkdir(parents=True, exist_ok=True)
        pth = d / "chevron_down.png"
        pm = QPixmap(24, 24)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(_pen(MUTED, 2.2))
        p.drawLine(QPointF(6, 9), QPointF(12, 15))
        p.drawLine(QPointF(12, 15), QPointF(18, 9))
        p.end()
        pm.save(str(pth))
        url = str(pth).replace("\\", "/")
        extra = f"QComboBox::down-arrow {{ image: url({url}); width: 12px; height: 12px; }}"
    except Exception:  # noqa: BLE001
        extra = ""
    load_fonts()
    app.setFont(font_pt(9.75))
    app.setStyleSheet(build_qss() + "\n" + extra)

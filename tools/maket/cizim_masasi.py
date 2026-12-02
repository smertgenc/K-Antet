"""Faz 2 maketi — "Çizim masası" yönü (Qt prototipi; yalnız sentetik veri, uygulama kodu değildir).

Kavram: her sayfa, açık yeşil-gri çizim masası kaplamasının (ince ızgaralı) üstüne konmuş beyaz bir pafta. İmza öğesi:
genel bakıştaki özet bir antet bloğu gibi çizilir (hücre etiketi + değer). Bulgular çizimde revizyon bulutu ve delta
üçgeniyle işaretlenir. Kodlar ve parça numaraları eş aralıklı yazıyla. Geri kalan her şey sakin ve disiplinli.

Kullanım: .venv\\Scripts\\python.exe tools\\maket\\cizim_masasi.py [çıktı klasörü]
Üretir: genel_bakis / inceleme / kod_donusumu × 1366x728 ve 1920x1040 PNG.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "artifacts" / "ui" / "maket"

import pymupdf as fitz  # noqa: E402
import pymupdf_fonts as pf  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, QSize, Qt  # noqa: E402
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QImage, QPainter, QPainterPath, QPen,  # noqa: E402
                           QTextLayout, QTextOption,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect,  # noqa: E402
                               QGridLayout, QStyle, QStyledItemDelegate,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

# ------------------------------------------------------------------ token'lar
BOARD, GRID_MINOR, GRID_MAJOR = "#E3EAE4", "#DAE2DC", "#CDD7D0"     # çizim masası kaplaması
RAIL = "#F6F8F6"
SHEET, SHEET_LINE, FRAME = "#FFFFFF", "#CAD2CD", "#26313F"          # pafta, ince çizgi, çerçeve mürekkebi
INK, INK2, INK3 = "#17212E", "#4A5563", "#636D78"      # INK3 #7A848F idi: 3,8:1, hedef >= 4,5
BLUE, BLUE_H = "#1E3F8F", "#163272"                                 # teknik kalem mavisi (ana eylem)
NONPHOTO, NONPHOTO_LINE = "#DCEFF6", "#86C6DE"                      # fotoğraf-dışı mavi: seçim
SEV = {  # renk, zemin, simge, ad
    "KRİTİK": ("#B8322A", "#FBE7E4", "tri", "KRİTİK"),
    "MAJOR": ("#8A5600", "#FBEFD8", "sq", "MAJOR"),
    "MINOR": ("#38566E", "#E5EDF3", "dot", "MINOR"),
    "VERIFY": ("#6A3FA0", "#F0EAF8", "dia", "Doğrulanacak"),
    "OK": ("#2B7649", "#E2F2E8", "chk", "Uygun"),
    "NA": ("#5A6470", "#ECEFEE", "x", "Uygulanamaz"),
}
UI, MONO = "FiraGO", "Fira Mono"
# çizim kâğıdı her temada beyaz: üstündeki işaretler kâğıt renkleriyle çizilir
PAPER_SEV = {k: v[0] for k, v in SEV.items()}
SEL_TEXT = "#1E3F8F"                                 # seçili satır yazısı (koyu temada beyaz)


def load_fonts():
    for k in ("figo", "figbo", "fimo", "fimbo"):
        QFontDatabase.addApplicationFontFromData(pf.fontdescriptors[k]["loader"]())


def f(pt: float, bold=False, family=UI, caps_spacing=0.0) -> QFont:
    q = QFont(family)
    q.setPointSizeF(pt)
    q.setBold(bold)
    if caps_spacing:
        q.setLetterSpacing(QFont.AbsoluteSpacing, caps_spacing)
    if family == MONO:
        try:                                            # çizgili sıfır: 0 ile O karışmasın
            q.setFeature(QFont.Tag("zero"), 1)
        except Exception:  # noqa: BLE001
            pass
    return q


def code_layout(text: str, font: QFont, width: float | None = None):
    """Kod/parça no metni QTextLayout ile: yazı tipi özellikleri (çizgili sıfır) yalnız bu yolda uygulanır."""
    lay = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere if width else QTextOption.NoWrap)
    lay.setTextOption(opt)
    lay.beginLayout()
    y = 0.0
    while True:
        line = lay.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width or 100000)
        line.setPosition(QPointF(0, y))
        y += line.height()
    lay.endLayout()
    w = max((lay.lineAt(i).naturalTextWidth() for i in range(lay.lineCount())), default=0)
    return lay, w, y


def draw_code(p: QPainter, rect: QRectF, text: str, font: QFont, align=Qt.AlignLeft | Qt.AlignVCenter, color=None):
    lay, w, h = code_layout(text, font)
    x = rect.left() if align & Qt.AlignLeft else (rect.right() - w if align & Qt.AlignRight else rect.center().x() - w / 2)
    y = rect.top() + (rect.height() - h) / 2 if align & Qt.AlignVCenter else rect.top()
    if color:
        p.setPen(QColor(color))
    lay.draw(p, QPointF(x, y))
    return w


class CodeLabel(QWidget):
    """Parça numarası ve kodlar için tek bileşen: Fira Mono, çizgili sıfır, seçilebilir kopyalama Faz 4'te."""

    def __init__(self, text, font, color, wrap=False):
        super().__init__()
        self._t, self._f, self._c, self._wrap = text, font, color, wrap
        sp = self.sizePolicy()
        sp.setHeightForWidth(wrap)
        self.setSizePolicy(sp)

    def text(self):
        return self._t

    def setTextInteractionFlags(self, *_a):           # maket: seçerek kopyalama Faz 4'te (QTextLayout + seçim)
        pass

    def sizeHint(self):
        _l, w, h = code_layout(self._t, self._f)
        return QSize(int(w) + 2, int(h) + 1)

    def minimumSizeHint(self):
        return QSize(40, self.sizeHint().height()) if self._wrap else self.sizeHint()

    def hasHeightForWidth(self):
        return self._wrap

    def heightForWidth(self, w):
        return int(code_layout(self._t, self._f, w)[2]) + 1

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setPen(QColor(self._c))
        lay, _w, h = code_layout(self._t, self._f, self.width() if self._wrap else None)
        lay.draw(p, QPointF(0, max(0.0, (self.height() - h) / 2)))


class CodeDelegate(QStyledItemDelegate):
    def paint(self, p, opt, idx):
        self.initStyleOption(opt, idx)
        text, opt.text = opt.text, ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, p, opt.widget)
        p.save()
        draw_code(p, QRectF(opt.rect).adjusted(8, 0, -4, 0), text, f(9.5, False, MONO), color=INK)
        p.restore()


def lab(text, pt=9.75, bold=False, color=None, family=UI, wrap=False, caps=0.0):
    color = INK if color is None else color             # tema değişince güncel mürekkep rengi
    if family == MONO:
        return CodeLabel(text, f(pt, bold, MONO), color, wrap)
    w = QLabel(text)
    w.setFont(f(pt, bold, family, caps))
    w.setStyleSheet(f"color: {color}; background: transparent;")
    w.setWordWrap(wrap)
    return w


def build_qss():
    return f"""
QLabel {{ color: {INK}; }}
QPushButton {{ background: {SHEET}; border: 1px solid {SHEET_LINE}; border-radius: 6px; padding: 6px 14px; color: {INK}; }}
QPushButton:hover {{ border-color: {INK3}; }}
QPushButton#Primary {{ background: {BLUE}; border: 1px solid {BLUE}; color: white; font-weight: 600; }}
QPushButton#Seg {{ border-radius: 0; padding: 5px 11px; margin: 0; }}
QPushButton#SegOn {{ border-radius: 0; padding: 5px 11px; background: {NONPHOTO}; border-color: {NONPHOTO_LINE}; color: {BLUE}; font-weight: 600; }}
QCheckBox {{ color: {INK}; }}
QComboBox, QLineEdit {{ color: {INK}; background: {SHEET}; border: 1px solid {SHEET_LINE}; border-radius: 4px; padding: 5px 9px; min-height: 18px; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QTableWidget {{ background: {SHEET}; color: {INK}; border: none; gridline-color: #E6EBE8; selection-background-color: {NONPHOTO}; selection-color: {INK}; }}
QHeaderView::section {{ background: {SHEET}; color: {INK2}; border: none; border-bottom: 1px solid {FRAME}; padding: 6px 8px; font-weight: 600; font-size: 8.5pt; }}
"""


# ------------------------------------------------------------------ çizim yardımcıları
def pen(c, w=1.0, style=Qt.SolidLine):
    p = QPen(QColor(c), w)
    p.setStyle(style)
    p.setCapStyle(Qt.FlatCap)
    return p


def sev_symbol(p: QPainter, kind: str, c: str, x: float, y: float, s: float):
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(c))
    if kind == "tri":                                   # revizyon deltası
        path = QPainterPath(QPointF(x + s / 2, y))
        path.lineTo(x + s, y + s * 0.9)
        path.lineTo(x, y + s * 0.9)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "sq":
        p.drawRect(QRectF(x + 1, y + 1, s - 2, s - 2))
    elif kind == "dot":
        p.drawEllipse(QRectF(x + 1, y + 1, s - 2, s - 2))
    elif kind == "dia":
        p.setBrush(Qt.NoBrush)
        p.setPen(pen(c, 1.4, Qt.DashLine))
        path = QPainterPath(QPointF(x + s / 2, y))
        path.lineTo(x + s, y + s / 2)
        path.lineTo(x + s / 2, y + s)
        path.lineTo(x, y + s / 2)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "x":
        p.setBrush(Qt.NoBrush)
        p.setPen(pen(c, 1.6))
        p.drawLine(QPointF(x + 1.5, y + 1.5), QPointF(x + s - 1.5, y + s - 1.5))
        p.drawLine(QPointF(x + s - 1.5, y + 1.5), QPointF(x + 1.5, y + s - 1.5))
    elif kind == "chk":
        p.setBrush(Qt.NoBrush)
        p.setPen(pen(c, 1.8))
        p.drawPolyline([QPointF(x + 1, y + s * 0.55), QPointF(x + s * 0.4, y + s * 0.9), QPointF(x + s, y + s * 0.15)])


class Badge(QWidget):
    """Seviye: simge + metin + renk (renk körlüğünde de ayırt edilir)."""

    def __init__(self, key, text=None, solid=False):
        super().__init__()
        self.key, self.text, self.solid = key, text or SEV[key][3], solid
        self.font_ = f(8.25, True)
        w = self.fontMetrics().horizontalAdvance(self.text) if False else None  # noqa: F841
        from PySide6.QtGui import QFontMetrics
        self.setFixedSize(QFontMetrics(self.font_).horizontalAdvance(self.text) + 30, 22)

    def paintEvent(self, _e):
        c, bg, kind, _n = SEV[self.key]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 3, 3)
        sev_symbol(p, kind, c, 8, 6, 10)
        p.setPen(QColor(c))
        p.setFont(self.font_)
        p.drawText(QRectF(23, 0, self.width() - 23, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text)


class Board(QWidget):
    """Çizim masası kaplaması: 6 mm benzeri ince ızgara, her beşte bir belirgin çizgi."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BOARD))
        step = 12
        for i, x in enumerate(range(0, self.width(), step)):
            p.setPen(pen(GRID_MAJOR if i % 5 == 0 else GRID_MINOR, 1))
            p.drawLine(x, 0, x, self.height())
        for i, y in enumerate(range(0, self.height(), step)):
            p.setPen(pen(GRID_MAJOR if i % 5 == 0 else GRID_MINOR, 1))
            p.drawLine(0, y, self.width(), y)


class Sheet(QFrame):
    """Beyaz pafta: ince kenar, köşelerde kesim işaretleri, masaya hafif oturan gölge."""

    def __init__(self, marks=True, pad=(18, 16, 18, 16), spacing=12):
        super().__init__()
        self.marks = marks
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*pad)
        self.lay.setSpacing(spacing)
        sh = QGraphicsDropShadowEffect(self)
        sh.setBlurRadius(14)
        sh.setOffset(0, 2)
        sh.setColor(QColor(30, 50, 40, 34))
        self.setGraphicsEffect(sh)

    def paintEvent(self, _e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillRect(r, QColor(SHEET))
        p.setPen(pen(SHEET_LINE, 1))
        p.drawRect(r)
        if self.marks:
            p.setPen(pen(INK3, 1))
            L, o = 9, 5
            for cx, cy, sx, sy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                                   (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
                p.drawLine(QPointF(cx + sx * o, cy + sy * o), QPointF(cx + sx * (o + L), cy + sy * o))
                p.drawLine(QPointF(cx + sx * o, cy + sy * o), QPointF(cx + sx * o, cy + sy * (o + L)))


def sheet_header(title: str, note: str = "", right: QWidget | None = None) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    v = QVBoxLayout()
    v.setSpacing(2)
    v.addWidget(lab(title, 11.5, True))
    if note:
        v.addWidget(lab(note, 8.75, color=INK3))
    h.addLayout(v, 1)
    if right:
        h.addWidget(right)
    return w


# ------------------------------------------------------------------ imza: antet bloğu biçiminde özet
class TitleBlock(QWidget):
    """Özet, bir teknik resim antedi gibi: ortak çizgili hücreler, sol üstte küçük hücre etiketi, altta değer."""

    def __init__(self, cells: list, rows=1):
        super().__init__()
        self.cells = cells          # (etiket, değer, alt not, seviye anahtarı | None, genişlik payı)
        self.setMinimumHeight(86)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -1.5, -1.5)
        total = sum(c[4] for c in self.cells)
        x = r.left()
        p.fillRect(r, QColor(SHEET))
        for i, (label_, value, sub, sev, share) in enumerate(self.cells):
            w = r.width() * share / total
            cell = QRectF(x, r.top(), w, r.height())
            if i:
                p.setPen(pen(FRAME, 0.8))
                p.drawLine(cell.topLeft(), cell.bottomLeft())
            p.setPen(QColor(INK2))
            p.setFont(f(7.25, False, UI, 0.4))
            p.drawText(cell.adjusted(9, 6, -6, 0), Qt.AlignLeft | Qt.AlignTop, label_)
            if sev:
                c, _bg, kind, _n = SEV[sev]
                p.setRenderHint(QPainter.Antialiasing, True)
                sev_symbol(p, kind, c, cell.left() + 10, cell.top() + 35, 11)
                p.setRenderHint(QPainter.Antialiasing, False)
                vx = 27
            else:
                vx = 9
            draw_code(p, QRectF(cell.left() + vx, cell.top() + 20, w - vx - 6, 40), value, f(19, False, MONO),
                      color=SEV[sev][0] if sev else INK)
            if sub:
                p.setPen(QColor(INK3))
                p.setFont(f(7.75))
                p.drawText(QRectF(cell.left() + 9, cell.bottom() - 20, w - 12, 16), Qt.AlignLeft | Qt.AlignVCenter, sub)
            x += w
        p.setBrush(Qt.NoBrush)
        p.setPen(pen(FRAME, 1.6))                       # antet dış çerçevesi kalın
        p.drawRect(r)


class ScaleBar(QWidget):
    """Sonuç dağılımı: cetvel gibi; bölmeler oranlı, altında ölçek çentikleri."""

    def __init__(self, parts):
        super().__init__()
        self.parts = parts
        self.setFixedHeight(58)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W = self.width() - 2
        tot = sum(v for _k, v, _t in self.parts)
        x = 1.0
        for k, v, t in self.parts:
            w = W * v / tot
            p.fillRect(QRectF(x, 6, w - 2, 14), QColor(SEV[k][0]))
            x += w
        lx = 1.0
        for k, v, t in self.parts:
            c, _bg, kind, _n = SEV[k]
            sev_symbol(p, kind, c, lx, 32, 10)
            p.setPen(QColor(INK))
            p.setFont(f(8.75, True))
            tw = p.fontMetrics().horizontalAdvance(t)
            p.drawText(QRectF(lx + 15, 26, tw + 4, 20), Qt.AlignLeft | Qt.AlignVCenter, t)
            nt = f"{v} (%{round(100 * v / tot)})"
            nw = draw_code(p, QRectF(lx + 21 + tw, 26, 120, 20), nt, f(8.75, False, MONO), color=INK2)
            lx += 21 + tw + nw + 22
        p.setPen(pen(INK3, 1))                          # cetvel çentikleri
        for i in range(0, 51):
            tx = 1 + W * i / 50
            p.drawLine(QPointF(tx, 0), QPointF(tx, 3 if i % 5 else 5))


class DimRow(QWidget):
    """En sık hata: ölçü çizgisi gibi; iki ucu oklu çizgi, değer çizginin üstünde ortada."""

    def __init__(self, text, n, mx, sev):
        super().__init__()
        self.text, self.n, self.mx, self.sev = text, n, mx, sev
        self.setFixedHeight(40)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = SEV[self.sev][0]
        sev_symbol(p, SEV[self.sev][2], c, 0, 4, 10)
        p.setPen(QColor(INK))
        p.setFont(f(9.25))
        p.drawText(QRectF(18, 0, self.width() - 60, 18), Qt.AlignLeft | Qt.AlignVCenter, self.text)
        L = (self.width() - 60) * self.n / self.mx
        y = 29
        p.setPen(pen(c, 1.2))
        p.drawLine(QPointF(18, y - 5), QPointF(18, y + 5))
        p.drawLine(QPointF(18 + L, y - 5), QPointF(18 + L, y + 5))
        p.drawLine(QPointF(18, y), QPointF(18 + L, y))
        for x0, d in ((18, 1), (18 + L, -1)):
            path = QPainterPath(QPointF(x0, y))
            path.lineTo(x0 + d * 6, y - 2.5)
            path.lineTo(x0 + d * 6, y + 2.5)
            path.closeSubpath()
            p.fillPath(path, QColor(c))
        draw_code(p, QRectF(24 + L, y - 9, 40, 18), str(self.n), f(9, True, MONO), color=INK)


# ------------------------------------------------------------------ simgeler (tek çizgi ailesi, 1,5 px, 18 px ızgara)
def icon(kind: str, color=INK2, s=18) -> QPixmap:
    pm = QPixmap(s * 2, s * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(pen(color, 1.5))
    p.setBrush(Qt.NoBrush)
    if kind == "dash":
        for x, y in ((2, 2), (10, 2), (2, 10), (10, 10)):
            p.drawRect(QRectF(x, y, 6, 6))
    elif kind == "sheet":
        p.drawRect(QRectF(2, 3, 14, 12))
        p.drawRect(QRectF(9, 10, 7, 5))
        p.drawLine(QPointF(9, 12.5), QPointF(16, 12.5))
    elif kind == "pen":
        p.drawLine(QPointF(3, 15), QPointF(13, 5))
        p.drawLine(QPointF(5, 15), QPointF(15, 5))
        p.drawLine(QPointF(3, 15), QPointF(5, 15))
    elif kind == "report":
        p.drawLine(QPointF(3, 15), QPointF(15, 15))
        for x, h in ((5, 6), (9, 10), (13, 4)):
            p.drawLine(QPointF(x, 13), QPointF(x, 13 - h))
    elif kind == "swap":
        p.drawLine(QPointF(3, 6), QPointF(15, 6))
        p.drawPolyline([QPointF(12, 3), QPointF(15, 6), QPointF(12, 9)])
        p.drawLine(QPointF(3, 12), QPointF(15, 12))
        p.drawPolyline([QPointF(6, 9), QPointF(3, 12), QPointF(6, 15)])
    elif kind == "book":
        p.drawRect(QRectF(4, 2, 11, 14))
        p.drawLine(QPointF(7, 2), QPointF(7, 16))
    elif kind == "rules":
        for y in (4, 9, 14):
            p.drawLine(QPointF(8, y), QPointF(16, y))
            p.drawRect(QRectF(2.5, y - 1.5, 3, 3))
    elif kind == "help":
        p.drawEllipse(QRectF(2, 2, 14, 14))
        p.drawLine(QPointF(9, 8), QPointF(9, 13))
        p.drawPoint(QPointF(9, 5.5))
    p.end()
    return pm


def mark(size=34) -> QPixmap:
    """Seçilen logo (A · Antet köşesi): uygulamadaki çizimin aynısı."""
    from antet.ui_theme import draw_logo
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    draw_logo(p, size)
    p.end()
    return pm


# ------------------------------------------------------------------ kabuk
NAV = [("dash", "Genel bakış"), ("sheet", "Çizim inceleme"), ("pen", "Düzeltme taslağı"), ("report", "Raporlar"),
       ("swap", "Kod dönüşümü"), None, ("book", "Referans talimatlar"), ("rules", "Kural kapsamı"), ("help", "Kullanım rehberi")]


class Rail(QWidget):
    """Sol gezinme: açık şerit; sağ kenarında cetvel çentikleri (çizim masasının paralel cetveli)."""

    def __init__(self, active: str, narrow=False):
        super().__init__()
        self.narrow = narrow
        self.setFixedWidth(64 if narrow else 212)
        v = QVBoxLayout(self)
        v.setContentsMargins(12 if narrow else 16, 16, 14, 14)
        v.setSpacing(4)
        top = QHBoxLayout()
        lg = QLabel()
        lg.setPixmap(mark(34))
        top.addWidget(lg)
        if not narrow:
            tv = QVBoxLayout()
            tv.setSpacing(0)
            tv.addWidget(lab("K-Antet", 13, True))
            tv.addWidget(lab("Antet denetimi", 8.25, color=INK3))
            top.addLayout(tv)
        top.addStretch(1)
        v.addLayout(top)
        v.addSpacing(18)
        for item in NAV:
            if item is None:
                v.addSpacing(10)
                ln = QFrame()
                ln.setFixedHeight(1)
                ln.setStyleSheet(f"background: {SHEET_LINE};")
                v.addWidget(ln)
                v.addSpacing(10)
                continue
            k, t = item
            on = t == active
            row = QFrame()
            row.setFixedHeight(36)
            row.setObjectName("NavRow")
            row.setStyleSheet(f"QFrame#NavRow {{ background: {NONPHOTO if on else 'transparent'}; border-radius: 5px; }}")
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 0, 8, 0)
            h.setSpacing(11)
            ic = QLabel()
            ic.setPixmap(icon(k, BLUE if on else INK2))
            ic.setStyleSheet("background: transparent;")
            h.addWidget(ic)
            if not narrow:
                h.addWidget(lab(t, 9.75, on, BLUE if on else INK))
                h.addStretch(1)
                if t == "Çizim inceleme":
                    h.addWidget(lab("12", 8.5, True, SEV["KRİTİK"][0], MONO))
            v.addWidget(row)
        v.addStretch(1)
        if not narrow:
            v.addWidget(lab("Katalog 2026.11-5", 8, color=INK3, family=MONO))
            v.addWidget(lab("TA100 · TA200", 8, color=INK3))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(RAIL))
        x = self.width() - 1
        p.setPen(pen(SHEET_LINE, 1))
        p.drawLine(x, 0, x, self.height())
        p.setPen(pen(INK3, 1))
        for i, y in enumerate(range(8, self.height(), 6)):
            L = 8 if i % 10 == 0 else (5 if i % 5 == 0 else 3)
            p.drawLine(x - L, y, x, y)


def topbar(title: str, crumb: str, actions: list) -> QWidget:
    w = QWidget()
    w.setFixedHeight(62)
    w.setObjectName("TopBar")
    w.setAttribute(Qt.WA_StyledBackground, True)
    w.setStyleSheet(f"QWidget#TopBar {{ background: {SHEET}; }}")
    h = QHBoxLayout(w)
    h.setContentsMargins(22, 0, 18, 0)
    h.setSpacing(10)
    v = QVBoxLayout()
    v.setSpacing(0)
    v.setContentsMargins(0, 8, 0, 8)
    v.addWidget(lab(crumb, 8.25, color=INK3))
    v.addWidget(lab(title, 15, True, family=MONO if title.startswith("TR") else UI))
    h.addLayout(v)
    h.addStretch(1)
    for a in actions:
        h.addWidget(a)
    av = QLabel("SG")
    av.setFixedSize(32, 32)
    av.setAlignment(Qt.AlignCenter)
    av.setFont(f(8.5, True))
    av.setStyleSheet(f"background: {NONPHOTO}; color: {BLUE}; border: 1px solid {NONPHOTO_LINE}; border-radius: 16px;")
    av.setToolTip("Kullanıcı")
    h.addSpacing(6)
    h.addWidget(av)
    line = QFrame(w)
    return w


def btn(text, primary=False, name=None):
    b = QPushButton(text)
    b.setObjectName(name or ("Primary" if primary else ""))
    return b


def shell(active: str, title: str, crumb: str, actions: list, body: QWidget, size, narrow_rail=False) -> QWidget:
    win = QWidget()
    win.resize(*size)
    h = QHBoxLayout(win)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    h.addWidget(Rail(active, narrow_rail))
    right = QVBoxLayout()
    right.setSpacing(0)
    tb = topbar(title, crumb, actions)
    right.addWidget(tb)
    sep = QFrame()
    sep.setFixedHeight(1)
    sep.setStyleSheet(f"background: {SHEET_LINE};")
    right.addWidget(sep)
    board = Board()
    bl = QVBoxLayout(board)
    m = 18 if size[0] < 1500 else 26
    bl.setContentsMargins(m, m - 4, m, m - 4)
    bl.addWidget(body)
    right.addWidget(board, 1)
    h.addLayout(right, 1)
    return win


# ------------------------------------------------------------------ ekran 1: genel bakış
PRIORITY = [("TR002-P00-00400RA", "KRİTİK", "PARCA NO dosya adıyla aynı değil", 3),
            ("TR002-P00-00718RA", "KRİTİK", "Ölçek antette yok", 2),
            ("TR002-P00-00532RA", "MAJOR", "Malzeme gösterimi standarda uymuyor", 2),
            ("TR002-P00-00611RA", "MAJOR", "Çizen / kontrol eden boş", 1),
            ("TR002-P00-00245RA", "MINOR", "Tarih biçimi GG.AA.YYYY değil", 1),
            ("TR002-P00-00890RA", "VERIFY", "OCR güveni düşük: MALZEME", 1),
            ("TR002-P00-00134RA", "MINOR", "Revizyon tarihi boş", 1),
            ("TR002-P00-00977RA", "MINOR", "Ölçek 1:2 yerine 1/2 yazılmış", 1)]


def table(headers, rows, widths=None, mono_cols=(0,), badge_col=None) -> QTableWidget:
    t = QTableWidget(len(rows), len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setFocusPolicy(Qt.NoFocus)
    t.verticalHeader().setDefaultSectionSize(34)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.setStyleSheet(t.styleSheet() + "QTableWidget::item { border-bottom: 1px solid #E8ECE9; padding-left: 8px; }")
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if c == badge_col:
                cell = QWidget()
                hl = QHBoxLayout(cell)
                hl.setContentsMargins(6, 0, 0, 0)
                hl.addWidget(Badge(v))
                hl.addStretch(1)
                t.setCellWidget(r, c, cell)
                continue
            it = QTableWidgetItem(str(v))
            it.setFont(f(9.5, False, UI))
            t.setItem(r, c, it)
    for c in mono_cols:
        t.setItemDelegateForColumn(c, CodeDelegate(t))
    hh = t.horizontalHeader()
    for i in range(len(headers)):
        hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
    hh.setSectionResizeMode(len(headers) - 2 if badge_col != len(headers) - 2 else len(headers) - 1, QHeaderView.Stretch)
    if badge_col is not None:
        hh.setSectionResizeMode(badge_col, QHeaderView.Fixed)
        t.setColumnWidth(badge_col, 140)
    return t


def screen_dashboard(size):
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(14)
    s1 = Sheet()
    s1.lay.addWidget(sheet_header("Son denetim", "girdi klasörü · 48 PDF, 61 sayfa · 28 Kasım 2026 23:41",
                                  btn("Raporu aç")))
    s1.lay.addWidget(TitleBlock([
        ("TOPLAM PDF", "48", "61 sayfa", None, 1.0), ("UYGUN", "31", "%65", "OK", 1.0),
        ("HATALI", "12", "%25", "KRİTİK", 1.0), ("DOĞRULANACAK", "5", "hata sayılmaz", "VERIFY", 1.15),
        ("KRİTİK", "7", "önce bunlar", "KRİTİK", 0.9), ("MAJOR", "9", "", "MAJOR", 0.9), ("MINOR", "14", "", "MINOR", 0.9)]))
    v.addWidget(s1)
    row = QHBoxLayout()
    row.setSpacing(14)
    s2 = Sheet(marks=False)
    s2.lay.addWidget(sheet_header("Sonuç dağılımı", "PDF başına en ağır sonuç"))
    s2.lay.addWidget(ScaleBar([("OK", 31, "Uygun"), ("KRİTİK", 12, "Hatalı"), ("VERIFY", 5, "Doğrulanacak")]))
    s2.lay.addSpacing(6)
    s2.lay.addWidget(sheet_header("En sık hata türleri", "bulgu sayısı"))
    mx = 9
    for t, n, k in (("Tarih biçimi GG.AA.YYYY değil", 8, "MINOR"), ("PARCA NO dosya adıyla aynı değil", 6, "KRİTİK"),
                    ("Malzeme gösterimi standarda uymuyor", 5, "MAJOR"), ("Ölçek antette yok", 4, "KRİTİK"),
                    ("Çizen / kontrol eden boş", 3, "MAJOR")):
        s2.lay.addWidget(DimRow(t, n, mx, k))
    s2.lay.addStretch(1)
    row.addWidget(s2, 5)
    s3 = Sheet(marks=False)
    s3.lay.addWidget(sheet_header("Düzeltme önceliği", "en ağır bulgudan başlayarak", btn("İncelemeye git", True)))
    s3.lay.addWidget(table(["Parça no", "Seviye", "İlk bulgu", "Bulgu"],
                           [(a, b, c, d) for a, b, c, d in PRIORITY], badge_col=1, mono_cols=(0, 3)), 1)
    s3.lay.addWidget(lab("48 dosyanın 17'sinde bulgu var; liste en ağır bulgudan başlar. Satıra tıklayınca çizim açılır.",
                         8.5, color=INK3, wrap=True))
    row.addWidget(s3, 7)
    v.addLayout(row, 1)
    acts = [btn("Klasör seç…"), btn("Denetle", True)]
    return shell("Genel bakış", "Genel bakış", "Çalışma alanı", acts, body, size, narrow_rail=size[0] < 1500)


# ------------------------------------------------------------------ ekran 2: çizim inceleme
def synthetic_drawing():
    from tests import synth
    tmp = Path(tempfile.mkdtemp(prefix="maket_"))
    p = synth.drawing(tmp / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S355J"})
    from antet.audit import Auditor
    d = Auditor().audit_paths([str(p)]).docs[0]
    return p, d


class Drawing(QWidget):
    """Çizim pafta olarak masada; bulgular revizyon bulutu + delta numarasıyla işaretli."""

    def __init__(self, pdf, findings):
        super().__init__()
        self.pdf, self.findings = pdf, findings
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        with fitz.open(self.pdf) as d:
            pg = d[0]
            W, H = pg.rect.width, pg.rect.height
            sc = min((self.width() - 28) / W, (self.height() - 28) / H)
            pix = pg.get_pixmap(matrix=fitz.Matrix(sc * 2, sc * 2), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        img.setDevicePixelRatio(2)
        ox, oy = (self.width() - W * sc) / 2, (self.height() - H * sc) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(30, 50, 40, 30))
        p.drawRect(QRectF(ox + 2, oy + 3, W * sc, H * sc))
        p.drawImage(QPointF(ox, oy), img)
        for i, (rect, key) in enumerate(self.findings, start=1):
            r = QRectF(ox + rect[0] * sc - 5, oy + rect[1] * sc - 5, (rect[2] - rect[0]) * sc + 10, (rect[3] - rect[1]) * sc + 10)
            c = PAPER_SEV[key]
            p.setPen(pen(c, 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(cloud(r))
            tri = QRectF(r.right() - 4, r.top() - 20, 20, 18)
            path = QPainterPath(QPointF(tri.center().x(), tri.top()))
            path.lineTo(tri.right(), tri.bottom())
            path.lineTo(tri.left(), tri.bottom())
            path.closeSubpath()
            p.fillPath(path, QColor("#FFFFFF"))
            p.setPen(pen(c, 1.4))
            p.drawPath(path)
            draw_code(p, tri.adjusted(0, 5, 0, 0), str(i), f(7.5, True, MONO), Qt.AlignHCenter | Qt.AlignVCenter, c)


def cloud(r: QRectF, bump=7.0) -> QPainterPath:
    """Revizyon bulutu: dikdörtgen çevresinde dışa doğru yaylar."""
    path = QPainterPath()
    pts = []
    for (x0, y0), (x1, y1) in (((r.left(), r.top()), (r.right(), r.top())), ((r.right(), r.top()), (r.right(), r.bottom())),
                               ((r.right(), r.bottom()), (r.left(), r.bottom())), ((r.left(), r.bottom()), (r.left(), r.top()))):
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(L / (bump * 2)))
        for k in range(n):
            pts.append(((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n), (x0 + (x1 - x0) * (k + 1) / n, y0 + (y1 - y0) * (k + 1) / n)))
    path.moveTo(*pts[0][0])
    cx, cy = r.center().x(), r.center().y()
    for (ax, ay), (bx, by) in pts:
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = mx - cx, my - cy
        n = math.hypot(dx, dy) or 1
        path.quadTo(mx + dx / n * bump * 1.2, my + dy / n * bump * 1.2, bx, by)
    return path


def field_cell(label_: str, value: str, mono=True, color=None) -> QWidget:
    w = QFrame()
    w.setObjectName("Cell")
    w.setStyleSheet(f"QFrame#Cell {{ border: 1px solid {SHEET_LINE}; background: {SHEET}; }}")
    v = QVBoxLayout(w)
    v.setContentsMargins(8, 5, 8, 6)
    v.setSpacing(1)
    a = lab(label_, 7.25, color=INK2, caps=0.3)
    a.setStyleSheet(a.styleSheet() + "border: none;")
    b = lab(value, 10, False, color, MONO if mono else UI, wrap=True)
    b.setStyleSheet(b.styleSheet() + "border: none;")
    b.setTextInteractionFlags(Qt.TextSelectableByMouse)
    v.addWidget(a)
    v.addWidget(b)
    return w


def screen_inspect(size, pdf, doc):
    wide = size[0] >= 1500
    body = QWidget()
    h = QHBoxLayout(body)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(12)
    # dosyalar
    files = Sheet(marks=False, pad=(12, 12, 12, 12), spacing=6)
    files.setFixedWidth(232 if wide else 196)
    files.lay.addWidget(lab("Dosyalar", 10.5, True))
    q = QLineEdit()
    q.setPlaceholderText("Parça no ara")
    files.lay.addWidget(q)
    for name, key, n in (("TR002-P00-00222RA", "OK", ""), ("TR002-P00-00400RA", "KRİTİK", "2"), ("TR002-P00-00410RA", "OK", ""),
                         ("TR002-P00-00420RA", "VERIFY", "1"), ("TR002-P00-00532RA", "MAJOR", "2"), ("TR002-P00-00611RA", "MAJOR", "1")):
        on = name.endswith("00400RA")
        row = QFrame()
        row.setFixedHeight(34)
        row.setObjectName("FileRow")
        row.setStyleSheet(f"QFrame#FileRow {{ background: {NONPHOTO if on else 'transparent'}; border-left: 3px solid "
                          f"{BLUE if on else 'transparent'}; }}")
        hl = QHBoxLayout(row)
        hl.setContentsMargins(8, 0, 6, 0)

        class Sym(QWidget):
            def __init__(self, k):
                super().__init__()
                self.k = k
                self.setFixedSize(12, 12)

            def paintEvent(self, _e, k=key):
                sev_symbol(QPainter(self), SEV[self.k][2], SEV[self.k][0], 1, 1, 10)
        hl.addWidget(Sym(key))
        hl.addWidget(lab(name, 9.25, on, SEL_TEXT if on else INK, MONO))
        hl.addStretch(1)
        if n:
            hl.addWidget(lab(n, 8.5, True, SEV[key][0], MONO))
        files.lay.addWidget(row)
    files.lay.addStretch(1)
    files.lay.addWidget(lab("6 / 48 dosya gösteriliyor", 8, color=INK3))
    h.addWidget(files)
    # çizim
    mid = QVBoxLayout()
    mid.setSpacing(8)
    tools = QHBoxLayout()
    tools.setSpacing(0)
    tools.addWidget(lab("Sayfa 1 / 1   Standart antetli parça resmi", 9, color=INK2))
    tools.addStretch(1)
    for t, on in (("Sığdır", True), ("Genişliğe", False), ("%100", False)):
        tools.addWidget(btn(t, name="SegOn" if on else "Seg"))
    tools.addSpacing(8)
    tools.addWidget(btn("Taşma katmanı"))
    mid.addLayout(tools)
    findings = [(f.rect, "KRİTİK" if f.severity == "KRİTİK" else "MAJOR") for f in doc.findings if f.rect][:3]
    mid.addWidget(Drawing(pdf, findings), 1)
    h.addLayout(mid, 1)
    # bulgular
    right = Sheet(marks=False, pad=(14, 12, 14, 12), spacing=8)
    right.setFixedWidth(430 if wide else 372)
    hdr = QHBoxLayout()
    hdr.addWidget(lab("Bulgular", 10.5, True))
    hdr.addStretch(1)
    hdr.addWidget(lab("2 hata · 0 doğrulanacak", 8.5, color=INK3))
    right.lay.addLayout(hdr)
    for i, (k, alan, txt) in enumerate((("KRİTİK", "PARCA NO", "Dosya adıyla aynı değil"),
                                        ("KRİTİK", "MALZEME", "S355J geçerli bir malzeme kodu değil")), start=1):
        card = QFrame()
        on = i == 1
        card.setObjectName("FindCard")
        card.setStyleSheet(f"QFrame#FindCard {{ background: {NONPHOTO if on else SHEET}; border: 1px solid "
                           f"{NONPHOTO_LINE if on else SHEET_LINE}; border-radius: 4px; }}")
        cl = QHBoxLayout(card)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.addWidget(lab(f"△{i}", 9, True, SEV[k][0], MONO))
        tv = QVBoxLayout()
        tv.setSpacing(1)
        a = lab(alan, 9.5, True)
        a.setStyleSheet(a.styleSheet() + "border: none;")
        b = lab(txt, 9, color=INK2, wrap=True)
        b.setStyleSheet(b.styleSheet() + "border: none;")
        tv.addWidget(a)
        tv.addWidget(b)
        cl.addLayout(tv, 1)
        cl.addWidget(Badge(k))
        right.lay.addWidget(card)
    right.lay.addSpacing(4)
    right.lay.addWidget(lab("Bulgu △1 — kanıt", 9.5, True))
    crop = QLabel()
    with fitz.open(pdf) as d:
        fr = next(f.rect for f in doc.findings if f.rect)
        clip = fitz.Rect(fr[0] - 30, fr[1] - 14, fr[2] + 30, fr[3] + 10)
        pix = d[0].get_pixmap(clip=clip, dpi=220, alpha=False)
    ci = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    cw = (430 if wide else 372) - 30
    cpm = QPixmap.fromImage(ci).scaledToWidth(cw * 2, Qt.SmoothTransformation)
    cpm.setDevicePixelRatio(2)
    crop.setPixmap(cpm)
    crop.setStyleSheet(f"border: 1px solid {FRAME}; background: white;")
    right.lay.addWidget(crop)
    g = QGridLayout()
    g.setSpacing(0)
    g.addWidget(field_cell("OKUNAN (METİN KATMANI)", "TR002-P00-00222RA"), 0, 0)
    g.addWidget(field_cell("BEKLENEN (DOSYA ADI)", "TR002-P00-00400RA", color=SEV["KRİTİK"][0]), 0, 1)
    g.addWidget(field_cell("KURAL / DAYANAK", "R-ID-01 · TA100 md. 5.2", mono=False), 1, 0, 1, 2)
    g.addWidget(field_cell("ÖNERİLEN DÜZELTME", "PARCA NO → TR002-P00-00400RA veya dosya adını düzeltin", mono=False), 2, 0, 1, 2)
    right.lay.addLayout(g)
    bb = QHBoxLayout()
    bb.addWidget(btn("Dayanağı aç"))
    bb.addStretch(1)
    bb.addWidget(btn("Düzelt", True))
    right.lay.addLayout(bb)
    right.lay.addStretch(1)
    right.lay.addWidget(lab("Bu çizimin antedi", 9.5, True))
    g2 = QGridLayout()
    g2.setSpacing(0)
    for i, (a, b, c) in enumerate((("PARÇA NO", "TR002-P00-00222RA", SEV["KRİTİK"][0]), ("REVİZYON", "A", INK),
                                   ("MALZEME", "S355J", SEV["KRİTİK"][0]), ("ÖLÇEK", "1:5", INK))):
        g2.addWidget(field_cell(a, b, color=c), i // 2, i % 2)
    right.lay.addLayout(g2)
    h.addWidget(right)
    acts = [btn("Elle alan seç"), btn("Düzeltilmiş PDF oluştur", True)]
    return shell("Çizim inceleme", "TR002-P00-00400RA", "Çizim inceleme  /  girdi", acts, body, size,
                 narrow_rail=not wide)


# ------------------------------------------------------------------ ekran 3: kod dönüşümü
class DimSteps(QWidget):
    """Adımlar bir ölçü zinciri gibi: uzatma çizgileri, oklu ölçü çizgisi, adım adı ölçü yazısı yerinde."""

    def __init__(self, steps, current):
        super().__init__()
        self.steps, self.cur = steps, current
        self.setFixedHeight(54)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.steps)
        W = self.width() - 2
        y = 34
        for i, t in enumerate(self.steps):
            x0, x1 = 1 + W * i / n, 1 + W * (i + 1) / n
            done, cur = i < self.cur, i == self.cur
            c = SEV["OK"][0] if done else (BLUE if cur else INK3)
            p.setPen(pen(c, 1.6 if cur else 1.1))
            p.drawLine(QPointF(x0, y - 10), QPointF(x0, y + 8))
            p.drawLine(QPointF(x1, y - 10), QPointF(x1, y + 8))
            p.drawLine(QPointF(x0 + 2, y), QPointF(x1 - 2, y))
            for xa, d in ((x0 + 1, 1), (x1 - 1, -1)):
                path = QPainterPath(QPointF(xa, y))
                path.lineTo(xa + d * 7, y - 2.6)
                path.lineTo(xa + d * 7, y + 2.6)
                path.closeSubpath()
                p.fillPath(path, QColor(c))
            p.setPen(QColor(c))
            p.setFont(f(9.25, cur or done))
            p.drawText(QRectF(x0, y - 30, x1 - x0, 22), Qt.AlignCenter, ("✓ " if done else f"{i + 1}  ") + t)


def screen_conv(size):
    wide = size[0] >= 1500
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(12)
    s0 = Sheet(marks=False, pad=(18, 10, 18, 8))
    s0.lay.addWidget(DimSteps(["Excel yükle", "Sütunları eşle", "Doğrula ve önizle", "Seç ve uygula", "Raporu al"], 1))
    v.addWidget(s0)
    row = QHBoxLayout()
    row.setSpacing(12)
    s1 = Sheet(pad=(18, 14, 18, 14))
    s1.lay.addWidget(sheet_header("Sütun eşleme", "liste.xlsx · Sayfa1 · başlık satırı 1 · 214 veri satırı",
                                  btn("Yeniden oku")))
    g = QGridLayout()
    g.setHorizontalSpacing(0)
    g.setVerticalSpacing(0)
    pairs = [("ALAN", "Alan", True), ("ESKİ DEĞER", "Eski Değer", True), ("YENİ DEĞER", "Yeni Değer", True),
             ("ESKİ PARÇA ADI", "—", False), ("YENİ PARÇA ADI", "—", False), ("KAPSAM", "—", False),
             ("DEĞİŞİKLİK TÜRÜ", "—", False), ("REVİZYON AÇIKLAMASI", "—", False),
             ("DEĞİŞİKLİK NO", "—", False), ("NOT", "—", False)]
    cols = 2
    for i, (a, b, req) in enumerate(pairs):
        cell = QFrame()
        cell.setStyleSheet(f"QFrame#C {{ border: 1px solid {SHEET_LINE}; background: {SHEET}; }}")
        cell.setObjectName("C")
        cv = QVBoxLayout(cell)
        cv.setContentsMargins(10, 6, 10, 8)
        cv.setSpacing(4)
        cv.addWidget(lab(a + ("" if req else "  (isteğe bağlı)"), 7.25, color=INK2, caps=0.3))
        cb = QComboBox()
        cb.addItem(b)
        cv.addWidget(cb)
        g.addWidget(cell, i // cols, i % cols)
    s1.lay.addLayout(g)
    opts = QHBoxLayout()
    opts.setSpacing(18)
    for t_, on in (("BOM satırlarını da değiştir", False), ("Sağ üst revizyon bloğunu güncelle", True),
                   ("Gizli satırları dahil et", False)):
        cb_ = QCheckBox(t_)
        cb_.setChecked(on)
        opts.addWidget(cb_)
    opts.addStretch(1)
    s1.lay.addLayout(opts)
    s1.lay.addStretch(1)
    bb = QHBoxLayout()
    bb.addWidget(lab("Eşleme profil olarak saklanır; aynı başlıklı Excel'de kendiliğinden gelir.", 8.5, color=INK3, wrap=True), 1)
    bb.addWidget(btn("Doğrula ve önizle", True))
    s1.lay.addLayout(bb)
    row.addWidget(s1, 5)
    s2 = Sheet(marks=False, pad=(18, 14, 18, 14))
    s2.lay.addWidget(sheet_header("Önizleme", "ilk satırlar · eşleştirme sonucu"))
    rows = [("TR002-P00-00222RA", "MALZEME", "S235JR", "S355J2", "OK"),
            ("TR002-P00-00230RA", "MALZEME", "S235JR", "S355J2", "OK"),
            ("TR002-P00-00240RA", "MALZEME", "S235JR", "S355J2", "VERIFY"),
            ("TR002-P00-00250RA", "MALZEME", "C45", "—", "NA")]
    t = table(["Parça no", "Alan", "Eski", "Yeni", "Durum"], rows, badge_col=4, mono_cols=(0, 2, 3))
    s2.lay.addWidget(t, 1)
    s2.lay.addWidget(lab("4 eşleşme · 2 uygulanabilir · 1 doğrulanacak · 1 uygulanamaz (eski değer çizimde yok)", 8.5,
                         color=INK2, wrap=True))
    row.addWidget(s2, 6 if wide else 5)
    v.addLayout(row, 1)
    acts = [btn("Şablon indir"), btn("Excel yükle…", True)]
    return shell("Kod dönüşümü", "Kod dönüşümü", "Excel ile toplu dönüşüm", acts, body, size, narrow_rail=not wide)


DARK = dict(BOARD="#0F2A44", GRID_MINOR="#15355A", GRID_MAJOR="#1C426D", RAIL="#0C2339", SHEET="#132F4D",
            SHEET_LINE="#2B5079", FRAME="#A9C8EA", INK="#E8F1FA", INK2="#B3C9E0", INK3="#86A2BF", BLUE="#2F6BE0",
            BLUE_H="#2558BC", NONPHOTO="#1E4A74", NONPHOTO_LINE="#5B92C9", SEL_TEXT="#FFFFFF")
DARK_SEV = {"KRİTİK": ("#FF8F84", "#3B1F2A"), "MAJOR": ("#F2B864", "#3A301C"), "MINOR": ("#A3C8EA", "#1B3756"),
            "VERIFY": ("#CBAEF7", "#2E2548"), "OK": ("#86D9A8", "#173B2D"), "NA": ("#B3BFCC", "#22384F")}


def apply_dark():
    g = globals()
    g.update(DARK)
    for k, (c, bg) in DARK_SEV.items():
        SEV[k] = (c, bg, SEV[k][2], SEV[k][3])


def main() -> int:
    app = QApplication.instance() or QApplication([])
    load_fonts()
    app.setFont(f(9.75))
    app.setStyleSheet(build_qss())
    OUT.mkdir(parents=True, exist_ok=True)
    pdf, doc = synthetic_drawing()
    for size in ((1366, 728), (1920, 1040)):
        for name, mk in (("genel_bakis", lambda s: screen_dashboard(s)), ("inceleme", lambda s: screen_inspect(s, pdf, doc)),
                         ("kod_donusumu", lambda s: screen_conv(s))):
            w = mk(size)
            w.setFixedSize(*size)
            w.show()
            for _ in range(4):
                app.processEvents()
            w.grab().save(str(OUT / f"{name}_{size[0]}x{size[1]}.png"))
            w.close()
    apply_dark()                                        # ikinci tema: mavi kopya
    app.setStyleSheet(build_qss())
    for name, mk in (("genel_bakis", lambda s: screen_dashboard(s)), ("inceleme", lambda s: screen_inspect(s, pdf, doc))):
        w = mk((1366, 728))
        w.setFixedSize(1366, 728)
        w.show()
        for _ in range(4):
            app.processEvents()
        w.grab().save(str(OUT / f"{name}_1366x728_koyu.png"))
        w.close()
    print("kaydedildi:", OUT, "| fontlar:", QFontDatabase.families().count(UI) if hasattr(list, "count") else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

""""Çizim masası" bileşenleri (docs/tasarim_sistemi.md §7). Renkler çizim anında geçerli temadan (ui_theme.T) okunur.

Kodlar/parça numaraları yalnız CodeLabel ve CodeDelegate ile çizilir: Qt, yazı tipi özelliklerini (Fira Mono çizgili sıfır)
yalnız QTextLayout yolunda uygular; QLabel/QPainter.drawText bu özelliği yok sayar.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QSizePolicy, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from .ui_theme import T, font_pt, sev_colors

SEV_NAMES = {"KRİTİK": "KRİTİK", "MAJOR": "MAJOR", "MINOR": "MINOR", "VERIFY": "Doğrulanacak", "OK": "Uygun",
             "NA": "Uygulanamaz"}
SEV_SHAPE = {"KRİTİK": "tri", "MAJOR": "sq", "MINOR": "dot", "VERIFY": "dia", "OK": "chk", "NA": "x"}
_ALIASES = {"Hatalı": "KRİTİK", "Doğrulanması gerekiyor": "VERIFY", "Doğrulanacak": "VERIFY", "Uygun": "OK",
            "Uygulanamaz": "NA", "Kapsam dışı": "NA", "İncelenemedi": "NA",
            # kod dönüşümü işlem sütunu
            "Uygula": "OK", "Uygulanabilir": "OK", "Atla": "NA", "Ayar gerekli": "MAJOR", "Sığmadı": "NA",
            "Yazılamaz": "NA"}


def severity_key(status_or_severity: str) -> str:
    """Seviye/durum adı → simge anahtarı (KRİTİK, MAJOR, MINOR, VERIFY, OK, NA)."""
    s = (status_or_severity or "").strip()
    return s if s in SEV_SHAPE else _ALIASES.get(s, "NA")


def _pen(c, w=1.0, style=Qt.SolidLine):
    p = QPen(QColor(c), w)
    p.setStyle(style)
    p.setCapStyle(Qt.FlatCap)
    return p


def sev_symbol(p: QPainter, kind: str, color: str, x: float, y: float, s: float) -> None:
    """Seviye simgesi: ▲ revizyon deltası, ■, ●, kesikli ◇, ✓, ×."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    if kind == "tri":
        path = QPainterPath(QPointF(x + s / 2, y))
        path.lineTo(x + s, y + s * 0.9)
        path.lineTo(x, y + s * 0.9)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "sq":
        p.drawRect(QRectF(x + 1, y + 1, s - 2, s - 2))
    elif kind == "dot":
        p.drawEllipse(QRectF(x + 1, y + 1, s - 2, s - 2))
    else:
        p.setBrush(Qt.NoBrush)
        if kind == "dia":
            p.setPen(_pen(color, 1.4, Qt.DashLine))
            path = QPainterPath(QPointF(x + s / 2, y))
            for px, py in ((x + s, y + s / 2), (x + s / 2, y + s), (x, y + s / 2)):
                path.lineTo(px, py)
            path.closeSubpath()
            p.drawPath(path)
        elif kind == "chk":
            p.setPen(_pen(color, 1.8))
            p.drawPolyline([QPointF(x + 1, y + s * 0.55), QPointF(x + s * 0.4, y + s * 0.9), QPointF(x + s, y + s * 0.15)])
        elif kind == "x":
            p.setPen(_pen(color, 1.6))
            p.drawLine(QPointF(x + 1.5, y + 1.5), QPointF(x + s - 1.5, y + s - 1.5))
            p.drawLine(QPointF(x + s - 1.5, y + 1.5), QPointF(x + 1.5, y + s - 1.5))
    p.restore()


# ------------------------------------------------------------------ kod yazısı
def code_layout(text: str, font: QFont, width: float | None = None):
    """(QTextLayout, doğal genişlik, yükseklik). `width` verilirse sözcük/karakter sınırında satır kaydırır."""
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
        line.setLineWidth(width or 100000.0)
        line.setPosition(QPointF(0, y))
        y += line.height()
    lay.endLayout()
    w = max((lay.lineAt(i).naturalTextWidth() for i in range(lay.lineCount())), default=0.0)
    return lay, w, y


def draw_code(p: QPainter, rect: QRectF, text: str, font: QFont | None = None,
              align=Qt.AlignLeft | Qt.AlignVCenter, color: str | None = None) -> float:
    lay, w, h = code_layout(text, font or font_pt(9.75, mono=True))
    x = rect.left() if align & Qt.AlignLeft else (rect.right() - w if align & Qt.AlignRight else rect.center().x() - w / 2)
    y = rect.top() + (rect.height() - h) / 2 if align & Qt.AlignVCenter else rect.top()
    p.save()
    p.setPen(QColor(color or T["ink"]))
    lay.draw(p, QPointF(x, y))
    p.restore()
    return w


class CodeLabel(QWidget):
    """Parça numarası, kod, malzeme: Fira Mono, çizgili sıfır. Çift tık tümünü seçer, Ctrl+C kopyalar."""

    def __init__(self, text: str = "", pt: float = 9.75, bold: bool = False, color: str | None = None,
                 wrap: bool = False, selectable: bool = True):
        super().__init__()
        self._t, self._f, self._c, self._wrap = text, font_pt(pt, bold, mono=True), color, wrap
        self._sel = False
        self._selectable = selectable
        if selectable:
            self.setFocusPolicy(Qt.ClickFocus)
            self.setCursor(Qt.IBeamCursor)
            self.setToolTip(text)
        sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        sp.setHeightForWidth(wrap)
        self.setSizePolicy(sp)

    def text(self) -> str:
        return self._t

    def setText(self, text: str) -> None:
        self._t = text or ""
        if self._selectable:
            self.setToolTip(self._t)
        self.updateGeometry()
        self.update()

    def setColor(self, color: str | None) -> None:
        self._c = color
        self.update()

    def sizeHint(self) -> QSize:
        _l, w, h = code_layout(self._t or " ", self._f)
        return QSize(math.ceil(w) + 2, math.ceil(h) + 1)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self.sizeHint().height()) if self._wrap else self.sizeHint()

    def hasHeightForWidth(self) -> bool:
        return self._wrap

    def heightForWidth(self, w: int) -> int:
        return math.ceil(code_layout(self._t or " ", self._f, max(10, w))[2]) + 1

    def mouseDoubleClickEvent(self, ev):
        if self._selectable:
            self._sel = True
            self.update()
        super().mouseDoubleClickEvent(ev)

    def focusOutEvent(self, ev):
        self._sel = False
        self.update()
        super().focusOutEvent(ev)

    def keyPressEvent(self, ev):
        from PySide6.QtGui import QKeySequence
        if self._selectable and ev.matches(QKeySequence.Copy):
            QGuiApplication.clipboard().setText(self._t)
            return
        super().keyPressEvent(ev)

    def paintEvent(self, _e):
        p = QPainter(self)
        lay, w, h = code_layout(self._t, self._f, self.width() if self._wrap else None)
        y = max(0.0, (self.height() - h) / 2)
        if self._sel:
            p.fillRect(QRectF(0, y, min(w + 2, self.width()), h), QColor(T["select"]))
        p.setPen(QColor(self._c or T["ink"]))
        lay.draw(p, QPointF(0, y))


class CodeDelegate(QStyledItemDelegate):
    """Tablo/ağaç hücresinde kod yazısı (çizgili sıfır)."""

    def __init__(self, parent=None, pt: float = 9.5):
        super().__init__(parent)
        self.pt = pt

    def paint(self, p, opt, idx):
        self.initStyleOption(opt, idx)
        text, opt.text = opt.text, ""
        style = opt.widget.style() if opt.widget else QGuiApplication.instance().style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, p, opt.widget)
        color = idx.data(Qt.ForegroundRole)
        c = color.color().name() if hasattr(color, "color") else None
        r = QRectF(opt.rect).adjusted(8, 0, -4, 0)
        f = font_pt(self.pt, mono=True)
        shown = self.shown_text(text, f, r.width())
        p.save()
        p.setClipRect(opt.rect)                               # komşu hücreye taşmaz
        draw_code(p, r, shown, f, color=c)
        p.restore()

    @staticmethod
    def shown_text(text: str, f, width: float) -> str:
        """Sığmayan kod/yol soldan kısaltılır (sondaki parça no ve dosya adı görünür); boşluklu düz metin sağdan."""
        from PySide6.QtGui import QFontMetricsF
        _l, w, _h = code_layout(text, f)
        if w <= width:
            return text
        code_like = " " not in text.strip() or "/" in text or "!" in text or "\\" in text
        return QFontMetricsF(f).elidedText(text, Qt.ElideLeft if code_like else Qt.ElideRight, max(10.0, width))

    def helpEvent(self, ev, view, opt, idx):
        """Kısaltılmış hücrede tam metin ipucu olarak gösterilir (hücrenin kendi ipucu yoksa)."""
        from PySide6.QtWidgets import QToolTip
        text = str(idx.data() or "")
        if ev.type() == ev.Type.ToolTip and text and not idx.data(Qt.ToolTipRole):
            f = font_pt(self.pt, mono=True)
            if self.shown_text(text, f, opt.rect.width() - 12) != text:
                QToolTip.showText(ev.globalPos(), text, view)
                return True
        return super().helpEvent(ev, view, opt, idx)

    def sizeHint(self, opt, idx):
        s = super().sizeHint(opt, idx)
        _l, w, _h = code_layout(str(idx.data() or ""), font_pt(self.pt, mono=True))
        return QSize(max(s.width(), math.ceil(w) + 16), s.height())


class BadgeDelegate(QStyledItemDelegate):
    """Hücre metni seviye/durum adı: rozet (simge + metin + renk)."""

    def paint(self, p, opt, idx):
        self.initStyleOption(opt, idx)
        text, opt.text = opt.text, ""
        style = opt.widget.style() if opt.widget else QGuiApplication.instance().style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, p, opt.widget)
        if text:
            paint_badge(p, QRectF(opt.rect).adjusted(6, 0, 0, 0), severity_key(text), text)

    def sizeHint(self, opt, idx):
        s = super().sizeHint(opt, idx)
        return QSize(max(s.width(), badge_width(str(idx.data() or "")) + 12), max(s.height(), 28))


def badge_width(text: str) -> int:
    from PySide6.QtGui import QFontMetrics
    return QFontMetrics(font_pt(8.25, True)).horizontalAdvance(text) + 30


def paint_badge(p: QPainter, area: QRectF, key: str, text: str) -> None:
    c, bg = sev_colors(key)
    w = badge_width(text)
    r = QRectF(area.left(), area.center().y() - 11, min(w, area.width()), 22)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(bg))
    p.drawRoundedRect(r, 3, 3)
    sev_symbol(p, SEV_SHAPE[key], c, r.left() + 8, r.top() + 6, 10)
    p.setPen(QColor(c))
    p.setFont(font_pt(8.25, True))
    p.drawText(QRectF(r.left() + 23, r.top(), r.width() - 23, r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
    p.restore()


class Badge(QWidget):
    """Seviye rozeti: simge + metin + renk (renk körlüğünde de ayırt edilir)."""

    def __init__(self, key: str, text: str | None = None):
        super().__init__()
        self.key = severity_key(key)
        self._text = text or SEV_NAMES[self.key]
        self.setFixedSize(badge_width(self._text), 22)
        self.setAccessibleName(self._text)

    def text(self) -> str:
        return self._text

    def set(self, key: str, text: str | None = None) -> None:
        self.key = severity_key(key)
        self._text = text or SEV_NAMES[self.key]
        self.setFixedSize(badge_width(self._text), 22)
        self.setAccessibleName(self._text)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(badge_width(self._text), 22)

    def paintEvent(self, _e):
        p = QPainter(self)
        paint_badge(p, QRectF(self.rect()), self.key, self._text)


# ------------------------------------------------------------------ zemin ve paftalar
class Board(QWidget):
    """Çizim masası kaplaması: 12 px ızgara, her 5'te belirgin çizgi."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T["board"]))
        for i, x in enumerate(range(0, self.width(), 12)):
            p.setPen(_pen(T["grid_major"] if i % 5 == 0 else T["grid_minor"]))
            p.drawLine(x, 0, x, self.height())
        for i, y in enumerate(range(0, self.height(), 12)):
            p.setPen(_pen(T["grid_major"] if i % 5 == 0 else T["grid_minor"]))
            p.drawLine(0, y, self.width(), y)


class Sheet(QFrame):
    """Beyaz pafta: ince kenar, isteğe bağlı köşe kesim işaretleri, masaya hafif oturan gölge. İçerik `lay`."""

    def __init__(self, marks: bool = False, pad=(18, 16, 18, 16), spacing: int = 12, shadow: bool = True):
        super().__init__()
        self.marks = marks
        self.setObjectName("Sheet")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*pad)
        self.lay.setSpacing(spacing)
        if shadow:
            sh = QGraphicsDropShadowEffect(self)
            sh.setBlurRadius(14)
            sh.setOffset(0, 2)
            sh.setColor(QColor(30, 50, 40, 34))
            self.setGraphicsEffect(sh)

    def paintEvent(self, _e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillRect(r, QColor(T["sheet"]))
        p.setPen(_pen(T["sheet_line"]))
        p.drawRect(r)
        if self.marks:
            p.setPen(_pen(T["ink3"]))
            L, o = 9, 5
            for cx, cy, sx, sy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                                   (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
                p.drawLine(QPointF(cx + sx * o, cy + sy * o), QPointF(cx + sx * (o + L), cy + sy * o))
                p.drawLine(QPointF(cx + sx * o, cy + sy * o), QPointF(cx + sx * o, cy + sy * (o + L)))


class SheetHeader(QWidget):
    def __init__(self, title: str, note: str = "", right: QWidget | None = None):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.lbl_title = QLabel(title)
        self.lbl_title.setFont(font_pt(11.5, True))
        self.lbl_note = QLabel(note)
        self.lbl_note.setFont(font_pt(8.75))
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setVisible(bool(note))
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_note)
        h.addLayout(v, 1)
        if right is not None:
            h.addWidget(right, 0, Qt.AlignTop)
        self._style()

    def _style(self):
        self.lbl_title.setStyleSheet(f"color: {T['ink']}; background: transparent;")
        self.lbl_note.setStyleSheet(f"color: {T['ink3']}; background: transparent;")

    restyle = _style

    def set_note(self, note: str) -> None:
        self.lbl_note.setText(note)
        self.lbl_note.setVisible(bool(note))


# ------------------------------------------------------------------ imza: antet bloğu biçiminde özet
class TitleBlock(QWidget):
    """Ortak çizgili hücreler; sol üstte küçük hücre etiketi, altında değer (Fira Mono), kalın dış çerçeve.

    cells: [(etiket, değer, alt not, seviye anahtarı | None, genişlik payı)]
    """

    def __init__(self, cells: list):
        super().__init__()
        self.cells = list(cells)
        self.setMinimumHeight(86)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_cells(self, cells: list) -> None:
        self.cells = list(cells)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(120 * max(1, len(self.cells)), 86)

    def paintEvent(self, _e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -1.5, -1.5)
        p.fillRect(r, QColor(T["sheet"]))
        total = sum(c[4] for c in self.cells) or 1.0
        x = r.left()
        for i, (label_, value, sub, sev, share) in enumerate(self.cells):
            w = r.width() * share / total
            cell = QRectF(x, r.top(), w, r.height())
            if i:
                p.setPen(_pen(T["frame"], 0.8))
                p.drawLine(cell.topLeft(), cell.bottomLeft())
            p.setPen(QColor(T["ink2"]))
            lf = font_pt(7.25)
            lf.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
            p.setFont(lf)
            p.drawText(cell.adjusted(9, 6, -6, 0), Qt.AlignLeft | Qt.AlignTop, label_)
            vx = 9
            if sev:
                key = severity_key(sev)
                sev_symbol(p, SEV_SHAPE[key], sev_colors(key)[0], cell.left() + 10, cell.top() + 35, 11)
                vx = 27
            draw_code(p, QRectF(cell.left() + vx, cell.top() + 20, w - vx - 6, 40), str(value), font_pt(19, mono=True),
                      color=sev_colors(severity_key(sev))[0] if sev else T["ink"])
            if sub:
                p.setPen(QColor(T["ink3"]))
                p.setFont(font_pt(7.75))
                p.drawText(QRectF(cell.left() + 9, cell.bottom() - 20, w - 12, 16), Qt.AlignLeft | Qt.AlignVCenter, sub)
            x += w
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(T["frame"], 1.6))
        p.drawRect(r)


class ScaleBar(QWidget):
    """Oranlı dağılım çubuğu; üstünde cetvel çentikleri, altında simgeli lejant. parts: [(anahtar, sayı, ad)]"""

    def __init__(self, parts: list):
        super().__init__()
        self.parts = list(parts)
        self.setFixedHeight(58)

    def set_parts(self, parts: list) -> None:
        self.parts = list(parts)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W = self.width() - 2
        tot = sum(v for _k, v, _t in self.parts)
        p.setPen(_pen(T["ink3"]))
        for i in range(51):
            tx = 1 + W * i / 50
            p.drawLine(QPointF(tx, 0), QPointF(tx, 3 if i % 5 else 5))
        if not tot:
            p.fillRect(QRectF(1, 6, W, 14), QColor(T["board"]))
            return
        x = 1.0
        for k, v, _t in self.parts:
            w = W * v / tot
            if w > 0:
                p.fillRect(QRectF(x, 6, max(0.0, w - 2), 14), QColor(sev_colors(severity_key(k))[0]))
            x += w
        lx = 1.0
        for k, v, t in self.parts:
            key = severity_key(k)
            c = sev_colors(key)[0]
            sev_symbol(p, SEV_SHAPE[key], c, lx, 32, 10)
            p.setPen(QColor(T["ink"]))
            p.setFont(font_pt(8.75, True))
            tw = p.fontMetrics().horizontalAdvance(t)
            p.drawText(QRectF(lx + 15, 26, tw + 4, 20), Qt.AlignLeft | Qt.AlignVCenter, t)
            nt = f"{v} (%{round(100 * v / tot)})"
            nw = draw_code(p, QRectF(lx + 21 + tw, 26, 120, 20), nt, font_pt(8.75, mono=True), color=T["ink2"])
            lx += 21 + tw + nw + 22


class DimRow(QWidget):
    """Ölçü çizgisi biçiminde çubuk: iki ucu oklu, değer çizginin sonunda."""

    def __init__(self, text: str, n: int, mx: int, key: str):
        super().__init__()
        self.text_, self.n, self.mx, self.key = text, n, max(1, mx), severity_key(key)
        self.setFixedHeight(40)
        self.setToolTip(f"{text}: {n}")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = sev_colors(self.key)[0]
        sev_symbol(p, SEV_SHAPE[self.key], c, 0, 4, 10)
        p.setPen(QColor(T["ink"]))
        p.setFont(font_pt(9.25))
        p.drawText(QRectF(18, 0, self.width() - 60, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.text_, Qt.ElideRight, self.width() - 60))
        L = max(8.0, (self.width() - 60) * self.n / self.mx)
        y = 29
        p.setPen(_pen(c, 1.2))
        p.drawLine(QPointF(18, y - 5), QPointF(18, y + 5))
        p.drawLine(QPointF(18 + L, y - 5), QPointF(18 + L, y + 5))
        p.drawLine(QPointF(18, y), QPointF(18 + L, y))
        for x0, d in ((18, 1), (18 + L, -1)):
            path = QPainterPath(QPointF(x0, y))
            path.lineTo(x0 + d * 6, y - 2.5)
            path.lineTo(x0 + d * 6, y + 2.5)
            path.closeSubpath()
            p.fillPath(path, QColor(c))
        draw_code(p, QRectF(24 + L, y - 9, 40, 18), str(self.n), font_pt(9, True, mono=True), color=T["ink"])


class DimSteps(QWidget):
    """Adımlar ölçü zinciri gibi; `text()` "✓ 1 A › ● 2 B › ○ 3 C" biçiminde (erişilebilir ad ve testler)."""

    def __init__(self, steps: list, current: int = 0):
        super().__init__()
        self.steps, self.cur = list(steps), current
        self.setFixedHeight(54)
        self.setMinimumWidth(320)
        self.setAccessibleName(self.text())

    def set_current(self, current: int) -> None:
        self.cur = current
        self.setAccessibleName(self.text())
        self.update()

    def text(self) -> str:
        mk = lambda i: "✓" if i < self.cur else ("●" if i == self.cur else "○")  # noqa: E731
        return " › ".join(f"{mk(i)} {i + 1} {t}" for i, t in enumerate(self.steps))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.steps) or 1
        W = self.width() - 2
        y = 34
        for i, t in enumerate(self.steps):
            x0, x1 = 1 + W * i / n, 1 + W * (i + 1) / n
            done, cur = i < self.cur, i == self.cur
            c = sev_colors("OK")[0] if done else (T["primary"] if cur else T["ink3"])
            p.setPen(_pen(c, 1.6 if cur else 1.1))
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
            p.setFont(font_pt(9.25, cur or done))
            label_ = ("✓ " if done else f"{i + 1}  ") + t
            p.drawText(QRectF(x0, y - 30, x1 - x0, 22), Qt.AlignCenter,
                       p.fontMetrics().elidedText(label_, Qt.ElideRight, int(x1 - x0 - 6)))


class FieldCell(QFrame):
    """Antet hücresi: küçük etiket + değer (kodsa CodeLabel, değilse alt satıra geçen metin); değer kopyalanabilir."""

    def __init__(self, label_: str, value: str = "", mono: bool = True, color: str | None = None):
        super().__init__()
        self.setObjectName("Cell")
        self.mono = mono
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 5, 8, 6)
        v.setSpacing(1)
        self.lbl = QLabel(label_)
        lf = font_pt(7.25)
        lf.setLetterSpacing(QFont.AbsoluteSpacing, 0.3)
        self.lbl.setFont(lf)
        if mono:
            self.value_widget = CodeLabel(value, 10, color=color, wrap=True)
        else:
            self.value_widget = QLabel(value)
            self.value_widget.setFont(font_pt(9.75))
            self.value_widget.setWordWrap(True)
            self.value_widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._color = color
        v.addWidget(self.lbl)
        v.addWidget(self.value_widget)
        self.restyle()

    def restyle(self) -> None:
        self.setStyleSheet(f"QFrame#Cell {{ border: 1px solid {T['sheet_line']}; background: {T['sheet']}; }}")
        self.lbl.setStyleSheet(f"color: {T['ink2']}; background: transparent; border: none;")
        if not self.mono:
            self.value_widget.setStyleSheet(f"color: {self._color or T['ink']}; background: transparent; border: none;")

    def set_value(self, value: str, color: str | None = None) -> None:
        self._color = color
        self.value_widget.setText(value or "")
        if self.mono:
            self.value_widget.setColor(color)
        else:
            self.restyle()


def cloud(r: QRectF, bump: float = 7.0) -> QPainterPath:
    """Revizyon bulutu: dikdörtgen çevresinde dışa doğru yaylar (teknik resimde değişiklik işareti)."""
    path = QPainterPath()
    pts = []
    corners = ((r.left(), r.top()), (r.right(), r.top()), (r.right(), r.bottom()), (r.left(), r.bottom()))
    for k in range(4):
        (x0, y0), (x1, y1) = corners[k], corners[(k + 1) % 4]
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(L / (bump * 2)))
        for j in range(n):
            pts.append(((x0 + (x1 - x0) * j / n, y0 + (y1 - y0) * j / n),
                        (x0 + (x1 - x0) * (j + 1) / n, y0 + (y1 - y0) * (j + 1) / n)))
    path.moveTo(*pts[0][0])
    cx, cy = r.center().x(), r.center().y()
    for (ax, ay), (bx, by) in pts:
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = mx - cx, my - cy
        n = math.hypot(dx, dy) or 1.0
        path.quadTo(mx + dx / n * bump * 1.2, my + dy / n * bump * 1.2, bx, by)
    path.closeSubpath()
    return path


class EmptyState(QFrame):
    """Boş durum: kısa başlık, ne yapılacağını söyleyen metin ve tek eylem düğmesi (isteğe bağlı ikinci düğme)."""

    def __init__(self, title: str, text: str, action: str, on_action, secondary: str = "", on_secondary=None):
        super().__init__()
        self.setObjectName("EmptyState")
        from PySide6.QtWidgets import QPushButton
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 20)
        v.setSpacing(8)
        self.lbl_title = QLabel(title)
        self.lbl_title.setFont(font_pt(11.5, True))
        self.lbl_text = QLabel(text)
        self.lbl_text.setFont(font_pt(9.75))
        self.lbl_text.setWordWrap(True)
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_text)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.btn = QPushButton(action)
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(lambda _=False: on_action())
        row.addWidget(self.btn)
        if secondary and on_secondary:
            self.btn2 = QPushButton(secondary)
            self.btn2.setObjectName("Secondary")
            self.btn2.clicked.connect(lambda _=False: on_secondary())
            row.addWidget(self.btn2)
        row.addStretch(1)
        v.addLayout(row)
        self.restyle()

    def restyle(self) -> None:
        self.setStyleSheet(f"QFrame#EmptyState {{ background: {T['sheet']}; border: 1px dashed {T['ink3']}; }}")
        self.lbl_title.setStyleSheet(f"color: {T['ink']}; background: transparent; border: none;")
        self.lbl_text.setStyleSheet(f"color: {T['ink2']}; background: transparent; border: none;")


class RailFrame(QFrame):
    """Sol gezinme şeridi: açık zemin, sağ kenarında cetvel çentikleri (çizim masasının paralel cetveli)."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T["rail"]))
        x = self.width() - 1
        p.setPen(_pen(T["sheet_line"]))
        p.drawLine(x, 0, x, self.height())
        p.setPen(_pen(T["ink3"]))
        for i, y in enumerate(range(8, self.height(), 6)):
            L = 8 if i % 10 == 0 else (5 if i % 5 == 0 else 3)
            p.drawLine(x - L, y, x, y)


class OverflowBar(QWidget):
    """Araç çubuğu: sığmayan düğmeler sondan başlayarak "Diğer" menüsüne geçer; hiçbir düğme metni kesilmez."""

    def __init__(self, spacing: int = 6):
        super().__init__()
        from PySide6.QtWidgets import QMenu, QPushButton
        self.items: list = []
        from PySide6.QtWidgets import QLayout
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(spacing)
        # iç yerleşim çubuğun en küçük boyutunu bütün düğmelerin toplamına sabitlemesin; taşan düğmeler menüye geçer
        self._lay.setSizeConstraint(QLayout.SetNoConstraint)
        self.more = QPushButton("Diğer")
        self.more.setObjectName("Secondary")
        self.more.setToolTip("Sığmayan araçlar")
        self.more.setMenu(QMenu(self.more))
        self.more.hide()
        self._lay.addStretch(1)
        self._lay.addWidget(self.more)

    def add(self, w) -> None:
        self.items.append(w)
        self._lay.insertWidget(len(self.items) - 1, w)
        self._relayout()

    def _full(self) -> int:
        sp = self._lay.spacing()
        return sum(w.sizeHint().width() for w in self.items) + sp * max(0, len(self.items) - 1)

    def sizeHint(self) -> QSize:
        h = max([w.sizeHint().height() for w in self.items] + [self.more.sizeHint().height()])
        return QSize(self._full(), h)

    def minimumSizeHint(self) -> QSize:
        first = self.items[0].sizeHint().width() if self.items else 0
        return QSize(first + self.more.sizeHint().width() + self._lay.spacing(), self.sizeHint().height())

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._relayout()

    def _relayout(self) -> None:
        sp = self._lay.spacing()
        if self._full() <= self.width():
            for w in self.items:
                w.setVisible(True)
            self.more.hide()
            return
        used = self.more.sizeHint().width()
        shown = []
        for w in self.items:
            need = w.sizeHint().width() + sp
            if used + need > self.width():
                break
            shown.append(w)
            used += need
        menu = self.more.menu()
        menu.clear()
        for w in self.items:
            w.setVisible(w in shown)
            if w not in shown:
                act = menu.addAction(w.text() or w.toolTip())
                if w.isCheckable():
                    act.setCheckable(True)
                    act.setChecked(w.isChecked())
                act.triggered.connect(lambda _=False, w=w: w.click())
        self.more.show()


def fade_in(widget, ms: int = 180):
    """Bileşeni ms içinde saydamdan görünüre getirir; bitince efekt kaldırılır. Döndürür: animasyon."""
    from PySide6.QtCore import QEasingCurve, QPropertyAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)

    def _done():
        if widget.graphicsEffect() is eff:
            widget.setGraphicsEffect(None)
    anim.finished.connect(_done)
    anim.start()
    return anim

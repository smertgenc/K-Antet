"""Faz 3 — logo adayları ve karşılaştırma sayfası (açık/koyu zemin, 16–256 px, tek renk).

Konu: teknik resim antedi (başlık bloğu) + denetim/onay. Başka bir markanın işaretinden türetilmemiştir.
  A · Antet köşesi   — paftanın sağ alt köşesindeki antet bloğu; son hücrede onay işareti.
  B · Revizyon deltası — teknik resimde değişikliği gösteren delta üçgeni; içinde onay: "denetlendi".
  C · Antet hücresi K — K harfi bir antet hücresinin içinde, teknik yazı çizgileriyle; köşede kesim işareti.
Kullanım: .venv\\Scripts\\python.exe tools\\maket\\logo_adaylari.py [çıktı klasörü]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "artifacts" / "ui" / "logo"

import pymupdf  # noqa: E402,F401  (pymupdf_fonts yükleyicileri)
import pymupdf_fonts as pf  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

INK_BLUE, CHECK, WHITE, PAPER_INK = "#1E3F8F", "#7EE2A8", "#FFFFFF", "#17212E"


def _pen(c, w, cap=Qt.RoundCap):
    p = QPen(QColor(c), w)
    p.setCapStyle(cap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def _tile(p, s, mono, fg_mono):
    """Renkli: mürekkep mavisi yuvarlatılmış kare. Tek renk: zemin yok, yalnız çizgiler."""
    if not mono:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(INK_BLUE))
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.2, s * 0.2)
    return (fg_mono, fg_mono) if mono else (WHITE, CHECK)


def logo_a(p: QPainter, s: float, mono=False, fg_mono=PAPER_INK):
    line, chk = _tile(p, s, mono, fg_mono)
    lw = max(1.0, s * 0.07)
    p.setBrush(Qt.NoBrush)
    small = s < 30
    # paftanın sağ alt köşesi (dış çerçeve iki kenarı)
    p.setPen(_pen(line, lw, Qt.SquareCap))
    m = s * 0.2
    p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))
    p.drawLine(QPointF(s - m, m), QPointF(s - m, s - m))
    # antet bloğu
    tb = QRectF(s * 0.34, s * 0.5, s * 0.46, s * 0.3)
    p.drawRect(tb)
    if not small:
        p.setPen(_pen(line, lw * 0.7, Qt.SquareCap))
        p.drawLine(QPointF(tb.left(), tb.center().y()), QPointF(tb.center().x(), tb.center().y()))
        p.drawLine(QPointF(tb.center().x(), tb.top()), QPointF(tb.center().x(), tb.bottom()))
    # onay: antedin üstünden yükselir
    p.setPen(_pen(chk, lw * 1.25))
    p.drawPolyline([QPointF(s * 0.2, s * 0.36), QPointF(s * 0.33, s * 0.47), QPointF(s * 0.6, s * 0.18)])


def logo_b(p: QPainter, s: float, mono=False, fg_mono=PAPER_INK):
    line, chk = _tile(p, s, mono, fg_mono)
    lw = max(1.0, s * 0.075)
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(line, lw))
    tri = QPainterPath(QPointF(s * 0.5, s * 0.16))
    tri.lineTo(s * 0.84, s * 0.78)
    tri.lineTo(s * 0.16, s * 0.78)
    tri.closeSubpath()
    p.drawPath(tri)
    p.setPen(_pen(chk, lw * 1.15))
    p.drawPolyline([QPointF(s * 0.36, s * 0.56), QPointF(s * 0.46, s * 0.65), QPointF(s * 0.64, s * 0.43)])


def logo_c(p: QPainter, s: float, mono=False, fg_mono=PAPER_INK):
    line, chk = _tile(p, s, mono, fg_mono)
    lw = max(1.0, s * 0.08)
    p.setBrush(Qt.NoBrush)
    # antet hücresi: alt çizgi ve sağ kenar (hücre sınırı)
    p.setPen(_pen(line, lw * 0.6, Qt.SquareCap))
    if s >= 30:
        p.drawLine(QPointF(s * 0.16, s * 0.8), QPointF(s * 0.84, s * 0.8))
        p.drawLine(QPointF(s * 0.84, s * 0.2), QPointF(s * 0.84, s * 0.8))
    # K: teknik yazı (eşit kalınlık); alt bacak aşağı inip onay işaretine dönüşür
    p.setPen(_pen(line, lw, Qt.SquareCap))
    x0, top, bot, mid = s * 0.28, s * 0.24, s * 0.72, s * 0.5
    p.drawLine(QPointF(x0, top), QPointF(x0, bot))
    p.drawLine(QPointF(x0 + lw * 0.4, mid), QPointF(s * 0.58, top))
    p.setPen(_pen(chk, lw * 1.05))
    p.drawPolyline([QPointF(x0 + lw * 0.4, mid), QPointF(s * 0.48, s * 0.7), QPointF(s * 0.76, s * 0.3)])
    # kesim işareti (sol üst, karonun içinde)
    if s >= 30:
        p.setPen(_pen(line, lw * 0.5, Qt.SquareCap))
        p.drawLine(QPointF(s * 0.14, s * 0.14), QPointF(s * 0.22, s * 0.14))
        p.drawLine(QPointF(s * 0.14, s * 0.14), QPointF(s * 0.14, s * 0.22))


CANDS = [("A", "Antet köşesi", logo_a), ("B", "Revizyon deltası", logo_b), ("C", "Antet hücresi K", logo_c)]
SIZES = (16, 24, 32, 48, 256)


def render(fn, s, mono=False, fg_mono=PAPER_INK) -> QImage:
    img = QImage(s * 2, s * 2, QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(1)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    fn(p, s, mono, fg_mono)
    p.end()
    # gerçek boyuta indir (16 px'te nasıl göründüğü ölçülsün)
    return img.scaled(s, s, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    for k in ("figo", "figbo"):
        QFontDatabase.addApplicationFontFromData(pf.fontdescriptors[k]["loader"]())
    OUT.mkdir(parents=True, exist_ok=True)
    W, rowh = 1500, 330
    sheet = QImage(W, 70 + rowh * len(CANDS), QImage.Format_RGB32)
    sheet.fill(QColor("#FFFFFF"))
    p = QPainter(sheet)
    p.setRenderHint(QPainter.Antialiasing)
    tf = QFont("FiraGO")
    tf.setPixelSize(20)
    tf.setBold(True)
    p.setFont(tf)
    p.setPen(QColor(PAPER_INK))
    p.drawText(24, 40, "K-Antet logo adayları — açık zemin · koyu zemin · tek renk (gerçek piksel boyutlarında)")
    small = QFont("FiraGO")
    small.setPixelSize(13)
    for i, (key, name, fn) in enumerate(CANDS):
        y0 = 70 + i * rowh
        p.setFont(tf)
        p.setPen(QColor(PAPER_INK))
        p.drawText(24, y0 + 28, f"{key} · {name}")
        # büyük önizleme
        p.drawImage(QPointF(24, y0 + 44), render(fn, 256))
        # açık zemin
        x = 310
        p.fillRect(QRectF(x - 10, y0 + 44, 380, 120), QColor("#E3EAE4"))
        p.fillRect(QRectF(x - 10, y0 + 174, 380, 120), QColor("#0F2A44"))
        for s in SIZES[:-1]:
            p.drawImage(QPointF(x, y0 + 104 - s / 2), render(fn, s))
            p.drawImage(QPointF(x, y0 + 234 - s / 2), render(fn, s))
            p.setFont(small)
            p.setPen(QColor("#4A5563"))
            p.drawText(QPointF(x, y0 + 160), f"{s}")
            x += max(s, 24) + 40
        # tek renk
        x = 720
        p.fillRect(QRectF(x - 10, y0 + 44, 250, 250), QColor("#FFFFFF"))
        p.setPen(QColor("#CAD2CD"))
        p.drawRect(QRectF(x - 10, y0 + 44, 250, 250))
        p.drawImage(QPointF(x + 20, y0 + 60), render(fn, 128, True))
        for j, s in enumerate((16, 24, 32, 48)):
            p.drawImage(QPointF(x + 20 + j * 52, y0 + 240 - s / 2), render(fn, s, True))
        p.setFont(small)
        p.setPen(QColor("#4A5563"))
        p.drawText(QPointF(x - 6, y0 + 312), "tek renk (belge, faks, kabartma)")
        # uygulama içinde: kenar çubuğu ve görev çubuğu bağlamı
        x = 1000
        p.fillRect(QRectF(x, y0 + 44, 470, 120), QColor("#F6F8F6"))
        p.drawImage(QPointF(x + 16, y0 + 78), render(fn, 40))
        bf = QFont("FiraGO")
        bf.setPixelSize(20)
        bf.setBold(True)
        p.setFont(bf)
        p.setPen(QColor(PAPER_INK))
        p.drawText(QPointF(x + 68, y0 + 100), "K-Antet")
        p.setFont(small)
        p.setPen(QColor("#7A848F"))
        p.drawText(QPointF(x + 68, y0 + 118), "Antet denetimi")
        p.fillRect(QRectF(x, y0 + 174, 470, 48), QColor("#1F1F1F"))      # görev çubuğu benzeri
        for j in range(5):
            p.fillRect(QRectF(x + 20 + j * 44, y0 + 186, 24, 24), QColor("#3A3A3A"))
        p.drawImage(QPointF(x + 20 + 5 * 44, y0 + 186), render(fn, 24))
        p.setPen(QColor("#4A5563"))
        p.drawText(QPointF(x, y0 + 240), "görev çubuğunda 24 px")
    p.end()
    sheet.save(str(OUT / "logo_karsilastirma.png"))
    for key, _n, fn in CANDS:
        render(fn, 256).save(str(OUT / f"aday_{key}_256.png"))
    print("kaydedildi:", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

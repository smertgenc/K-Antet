"""PySide6 masaüstü arayüzü (Türkçe) — yan menülü, kart tabanlı tasarım."""
from __future__ import annotations

import os
import re
import sys
import threading
import traceback
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import Qt, QObject, QThread, Signal, QRectF, QPointF, QSettings, QUrl, QTimer, QSize
from PySide6.QtGui import (QAction, QColor, QBrush, QPen, QPixmap, QImage, QPainter, QKeySequence, QDesktopServices,
                           QFont, QFontMetrics, QIcon, QGuiApplication)
from PySide6.QtWidgets import (QProgressDialog, QStyledItemDelegate, QApplication, QMainWindow, QWidget, QSplitter, QTreeWidget, QTreeWidgetItem, QTabWidget,
                               QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QComboBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QGraphicsView,
                               QGraphicsScene, QGraphicsPixmapItem, QGraphicsRectItem, QFileDialog, QMessageBox,
                               QProgressBar, QTextBrowser, QCheckBox, QListWidget, QListWidgetItem, QDialog,
                               QDialogButtonBox, QSpinBox, QStatusBar, QScrollArea, QInputDialog, QSizePolicy, QFrame,
                               QStackedWidget, QMenu)

from PySide6.QtWidgets import QAbstractScrollArea

from . import APP_NAME, APP_VERSION, config
from .audit import Auditor, AuditRun
from .catalog import load_catalog
from .editor import Draft, Edit, write_corrected, preview, suggested_filename
from .model import (ST_ERROR, ST_VERIFY, SEV_KRITIK, SEV_MAJOR, SEV_MINOR, ED_OK, ED_PROTECTED, ED_MANUAL, ED_SOURCE,
                    RES_OK, RES_FAIL, RES_VERIFY, RES_UNREAD, RES_OUT)
from .pageanalysis import PageAnalysis, crop_page_png
from .refstore import RefStore
from .report import (build_report, export_xlsx, export_pdf, check_totals, T1_HEADERS, T2_HEADERS, T3_HEADERS,
                     T4_HEADERS, T5_HEADERS, T1_TITLE, T2_TITLE, T3_TITLE, T4_TITLE, T5_TITLE, summary_lines)
from .textnorm import fold
from .gui_kod import ConvPageMixin, CONV_RUN_LABEL
from .titleblock import FIELD_DEFS
from .ui_bilesen import (BadgeDelegate, Board, CodeDelegate, CodeLabel, DimRow, EmptyState, FieldCell, OverflowBar,
                         RailFrame, ScaleBar, Sheet, SheetHeader, TitleBlock, cloud, severity_key)
from .ui_theme import PAPER_SEV
from .ui_theme import (themed, T, font_pt, QSS, SEV, SERIF, SANS, TITLE, TEXT, TEXT_SOFT, MUTED, MUTED_2, EYEBROW, PRIMARY, CARD_LINE,
                       SIDEBAR_MUTED, SIDEBAR_TEXT, WS_TILE, STATUS_DOT, AVATAR_BG, TILE_BG, CHIP_BG, INPUT_LINE,
                       BAR_DARK, BAR_MID, BAR_LIGHT, font, label, button, chip, status_chip, Card, card_header,
                       divider, KpiCard, DonutChart, StackedBar, ClickableFrame, Emblem, icon, icon_pixmap,
                       logo_pixmap, apply_theme)

class _SevMap:
    """Durum/seviye → geçerli temanın rengi (0: yazı, 1: zemin). Sözlük gibi kullanılır; tema değişince yeni renk."""
    _KEYS = {SEV_KRITIK: "KRİTİK", SEV_MAJOR: "MAJOR", SEV_MINOR: "MINOR", ST_VERIFY: "VERIFY", RES_OK: "OK",
             RES_FAIL: "KRİTİK", RES_UNREAD: "NA", RES_OUT: "NA"}

    def __init__(self, i: int):
        self.i = i

    def get(self, k, default=None):
        from .ui_theme import sev_colors
        key = self._KEYS.get(k)
        return sev_colors(key)[self.i] if key else default

    def __getitem__(self, k):
        if k not in self._KEYS:
            raise KeyError(k)
        return self.get(k)

    def __contains__(self, k):
        return k in self._KEYS


COL, BG_COL = _SevMap(0), _SevMap(1)

PAGES = {"dash": "Genel bakış", "inspect": "Çizim inceleme", "fix": "Düzeltme taslağı", "reports": "Raporlar",
         "conv": "Kod dönüşümü",
         "refs": "Referans talimatlar", "rules": "Kural kapsamı", "help": "Kullanım rehberi"}

REP_EMPTY = "Henüz denetim yapılmadı. Genel bakış sayfasından bir klasör veya PDF seçin; tablolar burada dolar."
REP_TAB_NAMES = {"t1": "Tablo 1 · Genel", "t2": "Tablo 2 · Hatalar", "t3": "Tablo 3 · Boş alanlar", "t4": "Tablo 4 · Sığma",
                 "t5": "Tablo 5 · Taşma"}
REP_HELP = {
    "sum": "Sonuç değerlendirmesi: kaç PDF incelendi, kaç kesin hata bulundu, en sık hatalar ve düzeltme önceliği.",
    "t1": "Tablo 1 — her PDF için bir satır: sonuç (Uygun / Hatalı / Doğrulanması gerekiyor) ve kesin hata sayısı.",
    "t2": "Tablo 2 — her kesin hata bir satırdır. Bir satıra çift tıklayınca hatanın yeri çizimde açılır.",
    "t3": "Tablo 3 — antette boş bırakılmış alanlar ve boşluğun izinli olup olmadığı.",
    "t4": "Tablo 4 — antet hücrelerinde yazının taşması, kesilmesi, çakışması ve yazı boyutu.",
    "t5": "Tablo 5 — çizim alanı taşmaları: sayfa, çerçeve ve ayrılmış bölgeler (antet, BOM, revizyon bloğu). "
          "Her sayfa en az bir satırla yer alır; taşma yoksa \"Taşma yok\" yazar.",
    "ver": "Kesin hata sayılmayan, elle doğrulanması gereken kayıtlar (ör. düşük güvenli OCR). Hata sayısına katılmaz.",
}

HELP_STEPS = [
    ("1", "Çizimleri seçin",
     "Genel bakış sayfasında Klasör seç veya PDF seç düğmesine basın ya da klasörü pencereye sürükleyin. Alt "
     "klasörler, ZIP paketleri ve PDF portföyleri de taranır. Tarama bitince kaç PDF'in uygun, kaçının hatalı olduğu "
     "görünür; bir satıra tıklamak o çizimi açar."),
    ("2", "Hataları inceleyin",
     "Çizim inceleme sayfasında sağdaki Bulgular listesinden bir satıra tıklayın: çizim açılır, ilgili hücre "
     "çerçevelenir ve yakınlaşır. Düz çerçeve kesin hatadır; mor kesikli çerçeve elle doğrulanması gereken kayıttır ve "
     "hata sayısına katılmaz. Dayanağı aç ile ilgili talimat sayfası açılır."),
    ("3", "Taşmayı görün",
     "Çizim alanındaki taşmaları görmek için Taşma katmanı düğmesine basın: çerçeve iç sınırı, antet, BOM ve revizyon "
     "bloğu ile taşan kısımlar renkli gösterilir. Taşma bulguları çizimin kendisine aittir; düzeltmesi CAD'de yapılır "
     "(Kaynak çizim gerekli). Çerçeve yanlış bulunduysa Elle alan seç ile düzeltin."),
    ("4", "Antedi düzeltin ve onaylayın",
     "Düzeltme sekmesinde bir alan seçin veya çizimde hücreye tıklayın. Yeni değeri yazın ya da Öneriyi kullan'a basın; "
     "önce/sonra görünümü kendiliğinden hazırlanır. Sonra Değişikliği onayla düğmesine (veya Enter'a) basın; "
     "değişiklik Taslak listesine eklenir ve ortadaki ana çizimde yeşil kesikli çerçeveyle hemen görünür."),
    ("5", "Yeni PDF'i oluşturun",
     "Düzeltilmiş PDF oluştur'a basın ve kaynaktan farklı bir klasör seçin. Onaylamadığınız bir değer varsa önce "
     "sorulur. Yeni PDF yeniden açılıp doğrulanır ve yeniden denetlenir; kaynak dosya hiç değişmez."),
    ("6", "Raporları okuyun ve indirin",
     "Raporlar sayfasının üstünde kısa özet (kaç PDF, kaç hata) görünür. Sekmeler: Tablo 1 genel durum, Tablo 2 "
     "hatalar (çift tıklayınca hatanın yeri açılır), Tablo 3 boş alanlar, Tablo 4 sığma, Tablo 5 taşma. Excel veya PDF "
     "düğmesi bütün tabloları indirir."),
    ("7", "Kod dönüşümü (Excel ile toplu)",
     "Kod dönüşümü sayfasında adımları sırayla izleyin: Excel yükle → sütunları eşle → Doğrula ve önizle → İşlem "
     "sütununda Uygula/Atla seç → Seçili satırları uygula. Şablon indir ile hazır Excel alabilirsiniz. Çıktı ayrı bir "
     "Kod_Donusumu klasörüne yazılır; sonuç sekmesinden raporu ve Excel kopyasını alın."),
    ("8", "Hücre bulunamazsa",
     "Çizim inceleme sayfasında Elle alan seç'e basın, çizim üzerinde dikdörtgen çizin ve alanı seçin; o bölge yeniden "
     "incelenir. Sağ üst revizyon bloğu da bu yolla ayrıca seçilip düzenlenebilir."),
]

HELP_NOTES = [
    "Uygulama tamamen bu bilgisayarda çalışır; çizimler ve Excel dosyaları dışarı gönderilmez.",
    "Kaynak PDF ve Excel dosyalarına hiç yazılmaz; her çıktı ayrı klasöre gider ve yazıldıktan sonra doğrulanır.",
    "Düşük güvenli OCR okuması tek başına kesin hata üretmez; “Doğrulanması gerekiyor” olarak gösterilir.",
    "Büyük çizimlerde önce/sonra önizlemesi birkaç saniye sürebilir; bu sırada uygulama kullanılmaya devam eder.",
    "İlk çizen, kontrol ve onay kayıtları korunur; boş bir ilk kayıt yalnız doğrulanmış kaynakla tamamlanabilir.",
    "Antet açısından uygun bulunan PDF; SAP BOM, 3B model veya LS129 gibi harici kontrollerin yapıldığı anlamına gelmez.",
]

SHORTCUTS = [("Ctrl+O", "Klasör seç"), ("Ctrl+Shift+O", "PDF/dosya seç"), ("Ctrl+S", "Düzeltilmiş PDF oluştur"),
             ("F8", "Sonraki bulgu"), ("Shift+F8", "Önceki bulgu"), ("Ctrl+0", "Çizimi sayfaya sığdır"),
             ("Ctrl+=", "Yakınlaştır"), ("Ctrl+-", "Uzaklaştır"), ("Esc", "Süren işlemi iptal et"),
             ("F1", "Kullanım rehberi")]


def _item(text, fg=None, bg=None, bold=False, data=None):
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    if fg:
        it.setForeground(QBrush(QColor(fg)))
    if bg:
        it.setBackground(QBrush(QColor(bg)))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def _png_pixmap(png: bytes) -> QPixmap:
    pm = QPixmap()
    pm.loadFromData(png, "PNG")
    return pm


def open_res(res) -> fitz.Document:
    if res.data is not None:
        return fitz.open(stream=res.data, filetype="pdf")
    return fitz.open(res.source_path)


# ---------------------------------------------------------------- iş parçacıkları

def _fit_to_width(body: QWidget, keep=()) -> None:
    """Dar panelde yatay taşmayı önler: etiketler satır kaydırır, düğme ve onay kutuları gerekirse daralır."""
    for lbl in body.findChildren(QLabel):
        if lbl in keep:
            continue
        lbl.setWordWrap(True)
        lbl.setMinimumWidth(min(lbl.minimumWidth() or 40, 40))
    for b in body.findChildren(QPushButton) + body.findChildren(QCheckBox):
        b.setMinimumWidth(min(b.minimumSizeHint().width(), 90))


class _TopLevel(QStyledItemDelegate):
    """Ağaçta yalnız üst düzey (belge) satırlarını verilen çiziciyle çizer; alt satırlar düz metin."""

    def __init__(self, inner, parent=None):
        super().__init__(parent)
        self.inner = inner

    def paint(self, p, opt, idx):
        (self.inner if not idx.parent().isValid() else super()).paint(p, opt, idx)

    def sizeHint(self, opt, idx):
        return (self.inner if not idx.parent().isValid() else super()).sizeHint(opt, idx)


class _PreviewSignals(QObject):
    done = Signal(int, str, object, str)


class AuditWorker(QObject):
    progress = Signal(dict)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, auditor, paths, ref_hashes, output_dirs, label="Kaynak"):
        super().__init__()
        self.auditor, self.paths, self.ref_hashes, self.output_dirs, self.label = auditor, paths, ref_hashes, output_dirs, label
        self.cancelled = False

    def run(self):
        try:
            run = self.auditor.audit_paths(self.paths, self.ref_hashes, self.output_dirs,
                                           cancel=lambda: self.cancelled, progress=self.progress.emit, label=self.label)
            self.done.emit(run)
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


class WriteWorker(QObject):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, res, edits, out_dir, auditor, new_filename):
        super().__init__()
        self.res, self.edits, self.out_dir, self.auditor, self.new_filename = res, edits, out_dir, auditor, new_filename
        self.cancelled = False

    def run(self):
        try:
            wr = write_corrected(self.res, self.edits, self.out_dir, auditor=self.auditor,
                                 new_filename=self.new_filename, cancel=lambda: self.cancelled)
            self.done.emit(wr)
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


# ---------------------------------------------------------------- çizim görünümü

class PageView(QGraphicsView):
    clicked = Signal(float, float)
    region = Signal(tuple)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QFrame.NoFrame)
        self.setBackgroundBrush(QBrush(QColor(T["board"])))
        self.dpi = 150
        self.scale_pt = self.dpi / 72.0
        self.pix_item = None
        self.zoom_anim = None
        self.marks: list = []
        self.manual = False
        self._start = None
        self._band = None
        self.setAccessibleName("Çizim görünümü")
        self._auto_fit = True                    # kullanıcı yakınlaştırana kadar sayfa görünüme sığdırılır

    def show_page(self, doc: fitz.Document, pno: int):
        self.scene().clear()
        self.marks = []
        self.overlay = []
        page = doc[pno - 1]
        pix = page.get_pixmap(dpi=self.dpi, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        self.pix_item = QGraphicsPixmapItem(QPixmap.fromImage(img))
        self.scene().addItem(self.pix_item)
        self.scene().setSceneRect(QRectF(0, 0, pix.width, pix.height))
        self.fit()

    def set_page_image(self, img: QImage):
        """Sayfa resmini yakınlaştırmayı ve işaretleri bozmadan değiştirir (taslak görünümü)."""
        if self.pix_item is None:
            return
        self.pix_item.setPixmap(QPixmap.fromImage(img))

    def show_message(self, text: str):
        self.scene().clear()
        self.marks = []
        self.pix_item = None
        t = self.scene().addText(text)
        t.setFont(font_pt(11.25))
        t.setDefaultTextColor(QColor(T["ink2"]))
        self.scene().setSceneRect(t.boundingRect().adjusted(-40, -40, 40, 40))
        self.resetTransform()

    def fit(self):
        self._auto_fit = True
        if self.pix_item:
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def scale(self, sx, sy):                     # yakınlaştır/uzaklaştır, tekerlek: kullanıcı ölçeği
        self._auto_fit = False
        super().scale(sx, sy)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._auto_fit and self.pix_item:
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def showEvent(self, ev):
        super().showEvent(ev)
        if self._auto_fit and self.pix_item:
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def clear_marks(self):
        for m in self.marks:
            self.scene().removeItem(m)
        self.marks = []

    def mark(self, rect, color="#B91C1C", dashed=False, width=3, zoom=True, number=None, style="rect"):
        """Çizim üzerinde işaret. style="cloud": revizyon bulutu (+ numaralı delta); "rect": ince dikdörtgen."""
        if not rect:
            return
        if style == "cloud":
            self._cloud_mark(rect, color, dashed, number)
            if zoom:
                self.zoom_to(rect)
            return
        s = self.scale_pt
        r = QRectF(rect[0] * s - 4, rect[1] * s - 4, (rect[2] - rect[0]) * s + 8, (rect[3] - rect[1]) * s + 8)
        pen = QPen(QColor(color), width)
        if dashed:
            pen.setStyle(Qt.DashLine)
        item = QGraphicsRectItem(r)
        item.setPen(pen)
        item.setBrush(QBrush(QColor(0, 0, 0, 0)))
        self.scene().addItem(item)
        self.marks.append(item)
        if zoom:
            mx, my = max(r.width() * 0.5, 120), max(r.height() * 2.0, 90)
            area = r.adjusted(-mx, -my, mx, my)
            self._auto_fit = False
            self.fitInView(area, Qt.KeepAspectRatio)

    def _cloud_mark(self, rect, color, dashed, number):
        from PySide6.QtGui import QPolygonF
        from PySide6.QtWidgets import QGraphicsPathItem, QGraphicsPolygonItem, QGraphicsSimpleTextItem
        s = self.scale_pt
        r = QRectF(rect[0] * s - 6, rect[1] * s - 6, (rect[2] - rect[0]) * s + 12, (rect[3] - rect[1]) * s + 12)
        pen = QPen(QColor(color), 2)
        pen.setCosmetic(True)
        if dashed:
            pen.setStyle(Qt.DashLine)
        item = QGraphicsPathItem(cloud(r, bump=9.0))
        item.setPen(pen)
        item.setData(0, "bulut")
        self.scene().addItem(item)
        self.marks.append(item)
        if number is not None:
            cx, top = r.right() - 4, r.top() - 8
            tri = QGraphicsPolygonItem(QPolygonF([QPointF(cx, top - 26), QPointF(cx + 15, top), QPointF(cx - 15, top)]))
            tp = QPen(QColor(color), 1.6)
            tp.setCosmetic(True)
            tri.setPen(tp)
            tri.setBrush(QBrush(QColor("#FFFFFF")))
            txt = QGraphicsSimpleTextItem(str(number))
            f = font_pt(9, True, mono=True)
            f.setPixelSize(14)
            txt.setFont(f)
            txt.setBrush(QBrush(QColor(color)))
            br = txt.boundingRect()
            txt.setPos(cx - br.width() / 2, top - 4 - br.height())
            for it in (tri, txt):
                self.scene().addItem(it)
                self.marks.append(it)

    def zoom_to(self, rect):
        """Bulgu hücresine yakınlaş (sayfa bağlamı kalsın diye çevresiyle)."""
        s = self.scale_pt
        r = QRectF(rect[0] * s, rect[1] * s, (rect[2] - rect[0]) * s, (rect[3] - rect[1]) * s)
        mx, my = max(r.width() * 0.5, 120), max(r.height() * 2.0, 90)
        self._auto_fit = False
        if self.zoom_anim is not None:
            self.zoom_anim.stop()
            self.zoom_anim = None
        t0, c0 = self.transform(), self.mapToScene(self.viewport().rect().center())
        target = r.adjusted(-mx, -my, mx, my)
        self.fitInView(target, Qt.KeepAspectRatio)
        if not config.animations_enabled():
            return
        t1, c1 = self.transform(), target.center()
        from PySide6.QtCore import QEasingCurve, QVariantAnimation
        from PySide6.QtGui import QTransform
        k0, k1 = t0.m11(), t1.m11()
        self.setTransform(t0)
        self.centerOn(c0)
        anim = QVariantAnimation(self)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def step(f):
            f = float(f)
            k = k0 * (k1 / k0) ** f if k0 > 0 and k1 > 0 else k1      # ölçekte geometrik ara değer
            self.setTransform(QTransform.fromScale(k, k))
            self.centerOn(c0 + (c1 - c0) * f)

        def done():
            self.setTransform(t1)
            self.centerOn(c1)
        anim.valueChanged.connect(step)
        anim.finished.connect(done)
        self.zoom_anim = anim
        anim.start()

    def fit_width(self):
        """Sayfa genişliği görünüme sığar (dikeyde kaydırılır)."""
        if not self.pix_item:
            return
        from PySide6.QtGui import QTransform
        sr = self.scene().sceneRect()
        k = self.viewport().width() / sr.width()
        self._auto_fit = False
        if self.zoom_anim is not None:                         # süren yakınlaşma yeni kipi ezmesin
            self.zoom_anim.stop()
            self.zoom_anim = None
        self.setTransform(QTransform.fromScale(k, k))
        self.centerOn(sr.center().x(), sr.top())

    def zoom_100(self):
        """%100: çizim kâğıttaki gerçek boyutunda (96 dpi ekranda 1:1)."""
        from PySide6.QtGui import QTransform
        self._auto_fit = False
        if self.zoom_anim is not None:
            self.zoom_anim.stop()
            self.zoom_anim = None
        self.setTransform(QTransform.fromScale(96 / self.dpi, 96 / self.dpi))

    def wheelEvent(self, ev):
        f = 1.2 if ev.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)

    def clear_overlay(self):
        for it in getattr(self, "overlay", []):
            if it.scene() is self.scene():
                self.scene().removeItem(it)
        self.overlay = []

    def _ov_label(self, text, x, y, fg, bg):
        t = self.scene().addText("")
        t.setHtml(f"<span style='background:{bg}; color:{fg}; font-family:{SANS}; font-size:8.25pt; "
                  f"font-weight:600'>&nbsp;{text}&nbsp;</span>")
        t.setPos(x, y - 20)
        t.setZValue(30)
        self.overlay.append(t)

    def show_overlay(self, pr):
        """Taşma katmanı: çerçeve iç sınırı, ayrılmış bölgeler, taşan kısımlar (renk + desen + metin)."""
        self.clear_overlay()
        if pr is None:
            return
        s = self.scale_pt

        def rect_item(r, pen, brush, z):
            it = QGraphicsRectItem(QRectF(r[0] * s, r[1] * s, (r[2] - r[0]) * s, (r[3] - r[1]) * s))
            it.setPen(pen)
            it.setBrush(brush)
            it.setZValue(z)
            self.scene().addItem(it)
            self.overlay.append(it)
            return it

        if getattr(pr, "frame", None):
            pen = QPen(QColor("#214ED0"), 2.5, Qt.DashLine)
            rect_item(pr.frame, pen, QBrush(Qt.NoBrush), 20)
            self._ov_label("Çerçeve iç sınırı", pr.frame[0] * s + 6, pr.frame[1] * s + 22, "#FFFFFF", "#214ED0")
        for name, r in getattr(pr, "regions", []) or []:
            br = QBrush(QColor(71, 84, 103, 70), Qt.BDiagPattern)
            rect_item(r, QPen(QColor("#475467"), 1.5), br, 21)
            self._ov_label(f"Ayrılmış: {name}", r[0] * s + 4, r[1] * s, "#FFFFFF", "#475467")
        for ev in getattr(pr, "overflow", []) or []:
            verify = ev.status == ST_VERIFY
            col = QColor("#6941C6" if verify else "#B42318")
            pen = QPen(col, 2.5, Qt.DashLine if verify else Qt.SolidLine)
            fill = QColor(col)
            fill.setAlpha(110)
            for part in (ev.parts or [ev.rect]):
                rect_item(part, pen, QBrush(fill, Qt.DiagCrossPattern), 25)
            amt = f" · {ev.amount_mm:.1f} mm".replace(".", ",") if ev.amount_mm else ""
            lab = f"{', '.join(ev.types)}{amt} — {'Doğrulanması gerekiyor' if verify else ev.severity}"
            self._ov_label(lab, ev.rect[0] * s, ev.rect[1] * s, "#FFFFFF", col.name())

    def set_manual(self, on: bool):
        self.manual = on
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)

    def mousePressEvent(self, ev):
        p = self.mapToScene(ev.position().toPoint())
        if self.manual and ev.button() == Qt.LeftButton:
            self._start = p
            self._band = QGraphicsRectItem(QRectF(p, p))
            self._band.setPen(QPen(QColor("#0EA5E9"), 2, Qt.DashLine))
            self.scene().addItem(self._band)
            return
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(p.x() / self.scale_pt, p.y() / self.scale_pt)
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self.manual and self._band is not None:
            p = self.mapToScene(ev.position().toPoint())
            self._band.setRect(QRectF(self._start, p).normalized())
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self.manual and self._band is not None:
            r = self._band.rect()
            self.scene().removeItem(self._band)
            self._band = None
            s = self.scale_pt
            if r.width() > 6 and r.height() > 6:
                self.region.emit((r.left() / s, r.top() / s, r.right() / s, r.bottom() / s))
            return
        super().mouseReleaseEvent(ev)


class RefViewer(QDialog):
    def __init__(self, parent, path: str, page: int = 1, title: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Referans talimat — {title or Path(path).name}")
        self.resize(900, 1000)
        self.doc = fitz.open(path)
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.spin = QSpinBox()
        self.spin.setRange(1, self.doc.page_count)
        self.spin.setValue(max(1, min(page, self.doc.page_count)))
        self.spin.setPrefix("Sayfa ")
        self.spin.setSuffix(f" / {self.doc.page_count}")
        bar.addWidget(self.spin)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.view = PageView()
        lay.addWidget(self.view)
        self.spin.valueChanged.connect(lambda v: self.view.show_page(self.doc, v))
        self.view.show_page(self.doc, self.spin.value())

    def closeEvent(self, ev):
        self.doc.close()
        super().closeEvent(ev)


# ---------------------------------------------------------------- ana pencere

RAIL_WIDE, RAIL_NARROW = 212, 64            # kenar şeridi: metinli / simge kipi (<1500 px)


class NavButton(QPushButton):
    """Yan menü öğesi: ikon, metin ve isteğe bağlı sayı rozeti."""

    def __init__(self, text: str, kind: str):
        super().__init__()
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(38)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self._kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(11)
        self.ic = QLabel()
        self.tx = QLabel(text)
        self.badge = QLabel("")
        self.badge.setObjectName("NavBadge")
        self.badge.hide()
        for w in (self.ic, self.tx, self.badge):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.ic)
        lay.addWidget(self.tx, 1)
        lay.addWidget(self.badge)
        self.toggled.connect(self._style)
        self._style(False)

    def _style(self, on: bool):
        from .ui_theme import T as _T
        self.ic.setPixmap(icon_pixmap(self._kind, _T["select_text"] if on else _T["ink2"], 18, 1.5))
        self.tx.setFont(font_pt(9.75, on))
        self.tx.setStyleSheet(f"color: {_T['select_text'] if on else _T['ink']}; background: transparent;")

    def set_badge(self, n: int):
        self.badge.setText(str(n))
        self.badge.setVisible(n > 0 and self.tx.isVisible())

    def set_collapsed(self, c: bool):
        self.tx.setVisible(not c)
        self.badge.setVisible((not c) and bool(self.badge.text()) and self.badge.text() != "0")
        self.layout().setContentsMargins(10 if not c else 11, 0, 8 if not c else 0, 0)


class MainWindow(ConvPageMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setWindowIcon(QIcon(logo_pixmap(64)))
        # 1180×740 idi: 1366×768 ekranda (görev çubuğu, %125 ölçek) sığmıyor, Windows pencereyi yine de ekrana
        # sığdırınca yerleşim bileşenleri eziyordu (G1–G2). Sayfalar artık kaydırma alanında.
        self.setMinimumSize(900, 520)
        self.resize(1600, 960)
        self.setAcceptDrops(True)
        self.settings = config.app_settings()
        self.cat = load_catalog()
        self.refs = RefStore(self.cat)
        self.refs.autodiscover()
        self.auditor = Auditor(self.cat)
        self.run: AuditRun | None = None
        self.out_run: AuditRun | None = None
        self.out_doc = None
        self.draft = Draft()
        self.cur_res = None
        self.cur_page = 1
        self._doc = None
        self._doc_key = None
        self._thread = None
        self._worker = None
        self._manual_count = 0
        self._build()
        self._refresh_refs()
        self._fill_coverage()
        self.fill_dashboard()
        self.update_badges()
        self.view.show_message("Henüz çizim açılmadı.\nGenel bakış sayfasından bir klasör veya PDF seçin.")
        QTimer.singleShot(0, lambda: self.pages["dash"].setFocus())
        self.statusBar().showMessage("Başlamak için bir klasör veya PDF seçin ya da dosyaları pencereye sürükleyin.")

    # ------------------------------------------------------------ düzen
    def _build(self):
        def act(text, slot, shortcut):
            a = QAction(text, self)
            a.triggered.connect(slot)
            a.setShortcut(QKeySequence(shortcut))
            self.addAction(a)
            return a

        act("Klasör seç", self.choose_folder, "Ctrl+O")
        act("PDF/dosyalar seç", self.choose_files, "Ctrl+Shift+O")
        self.a_cancel = act("İptal", self.cancel_work, "Esc")
        self.a_cancel.setEnabled(False)
        act("Düzeltilmiş PDF oluştur", self.create_corrected, "Ctrl+S")
        act("Kullanım rehberi", self.show_help, "F1")
        act("Sonraki bulgu", lambda: self.next_finding(1), "F8")
        act("Önceki bulgu", lambda: self.next_finding(-1), "Shift+F8")
        act("Sayfayı sığdır", lambda: self.view.fit(), "Ctrl+0")
        act("Yakınlaştır", self._zoom_in, "Ctrl+=")
        act("Uzaklaştır", self._zoom_out, "Ctrl+-")

        root = QWidget()
        root.setObjectName("Root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        main = QWidget()
        main.setObjectName("Main")
        mv = QVBoxLayout(main)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        mv.addWidget(self._build_topbar())
        self.stack = QStackedWidget()
        board = Board()
        board.setObjectName("PageBoard")
        bl = QVBoxLayout(board)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self.stack)
        mv.addWidget(board, 1)
        h.addWidget(main, 1)
        self.setCentralWidget(root)
        self.pages = {"dash": self._page_dashboard(), "inspect": self._page_inspect(),
                      "reports": self._page_reports(), "conv": self._page_conv(), "refs": self._page_refs(),
                      "rules": self._page_rules(),
                      "help": self._page_help()}
        for k, w in list(self.pages.items()):
            if not isinstance(w, QAbstractScrollArea):
                # içerik sığmazsa sayfa kayar; bileşenler en küçük boyutlarının altına ezilmez
                sc = QScrollArea()
                sc.setObjectName("PageScroll")
                sc.setWidgetResizable(True)
                sc.setFrameShape(QFrame.NoFrame)
                sc.setWidget(w)
                self.pages[k] = sc
            self.stack.addWidget(self.pages[k])
        self._auto_collapsed = False
        self.navigate("dash")

    def _build_sidebar(self):
        sb = RailFrame()
        sb.setObjectName("Rail")
        sb.setFixedWidth(RAIL_WIDE)
        self.sidebar = self.rail = sb
        inner = QWidget()                           # kısa ekranda menü kayar, kart ve etiketler ezilmez
        inner.setObjectName("SidebarInner")
        v = QVBoxLayout(inner)
        v.setContentsMargins(14, 16, 16, 14)
        v.setSpacing(0)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(34))
        logo.setToolTip(f"{APP_NAME} {APP_VERSION}")
        brand.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        self.brand1 = QLabel("K-Antet")
        self.brand1.setFont(font_pt(13, True))
        self.brand2 = QLabel("Antet denetimi")
        self.brand2.setFont(font_pt(8.25))
        self._rail_labels = [self.brand1, self.brand2]
        bt.addWidget(self.brand1)
        bt.addWidget(self.brand2)
        brand.addLayout(bt)
        brand.addStretch(1)
        v.addLayout(brand)
        v.addSpacing(22)
        self.nav: dict[str, NavButton] = {}
        self.nav_sections = []

        def section(text):
            lab = QLabel(text)
            lab.setFont(font_pt(8.25, True))
            lab.setContentsMargins(10, 0, 0, 0)
            v.addWidget(lab)
            v.addSpacing(6)
            self.nav_sections.append(lab)
            self._rail_labels.append(lab)

        def nav(key, text, kind):
            b = NavButton(text, kind)
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            v.addWidget(b)
            v.addSpacing(2)
            self.nav[key] = b

        section("Çalışma alanı")
        nav("dash", PAGES["dash"], "grid")
        nav("inspect", PAGES["inspect"], "drawing")
        nav("fix", PAGES["fix"], "edit")
        nav("reports", PAGES["reports"], "report")
        nav("conv", PAGES["conv"], "edit")
        v.addSpacing(18)
        section("Kaynak ve yardım")
        nav("refs", PAGES["refs"], "book")
        nav("rules", PAGES["rules"], "rules")
        nav("help", PAGES["help"], "help")
        v.addStretch(1)
        self.lbl_side_foot = QLabel(f"Sürüm {APP_VERSION}\nKatalog {self.cat.version}")
        self.lbl_side_foot.setFont(font_pt(8))
        self.lbl_side_foot.setContentsMargins(10, 0, 0, 0)
        self._rail_labels.append(self.lbl_side_foot)
        v.addWidget(self.lbl_side_foot)
        v.addSpacing(10)
        self.btn_collapse = QPushButton("‹   Menüyü daralt")
        self.btn_collapse.setObjectName("Collapse")
        self.btn_collapse.setCursor(Qt.PointingHandCursor)
        self.btn_collapse.clicked.connect(self.toggle_sidebar)
        v.addWidget(self.btn_collapse)
        sc = QScrollArea()
        sc.setObjectName("SidebarScroll")
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea#SidebarScroll, QWidget#SidebarInner { background: transparent; }")
        sc.viewport().setAutoFillBackground(False)
        sc.setWidget(inner)
        ol = QVBoxLayout(sb)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.addWidget(sc)
        self._style_rail()
        return sb

    def _style_rail(self):
        for lab in self._rail_labels:
            color = T["ink"] if lab is self.brand1 else T["ink3"]
            lab.setStyleSheet(f"color: {color}; background: transparent;")

    def toggle_sidebar(self, _checked=False, auto: bool = False):
        collapsed = self.sidebar.width() > 100
        self.sidebar.setFixedWidth(RAIL_NARROW if collapsed else RAIL_WIDE)
        if not auto:
            self._auto_collapsed = False        # kullanıcı elle seçti: pencere boyutu artık değiştirmez
            self._manual_rail = True
        for w in (self.brand1, self.brand2, self.lbl_side_foot, *self.nav_sections):
            w.setVisible(not collapsed)
        for b in self.nav.values():
            b.set_collapsed(collapsed)
        self.btn_collapse.setText("›" if collapsed else "‹   Menüyü daralt")
        self.btn_collapse.setToolTip("Menüyü genişlet" if collapsed else "Menüyü daralt")

    def _build_topbar(self):
        tb = QFrame()
        tb.setObjectName("TopBar")
        tb.setFixedHeight(62)
        h = QHBoxLayout(tb)
        h.setContentsMargins(22, 0, 18, 0)
        h.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.setContentsMargins(0, 8, 0, 8)
        self.crumb_page = QLabel("Çalışma alanı")
        self.crumb_page.setFont(font_pt(8.25))
        self.lbl_page_title = QLabel(PAGES["dash"])
        self.lbl_page_title.setFont(font_pt(15, True))
        col.addWidget(self.crumb_page)
        col.addWidget(self.lbl_page_title)
        h.addLayout(col)
        h.addStretch(1)
        self.topbar_actions = QHBoxLayout()
        self.topbar_actions.setSpacing(10)
        h.addLayout(self.topbar_actions)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        themed(dot, "background: {select_line}; border-radius: 4px;")
        h.addWidget(dot)
        self.lbl_mode = QLabel("Yerel çalışma")
        self.lbl_mode.setFont(font_pt(9))
        self._top_labels = [(self.crumb_page, "ink3"), (self.lbl_page_title, "ink"), (self.lbl_mode, "ink2")]
        for lab_, tok in self._top_labels:
            lab_.setStyleSheet(f"color: {T[tok]}; background: transparent;")
        self.lbl_mode.setToolTip("Tüm işlem bu bilgisayarda yapılır; internet veya API anahtarı gerekmez.")
        h.addWidget(self.lbl_mode)
        h.addSpacing(18)
        av = QPushButton()
        av.setObjectName("Avatar")
        av.setFixedSize(32, 32)
        av.setCursor(Qt.PointingHandCursor)
        menu = QMenu(av)
        menu.addAction("Kullanıcı adı…", self.change_user_name)
        menu.addAction("Ayarlar…", self.show_settings)
        menu.addAction("Tanılama paketi oluştur…", self.make_diagnostics)
        menu.addAction("Hakkında…", self.show_about)
        av.setMenu(menu)
        self.btn_avatar = av
        self._update_avatar()
        h.addWidget(av)
        return tb

    def _update_avatar(self):
        name = config.user_name()
        self.btn_avatar.setText(config.initials(name))
        self.btn_avatar.setToolTip(f"Kullanıcı: {name}\nİşlem geçmişine bu ad yazılır.\n{APP_NAME} {APP_VERSION}")
        self.btn_avatar.setAccessibleName(f"Kullanıcı: {name}")

    def show_about(self, modal: bool = True):
        """Hakkında: logo, sürüm, katalog, dayanak talimatlar, yazı tipi lisansı; her şey yerel."""
        d = QDialog(self)
        d.setWindowTitle(f"{APP_NAME} hakkında")
        v = QVBoxLayout(d)
        v.setContentsMargins(26, 24, 26, 20)
        v.setSpacing(10)
        top = QHBoxLayout()
        lg = QLabel()
        lg.setPixmap(logo_pixmap(72))
        top.addWidget(lg)
        tv = QVBoxLayout()
        t1 = QLabel(APP_NAME)
        t1.setFont(font_pt(16, True))
        t2 = QLabel(f"Sürüm {APP_VERSION} · Katalog {self.cat.version}")
        t2.setFont(font_pt(9.5))
        tv.addWidget(t1)
        tv.addWidget(t2)
        top.addLayout(tv, 1)
        v.addLayout(top)
        for text in ("Teknik resim antedini ve çizim alanını TA100 ve TA200'a göre denetler, hatayı "
                     "hücresinde gösterir ve onaylanan düzeltmelerle yeni PDF üretir.",
                     "Bütün işlem bu bilgisayarda yapılır; internet veya API anahtarı gerekmez.",
                     "Yazı tipleri: FiraGO ve Fira Mono (SIL Open Font License 1.1)."):
            lab_ = QLabel(text)
            lab_.setWordWrap(True)
            lab_.setFont(font_pt(9.5))
            v.addWidget(lab_)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(d.reject)
        bb.button(QDialogButtonBox.Close).setText("Kapat")
        v.addWidget(bb)
        d.resize(520, 300)
        if modal:
            d.exec()
        else:
            d.show()
        return d

    def make_diagnostics(self):
        """Tanılama paketi (zip): öz test ayrı süreçte arka planda çalışır; arayüz donmaz."""
        import threading
        from . import tanilama
        fn, _ = QFileDialog.getSaveFileName(self, "Tanılama paketini kaydet",
                                            str(Path.home() / "Desktop" / f"K-Antet_tanilama_{APP_VERSION}.zip"),
                                            "Zip (*.zip)")
        if not fn:
            return
        box = QProgressDialog("Öz test çalışıyor ve tanılama paketi hazırlanıyor…", None, 0, 0, self)
        box.setWindowTitle("Tanılama paketi")
        box.setWindowModality(Qt.WindowModal)
        box.setMinimumDuration(0)
        box.show()
        res = {}
        th = threading.Thread(target=lambda: res.setdefault("st", tanilama.run_self_test()), daemon=True)
        th.start()
        tm = QTimer(self)

        def poll():
            if th.is_alive():
                return
            tm.stop()
            try:
                out = tanilama.build_zip(fn, self, res.get("st", ""))
                box.close()
                QMessageBox.information(self, APP_NAME, f"Tanılama paketi oluşturuldu:\n{out}\n\n"
                                        "Pakette çizim, dosya adı veya kişisel klasör yolu yoktur.")
            except Exception as e:  # noqa: BLE001
                box.close()
                QMessageBox.warning(self, APP_NAME, f"Tanılama paketi oluşturulamadı: {e}")
        tm.timeout.connect(poll)
        tm.start(250)

    def show_settings(self):
        from .gui_ayarlar import AyarlarDialog
        AyarlarDialog(self).exec()

    def apply_theme_live(self, name: str) -> None:
        """Temayı yeniden başlatmadan değiştirir: QSS, token'lı etiketler, kendi stilini taşıyan bileşenler."""
        from .ui_theme import restyle_labels, set_theme
        set_theme(name)
        apply_theme(QApplication.instance())
        restyle_labels()
        for wdg in self.findChildren(QWidget):
            if hasattr(wdg, "restyle") and callable(wdg.restyle):
                wdg.restyle()
        for b in self.nav.values():
            b._style(b.isChecked())
        self._style_rail()
        for lab_, tok in self._top_labels:
            lab_.setStyleSheet(f"color: {T[tok]}; background: transparent;")
        self.view.setBackgroundBrush(QBrush(QColor(T["board"])))
        if self.run:
            self.fill_dashboard()
            self.fill_reports()                            # rapor özeti ve tablo renkleri yeni temayla
        if self.cur_res is not None and getattr(self, "_doc", None) is not None:
            self.goto_page(self.cur_page)                 # sayfa bilgisi ve işaretler yeni temayla
        elif self.view.pix_item is None and self.view.scene().items():
            for it in self.view.scene().items():          # boş görünüm iletisi
                if hasattr(it, "setDefaultTextColor"):
                    it.setDefaultTextColor(QColor(T["ink2"]))
        for wdg in self.findChildren(QWidget):
            wdg.update()

    def change_user_name(self):
        name, ok = QInputDialog.getText(self, "Kullanıcı adı", "İşlem geçmişine yazılacak ad (boş: Windows kullanıcı adı):",
                                        text=config.user_name())
        if ok:
            config.set_user_name(name)
            self._update_avatar()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # dar pencerede (ör. 1366×768 ekranda %125 ölçek) menü kendiliğinden daralır, genişleyince geri açılır
        if not hasattr(self, "_auto_collapsed"):
            return
        # dar pencerede çizime yer açmak için dosya paneli kendiliğinden gizlenir ("Dosyalar" ile açılır)
        if hasattr(self, "btn_files") and not getattr(self, "_files_manual", False):
            if self.width() < 1280 and self.btn_files.isChecked():
                self.btn_files.setChecked(False)
            elif self.width() >= 1400 and not self.btn_files.isChecked():
                self.btn_files.setChecked(True)
        if getattr(self, "_manual_rail", False):
            return
        expanded = self.sidebar.width() > 100
        if expanded and self.width() < 1500:
            self.toggle_sidebar(auto=True)
            self._auto_collapsed = True
        elif not expanded and self._auto_collapsed and self.width() >= 1500:
            self.toggle_sidebar(auto=True)
            self._auto_collapsed = False

    def navigate(self, key: str):
        page = "inspect" if key == "fix" else key
        if key == "conv":
            self._conv_update_steps()
        prev = self.stack.currentWidget()
        self.stack.setCurrentWidget(self.pages[page])
        if getattr(self, "_page_anim", None) is not None:          # önceki solma yarıda kaldıysa bitir
            self._page_anim.setCurrentTime(self._page_anim.duration())
        self._page_anim = None
        if config.animations_enabled() and prev is not self.pages[page]:
            from .ui_bilesen import fade_in
            self._page_anim = fade_in(self.pages[page], 180)
        self.pages[page].setFocus(Qt.OtherFocusReason)  # gizlenen düğmeden sonraki düğmeye odak sıçramasın
        for k, b in self.nav.items():
            b.setChecked(k == key)
        self.crumb_page.setText("Kaynak ve yardım" if key in ("refs", "rules", "help") else "Çalışma alanı")
        self.lbl_page_title.setText(PAGES[key])
        if key == "fix":
            self.tabs.setCurrentIndex(1)

    # ------------------------------------------------------------ sayfa iskeleti
    def _scroll_page(self, margins=(48, 36, 48, 40), spacing=22):
        body = QWidget()
        body.setObjectName("PageBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(*margins)
        v.setSpacing(spacing)
        sc = QScrollArea()
        sc.setObjectName("PageScroll")
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(body)
        return sc, v

    def _plain_page(self, margins=(48, 36, 48, 32), spacing=20):
        body = QWidget()
        body.setObjectName("PageBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(*margins)
        v.setSpacing(spacing)
        return body, v

    def _page_header(self, eyebrow, title, subtitle="", buttons=(), title_size=40):
        """Sayfa başı: kısa açıklama solda, sayfa eylemleri sağda. Sayfa adı üst bantta olduğu için tekrarlanmaz."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        t = QLabel(title)                                # geriye uyum: çağıranlar başlık etiketini alır (gösterilmez)
        sub = QLabel(subtitle)
        sub.setFont(font_pt(9.75))
        sub.setWordWrap(True)
        themed(sub, "color: {ink2}; background: transparent;")
        sub.setVisible(bool(subtitle))
        h.addWidget(sub, 1)
        for b in buttons:
            h.addWidget(b, 0, Qt.AlignVCenter)
        return w, t

    # ------------------------------------------------------------ Genel bakış
    def _page_dashboard(self):
        sc, v = self._scroll_page(margins=(24, 18, 24, 22), spacing=14)
        # eylem satırı: gösterilen denetim solda, rapor ve girdi seçimi sağda
        top = QHBoxLayout()
        top.setSpacing(10)
        self.cb_dash_run = QComboBox()
        self.cb_dash_run.addItem("Kaynak denetimi")
        self.cb_dash_run.setMinimumWidth(220)
        self.cb_dash_run.setAccessibleName("Gösterilen denetim")
        self.cb_dash_run.currentIndexChanged.connect(lambda _i: self.fill_dashboard())
        top.addWidget(self.cb_dash_run)
        top.addStretch(1)
        self.btn_dash_report = button("Rapor indir", "Secondary")
        m = QMenu(self.btn_dash_report)
        m.addAction("Excel (.xlsx) — beş tablo ve sonuç", lambda: self.export("xlsx"))
        m.addAction("PDF raporu — çok sayfalı", lambda: self.export("pdf"))
        self.btn_dash_report.setMenu(m)
        b_files = button("PDF/dosya seç", "Secondary")
        b_files.clicked.connect(self.choose_files)
        b_folder = button("Klasör seç", "Primary")
        b_folder.clicked.connect(self.choose_folder)
        for b in (self.btn_dash_report, b_files, b_folder):
            top.addWidget(b)
        v.addLayout(top)
        # ilerleme (tarama sırasında)
        self.progress_card = Sheet(pad=(18, 14, 18, 14), spacing=8)
        pt = QHBoxLayout()
        self.lbl_prog_title = QLabel("Denetim sürüyor")
        self.lbl_prog_title.setFont(font_pt(11.5, True))
        pt.addWidget(self.lbl_prog_title, 1)
        self.btn_cancel = button("İptal", "Secondary")
        self.btn_cancel.clicked.connect(self.cancel_work)
        pt.addWidget(self.btn_cancel)
        self.progress_card.lay.addLayout(pt)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.progress_card.lay.addWidget(self.bar)
        self.lbl_progress = QLabel("Hazır")
        self.lbl_progress.setFont(font_pt(9.5))
        self.lbl_progress.setWordWrap(True)
        self.progress_card.lay.addWidget(self.lbl_progress)
        self.progress_card.hide()
        v.addWidget(self.progress_card)
        # boş durum
        self.empty_card = EmptyState("Henüz denetim yok",
                                     "Denetlenecek klasörü ya da PDF dosyalarını seçin; pencereye sürükleyip de "
                                     "bırakabilirsiniz. Kaynak dosyalar değişmez.",
                                     "Klasör seç", self.choose_folder, "PDF/dosya seç", self.choose_files)
        v.addWidget(self.empty_card)
        # imza: antet bloğu biçiminde özet
        self.dash_summary = Sheet(marks=True, pad=(18, 14, 18, 16))
        self.btn_go_inspect = button("İncelemeye git", "Secondary")
        self.btn_go_inspect.clicked.connect(lambda: self.navigate("inspect"))
        self.dash_head = SheetHeader("Son denetim", "", self.btn_go_inspect)
        self.dash_summary.lay.addWidget(self.dash_head)
        self.dash_tb = TitleBlock([])
        self.dash_summary.lay.addWidget(self.dash_tb)
        v.addWidget(self.dash_summary)
        # alt: dağılım + en sık hatalar | düzeltme önceliği
        row = QHBoxLayout()
        row.setSpacing(14)
        self.dash_left = Sheet(pad=(18, 14, 18, 14))
        self.dash_left.lay.addWidget(SheetHeader("Sonuç dağılımı", "PDF başına en ağır sonuç"))
        self.dash_scale = ScaleBar([])
        self.dash_left.lay.addWidget(self.dash_scale)
        go_ver = button("Doğrulanacakları gör", "Ghost")
        go_ver.clicked.connect(self._show_verifications)
        self.dash_left.lay.addWidget(SheetHeader("En sık hata türleri", "kesin hata sayısı", go_ver))
        self.issues_box = QVBoxLayout()
        self.issues_box.setSpacing(2)
        self.dash_left.lay.addLayout(self.issues_box)
        self.dash_left.lay.addStretch(1)
        row.addWidget(self.dash_left, 5)
        self.dash_right = Sheet(pad=(18, 14, 18, 14))
        self.dash_right.lay.addWidget(SheetHeader("Düzeltme önceliği", "en ağır bulgudan başlayarak; satıra tıklayınca "
                                                  "çizim açılır"))
        t = QTableWidget(0, 4)
        t.setHorizontalHeaderLabels(["Parça no", "Seviye", "İlk bulgu", "Bulgu"])
        t.verticalHeader().setVisible(False)
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.verticalHeader().setDefaultSectionSize(34)
        t.setItemDelegateForColumn(0, CodeDelegate(t))
        t.setItemDelegateForColumn(1, BadgeDelegate(t))
        t.setItemDelegateForColumn(3, CodeDelegate(t))
        hh = t.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        t.setColumnWidth(1, 150)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        t.setMinimumHeight(200)
        t.cellClicked.connect(self._dash_prio_clicked)
        self.tbl_dash_prio = t
        self.dash_right.lay.addWidget(t, 1)
        row.addWidget(self.dash_right, 7)
        v.addLayout(row, 1)
        self.lbl_dash_note = QLabel("Göstergeler yalnız seçili denetimin sonuçlarını içerir. Antet açısından uygun bulunan "
                                    "PDF, SAP, CAD ve LS129 kontrollerinin tamamlandığı anlamına gelmez.")
        self.lbl_dash_note.setWordWrap(True)
        self.lbl_dash_note.setFont(font_pt(8.5))
        v.addWidget(self.lbl_dash_note)
        self._dash_content = (self.dash_summary, self.dash_left, self.dash_right, self.lbl_dash_note)
        return sc

    def _show_verifications(self):
        self.navigate("reports")
        self.rtabs.setCurrentWidget(self.tbl_ver)

    # ------------------------------------------------------------ Çizim inceleme
    def _page_inspect(self):
        page, v = self._plain_page(margins=(28, 20, 28, 20), spacing=14)
        self.inspect_empty = EmptyState("Çizim seçilmedi", "Önce bir klasör veya PDF denetleyin; ardından "
                                        "dosyalar listesinden bir çizim seçin.", "Klasör seç", self.choose_folder,
                                        "Genel bakışa dön", lambda: self.navigate("dash"))
        v.addWidget(self.inspect_empty)
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        # parça numarası eş aralıklı yazıyla (çizgili sıfır); tam yol ipucunda
        self.lbl_doc_title = CodeLabel("Çizim seçilmedi", 13, True)
        hdr.addWidget(self.lbl_doc_title, 1, Qt.AlignVCenter)
        self.btn_manual = button("  Elle alan seç", "Secondary", "select",
                                 "Çizim üzerinde dikdörtgen çizerek antet hücresini veya revizyon bloğunu gösterin")
        self.btn_manual.setCheckable(True)
        self.btn_manual.toggled.connect(lambda on: self.view.set_manual(on))
        b_corr = button("  Düzeltilmiş PDF oluştur", "Primary", "check", "Taslaktaki düzeltmelerle yeni PDF yaz (Ctrl+S)")
        b_corr.clicked.connect(self.create_corrected)
        for b in (self.btn_manual, b_corr):
            hdr.addWidget(b, 0, Qt.AlignVCenter)
        v.addLayout(hdr)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.split_inspect = split
        left = Sheet(pad=(12, 12, 12, 12), spacing=8)
        self.inspect_left = left
        left.lay.addWidget(SheetHeader("Dosyalar", "parça no · sonuç"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Belge / sayfa", "Sonuç"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setIndentation(14)
        self.tree.setTextElideMode(Qt.ElideNone)           # parça numarası kısaltılmaz; gerekirse yatay kayar
        self.tree.setFrameShape(QFrame.NoFrame)
        self.tree.itemClicked.connect(self.on_tree)
        self.tree.setItemDelegateForColumn(0, _TopLevel(CodeDelegate(self.tree), self.tree))
        self.tree.setItemDelegateForColumn(1, _TopLevel(BadgeDelegate(self.tree), self.tree))
        left.lay.addWidget(self.tree, 1)
        left.setMinimumWidth(200)
        split.addWidget(left)
        mid = QWidget()
        mid.lay = QVBoxLayout(mid)
        mid.lay.setContentsMargins(0, 0, 0, 0)
        mid.lay.setSpacing(8)
        self.lbl_page = label("Çizim seçilmedi", 13, 400, TEXT_SOFT)
        self.lbl_page.setTextFormat(Qt.RichText)
        self.lbl_page.setWordWrap(True)
        bar = OverflowBar()
        self.inspect_bar = bar
        self.btn_files = button("Dosyalar", "Secondary", tip="Dosya listesini göster/gizle")
        self.btn_files.setCheckable(True)
        self.btn_files.setChecked(True)
        self.btn_files.toggled.connect(lambda on: self.inspect_left.setVisible(on))
        self.btn_files.clicked.connect(lambda _=False: setattr(self, "_files_manual", True))   # elle seçim kalıcı
        bar.add(self.btn_files)
        for text, tip, fn in (("−", "Uzaklaştır (Ctrl+-)", self._zoom_out), ("+", "Yakınlaştır (Ctrl+=)", self._zoom_in)):
            b = button(text, "Icon", tip=tip)
            b.clicked.connect(fn)
            bar.add(b)
        for text, tip, fn in (("Sığdır", "Sayfayı görünüme sığdır (Ctrl+0)", lambda: self.view.fit()),
                              ("Genişliğe", "Sayfa genişliğini görünüme sığdır", lambda: self.view.fit_width()),
                              ("%100", "Gerçek boyut", lambda: self.view.zoom_100())):
            b = button(text, "Secondary", tip=tip)
            b.clicked.connect(fn)
            bar.add(b)
        self.btn_prev = button("‹", "Icon", tip="Önceki sayfa")
        self.btn_next = button("›", "Icon", tip="Sonraki sayfa")
        self.btn_prev.clicked.connect(lambda: self.goto_page(self.cur_page - 1))
        self.btn_next.clicked.connect(lambda: self.goto_page(self.cur_page + 1))
        bar.add(self.btn_prev)
        bar.add(self.btn_next)
        self.btn_overlay = button("Taşma katmanı", "Secondary", tip="Çerçeve iç sınırı, ayrılmış bölgeler ve taşan kısımları göster")
        self.btn_overlay.setCheckable(True)
        self.btn_overlay.toggled.connect(lambda _on: self._refresh_overlay())
        bar.add(self.btn_overlay)
        mid.lay.addWidget(self.lbl_page)                 # sayfa bilgisi kendi satırında, kesilmez
        mid.lay.addWidget(bar)
        self.lbl_view_state = label("", 12.5, 600, TEXT, wrap=True)
        self.lbl_view_state.setProperty("ink_token", None)
        themed(self.lbl_view_state, "color: {sev_OK}; background: transparent;")
        mid.lay.addWidget(self.lbl_view_state)
        self.view = PageView()
        self.view.clicked.connect(self.on_page_click)
        self.view.region.connect(self.on_region)
        mid.lay.addWidget(self.view, 1)
        split.addWidget(mid)
        right = Sheet(pad=(12, 10, 12, 12), spacing=6)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_findings(), "Bulgular")
        self.tabs.addTab(self._build_edit(), "Düzeltme")
        self.tabs.currentChanged.connect(self._tab_changed)
        right.lay.addWidget(self.tabs)
        right.setMinimumWidth(470)                      # Düzeltme sekmesi içeriği (en az ~444 px) kırpılmasın
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setSizes([260, 700, 620])
        self._restored_split = None
        saved = self.settings.value("inceleme/ayirici")
        if saved:
            try:
                sizes = [int(x) for x in saved]
                if len(sizes) == 3:
                    split.setSizes(sizes)
                    self._restored_split = sizes
            except (TypeError, ValueError):
                pass
        split.splitterMoved.connect(lambda *_a: self.settings.setValue("inceleme/ayirici", split.sizes()))
        v.addWidget(split, 1)
        return page

    def _zoom_in(self):
        self.view.scale(1.25, 1.25)

    def _zoom_out(self):
        self.view.scale(1 / 1.25, 1 / 1.25)

    def next_finding(self, step: int = 1):
        """F8 / Shift+F8: sonraki / önceki bulgu (liste sonunda başa döner)."""
        t = self.tbl_find
        n = t.rowCount()
        if not n:
            return
        rows = t.selectionModel().selectedRows() if t.selectionModel() else []
        r = rows[0].row() if rows else -1
        r = 0 if r < 0 else (r + step) % n
        t.setCurrentCell(r, 0)
        t.selectRow(r)

    def _refresh_overlay(self):
        d = self.cur_res
        pr = d.pages[self.cur_page - 1] if d and self.cur_page - 1 < len(d.pages) else None
        if self.btn_overlay.isChecked() and pr is not None and self.view.pix_item is not None:
            self.view.show_overlay(pr)
        else:
            self.view.clear_overlay()

    def _tab_changed(self, i: int):
        if self.stack.currentWidget() is self.pages.get("inspect"):
            key = "fix" if i == 1 else "inspect"
            for k, b in self.nav.items():
                b.setChecked(k == key)
            self.crumb_page.setText(PAGES[key])

    def _build_findings(self):
        w = QWidget()
        w.setObjectName("FindBody")
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 10, 4, 4)
        v.setSpacing(8)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Ara (Türkçe karakter duyarsız): alan, değer, hata…")
        self.ed_search.setAccessibleName("Bulgu ara")
        self.ed_search.setClearButtonEnabled(True)
        self.cb_file = QComboBox()
        self.cb_file.setAccessibleName("Dosya filtresi")
        self.cb_level = QComboBox()
        self.cb_level.addItems(["Tüm seviyeler", SEV_KRITIK, SEV_MAJOR, SEV_MINOR])
        self.cb_level.setAccessibleName("Seviye filtresi")
        self.cb_state = QComboBox()
        self.cb_state.addItems(["Tüm durumlar", "Hata", "Doğrulanması gerekiyor"])
        self.cb_state.setAccessibleName("Durum filtresi")
        self.ed_search.textChanged.connect(self.fill_findings)
        for c, n in ((self.cb_file, 12), (self.cb_level, 8), (self.cb_state, 8)):
            c.currentIndexChanged.connect(self.fill_findings)
            # uzun dosya adı süzgeç satırını (ve paneli) genişletmesin; tam metin açılır listede görünür
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(n)
        v.addWidget(self.ed_search)
        f2 = QHBoxLayout()
        f2.setSpacing(8)
        f2.addWidget(self.cb_file, 2)
        f2.addWidget(self.cb_level, 1)
        f2.addWidget(self.cb_state, 1)
        v.addLayout(f2)
        self.tbl_find = QTableWidget(0, 6)
        self.tbl_find.setHorizontalHeaderLabels(["Durum / seviye", "PDF Dosya Adı", "Sayfa", "Alan", "Tespit", "Kural"])
        self.tbl_find.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tbl_find.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_find.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_find.verticalHeader().setVisible(False)
        self.tbl_find.setShowGrid(False)
        self.tbl_find.setAlternatingRowColors(True)
        self.tbl_find.verticalHeader().setDefaultSectionSize(30)
        self.tbl_find.setMinimumHeight(150)              # en dar yükseklikte de birkaç satır görünür (G2-4)
        self.tbl_find.itemSelectionChanged.connect(self.on_finding)
        self.tbl_find.setItemDelegateForColumn(0, BadgeDelegate(self.tbl_find))
        self.tbl_find.setItemDelegateForColumn(1, CodeDelegate(self.tbl_find))
        self.tbl_find.setItemDelegateForColumn(5, CodeDelegate(self.tbl_find))
        v.addWidget(self.tbl_find, 3)
        det = QFrame()
        g = QGridLayout(det)
        g.setContentsMargins(0, 6, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        head = QHBoxLayout()
        head.addWidget(label("Bulgu ayrıntısı", 15, 600, TITLE))
        head.addStretch(1)
        self.lbl_badge = QLabel("")
        self.lbl_badge.setFont(font(12.5, 700))
        head.addWidget(self.lbl_badge)
        g.addLayout(head, 0, 0, 1, 2)
        self.img_crop = QLabel("Yakın plan: bir bulgu seçin")
        self.img_crop.setMinimumHeight(130)
        self.img_crop.setAlignment(Qt.AlignCenter)
        self.img_crop.setStyleSheet(f"background: white; color: {MUTED}; border: 1px solid {CARD_LINE}; border-radius: 8px;")
        sc = QScrollArea()
        sc.setWidget(self.img_crop)
        sc.setWidgetResizable(True)
        sc.setMinimumHeight(140)
        sc.setFrameShape(QFrame.NoFrame)
        g.addWidget(sc, 1, 0, 1, 2)
        self.det = {}
        rows = [("Ham okuma (metin katmanı)", "layer"), ("Görüntüden okunan (OCR)", "ocr"), ("Mevcut durum", "cur"),
                ("Tespit edilen hata", "err"), ("Önerilen düzeltme", "sug"), ("Kural / dayanak", "rule"),
                ("Tespit yöntemi", "meth"), ("Gerekli kanıt", "need")]
        caps = {"layer": "HAM OKUMA (METİN KATMANI)", "ocr": "GÖRÜNTÜDEN OKUNAN (OCR)", "cur": "MEVCUT DURUM",
                "err": "TESPİT EDİLEN HATA", "sug": "ÖNERİLEN DÜZELTME", "rule": "KURAL / DAYANAK",
                "meth": "TESPİT YÖNTEMİ", "need": "GEREKLİ KANIT"}
        cg = QGridLayout()
        cg.setSpacing(0)
        place = {"layer": (0, 0, 1), "ocr": (0, 1, 1), "cur": (1, 0, 2), "err": (2, 0, 2), "sug": (3, 0, 2),
                 "rule": (4, 0, 2), "meth": (5, 0, 1), "need": (5, 1, 1)}
        for _t, k in rows:
            cell = FieldCell(caps[k], "", mono=k in ("layer", "ocr", "cur"))
            r_, c_, span = place[k]
            cg.addWidget(cell, r_, c_, 1, span)
            self.det[k] = cell.value_widget
        g.addLayout(cg, 2, 0, 1, 2)
        i = len(rows) + 1
        hb = QHBoxLayout()
        self.btn_ref = button("  Dayanağı aç", "Secondary", "book", "İlgili talimat sayfasını açar")
        self.btn_ref.clicked.connect(self.open_basis)
        self.btn_fix = button("  Düzelt", "Primary", "edit", "Bu bulgunun alanını düzenle")
        self.btn_fix.clicked.connect(self.fix_selected)
        hb.addWidget(self.btn_ref)
        hb.addStretch(1)
        hb.addWidget(self.btn_fix)
        g.addLayout(hb, 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        # ayrıntı kendi içinde kayar: alt satıra geçen uzun değerler ve kanıt görüntüsü üst üste binmez (G2-5, G2-6)
        dsc = QScrollArea()
        dsc.setObjectName("FindDetailScroll")
        dsc.setWidgetResizable(True)
        dsc.setFrameShape(QFrame.NoFrame)
        dsc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        dsc.setWidget(det)
        dsc.viewport().setAutoFillBackground(False)
        det.setStyleSheet("QFrame { background: transparent; }")
        dsc.setMinimumHeight(220)
        v.addWidget(dsc, 4)
        return w

    def _build_edit(self):
        outer = QScrollArea()
        self.edit_scroll = outer
        outer.setWidgetResizable(True)
        outer.setFrameShape(QFrame.NoFrame)
        outer.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.viewport().setObjectName("EditViewport")
        outer.viewport().setStyleSheet("QWidget#EditViewport { background: white; }")   # yalnız görüntü alanı; alt öğelere yayılmasın (ana düğmeler beyaz kalıyordu)
        w = QWidget()
        w.setObjectName("EditBody")
        outer.setWidget(w)
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 10, 8, 4)
        v.setSpacing(10)
        v.addWidget(label("Nereleri değiştirebilirim?", 15, 600, TITLE))
        v.addWidget(label("Seçili belgedeki antet alanları. Düzenlemek için bir satır seçin veya çizimde hücreye tıklayın.",
                          12.5, 400, MUTED, wrap=True))
        self.tbl_fields = QTableWidget(0, 6)
        self.tbl_fields.setHorizontalHeaderLabels(["Sayfa", "Alan", "Mevcut değer", "Öneri", "Düzenlenebilirlik", "Neden"])
        self.tbl_fields.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.tbl_fields.setItemDelegateForColumn(2, CodeDelegate(self.tbl_fields))
        self.tbl_fields.setItemDelegateForColumn(3, CodeDelegate(self.tbl_fields))
        self.tbl_fields.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_fields.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_fields.verticalHeader().setVisible(False)
        self.tbl_fields.setShowGrid(False)
        self.tbl_fields.setAlternatingRowColors(True)
        self.tbl_fields.setMinimumHeight(220)
        self.tbl_fields.itemSelectionChanged.connect(self.on_field)
        v.addWidget(self.tbl_fields, 3)
        v.addWidget(divider())
        v.addWidget(label("Alanı düzenle", 15, 600, TITLE))
        f = QGridLayout()
        f.setHorizontalSpacing(10)
        f.setVerticalSpacing(8)
        self.lbl_edit_field = label("—", 13, 600, TEXT)
        f.addWidget(label("Alan", 12.5, 400, MUTED), 0, 0)
        f.addWidget(self.lbl_edit_field, 0, 1, 1, 3)
        f.addWidget(label("Eski değer", 12.5, 400, MUTED), 1, 0)
        self.lbl_old = label("", 13, 400, TEXT)
        self.lbl_old.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addWidget(self.lbl_old, 1, 1, 1, 3)
        f.addWidget(label("Yeni değer", 12.5, 400, MUTED), 2, 0)
        self.ed_new = QLineEdit()
        self.ed_new.setAccessibleName("Yeni değer")
        self.ed_new.textChanged.connect(lambda _: self._preview_timer.start(350))
        self.ed_new.returnPressed.connect(self.add_to_draft)          # Enter = onayla
        self.ed_new.setPlaceholderText("Yeni değeri yazın; Enter veya Onayla ile taslağa ekleyin")
        f.addWidget(self.ed_new, 2, 1, 1, 2)
        self.btn_sug = button("Öneriyi kullan", "Secondary")
        self.btn_sug.clicked.connect(self.use_suggestion)
        f.addWidget(self.btn_sug, 2, 3)
        f.addWidget(label("Gerekçe", 12.5, 400, MUTED), 3, 0)
        self.ed_reason = QLineEdit()
        self.ed_reason.setPlaceholderText("ör. Tablo 2 bulgusu; kayıt no …")
        f.addWidget(self.ed_reason, 3, 1, 1, 3)
        self.chk_verified = QCheckBox("Değer doğrulanmış kaynaktan alındı")
        self.chk_verified.setToolTip("Boş çizen/kontrol/onay kayıtlarını tamamlarken zorunludur.")
        f.addWidget(self.chk_verified, 4, 0, 1, 4)
        self.lbl_identity = label("", 12.5, 400, SEV["Doğrulanması gerekiyor"][0], wrap=True)
        self.lbl_identity.setMinimumWidth(40)
        f.addWidget(self.lbl_identity, 5, 0, 1, 4)
        self.img_before = QLabel("Önce")
        self.img_after = QLabel("Sonra")
        for im in (self.img_before, self.img_after):
            im.setAlignment(Qt.AlignCenter)
            im.setMinimumHeight(70)
            im.setMaximumHeight(110)
            im.setMinimumWidth(40)
            im.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            im.setFixedHeight(104)
            im.setStyleSheet(f"background: white; color: {MUTED}; border: 1px solid {CARD_LINE}; border-radius: 8px;")
        f.addWidget(label("Önce", 12.5, 400, MUTED), 6, 0)
        f.addWidget(self.img_before, 6, 1, 1, 3)
        f.addWidget(label("Sonra", 12.5, 400, MUTED), 7, 0)
        f.addWidget(self.img_after, 7, 1, 1, 3)
        self.lbl_fit = label("", 12.5, 600, TEXT_SOFT, wrap=True)
        self.lbl_fit.setMinimumWidth(40)
        f.addWidget(self.lbl_fit, 8, 1, 1, 3)
        self.btn_add = button("  Değişikliği onayla", "Primary", "check")
        self.btn_add.setToolTip("Yazdığınız yeni değeri taslağa ekler (Enter da aynı işi yapar). PDF'e yazmak için "
                                "ardından 'Düzeltilmiş PDF oluştur'a basın.")
        self.btn_add.clicked.connect(self.add_to_draft)
        add_row = QHBoxLayout()
        add_row.addWidget(self.btn_add)
        add_row.addStretch(1)
        f.addLayout(add_row, 9, 0, 1, 4)
        f.setColumnStretch(1, 1)
        v.addLayout(f)
        v.addWidget(divider())
        dh = QHBoxLayout()
        dh.addWidget(label("Taslak", 15, 600, TITLE))
        dh.addWidget(label("henüz PDF'e yazılmadı", 12.5, 400, MUTED, wrap=True), 1)
        dh.addStretch(1)
        v.addLayout(dh)
        self.lst_draft = QListWidget()
        self.lst_draft.setMinimumHeight(90)
        v.addWidget(self.lst_draft, 1)
        hb = QHBoxLayout()
        hb.setSpacing(8)
        for t, s in (("Kaldır", self.draft_remove), ("Geri al", self.draft_undo), ("Taslağı iptal et", self.draft_cancel)):
            b = button(t, "Secondary")
            b.clicked.connect(s)
            hb.addWidget(b)
        hb.addStretch(1)
        v.addLayout(hb)
        v.addWidget(label("Yeni PDF farklı bir klasöre yazılır; kaynak dosya değişmez.", 12.5, 400, MUTED, wrap=True))
        b = button("  Düzeltilmiş PDF oluştur", "Primary", "check")
        b.clicked.connect(self.create_corrected)
        v.addWidget(b, 0, Qt.AlignLeft)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self.update_preview)
        self._pv_sig = _PreviewSignals()
        self._pv_sig.done.connect(self._preview_done)
        self._pv_busy, self._pv_pending, self._pv_seq = False, None, 0
        self._edit_target = None
        _fit_to_width(w, keep=(self.img_before, self.img_after))
        return outer

    # ------------------------------------------------------------ Raporlar
    def _page_reports(self):
        page, v = self._plain_page()
        self.rep_empty = EmptyState("Rapor için önce denetim gerekli", "Genel bakış sayfasında bir klasör "
                                    "veya PDF denetleyin; tablolar ve dışa aktarma burada açılır.",
                                    "Denetime git", lambda: self.navigate("dash"))
        v.addWidget(self.rep_empty)
        bx = button("  Excel (.xlsx) indir", "Primary", "download")
        bx.clicked.connect(lambda: self.export("xlsx"))
        bp = button("  PDF raporu indir", "Secondary", "download")
        bp.clicked.connect(lambda: self.export("pdf"))
        hdr, _t = self._page_header("SONUÇ VE DIŞA AKTARIM", "Raporlar",
                                    "Beş tablo, sonuç değerlendirmesi ve doğrulanması gereken kayıtlar.", [bp, bx],
                                    title_size=36)
        v.addWidget(hdr)
        sel = QHBoxLayout()
        sel.setSpacing(10)
        sel.addWidget(label("Rapor kaynağı", 13, 600, TEXT_SOFT))
        self.cb_runsel = QComboBox()
        self.cb_runsel.addItems(["Kaynak denetimi"])
        self.cb_runsel.setMinimumWidth(280)
        self.cb_runsel.currentIndexChanged.connect(self.fill_reports)
        sel.addWidget(self.cb_runsel)
        sel.addWidget(label("Kaynak ve düzeltilmiş kopya raporları birbirine karıştırılmaz.", 12.5, 400, MUTED))
        sel.addStretch(1)
        v.addLayout(sel)
        self.rep_tb = TitleBlock([])
        self.rep_tb.hide()
        v.addWidget(self.rep_tb)
        self.lbl_rep_stats = label(REP_EMPTY, 13, 400, TEXT_SOFT, wrap=True)
        v.addWidget(self.lbl_rep_stats)
        card = Card(padding=16, spacing=8)
        self.lbl_rep_help = label("", 12.5, 400, TEXT_SOFT, wrap=True)
        card.lay.addWidget(self.lbl_rep_help)
        self.rtabs = QTabWidget()
        self.sum_view = QTextBrowser()
        self.sum_view.setFrameShape(QFrame.NoFrame)
        self.rtabs.addTab(self.sum_view, "Sonuç değerlendirmesi")
        self.rt = {}
        for key, title, headers in (("t1", T1_TITLE, T1_HEADERS), ("t2", T2_TITLE, T2_HEADERS), ("t3", T3_TITLE, T3_HEADERS),
                                    ("t4", T4_TITLE, T4_HEADERS), ("t5", T5_TITLE, T5_HEADERS)):
            t = QTableWidget(0, len(headers))
            t.setHorizontalHeaderLabels(headers)
            t.verticalHeader().setVisible(False)
            t.setSelectionBehavior(QAbstractItemView.SelectRows)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            t.setWordWrap(True)
            t.setShowGrid(False)
            t.setAlternatingRowColors(True)
            t.setItemDelegateForColumn(headers.index("PDF Dosya Adı"), CodeDelegate(t))
            if "Hata Seviyesi" in headers:
                t.setItemDelegateForColumn(headers.index("Hata Seviyesi"), BadgeDelegate(t))
            self.rt[key] = t
            self.rtabs.addTab(t, REP_TAB_NAMES[key])
            self.rtabs.setTabToolTip(self.rtabs.count() - 1, title)
        self.rt["t2"].itemDoubleClicked.connect(self.on_t2_row)
        self.tbl_ver = QTableWidget(0, 5)
        self.tbl_ver.setHorizontalHeaderLabels(["PDF Dosya Adı", "Sayfa", "Alan", "Neden", "Gerekli kanıt"])
        self.tbl_ver.verticalHeader().setVisible(False)
        self.tbl_ver.setShowGrid(False)
        self.tbl_ver.setAlternatingRowColors(True)
        self.tbl_ver.setItemDelegateForColumn(0, CodeDelegate(self.tbl_ver))
        self.rtabs.addTab(self.tbl_ver, "Doğrulanması gerekenler")
        self._rep_help = {self.sum_view: REP_HELP["sum"], self.tbl_ver: REP_HELP["ver"],
                          **{self.rt[k]: REP_HELP[k] for k in self.rt}}
        self.rtabs.currentChanged.connect(lambda _i: self.lbl_rep_help.setText(
            self._rep_help.get(self.rtabs.currentWidget(), "")))
        self.lbl_rep_help.setText(REP_HELP["sum"])
        card.lay.addWidget(self.rtabs)
        v.addWidget(card, 1)
        return page

    # ------------------------------------------------------------ Referans talimatlar
    def _page_refs(self):
        sc, v = self._scroll_page()
        b = button("  Referans PDF bağla…", "Primary", "plus")
        b.clicked.connect(self.bind_ref)
        hdr, _t = self._page_header("KURAL KAYNAKLARI", "Referans talimatlar",
                                    "Kural kataloğunun dayandığı talimatlar. Bir bulgudan dayanak sayfasına gitmek için "
                                    "yerel PDF'leri bağlayın.", [b], title_size=36)
        v.addWidget(hdr)
        self.refs_box = QVBoxLayout()
        self.refs_box.setSpacing(18)
        v.addLayout(self.refs_box)
        v.addWidget(label("Referans PDF'ler yalnız bu bilgisayarda açılır; içerikleri dışarı gönderilmez. Yeni bir revizyon "
                          "bağlanırsa mevcut kurallar o revizyonla doğrulanmış gibi gösterilmez.", 13, 400, MUTED, wrap=True))
        v.addStretch(1)
        return sc

    # ------------------------------------------------------------ Kural kapsamı
    def _page_rules(self):
        page, v = self._plain_page()
        hdr, _t = self._page_header("TA100", "Kural kapsamı",
                                    "38 kriterin hangisinin PDF'den denetlendiği, hangisinin insan doğrulaması veya harici "
                                    "kayıt gerektirdiği.", title_size=36)
        v.addWidget(hdr)
        self.cov_chips = QHBoxLayout()
        self.cov_chips.setSpacing(10)
        v.addLayout(self.cov_chips)
        card = Card(padding=16, spacing=8)
        self.tbl_cov = QTableWidget(0, 5)
        self.tbl_cov.setHorizontalHeaderLabels(["No", "Denetim", "Kurallar", "Harici kayıt", "Not"])
        self.tbl_cov.verticalHeader().setVisible(False)
        self.tbl_cov.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tbl_cov.setShowGrid(False)
        self.tbl_cov.setAlternatingRowColors(True)
        self.tbl_cov.setWordWrap(True)
        card.lay.addWidget(self.tbl_cov)
        v.addWidget(card, 1)
        return page

    @staticmethod
    def _fit_table(t: QTableWidget, widths: list):
        hh = t.horizontalHeader()
        for i, w in enumerate(widths):
            if i < t.columnCount():
                hh.setSectionResizeMode(i, QHeaderView.Interactive)
                t.setColumnWidth(i, w)
        hh.setStretchLastSection(True)
        t.setWordWrap(True)
        t.resizeRowsToContents()

    def _fill_coverage(self):
        rows = self.cat.coverage_matrix()
        self.tbl_cov.setRowCount(len(rows))
        counts = {}
        colors = {"PDF'den denetlenir": SEV["Uygun"], "İnsan doğrulaması gerekir": SEV["Doğrulanması gerekiyor"],
                  "Harici kaynak gerekir": SEV["MAJOR"]}
        for i, r in enumerate(rows):
            counts[r["check"]] = counts.get(r["check"], 0) + 1
            fg, bg = colors.get(r["check"], (TEXT, CHIP_BG))
            for j, val in enumerate([r["no"], r["check"], ", ".join(r["rules"]), r["external"], r["note"]]):
                self.tbl_cov.setItem(i, j, _item(val, fg if j == 1 else None, bg if j == 1 else None, bold=(j == 1)))
        self._fit_table(self.tbl_cov, [52, 210, 340, 280, 300])
        while self.cov_chips.count():
            it = self.cov_chips.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for k in ("PDF'den denetlenir", "İnsan doğrulaması gerekir", "Harici kaynak gerekir"):
            fg, bg = colors[k]
            self.cov_chips.addWidget(chip(f"{counts.get(k, 0)} · {k}", fg, bg, 13, 600))
        self.cov_chips.addStretch(1)

    # ------------------------------------------------------------ Kullanım rehberi
    def _page_help(self):
        sc, v = self._scroll_page()
        hdr, _t = self._page_header("ADIM ADIM", "Kullanım rehberi",
                                    "Çizimleri seçin, hataları görün, düzeltip onaylayın, raporlayın; kodları Excel ile toplu dönüştürün.",
                                    title_size=36)
        v.addWidget(hdr)
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(20)
        for i, (no, title, text) in enumerate(HELP_STEPS):
            c = Card(padding=22, spacing=8)
            top = QHBoxLayout()
            n = QLabel(no)                               # adım numarası antet hücresi gibi (sıra gerçek bir sıra)
            n.setObjectName("StepNo")
            n.setFixedSize(30, 30)
            n.setAlignment(Qt.AlignCenter)
            n.setFont(font_pt(11, True, mono=True))
            themed(n, "QLabel#StepNo {{ background: {sheet}; color: {ink}; border: 1.5px solid {frame}; }}")
            top.addWidget(n)
            top.addSpacing(6)
            top.addWidget(label(title, 16.5, 600, TITLE), 1)
            c.lay.addLayout(top)
            c.lay.addWidget(label(text, 13.5, 400, TEXT_SOFT, wrap=True))
            c.lay.addStretch(1)
            grid.addWidget(c, i // 2, i % 2)
        v.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(20)
        notes = Card(padding=24, spacing=10)
        notes.lay.addWidget(card_header("Bilinmesi gerekenler"))
        for t in HELP_NOTES:
            notes.lay.addWidget(label("•  " + t, 13.5, 400, TEXT_SOFT, wrap=True))
        row.addWidget(notes, 3)
        keys = Card(padding=24, spacing=10)
        keys.lay.addWidget(card_header("Klavye kısayolları"))
        for k, t in SHORTCUTS:
            r = QHBoxLayout()
            kk = QLabel(k)
            kk.setFont(font_pt(9, True, mono=True))
            themed(kk, "color: {ink}; background: {board}; border: 1px solid {sheet_line}; padding: 2px 8px;")
            r.addWidget(kk)
            r.addSpacing(8)
            r.addWidget(label(t, 13.5, 400, TEXT_SOFT), 1)
            keys.lay.addLayout(r)
        keys.lay.addStretch(1)
        row.addWidget(keys, 2)
        v.addLayout(row)
        v.addStretch(1)
        return sc

    # ------------------------------------------------------------ pano doldurma
    def _dash_run(self):
        if self.cb_dash_run.currentIndex() == 1 and self.out_run:
            return self.out_run
        return self.run

    @staticmethod
    def _clear(layout):
        while layout.count():
            it = layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                MainWindow._clear(it.layout())

    def update_badges(self):
        self.nav["inspect"].set_badge(len(self.run.docs) if self.run else 0)
        self.nav["fix"].set_badge(len(self.draft.edits))

    def fill_dashboard(self):
        run = self._dash_run()
        has = bool(run and run.docs)
        self.empty_card.setVisible(not has and self._thread is None)
        for w in self._dash_content:
            w.setVisible(has)
        themed(self.lbl_dash_note, "color: {ink2}; background: transparent;")
        if not has:
            self.dash_tb.set_cells([])
            self.tbl_dash_prio.setRowCount(0)
            return
        rep = build_report(run, self.cat)
        s = rep.summary
        g = s["gruplar"]
        sv = s["seviye"]
        tot = max(1, s["toplam_pdf"])
        ts = getattr(run, "finished", 0) or getattr(run, "started", 0)
        when = __import__("datetime").datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M") if ts else ""
        src = ", ".join(Path(r).name for r in (getattr(run, "roots", None) or [])[:2])
        note = f"{s['toplam_pdf']} PDF, {s['toplam_sayfa']} sayfa" + (f" · {src}" if src else "")
        if when:
            note += f" · {when}"
        self.dash_head.set_note(note)
        self.dash_tb.set_cells([
            ("TOPLAM PDF", s["toplam_pdf"], f"{s['toplam_sayfa']} sayfa", None, 1.0),
            ("UYGUN", g[RES_OK], f"%{round(100 * g[RES_OK] / tot)}", "OK", 1.0),
            ("HATALI", g[RES_FAIL], f"%{round(100 * g[RES_FAIL] / tot)}", "KRİTİK", 1.0),
            ("DOĞRULANACAK", s["dogrulama_sayisi"], "hata sayılmaz", "VERIFY", 1.15),
            ("KRİTİK", sv[SEV_KRITIK], "önce bunlar" if sv[SEV_KRITIK] else "", "KRİTİK", 0.9),
            ("MAJOR", sv[SEV_MAJOR], "", "MAJOR", 0.9),
            ("MINOR", sv[SEV_MINOR], "", "MINOR", 0.9)])
        parts = [("OK", g[RES_OK], "Uygun"), ("KRİTİK", g[RES_FAIL], "Hatalı"), ("VERIFY", g[RES_VERIFY], "Doğrulanacak")]
        other = g[RES_UNREAD] + g[RES_OUT]
        if other:
            parts.append(("NA", other, "İncelenemedi / kapsam dışı"))
        self.dash_scale.set_parts([x for x in parts if x[1]])
        # en sık hata türleri: ölçü çizgisi; seviye o türdeki en ağır bulgu
        order = {SEV_KRITIK: 0, SEV_MAJOR: 1, SEV_MINOR: 2}
        worst: dict = {}
        for d in run.docs:
            for f in d.errors:
                t = self.cat.rule(f.rule_id).get("title", f.rule_id)
                if t not in worst or order.get(f.severity, 3) < order.get(worst[t], 3):
                    worst[t] = f.severity
        self._clear(self.issues_box)
        top = s["en_sik"][:5]
        if not top:
            ok = QLabel("Kesin hata yok.")
            themed(ok, "color: {ink2}; background: transparent;")
            self.issues_box.addWidget(ok)
        mx = max((n for _t, n in top), default=1)
        for t, n in top:
            self.issues_box.addWidget(DimRow(t, n, mx, worst.get(t, SEV_MINOR)))
        # düzeltme önceliği
        def prio(d):
            return (-sum(f.severity == SEV_KRITIK for f in d.errors), -sum(f.severity == SEV_MAJOR for f in d.errors),
                    -len(d.errors), -len(d.verifications), d.doc_key)

        docs = [d for d in sorted(run.docs, key=prio) if d.errors or d.verifications]
        t = self.tbl_dash_prio
        t.setRowCount(len(docs))
        self._dash_prio_docs = docs
        for r, d in enumerate(docs):
            sev = min((f.severity for f in d.errors), key=lambda x: order.get(x, 3), default=None)
            first = (d.errors or d.verifications)[0]
            vals = [re.sub(r"(?i)\.pdf$", "", re.split(r"[/!]+", d.doc_key)[-1]),
                    sev or RES_VERIFY, self.cat.rule(first.rule_id).get("title", first.rule_id),
                    str(len(d.errors) + len(d.verifications))]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c == 0:
                    it.setToolTip(d.doc_key)
                t.setItem(r, c, it)

    def _dash_prio_clicked(self, row: int, _col: int = 0):
        docs = getattr(self, "_dash_prio_docs", [])
        if 0 <= row < len(docs):
            self._open_doc_from_dash(docs[row])

    def _open_doc_from_dash(self, d):
        self.navigate("inspect")
        self.select_doc(d, 1)
        self.cb_file.setCurrentText(d.doc_key)

    # ------------------------------------------------------------ girdi
    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Denetlenecek klasörü seçin", self.settings.value("last_dir", ""))
        if d:
            self.settings.setValue("last_dir", d)
            self.start_audit([d])

    def choose_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "PDF veya paket seçin", self.settings.value("last_dir", ""),
                                             "PDF ve paketler (*.pdf *.PDF *.zip *.ZIP);;Tüm dosyalar (*.*)")
        if fs:
            self.settings.setValue("last_dir", str(Path(fs[0]).parent))
            self.start_audit(fs)

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        paths = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.start_audit(paths)

    def start_audit(self, paths):
        if self._thread is not None:
            QMessageBox.information(self, APP_NAME, "Önceki işlem sürüyor. Bitmesini bekleyin veya iptal edin.")
            return
        if self.draft.edits and QMessageBox.question(self, APP_NAME, "Taslaktaki düzeltmeler silinecek. Devam edilsin mi?") != QMessageBox.Yes:
            return
        self.draft = Draft()
        self.refresh_draft()
        self.auditor = Auditor(self.cat)
        outs = [self.settings.value("out_dir", "")] if self.settings.value("out_dir", "") else []
        self._worker = AuditWorker(self.auditor, paths, self.refs.hashes(), outs)
        self._run_thread(self._worker, self.on_audit_done)
        self._worker.progress.connect(self.on_progress)
        self.navigate("dash")
        self.empty_card.hide()
        self.progress_card.show()
        self.lbl_prog_title.setText("Denetim sürüyor")
        self.bar.setMaximum(0)
        self.lbl_progress.setText("Envanter oluşturuluyor…")

    def _run_thread(self, worker, done_slot):
        self._thread = QThread(self)
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.done.connect(done_slot)
        worker.failed.connect(self.on_failed)
        worker.done.connect(self._thread.quit)
        worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_finished)
        self.a_cancel.setEnabled(True)
        self.btn_cancel.setEnabled(True)
        QApplication.setOverrideCursor(Qt.BusyCursor)
        self._thread.start()

    def _thread_finished(self):
        self.a_cancel.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        QApplication.restoreOverrideCursor()
        if self._thread:
            self._thread.deleteLater()
        self._thread = None
        self.progress_card.hide()
        self.fill_dashboard()

    def cancel_work(self):
        if self._worker is not None:
            self._worker.cancelled = True
            self.lbl_progress.setText("İptal ediliyor…")

    def on_progress(self, st: dict):
        total = st["pages_total"]
        done = max(0, st["discovered"] - st["pending"])
        cur = re.sub(r"(?i)\.pdf$", "", re.split(r"[/\\!]+", str(st.get("current") or ""))[-1])
        self.lbl_progress.setText(
            f"{done} / {st['discovered']} dosya" + (f"   ·   {cur}" if cur else "") +
            f"\nİncelenen sayfa: {st['pages_inspected']} / {total}   ·   Başarısız: {st['failed']}")
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(st["pages_inspected"])

    def on_failed(self, tb):
        QMessageBox.critical(self, APP_NAME, "Beklenmeyen hata:\n" + tb[-1500:])

    def on_audit_done(self, run: AuditRun):
        self.run = run
        self.out_run = None
        self.cb_runsel.blockSignals(True)
        self.cb_runsel.clear()
        self.cb_runsel.addItems(["Kaynak denetimi"])
        self.cb_runsel.blockSignals(False)
        msg = f"Tarama tamamlandı: {len(run.docs)} PDF."
        if run.cancelled:
            msg = f"Tarama İPTAL edildi; kaldığı dosya: {run.cancelled_at}. Tamamlanan {len(run.docs)} PDF gösteriliyor."
        self.lbl_progress.setText(msg)
        self.statusBar().showMessage(msg)
        self.fill_tree()
        self.cb_file.blockSignals(True)
        self.cb_file.clear()
        self.cb_file.addItem("Tüm dosyalar")
        self.cb_file.addItems([d.doc_key for d in run.docs])
        self.cb_file.blockSignals(False)
        self.fill_findings()
        self.fill_reports()
        self.cb_dash_run.blockSignals(True)
        self.cb_dash_run.clear()
        self.cb_dash_run.addItem("Kaynak denetimi")
        self.cb_dash_run.blockSignals(False)
        self.update_badges()
        if run.docs:
            first = next((d for d in run.docs if d.findings), run.docs[0])
            self.select_doc(first, 1)
        self.fill_dashboard()

    # ------------------------------------------------------------ ağaç
    def fill_tree(self):
        self.tree.clear()
        for d in self.run.docs:
            it = QTreeWidgetItem([re.sub(r"(?i)\.pdf$", "", re.split(r"[/!]+", d.doc_key)[-1]), d.status])
            it.setForeground(1, QBrush(QColor(COL.get(d.status, "#0F172A"))))
            it.setData(0, Qt.UserRole, (d.doc_key, 1))
            it.setToolTip(0, f"{d.doc_key}\n{d.control or d.error}")
            for p in d.pages:
                n_err = sum(1 for f in d.errors if f.page == p.page)
                n_ver = sum(1 for f in d.verifications if f.page == p.page)
                c = QTreeWidgetItem([f"Sayfa {p.page} — {p.page_type}", f"{n_err} hata, {n_ver} doğrulama" if (n_err or n_ver) else ("Uygun" if p.in_scope else "Kapsam dışı")])
                c.setData(0, Qt.UserRole, (d.doc_key, p.page))
                it.addChild(c)
            self.tree.addTopLevelItem(it)
        inv = self.run.inventory
        if inv and (inv.problems or inv.skipped_refs):
            it = QTreeWidgetItem(["PDF dışı / okunamayan girdiler", str(len(inv.problems))])
            for pth, kind, why in inv.problems:
                it.addChild(QTreeWidgetItem([pth, f"{kind}: {why}"]))
            for r in inv.skipped_refs:
                it.addChild(QTreeWidgetItem([str(r), "Referans talimat (denetim dışı)"]))
            self.tree.addTopLevelItem(it)

    def on_tree(self, item, _col):
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        d = self.doc_by_key(data[0])
        if d:
            self.select_doc(d, data[1])

    def doc_by_key(self, key):
        runs = [self.run] + ([self.out_run] if self.out_run else [])
        for r in runs:
            if r is None:
                continue
            for d in r.docs:
                if d.doc_key == key:
                    return d
        return None

    def select_doc(self, d, page=1):
        self.cur_res = d
        self.inspect_empty.setVisible(False)
        if self._doc_key != d.doc_key or self._doc is None:
            if self._doc is not None:
                self._doc.close()
            self._doc = None
            self._doc_key = d.doc_key
            if d.page_count:
                try:
                    self._doc = open_res(d)
                except Exception as e:  # noqa: BLE001
                    self.lbl_page.setText(f"Açılamadı: {e}")
        self.fill_fields()
        self.goto_page(page)

    def goto_page(self, page):
        d = self.cur_res
        if d is None or self._doc is None:
            self.view.scene().clear()
            self.lbl_page.setText(f"{d.doc_key if d else ''} — görüntülenemiyor ({d.error if d else ''})")
            return
        page = max(1, min(page, self._doc.page_count))
        self.cur_page = page
        self.view.show_page(self._doc, page)
        self._update_draft_view()
        pr = d.pages[page - 1] if page - 1 < len(d.pages) else None
        ptype = pr.page_type if pr else ""
        self.lbl_page.setText(f"Sayfa <b>{page}</b> / {self._doc.page_count} · {ptype} · "
                              f"<span style='color:{COL.get(d.status, TEXT)}; font-weight:600'>{d.status}</span>")
        self.lbl_doc_title.setText(re.sub(r"(?i)\.pdf$", "", re.split(r"[/!]+", d.doc_key)[-1]))
        self.lbl_doc_title.setToolTip(d.doc_key)
        if pr and pr.title_block:
            self.view.mark(pr.title_block, color="#64748B", width=1, zoom=False)
        self._mark_numbers = {}
        n = 0
        for f in d.findings:
            if f.page == page and f.rect and f.status in (ST_ERROR, ST_VERIFY):
                n += 1
                self._mark_numbers[f.id] = n
                key = severity_key(f.severity) if f.status == ST_ERROR else "VERIFY"
                self.view.mark(f.rect, color=PAPER_SEV[key], dashed=f.status == ST_VERIFY, zoom=False, number=n,
                               style="cloud")
        self._refresh_overlay()

    # ------------------------------------------------------------ bulgular
    def _all_findings(self):
        if not self.run:
            return []
        return [(d, f) for d in self.run.docs for f in d.findings if f.status in (ST_ERROR, ST_VERIFY)]

    def fill_findings(self):
        q = fold(self.ed_search.text())
        fsel = self.cb_file.currentText()
        lsel = self.cb_level.currentText()
        ssel = self.cb_state.currentText()
        rows = []
        for d, f in self._all_findings():
            if fsel and fsel != "Tüm dosyalar" and d.doc_key != fsel:
                continue
            if lsel in (SEV_KRITIK, SEV_MAJOR, SEV_MINOR) and f.severity != lsel:
                continue
            if ssel == "Hata" and f.status != ST_ERROR:
                continue
            if ssel == "Doğrulanması gerekiyor" and f.status != ST_VERIFY:
                continue
            if q and q not in fold(" ".join([d.doc_key, f.field, f.current, f.error, f.suggestion, f.rule_id])):
                continue
            rows.append((d, f))
        order = {SEV_KRITIK: 0, SEV_MAJOR: 1, SEV_MINOR: 2, None: 3}
        rows.sort(key=lambda x: (order[x[1].severity], x[0].doc_key, x[1].page))
        t = self.tbl_find
        t.setRowCount(len(rows))
        for i, (d, f) in enumerate(rows):
            label = f.severity if f.status == ST_ERROR else "Doğrulanması gerekiyor"
            key = f.severity if f.status == ST_ERROR else ST_VERIFY
            t.setItem(i, 0, _item(label, data=(d.doc_key, f.id)))
            t.setItem(i, 1, _item(d.doc_key))
            t.setItem(i, 2, _item(f.page))
            t.setItem(i, 3, _item(f.field))
            t.setItem(i, 4, _item(f.error))
            t.setItem(i, 5, _item(f.rule_id))
        t.resizeColumnsToContents()
        t.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)

    def _selected_finding(self):
        rows = self.tbl_find.selectionModel().selectedRows() if self.tbl_find.selectionModel() else []
        if not rows:
            return None, None
        key, fid = self.tbl_find.item(rows[0].row(), 0).data(Qt.UserRole)
        d = self.doc_by_key(key)
        f = next((x for x in d.findings if x.id == fid), None) if d else None
        return d, f

    def on_finding(self):
        d, f = self._selected_finding()
        if not f:
            return
        if self.cur_res is not d or self.cur_page != f.page:
            self.select_doc(d, f.page)
        self.goto_page(f.page)
        if f.rect:
            self.view.zoom_to(f.rect)                 # bulut ve numara goto_page'de çizildi
        label = f"{f.severity} — kesin hata" if f.status == ST_ERROR else "Doğrulanması gerekiyor — hata sayısına katılmaz"
        key = f.severity if f.status == ST_ERROR else ST_VERIFY
        self.lbl_badge.setText(label)
        self.lbl_badge.setStyleSheet(f"color:{COL[key]};background:{BG_COL[key]};border-radius:6px;padding:4px 10px;")
        self.det["layer"].setText(f.layer_text if f.layer_text is not None else "(metin katmanı yok)")
        self.det["ocr"].setText(f.ocr_text if f.ocr_text is not None else "(OCR gerekmedi)")
        self.det["cur"].setText(f.current)
        self.det["err"].setText(f.error)
        self.det["sug"].setText(f.suggestion or "—")
        self.det["rule"].setText(f"{f.rule_id} — {self.cat.rule(f.rule_id).get('title', '')}\n{f.basis}")
        self.det["meth"].setText(f.method)
        self.det["need"].setText(f.needed_evidence or "—")
        if f.rect and self._doc is not None:
            try:
                png = crop_page_png(self._doc[f.page - 1], f.rect, dpi=220, margin=12)   # çözümlemesiz, hızlı
                pm = _png_pixmap(png)
                self.img_crop.setPixmap(pm.scaledToWidth(min(pm.width(), 620), Qt.SmoothTransformation))
            except Exception as e:  # noqa: BLE001
                self.img_crop.setText(f"Yakın plan üretilemedi: {e}")
        else:
            self.img_crop.setText("Bu bulgunun tek bir hücresi yok")

    def open_basis(self):
        d, f = self._selected_finding()
        if not f:
            return
        m = re.search(r"(TA\d{3})[^;]*?s\.\s?(\d+)", f.basis)
        if not m:
            QMessageBox.information(self, APP_NAME, f"Bu bulgunun dayanağı bir talimat sayfası değil:\n{f.basis}")
            return
        doc_no, page = m.group(1), int(m.group(2))
        path = self.refs.path_for(doc_no)
        if not path:
            QMessageBox.information(self, APP_NAME, f"{doc_no} bağlı değil. 'Referans talimatlar' sekmesinden yerel PDF'i bağlayın.")
            return
        RefViewer(self, path, page, f"{doc_no} s.{page}").exec()

    def fix_selected(self):
        d, f = self._selected_finding()
        if not f:
            return
        if f.field_key.startswith("OV:"):
            QMessageBox.information(self, APP_NAME, "Bu bulgu çizim geometrisine aittir: Kaynak çizim gerekli.\n"
                                    "Uygulama görünüş taşıyarak, ölçekleyerek veya ölçü yazısını kaydırarak çizimi "
                                    f"değiştirmez.\n\nÖnerilen düzeltme (CAD'de):\n{f.suggestion}")
            return
        self.tabs.setCurrentIndex(1)
        for r in range(self.tbl_fields.rowCount()):
            data = self.tbl_fields.item(r, 0).data(Qt.UserRole)
            if data and data[0] == f.page and data[1] == f.field_key:
                self.tbl_fields.selectRow(r)
                self.tbl_fields.scrollToItem(self.tbl_fields.item(r, 0))
                if f.suggestion and not f.suggestion.startswith(("Gerçek", "Değeri", "İlk", "Hangi", "Yakın", "Sayfa")):
                    self.ed_new.setText(f.suggestion.split("  ")[0])
                self.ed_reason.setText(f"{f.rule_id}: {f.error}")
                return
        QMessageBox.information(self, APP_NAME, "Bu bulgu tek bir antet hücresine bağlı değil; çizim üzerinde 'Elle alan seç' ile bölgeyi gösterebilirsiniz.")

    # ------------------------------------------------------------ alanlar / taslak
    def fill_fields(self):
        d = self.cur_res
        t = self.tbl_fields
        t.setRowCount(0)
        if not d:
            return
        rows = []
        for p in d.pages:
            if not p.title_block and not any(fv.manual for fv in p.fields.values()):
                continue
            for key, fv in p.fields.items():
                sug = ""
                for f in d.findings:
                    if f.page == p.page and f.field_key == key and f.suggestion:
                        sug = f.suggestion
                        break
                cur = "(alan yok)" if not fv.found else ("(boş)" if fv.state == "blank" else ("(okunamadı)" if fv.state == "unreadable" else fv.raw))
                rows.append((p.page, key, fv, cur, sug))
        t.setRowCount(len(rows))
        for i, (pg, key, fv, cur, sug) in enumerate(rows):
            ed = fv.editability if fv.found else ED_MANUAL
            reason = fv.edit_reason if fv.found else "Hücre bulunamadı; çizimde alanı elle seçin"
            t.setItem(i, 0, _item(pg, data=(pg, key)))
            t.setItem(i, 1, _item(fv.label))
            t.setItem(i, 2, _item(cur))
            t.setItem(i, 3, _item(sug))
            colr = {ED_OK: "#047857", ED_PROTECTED: "#6D28D9", ED_MANUAL: "#B45309", ED_SOURCE: "#B91C1C"}.get(ed, "#0F172A")
            t.setItem(i, 4, _item(ed, colr, bold=True))
            t.setItem(i, 5, _item(reason))
        t.resizeColumnsToContents()
        for col, wmax in ((2, 170), (3, 170)):
            if t.columnWidth(col) > wmax:
                t.setColumnWidth(col, wmax)
        t.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        t.verticalHeader().setDefaultSectionSize(24)

    def on_field(self):
        rows = self.tbl_fields.selectionModel().selectedRows()
        if not rows or not self.cur_res:
            return
        pg, key = self.tbl_fields.item(rows[0].row(), 0).data(Qt.UserRole)
        fv = self.cur_res.pages[pg - 1].fields[key]
        self._edit_target = (pg, key)
        if self.cur_page != pg:
            self.goto_page(pg)
        if fv.cell:
            self.view.mark(fv.cell, color="#0EA5E9", width=3, zoom=True)
        self.lbl_edit_field.setText(f"Sayfa {pg} — {fv.label}  [{fv.editability}]")
        self.lbl_old.setText("(boş)" if fv.state == "blank" else fv.raw)
        existing = next((e for e in self.draft.edits if e.key() == (self.cur_res.doc_key, pg, key)), None)
        self.ed_new.blockSignals(True)
        self.ed_new.setText(existing.new if existing else "")
        self.ed_new.blockSignals(False)
        self.chk_verified.setChecked(False)
        self.ed_reason.clear()
        note = ""
        if key == "PARCA_NO":
            note = ("Kimlik değişikliği: parça kodu değişirse dosya adı ve sağ üst revizyon kaydı birlikte güncellenmelidir. "
                    "Yeni revizyon otomatik üretilmez; revizyon bloğu ayrıca ve açıkça seçilirse düzenlenir.")
        elif fv.editability == ED_PROTECTED:
            note = "İlk çizen/kontrol/onay kaydı günlük düzenlemede korunur (TA100, madde 21)."
        elif key in ("CIZEN", "KONTROL", "ONAY") and fv.state == "blank":
            note = "Boş ilk kimlik kaydı yalnız doğrulanmış kaynakla tamamlanabilir: kutuyu işaretleyin ve gerekçe yazın."
        self.lbl_identity.setText(note)
        enabled = fv.editability in (ED_OK,) or (fv.manual and fv.editability != ED_SOURCE)
        if key in ("CIZEN", "KONTROL", "ONAY") and fv.state == "blank":
            enabled = True
        self.btn_add.setEnabled(enabled)
        self.ed_new.setEnabled(enabled)
        if not enabled:
            self.lbl_fit.setText(f"Bu alan düzenlenemez: {fv.edit_reason}")
        self.update_preview()

    def use_suggestion(self):
        if not self._edit_target or not self.cur_res:
            return
        pg, key = self._edit_target
        for f in self.cur_res.findings:
            if f.page == pg and f.field_key == key and f.suggestion:
                self.ed_new.setText(f.suggestion.split("  ")[0])
                return
        QMessageBox.information(self, APP_NAME, "Bu alan için öneri yok.")

    def _make_edit(self):
        pg, key = self._edit_target
        fv = self.cur_res.pages[pg - 1].fields[key]
        return Edit(self.cur_res.doc_key, pg, key, fv.label, fv.cell, fv.label_rect,
                    "(boş)" if fv.state == "blank" else fv.raw, self.ed_new.text(), self.ed_reason.text(),
                    verified_source=self.chk_verified.isChecked())

    def update_preview(self):
        if not self._edit_target or not self.cur_res:
            return
        pg, key = self._edit_target
        fv = self.cur_res.pages[pg - 1].fields[key]
        if not fv.cell:
            self.img_before.setText("Hücre yok")
            self.img_after.setText("")
            return
        edits = [e for e in self.draft.for_doc(self.cur_res.doc_key) if e.page == pg and e.field_key != key]
        if self.ed_new.text() != "" or fv.state != "blank":
            if self.ed_new.text():
                edits.append(self._make_edit())
        req = (self.cur_res, edits, pg, fv.cell, key)
        self.lbl_fit.setText("Önizleme hazırlanıyor…")
        themed(self.lbl_fit, "color:{ink3};")
        if self._pv_busy:
            self._pv_pending = req                      # yalnız en son istek işlenir
            return
        self._start_preview(req)

    def _start_preview(self, req):
        """Önce/sonra önizlemesi arka planda (büyük çizimlerde arayüz donmasın)."""
        res, edits, pg, cell, key = req
        self._pv_busy = True
        self._pv_seq += 1
        seq, sig, cat = self._pv_seq, self._pv_sig, self.cat

        def work():
            try:
                out, err = preview(res, edits, pg, cell, dpi=150, catalog=cat), ""
            except Exception as e:  # noqa: BLE001
                out, err = None, str(e) or type(e).__name__
            try:
                sig.done.emit(seq, key, out, err)
            except RuntimeError:
                pass                                   # pencere kapandı

        threading.Thread(target=work, daemon=True).start()

    def _preview_done(self, seq, key, out, err):
        self._pv_busy = False
        if self._pv_pending is not None:
            req, self._pv_pending = self._pv_pending, None
            self._start_preview(req)
            return
        if seq != self._pv_seq or not self._edit_target or self._edit_target[1] != key:
            return
        if err or out is None:
            self.lbl_fit.setText(f"Önizleme üretilemedi: {err}")
            return
        try:
            before, after, outs = out
            wmax = max(160, self.img_before.width() - 10)
            self.img_before.setPixmap(_png_pixmap(before).scaled(wmax, 98, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.img_after.setPixmap(_png_pixmap(after).scaled(wmax, 98, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            mine = [o for o in outs if o.edit.field_key == key]
            if mine:
                o = mine[0]
                self.lbl_fit.setText(("✓ " if o.ok else "✗ ") + (o.fit.message if o.fit else o.message) + f" · {o.method}")
                themed(self.lbl_fit, "color:{sev_OK};font-weight:600;" if o.ok else "color:{sev_KRİTİK};font-weight:600;")
            else:
                self.lbl_fit.setText("")
        except Exception as e:  # noqa: BLE001
            self.lbl_fit.setText(f"Önizleme üretilemedi: {e}")

    def add_to_draft(self):
        if not self._edit_target or not self.cur_res:
            return
        pg, key = self._edit_target
        fv = self.cur_res.pages[pg - 1].fields[key]
        new = self.ed_new.text()
        if new == fv.raw:
            QMessageBox.information(self, APP_NAME, "Yeni değer eskisiyle aynı.")
            return
        if key in ("CIZEN", "KONTROL", "ONAY"):
            if fv.state == "value":
                QMessageBox.warning(self, APP_NAME, "İlk çizen/kontrol/onay kaydı korunur; değiştirilemez.")
                return
            if not (self.chk_verified.isChecked() and self.ed_reason.text().strip()):
                QMessageBox.warning(self, APP_NAME, "Boş kimlik kaydı yalnız doğrulanmış kaynakla ve gerekçeyle tamamlanabilir.")
                return
        if key == "TARIH" and not self.ed_reason.text().strip():
            self.ed_reason.setText("Tarih biçim düzeltmesi")
        self.draft.add(self._make_edit())
        self.refresh_draft()
        self.statusBar().showMessage(f"Taslağa eklendi: s.{pg} {fv.label} → {new}")

    def _offer_pending_edit(self):
        """Yazılmış ama onaylanmamış yeni değer varsa taslağa eklemeyi önerir."""
        if not self._edit_target or not self.cur_res or not self.ed_new.isEnabled():
            return
        new = self.ed_new.text()
        pg, key = self._edit_target
        fv = self.cur_res.pages[pg - 1].fields[key]
        if not new.strip() or new == fv.raw:
            return
        cur = next((e for e in self.draft.edits if e.key() == (self.cur_res.doc_key, pg, key)), None)
        if cur is not None and cur.new == new:
            return
        ans = QMessageBox.question(self, APP_NAME, f"{fv.label} için yazdığınız '{new}' değeri henüz taslakta değil. "
                                                   f"Taslağa eklenip PDF'e yazılsın mı?")
        if ans == QMessageBox.Yes:
            self.add_to_draft()

    def refresh_draft(self):
        if hasattr(self, "nav"):
            self.nav["fix"].set_badge(len(self.draft.edits))
        self.lst_draft.clear()
        for e in self.draft.edits:
            it = QListWidgetItem(f"{e.doc_key} · s.{e.page} · {e.field_label}: '{e.old}' → '{e.new}'" + (f"  ({e.reason})" if e.reason else ""))
            it.setData(Qt.UserRole, e.key())
            self.lst_draft.addItem(it)
        self._update_draft_view()

    def _update_draft_view(self):
        """Taslaktaki değişiklikleri ana çizimde gösterir: belleğe alınmış kopyaya editörün yazma yoluyla uygulanır ve
        arka planda çizilir. Kaynak PDF'e yazılmaz. Taslak yoksa özgün sayfa gösterilir."""
        if not hasattr(self, "_dv_sig"):
            self._dv_sig = _PreviewSignals()
            self._dv_sig.done.connect(self._draft_view_done)
            self._dv_busy, self._dv_seq, self._dv_shown = False, 0, False
        if not self.cur_res or self._doc is None or not hasattr(self, "view"):
            return
        pg = self.cur_page
        edits = [e for e in self.draft.for_doc(self.cur_res.doc_key) if e.page == pg]
        self._dv_seq += 1
        seq = self._dv_seq
        if not edits:
            self._dv_busy = False
            if self._dv_shown:
                pix = self._doc[pg - 1].get_pixmap(dpi=self.view.dpi, alpha=False)
                self.view.set_page_image(QImage(pix.samples, pix.width, pix.height, pix.stride,
                                                QImage.Format_RGB888).copy())
                self.view.marks = [m for m in self.view.marks if not getattr(m, "_draft", False)]
                for it in [i for i in self.view.scene().items() if getattr(i, "_draft", False)]:
                    self.view.scene().removeItem(it)
            self._dv_shown = False
            self.lbl_view_state.setText("")
            return
        self._dv_busy = True
        self.lbl_view_state.setText("Taslak görünümü hazırlanıyor…")
        res, cat, dpi, sig = self.cur_res, self.cat, self.view.dpi, self._dv_sig

        def work():
            from .editor import apply_in_memory, source_bytes
            try:
                d = fitz.open(stream=source_bytes(res), filetype="pdf")
                try:
                    outs = apply_in_memory(d, edits, cat)
                    pix = d[pg - 1].get_pixmap(dpi=dpi, alpha=False)
                    png = pix.tobytes("png")
                finally:
                    d.close()
                ok = [o.edit.cell for o in outs if o.ok and o.edit.cell]
                bad = [f"{o.edit.field_label}: {o.message}" for o in outs if not o.ok]
                out, err = (png, ok, bad), ""
            except Exception as e:  # noqa: BLE001
                out, err = None, str(e) or type(e).__name__
            try:
                sig.done.emit(seq, str(pg), out, err)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _draft_view_done(self, seq, pg, out, err):
        if seq != getattr(self, "_dv_seq", -1):
            return
        self._dv_busy = False
        if str(self.cur_page) != pg:
            return
        if err or out is None:
            self.lbl_view_state.setText(f"Taslak görünümü üretilemedi: {err}")
            return
        png, cells, bad = out
        img = QImage.fromData(png, "PNG")
        self.view.set_page_image(img)
        self._dv_shown = True
        for c in cells:
            self.view.mark(c, color="#059669", dashed=True, width=3, zoom=False)
            self.view.marks[-1]._draft = True
        n = len(cells)
        txt = (f"Taslak görünümü: bu sayfada onaylanan {n} değişiklik gösteriliyor (yeşil kesikli çerçeve). "
               f"PDF'e henüz yazılmadı; kaynak dosya değişmedi.")
        if bad:
            txt += " Uygulanamayan: " + "; ".join(bad)
        self.lbl_view_state.setText(txt)

    def draft_remove(self):
        it = self.lst_draft.currentItem()
        if not it:
            return
        k = it.data(Qt.UserRole)
        e = next((x for x in self.draft.edits if x.key() == k), None)
        if e:
            self.draft.remove(e)
            self.refresh_draft()

    def draft_undo(self):
        if self.draft.undo():
            self.refresh_draft()
            self.update_preview()

    def draft_cancel(self):
        if self.draft.edits and QMessageBox.question(self, APP_NAME, "Taslaktaki tüm düzeltmeler iptal edilsin mi?") == QMessageBox.Yes:
            self.draft.cancel()
            self.refresh_draft()

    # ------------------------------------------------------------ PDF üretimi
    def create_corrected(self):
        if not self.cur_res:
            return
        self._offer_pending_edit()
        edits = self.draft.for_doc(self.cur_res.doc_key)
        if not edits:
            others = sorted({e.doc_key for e in self.draft.edits})
            msg = "Seçili belge için taslakta düzeltme yok."
            if others:
                msg += "\nTaslakta düzeltmesi olan belgeler: " + ", ".join(others)
            QMessageBox.information(self, APP_NAME, msg)
            return
        out = QFileDialog.getExistingDirectory(self, "Düzeltilmiş PDF'lerin yazılacağı çıktı klasörü",
                                               self.settings.value("out_dir", ""))
        if not out:
            return
        self.settings.setValue("out_dir", out)
        newname = suggested_filename(edits, self.cur_res)
        if newname:
            r = QMessageBox.question(self, APP_NAME,
                                     f"Parça kodu değiştirildi. Yeni kodla uyumlu dosya adı:\n\n{newname}\n\n"
                                     "Çıktı bu adla kaydedilsin mi? (Hayır: özgün ad korunur)")
            newname = newname if r == QMessageBox.Yes else None
        self._worker = WriteWorker(self.cur_res, edits, out, Auditor(self.cat), newname)
        self._run_thread(self._worker, self.on_written)
        self.lbl_progress.setText("Düzeltilmiş PDF yazılıyor ve doğrulanıyor…")

    def on_written(self, wr):
        lines = [("✓ " if c[1] else "✗ ") + f"{c[0]} — {c[2]}" for c in wr.checks]
        for o in wr.outcomes:
            lines.append(("✓ " if o.ok else "✗ ") + f"s.{o.edit.page} {o.edit.field_label}: {o.method} {o.message}")
        txt = "\n".join(lines)
        if wr.ok:
            res = [f"Giderilen bulgular ({len(wr.resolved)}):"] + [f"  • s.{f.page} {f.field}: {f.error}" for f in wr.resolved]
            res += [f"Devam eden bulgular ({len(wr.remaining)}):"] + [f"  • s.{f.page} {f.field}: {f.error}" for f in wr.remaining]
            res += [f"Yeni oluşan bulgular ({len(wr.new)}):"] + [f"  • s.{f.page} {f.field}: {f.error}" for f in wr.new]
            if wr.signed_note:
                res.append("\n" + wr.signed_note)
            if wr.revision_note:
                res.append("\n" + wr.revision_note)
            box = QMessageBox(self)
            box.setWindowTitle("Düzeltilmiş PDF oluşturuldu")
            box.setText(f"Kaydedildi:\n{wr.output_path}\n\nKaynak SHA-256 değişmedi.")
            box.setDetailedText(txt + "\n\n" + "\n".join(res))
            box.setInformativeText("\n".join(res[:14]))
            b_open = box.addButton("Klasörü aç", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() == b_open:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(wr.output_path).parent)))
            # düzenlenen alanları taslaktan çıkar, yeniden denetim sonucunu ayrı rapor olarak ekle
            self.draft.edits = [e for e in self.draft.edits if e.doc_key != self.cur_res.doc_key]
            self.refresh_draft()
            if wr.output_run is not None:
                ores = wr.output_run
                ores.doc_key = f"[Düzeltilmiş] {Path(wr.output_path).name}"
                ores.source_path = wr.output_path
                if self.out_run is None:
                    self.out_run = AuditRun(label="Düzeltilmiş kopya", catalog_version=self.cat.version,
                                            references=self.cat.reference_label())
                    self.cb_runsel.addItem("Düzeltilmiş kopya denetimi")
                    self.cb_dash_run.addItem("Düzeltilmiş kopya denetimi")
                self.out_run.docs = [d for d in self.out_run.docs if d.doc_key != ores.doc_key] + [ores]
            self.lbl_progress.setText(f"Yazıldı ve doğrulandı: {wr.output_path}")
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("PDF yayımlanmadı")
            box.setText(wr.message)
            box.setDetailedText(txt)
            box.exec()
            self.lbl_progress.setText("Düzeltilmiş PDF yayımlanmadı: " + wr.message[:120])

    # ------------------------------------------------------------ elle alan seçimi / tıklama
    def on_page_click(self, x, y):
        d = self.cur_res
        if not d or self.cur_page - 1 >= len(d.pages):
            return
        p = d.pages[self.cur_page - 1]
        for key, fv in p.fields.items():
            if fv.found and fv.cell and fv.cell[0] <= x <= fv.cell[2] and fv.cell[1] <= y <= fv.cell[3]:
                for r in range(self.tbl_fields.rowCount()):
                    if self.tbl_fields.item(r, 0).data(Qt.UserRole) == (p.page, key):
                        self.tabs.setCurrentIndex(1)
                        self.tbl_fields.selectRow(r)
                        return

    def on_region(self, rect):
        d = self.cur_res
        if not d:
            return
        free = "Serbest bölge (ör. sağ üst revizyon bloğu hücresi) — ayrıca ve açıkça düzenlenir"
        region_opts = {"Taşma denetimi: çizim çerçevesi iç sınırı": "frame", "Taşma denetimi: antet bölgesi": "tb",
                       "Taşma denetimi: revizyon bloğu bölgesi": "rev", "Taşma denetimi: BOM bölgesi": "bom"}
        names = [f"{v[0]}" for v in FIELD_DEFS.values()] + [free] + list(region_opts)
        keys = list(FIELD_DEFS)
        choice, ok = QInputDialog.getItem(self, "Elle alan seçimi", "Seçtiğiniz bölge hangi alan?", names, 0, False)
        self.btn_manual.setChecked(False)
        if not ok:
            return
        if choice in region_opts:
            from .audit import save_region_override
            key = region_opts[choice]
            try:
                self.auditor.recheck_overflow(d, self.cur_page, {key: tuple(rect)})
                if d.sha256:
                    save_region_override(d.sha256, self.cur_page, key, rect)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, APP_NAME, f"Sayfa yeniden denetlenemedi: {e}")
                return
            self.btn_overlay.setChecked(True)
            self.fill_tree()
            self.fill_findings()
            self.fill_reports()
            self.fill_dashboard()
            self.goto_page(self.cur_page)
            self.statusBar().showMessage(f"{choice} bu belge için düzeltildi ve sayfa yeniden denetlendi.")
            return
        if choice == free:
            try:
                key = self.auditor.add_free_region(d, self.cur_page, rect)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, APP_NAME, f"Bölge okunamadı: {e}")
                return
            self.fill_fields()
            for r in range(self.tbl_fields.rowCount()):
                if self.tbl_fields.item(r, 0).data(Qt.UserRole) == (self.cur_page, key):
                    self.tabs.setCurrentIndex(1)
                    self.tbl_fields.selectRow(r)
                    self.tbl_fields.scrollToItem(self.tbl_fields.item(r, 0))
            self.view.mark(rect, color="#0EA5E9", width=3, zoom=True)
            return
        key = keys[names.index(choice)]
        try:
            self.auditor.reanalyze_field(d, self.cur_page, key, rect)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, f"Yeniden analiz yapılamadı: {e}")
            return
        self.fill_tree()
        self.fill_findings()
        self.fill_fields()
        self.fill_reports()
        self.goto_page(self.cur_page)
        self.view.mark(rect, color="#0EA5E9", width=3, zoom=True)
        fv = d.pages[self.cur_page - 1].fields[key]
        self.statusBar().showMessage(f"Elle seçilen alan yeniden incelendi: {fv.label} = '{fv.raw}' ({fv.method})")

    # ------------------------------------------------------------ raporlar
    def _report_run(self):
        if self.cb_runsel.currentText() == CONV_RUN_LABEL and getattr(self, "conv_run", None):
            return self.conv_run
        if self.cb_runsel.currentText() == "Düzeltilmiş kopya denetimi" and self.out_run:
            return self.out_run
        return self.run

    def fill_reports(self):
        run = self._report_run()
        self.rep_empty.setVisible(not run)
        self.rep_tb.setVisible(bool(run))
        if not run:
            self.lbl_rep_stats.setText(REP_EMPTY)
            self.sum_view.setHtml(f"<p style='color:{MUTED}'>{REP_EMPTY}</p>")
            return
        rep = build_report(run, self.cat)
        self._rep = rep
        s = rep.summary
        g = s.get("gruplar", {})
        sv_ = s.get("seviye", {})
        self.rep_tb.set_cells([
            ("TOPLAM PDF", s.get("toplam_pdf", 0), f"{s.get('toplam_sayfa', 0)} sayfa", None, 1.0),
            ("UYGUN", g.get(RES_OK, 0), "", "OK", 1.0), ("HATALI", g.get(RES_FAIL, 0), "", "KRİTİK", 1.0),
            ("DOĞRULANACAK", s.get("dogrulama_sayisi", 0), "hata sayılmaz", "VERIFY", 1.15),
            ("KRİTİK", sv_.get(SEV_KRITIK, 0), "", "KRİTİK", 0.9), ("MAJOR", sv_.get(SEV_MAJOR, 0), "", "MAJOR", 0.9),
            ("MINOR", sv_.get(SEV_MINOR, 0), "", "MINOR", 0.9)])
        parts = [f"<b>{s.get('toplam_pdf', 0)} PDF</b> denetlendi",
                 f"<span style='color:{COL[RES_OK]}'>{g.get(RES_OK, 0)} uygun</span>",
                 f"<span style='color:{COL[RES_FAIL]}'>{g.get(RES_FAIL, 0)} hatalı</span>",
                 f"<b>{s.get('toplam_hata', 0)} kesin hata</b>",
                 f"<span style='color:{COL[ST_VERIFY]}'>{s.get('dogrulama_sayisi', 0)} doğrulanacak kayıt</span>"]
        other = sum(v for k, v in g.items() if k not in (RES_OK, RES_FAIL))
        if other:
            parts.append(f"{other} incelenemedi/kapsam dışı/doğrulanacak")
        self.lbl_rep_stats.setText(" · ".join(parts) + f"<br><span style='color:{T['ink3']};font-size:12px'>Kaynak: "
                                   f"{self.cb_runsel.currentText()}. Ayrıntı için aşağıdaki sekmeleri kullanın; "
                                   f"Excel/PDF düğmeleri bütün tabloları indirir.</span>")
        for key in ("t1", "t2", "t3", "t4", "t5"):
            t = self.rt[key]
            rows = getattr(rep, key)
            t.setRowCount(len(rows))
            for i, r in enumerate(rows):
                for j, v in enumerate(r):
                    fg = bg = None
                    if key == "t2" and j == 6:
                        fg, bg = COL.get(v), BG_COL.get(v)
                    if key == "t1" and j == 5:
                        fg, bg = COL.get(v), BG_COL.get(v)
                    if key == "t4" and v == "Var":
                        fg = COL[SEV_MAJOR]
                    if key == "t5" and j == 7:
                        fg, bg = COL.get(v), BG_COL.get(v)
                    t.setItem(i, j, _item(v, fg, bg, bold=bool(fg)))
            self._fit_table(t, {"t1": [48, 300, 96, 440, 92, 170], "t2": [210, 52, 160, 190, 320, 236, 100],
                                "t3": [300, 60, 260, 300], "t4": [300, 60, 240, 96, 96, 96, 110, 120],
                                "t5": [260, 52, 220, 130, 110, 120, 170, 150]}[key])
        self.tbl_ver.setRowCount(len(rep.verifications))
        for i, r in enumerate(rep.verifications):
            for j, v in enumerate(r[:5]):
                self.tbl_ver.setItem(i, j, _item(v))
        self._fit_table(self.tbl_ver, [260, 60, 200, 430, 320])
        rows = []
        for a, b in summary_lines(rep):
            if str(a).startswith("  "):
                rows.append(f"<tr><td style='padding:3px 10px 3px 22px; color:{TEXT_SOFT}'>{str(a).strip()}</td>"
                            f"<td style='padding:3px 8px; color:{TEXT}'>{b}</td></tr>")
            else:
                rows.append(f"<tr><td style='padding:9px 10px 3px 0; color:{TITLE}; font-weight:600'>{a}</td>"
                            f"<td style='padding:9px 8px 3px 8px; color:{TEXT}; font-weight:600'>{b}</td></tr>")
        html = f"<table cellspacing=0 style='font-family:{SANS}; font-size:13px'>" + "".join(rows) + "</table>"
        probs = check_totals(rep)
        if probs:
            html = "<p style='color:#B91C1C'><b>Toplam tutarsızlığı:</b> " + "; ".join(probs) + "</p>" + html
        self.sum_view.setHtml(html)

    def on_t2_row(self, item):
        r = item.row()
        f = self._rep.t2_findings[r]
        d = self.doc_by_key(f.doc_key)
        if d:
            self.navigate("inspect")
            self.tabs.setCurrentIndex(0)
            for i in range(self.tbl_find.rowCount()):
                if self.tbl_find.item(i, 0).data(Qt.UserRole) == (d.doc_key, f.id):
                    self.tbl_find.selectRow(i)
                    return

    def export(self, kind):
        run = self._report_run()
        if not run:
            QMessageBox.information(self, APP_NAME, "Önce bir denetim çalıştırın.")
            return
        rep = build_report(run, self.cat)
        probs = check_totals(rep)
        if probs:
            QMessageBox.warning(self, APP_NAME, "Rapor toplamları tutarsız: " + "; ".join(probs))
        default = str(Path(self.settings.value("out_dir", str(Path.home()))) /
                      f"antet_raporu_{'duzeltilmis' if run is self.out_run else 'kaynak'}.{kind}")
        filt = "Excel (*.xlsx)" if kind == "xlsx" else "PDF (*.pdf)"
        path, _ = QFileDialog.getSaveFileName(self, "Raporu kaydet", default, filt)
        if not path:
            return
        try:
            (export_xlsx if kind == "xlsx" else export_pdf)(rep, path)
            self.statusBar().showMessage(f"Rapor kaydedildi: {path}")
            QMessageBox.information(self, APP_NAME, f"Rapor kaydedildi:\n{path}")
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP_NAME, f"Rapor yazılamadı: {e}")

    # ------------------------------------------------------------ referanslar
    def _refresh_refs(self):
        self._clear(self.refs_box)
        for doc_no, v in self.cat.references().items():
            b = self.refs.refs.get(doc_no)
            c = Card(padding=24, spacing=12)
            top = QHBoxLayout()
            top.setSpacing(14)
            tile = QLabel(doc_no)
            tile.setFixedHeight(40)
            tile.setAlignment(Qt.AlignCenter)
            tile.setStyleSheet(f"background: {TILE_BG}; color: {TITLE}; border: 1px solid #C9D7F5; border-radius: 8px;"
                               f" padding: 0 12px; font-size: 14px; font-weight: 700;")
            top.addWidget(tile)
            tcol = QVBoxLayout()
            tcol.setSpacing(2)
            tcol.addWidget(label(v["title"], 17, 600, TITLE))
            tcol.addWidget(label(f"Katalog revizyonu: Rev.{v['revision']} · {v['date']} · {v['pages']} sayfa", 13, 400, MUTED))
            top.addLayout(tcol, 1)
            if b is None:
                st = chip("Bağlı değil", SEV["MAJOR"][0], SEV["MAJOR"][1], 12.5)
            elif b.matches_catalog:
                st = chip("Doğrulandı · katalogla aynı dosya", SEV["Uygun"][0], SEV["Uygun"][1], 12.5)
            else:
                st = chip("Farklı dosya / revizyon", SEV["KRİTİK"][0], SEV["KRİTİK"][1], 12.5)
            top.addWidget(st, 0, Qt.AlignTop)
            c.lay.addLayout(top)
            c.lay.addWidget(divider())
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(6)
            info = [("Bağlı dosya", b.path if b else "Dayanak sayfalarını açmak için yerel PDF'i bağlayın"),
                    ("Dosya revizyonu", f"Rev.{b.revision} · {b.date} · {b.pages} sayfa" if b else "—"),
                    ("SHA-256", (b.sha256[:24] + "…") if b else (v.get("sha256", "")[:24] + "… (katalog)")),
                    ("Durum", b.status if b else "Bağlı değil")]
            for i, (k, val) in enumerate(info):
                grid.addWidget(label(k, 12.5, 400, MUTED), i, 0)
                vl = label(str(val), 13, 400, TEXT, wrap=True)
                vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                grid.addWidget(vl, i, 1)
            grid.setColumnStretch(1, 1)
            c.lay.addLayout(grid)
            bl = QHBoxLayout()
            bl.addStretch(1)
            bopen = button("  Talimatı aç", "Secondary", "book")
            bopen.setEnabled(b is not None)
            bopen.clicked.connect(lambda _=False, k=doc_no: self._open_ref(k))
            bbind = button("Farklı dosya bağla…", "Ghost")
            bbind.clicked.connect(self.bind_ref)
            bl.addWidget(bbind)
            bl.addWidget(bopen)
            c.lay.addLayout(bl)
            self.refs_box.addWidget(c)

    def bind_ref(self):
        p, _ = QFileDialog.getOpenFileName(self, "Referans talimat PDF'i seçin", "", "PDF (*.pdf *.PDF)")
        if not p:
            return
        r = self.refs.bind(p)
        self._refresh_refs()
        QMessageBox.information(self, APP_NAME, f"{r.doc_no} Rev.{r.revision} ({r.date}), {r.pages} sayfa\n"
                                                f"SHA-256: {r.sha256[:20]}…\n\n{r.status}")

    def _open_ref(self, doc_no: str, page: int = 1):
        p = self.refs.path_for(doc_no)
        if p:
            RefViewer(self, p, page, doc_no).exec()
        else:
            QMessageBox.information(self, APP_NAME, f"{doc_no} bağlı değil. Referans talimatlar sayfasından yerel PDF'i bağlayın.")

    def show_help(self):
        self.navigate("help")

    def closeEvent(self, ev):
        if self._worker is not None:
            self._worker.cancelled = True
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
        super().closeEvent(ev)


def setup_app(app) -> None:
    """Uygulama geneli yazı tipi, tema ve simge (arayüz testleri de aynısını kullanır)."""
    from .ui_theme import set_theme
    try:
        set_theme(config.get_pref("tema", "acik") or "acik")      # kayıtlı tema (açık/koyu)
    except ValueError:
        set_theme("acik")
    app.setApplicationName(APP_NAME)
    app.setFont(font(13))
    apply_theme(app)
    app.setWindowIcon(QIcon(logo_pixmap(64)))


def _set_windows_app_id() -> None:
    """Görev çubuğunda Python'un değil K-Antet'in simgesi görünsün ve pencereler tek düğmede toplansın."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KAntet.AntetDenetimi.1")
    except Exception:  # noqa: BLE001
        pass


def _install_logging() -> None:
    """Yakalanmamış hatalar ve Qt uyarıları yerel günlüğe yazılır (tanılama paketinin 'günlük sonu')."""
    import traceback
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    old = sys.excepthook

    def hook(t, v, tb):
        config.log("HATA " + "".join(traceback.format_exception(t, v, tb))[-2000:].replace("\n", " | "))
        old(t, v, tb)
    sys.excepthook = hook

    def qt_msg(kind, _ctx, msg):
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            config.log(f"Qt {kind.name}: {msg}")
    qInstallMessageHandler(qt_msg)


def main(argv=None):
    _set_windows_app_id()
    _install_logging()
    config.log(f"{APP_NAME} {APP_VERSION} başladı")
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv or sys.argv)
    setup_app(app)
    w = MainWindow()
    w.showMaximized()
    return app.exec()

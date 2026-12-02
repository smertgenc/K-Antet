"""Tek sayfa için render, vektör metin/çizgi çıkarımı ve piksel analizi.

Tüm geometri **görüntü koordinatında** (döndürme uygulanmış sayfa, pt) tutulur;
PDF'e yazarken `to_unrotated` ile geri çevrilir.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

import cv2
import pymupdf as fitz
import numpy as np

from . import ocr
from .textnorm import fold

Rect = tuple[float, float, float, float]


@dataclass
class Char:
    c: str
    rect: Rect
    size: float
    visible: bool
    span_id: int
    origin: tuple[float, float]
    dir: tuple = (1.0, 0.0)        # sayfanın döndürülmemiş koordinatında yazı yönü
    color: tuple = (0.0, 0.0, 0.0)
    font: str = ""
    # MuPDF'in metin silmede kullandığı glif kutusu (görüntü koordinatı). Yazı tipinin ham ascender/descender
    # değerleriyle hesaplanır; PyMuPDF'in normalize ettiği `rect`ten büyüktür (ör. Noto Sans'ta ~%36 daha yüksek).
    mbox: Optional[tuple] = None
    uorigin: tuple = (0.0, 0.0)    # döndürülmemiş sayfa koordinatında taban noktası


def _mupdf_box(origin, bbox, d, asc: float, dsc: float, size: float) -> tuple:
    """Glifin MuPDF silme kutusu (döndürülmemiş koordinat): taban çizgisi boyunca ilerleme genişliği, dikeyde
    [descender, ascender] x yazı boyutu. Normalize kutudan küçük çıkmaz."""
    ox, oy = origin
    dx, dy = d
    ux, uy = dy, -dx                                    # yazının "yukarı" yönü (y aşağı büyür)
    corners = [(bbox[0], bbox[1]), (bbox[2], bbox[1]), (bbox[0], bbox[3]), (bbox[2], bbox[3])]
    ts = [(x - ox) * dx + (y - oy) * dy for x, y in corners]
    hs = [(x - ox) * ux + (y - oy) * uy for x, y in corners]
    top = max(max(hs), asc * size)
    bot = min(min(hs), dsc * size)
    pts = [(ox + t * dx + h * ux, oy + t * dy + h * uy) for t in (min(ts), max(ts)) for h in (bot, top)]
    return (min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts))


@dataclass
class Word:
    text: str
    rect: Rect
    size: float
    visible: bool
    source: str                 # "vector" | "ocr"
    line_id: int
    conf: float = 100.0
    span_ids: tuple = ()
    chars: list = field(default_factory=list)

    @property
    def cx(self):
        return (self.rect[0] + self.rect[2]) / 2

    @property
    def cy(self):
        return (self.rect[1] + self.rect[3]) / 2


@dataclass
class Segment:
    x0: float
    y0: float
    x1: float
    y1: float
    horizontal: bool
    source: str


def r_union(a: Optional[Rect], b: Rect) -> Rect:
    if a is None:
        return b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def r_inter(a: Rect, b: Rect) -> Optional[Rect]:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def r_area(a: Optional[Rect]) -> float:
    if not a:
        return 0.0
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def r_contains_pt(r: Rect, x: float, y: float, tol: float = 0.0) -> bool:
    return r[0] - tol <= x <= r[2] + tol and r[1] - tol <= y <= r[3] + tol


def r_inset(r: Rect, d: float) -> Rect:
    return (r[0] + d, r[1] + d, r[2] - d, r[3] - d)


class PageAnalysis:
    RENDER_DPI = 150

    def __init__(self, page: fitz.Page, use_ocr: bool = True):
        self.page = page
        self.pno = page.number
        self.rotation = page.rotation
        self.rot = page.rotation_matrix
        self.derot = page.derotation_matrix
        r = page.rect  # döndürülmüş (görüntü) boyut
        self.width, self.height = r.width, r.height
        self.use_ocr = use_ocr and ocr.available()
        self._renders: dict[int, np.ndarray] = {}
        self._ocr_cache: dict = {}
        self.chars: list[Char] = []
        self.words: list[Word] = []
        self.segments: list[Segment] = []
        self.images: list[tuple[int, Rect]] = []
        self.ocr_done = False
        self.notes: list[str] = []
        self._extract_text()
        self._extract_drawings()
        self._extract_images()
        self.scanned = self._looks_scanned()

    # ------------------------------------------------------------ dönüşüm
    def to_display(self, r) -> Rect:
        rr = fitz.Rect(r) * self.rot
        rr.normalize()
        return (rr.x0, rr.y0, rr.x1, rr.y1)

    def to_unrotated(self, r: Rect) -> fitz.Rect:
        rr = fitz.Rect(r) * self.derot
        rr.normalize()
        return rr

    def pt_display(self, p) -> tuple[float, float]:
        q = fitz.Point(p) * self.rot
        return (q.x, q.y)

    # ------------------------------------------------------------ çıkarım
    def _extract_text(self):
        try:
            trace = self.page.get_texttrace()
        except Exception:  # noqa: BLE001
            trace = []
        sid = 0
        for span in trace:
            sid += 1
            visible = span.get("type", 0) != 3 and span.get("opacity", 1) > 0.05
            col = span.get("color") or (0,)
            # beyaz üzerine beyaz metin görünmez sayılır
            if col and len(col) >= 1 and min(col) > 0.97:
                visible = False
            size = float(span.get("size", 0)) * float(span.get("scale", 1) or 1)
            d = tuple(span.get("dir", (1.0, 0.0)))
            colr = tuple(col) if col and len(col) == 3 else ((col[0],) * 3 if col else (0, 0, 0))
            asc = float(span.get("ascender", 0.8) or 0.8)
            dsc = float(span.get("descender", -0.2) or -0.2)
            fsz = float(span.get("size", 0) or 0)
            for ch in span.get("chars", ()):
                uni, _glyph, origin, bbox = ch[0], ch[1], ch[2], ch[3]
                c = chr(uni) if isinstance(uni, int) else str(uni)
                rect = self.to_display(bbox)
                try:
                    mbox = self.to_display(_mupdf_box(origin, bbox, d, asc, dsc, fsz))
                except Exception:  # noqa: BLE001
                    mbox = rect
                self.chars.append(Char(c, rect, size, visible, sid, self.pt_display(origin), d, colr,
                                       str(span.get("font", "")), mbox, (float(origin[0]), float(origin[1]))))
        self._group_words()
        self._widget_words()

    def _widget_words(self):
        """Form alanı (widget) değerlerini görünür metin olarak ekler."""
        try:
            widgets = list(self.page.widgets() or [])
        except Exception:  # noqa: BLE001
            widgets = []
        lid = 900000
        for w in widgets:
            val = w.field_value
            if not isinstance(val, str) or not val.strip():
                continue
            r = self.to_display(w.rect)
            if any(r_contains_pt(r, x.cx, x.cy) for x in self.words if x.source == "vector"):
                continue  # görünüm akışındaki metin zaten çıkarıldı
            lid += 1
            size = float(w.text_fontsize or 9)
            h = r[3] - r[1]
            top = r[1] + max(0.0, (h - size * 1.1) / 2)
            rect = (r[0] + 2, top, r[2] - 2, top + size * 1.1)
            self.words.append(Word(val.strip(), rect, size, True, "vector", lid, span_ids=(-(w.xref or lid),)))

    def _group_words(self):
        """Görüntü koordinatında satır ve kelime oluşturur."""
        chars = [c for c in self.chars if c.rect[2] > c.rect[0] or c.c.strip() == ""]
        # satırlar: span sırası korunarak yakın taban çizgisi
        lines: list[list[Char]] = []
        for ch in chars:
            placed = False
            if lines:
                last = lines[-1]
                lc = last[-1]
                same_base = abs(lc.origin[1] - ch.origin[1]) < max(1.0, 0.35 * max(lc.size, ch.size))
                gap = ch.rect[0] - lc.rect[2]
                if same_base and -0.6 * lc.size < gap < 1.6 * max(lc.size, ch.size):
                    last.append(ch)
                    placed = True
            if not placed:
                lines.append([ch])
        lid = 0
        words: list[Word] = []
        for line in lines:
            lid += 1
            cur: list[Char] = []

            def flush():
                if not cur:
                    return
                txt = "".join(c.c for c in cur)
                rect = None
                for c in cur:
                    rect = r_union(rect, c.rect)
                words.append(Word(txt, rect, max(c.size for c in cur), any(c.visible for c in cur), "vector",
                                  lid, span_ids=tuple(sorted({c.span_id for c in cur})), chars=list(cur)))

            prev = None
            for ch in line:
                if ch.c.isspace():
                    flush()
                    cur = []
                    prev = None
                    continue
                if prev is not None and ch.rect[0] - prev.rect[2] > 0.25 * max(ch.size, prev.size):
                    flush()
                    cur = []
                cur.append(ch)
                prev = ch
            flush()
        self.words = words

    def _extract_drawings(self):
        try:
            paths = self.page.get_drawings()
        except Exception:  # noqa: BLE001
            paths = []
        segs = []
        for p in paths:
            ptype = p.get("type") or ""
            scol = p.get("color")
            fcol = p.get("fill")
            stroke = scol is not None and "s" in ptype and not all(c > 0.95 for c in scol)
            fill = fcol is not None and "f" in ptype and not all(c > 0.95 for c in fcol)
            if not stroke:
                # yalnız dolgulu yollar (ör. çizgiye dönüştürülmüş yazı glifleri) çizgi sayılmaz;
                # ince ve uzun dolgu şeritleri ise CAD çizgisidir
                if fill:
                    rr = self.to_display(p["rect"])
                    w, h = rr[2] - rr[0], rr[3] - rr[1]
                    if (w < 1.6 and h > 8) or (h < 1.6 and w > 8):
                        if w >= h:
                            self._add_seg(segs, (rr[0], (rr[1] + rr[3]) / 2), (rr[2], (rr[1] + rr[3]) / 2), "vector")
                        else:
                            self._add_seg(segs, ((rr[0] + rr[2]) / 2, rr[1]), ((rr[0] + rr[2]) / 2, rr[3]), "vector")
                continue
            for it in p.get("items", ()):
                kind = it[0]
                if kind == "l":
                    a, b = self.pt_display(it[1]), self.pt_display(it[2])
                    self._add_seg(segs, a, b, "vector")
                elif kind == "re":
                    rr = self.to_display(it[1])
                    self._add_seg(segs, (rr[0], rr[1]), (rr[2], rr[1]), "vector")
                    self._add_seg(segs, (rr[0], rr[3]), (rr[2], rr[3]), "vector")
                    self._add_seg(segs, (rr[0], rr[1]), (rr[0], rr[3]), "vector")
                    self._add_seg(segs, (rr[2], rr[1]), (rr[2], rr[3]), "vector")
                elif kind == "qu":
                    q = it[1]
                    pts = [self.pt_display(q.ul), self.pt_display(q.ur), self.pt_display(q.lr), self.pt_display(q.ll)]
                    for i in range(4):
                        self._add_seg(segs, pts[i], pts[(i + 1) % 4], "vector")
        self.segments.extend(segs)
        self.vector_path_count = len(paths)

    @staticmethod
    def _add_seg(segs, a, b, source):
        (x0, y0), (x1, y1) = a, b
        if abs(y0 - y1) < 0.8 and abs(x1 - x0) > 3:
            y = (y0 + y1) / 2
            segs.append(Segment(min(x0, x1), y, max(x0, x1), y, True, source))
        elif abs(x0 - x1) < 0.8 and abs(y1 - y0) > 3:
            x = (x0 + x1) / 2
            segs.append(Segment(x, min(y0, y1), x, max(y0, y1), False, source))

    def _extract_images(self):
        try:
            infos = self.page.get_image_info(xrefs=True)
        except Exception:  # noqa: BLE001
            infos = []
        for inf in infos:
            self.images.append((inf.get("xref", 0), self.to_display(inf["bbox"])))

    def _looks_scanned(self) -> bool:
        page_area = self.width * self.height
        big = any(r_area(r) > 0.6 * page_area for _, r in self.images)
        vis_words = [w for w in self.words if w.visible]
        return big and len(vis_words) < 15

    # ------------------------------------------------------------ render
    def render(self, dpi: int | None = None) -> np.ndarray:
        dpi = dpi or self.RENDER_DPI
        if dpi not in self._renders:
            pix = self.page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, annots=True)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
            self._renders[dpi] = arr
        return self._renders[dpi]

    def crop(self, rect: Rect, dpi: int = 300, margin: float = 0.0) -> np.ndarray:
        r = fitz.Rect(rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
        r = r & fitz.Rect(0, 0, self.width, self.height)
        if r.is_empty:
            return np.zeros((1, 1), dtype=np.uint8) + 255
        # get_pixmap(clip=...) döndürülmüş (görüntü) sayfa koordinatı bekler
        pix = self.page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, clip=r, annots=True)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()

    def crop_png(self, rect: Rect, dpi: int = 300, margin: float = 0.0, rgb: bool = True) -> bytes:
        return crop_page_png(self.page, rect, dpi, margin, rgb)

    def ink_ratio(self, rect: Rect, dpi: int = 150, thresh: int = 160) -> float:
        img = self.render(dpi)
        s = dpi / 72.0
        x0, y0 = max(0, int(rect[0] * s)), max(0, int(rect[1] * s))
        x1, y1 = min(img.shape[1], int(np.ceil(rect[2] * s))), min(img.shape[0], int(np.ceil(rect[3] * s)))
        if x1 <= x0 or y1 <= y0:
            return 0.0
        sub = img[y0:y1, x0:x1]
        return float((sub < thresh).mean())

    # ------------------------------------------------------------ raster çizgiler
    def raster_segments(self, dpi: int = 150) -> list[Segment]:
        img = self.render(dpi)
        s = 72.0 / dpi
        bw = (img < 150).astype(np.uint8) * 255
        out: list[Segment] = []
        klen = max(25, int(dpi * 0.22))  # ~5.6 mm
        for horiz in (True, False):
            k = cv2.getStructuringElement(cv2.MORPH_RECT, (klen, 1) if horiz else (1, klen))
            m = cv2.morphologyEx(bw, cv2.MORPH_OPEN, k)
            n, _lab, stats, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
            for i in range(1, n):
                x, y, w, h, _a = stats[i]
                if horiz and h <= max(6, dpi // 25):
                    yy = (y + h / 2) * s
                    out.append(Segment(x * s, yy, (x + w) * s, yy, True, "raster"))
                elif not horiz and w <= max(6, dpi // 25):
                    xx = (x + w / 2) * s
                    out.append(Segment(xx, y * s, xx, (y + h) * s, False, "raster"))
        return out

    def ensure_raster_segments(self):
        if not any(s.source == "raster" for s in self.segments):
            self.segments.extend(self.raster_segments())

    # ------------------------------------------------------------ OCR
    def run_ocr(self, region: Rect | None = None, dpi: int = 300) -> list[Word]:
        """Bölgeyi (görüntü koordinatı) OCR'ler ve kelimeleri sayfaya ekler."""
        if not self.use_ocr:
            return []
        region = region or (0, 0, self.width, self.height)
        png = self.crop_png(region, dpi=dpi, rgb=False)
        try:
            ws = ocr.ocr_words(png, psm=11)
        except Exception as e:  # noqa: BLE001
            self.notes.append(f"OCR hatası: {e}")
            return []
        s = 72.0 / dpi
        out = []
        base_line = 100000 + len(self.words)
        line_ids: dict = {}
        for w in ws:
            lid = line_ids.setdefault(w.line_key, base_line + len(line_ids))
            rect = (region[0] + w.x0 * s, region[1] + w.y0 * s, region[0] + w.x1 * s, region[1] + w.y1 * s)
            h = rect[3] - rect[1]
            out.append(Word(w.text, rect, h / 0.72, True, "ocr", lid, conf=w.conf))
        # aynı bölgede tekrar OCR yapılırsa yinelenmesin
        self.words = [w for w in self.words if not (w.source == "ocr" and r_inter(w.rect, region))] + out
        self.ocr_done = True
        return out

    WHITELIST = {
        "OLCEK": "0123456789:/.,",
        "SAYFA": "0123456789/",
        "TARIH": "0123456789./-",
        "BOYUT": "A0123456789",
        "PARCA_NO": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.",
    }

    def _cell_png(self, rect: Rect, exclude, dpi: int):
        img = self.crop(rect, dpi=dpi)
        s = dpi / 72.0
        img = img.copy()
        for ex in exclude:
            if not ex:
                continue
            x0, y0 = int((ex[0] - rect[0]) * s) - 2, int((ex[1] - rect[1]) * s) - 2
            x1, y1 = int((ex[2] - rect[0]) * s) + 2, int((ex[3] - rect[1]) * s) + 2
            img[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 255
        img = remove_lines(img)
        if (img < 140).mean() < 0.0008:
            return None, img
        blur = cv2.GaussianBlur(img, (3, 3), 0)
        _t, bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        bw = cv2.copyMakeBorder(bw, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
        ok, buf = cv2.imencode(".png", bw)
        return buf.tobytes(), img

    def _ocr_job(self, rect, exclude, field, dpi):
        png, _img = self._cell_png(rect, exclude, dpi)
        if png is None:
            return "", 100.0, []
        s = dpi / 72.0
        single = (rect[3] - rect[1]) < 36
        extra = []
        wl = self.WHITELIST.get(field)
        if wl:
            extra = ["-c", f"tessedit_char_whitelist={wl}"]
        try:
            ws = ocr.ocr_words(png, psm=7 if single else 6, extra=extra)
        except Exception as e:  # noqa: BLE001
            self.notes.append(f"OCR hatası: {e}")
            return "", 0.0, []
        ws = [w for w in ws if w.text.strip() and w.conf >= 0]
        if not ws:
            return "", 0.0, []
        lines: dict = {}
        for w in ws:
            lines.setdefault(w.line_key, []).append(w)
        text = "\n".join(" ".join(x.text for x in sorted(v, key=lambda q: q.x0))
                         for _, v in sorted(lines.items(), key=lambda kv: min(q.y0 for q in kv[1])))
        conf = float(np.mean([w.conf for w in ws]))
        pad = 12
        boxes = [(rect[0] + (w.x0 - pad) / s, rect[1] + (w.y0 - pad) / s, rect[0] + (w.x1 - pad) / s,
                  rect[1] + (w.y1 - pad) / s, w.text, w.conf) for w in ws]
        return text, conf, boxes

    def prefetch_ocr(self, jobs: list, dpi: int = 450):
        """Hücre OCR işlerini sınırlı sayıda işçiyle paralel çalıştırır."""
        if not self.use_ocr or not jobs:
            return
        from concurrent.futures import ThreadPoolExecutor
        todo = []
        for r, ex, f in jobs:
            key = (tuple(r), f)
            if key not in self._ocr_cache:
                todo.append((tuple(r), [tuple(e) for e in ex if e], f))
        if not todo:
            return
        # crop() her çağrıda kendi render'ını yapar; iş parçacıkları belgeyi yalnız okur
        workers = max(1, min(4, (os.cpu_count() or 2)))
        with ThreadPoolExecutor(max_workers=workers) as exe:
            pngs = [(r, f, self._cell_png(r, e, dpi)[0]) for r, e, f in todo]  # MuPDF çağrıları ana iş parçacığında
            futs = {}
            for r, f, png in pngs:
                if png is None:
                    self._ocr_cache[(r, f)] = ("", 100.0, [])
                    continue
                futs[exe.submit(self._ocr_png, png, r, f, dpi)] = (r, f)
            for fut, key in futs.items():
                try:
                    self._ocr_cache[key] = fut.result()
                except Exception as e:  # noqa: BLE001
                    self.notes.append(f"OCR hatası: {e}")
                    self._ocr_cache[key] = ("", 0.0, [])

    def _ocr_png(self, png, rect, field, dpi):
        s = dpi / 72.0
        single = (rect[3] - rect[1]) < 36
        wl = self.WHITELIST.get(field)
        extra = ["-c", f"tessedit_char_whitelist={wl}"] if wl else []
        ws = ocr.ocr_words(png, psm=7 if single else 6, extra=extra)
        ws = [w for w in ws if w.text.strip() and w.conf >= 0]
        if not ws:
            return "", 0.0, []
        lines: dict = {}
        for w in ws:
            lines.setdefault(w.line_key, []).append(w)
        text = "\n".join(" ".join(x.text for x in sorted(v, key=lambda q: q.x0))
                         for _, v in sorted(lines.items(), key=lambda kv: min(q.y0 for q in kv[1])))
        conf = float(np.mean([w.conf for w in ws]))
        pad = 12
        boxes = [(rect[0] + (w.x0 - pad) / s, rect[1] + (w.y0 - pad) / s, rect[0] + (w.x1 - pad) / s,
                  rect[1] + (w.y1 - pad) / s, w.text, w.conf) for w in ws]
        return text, conf, boxes

    def ocr_cell(self, rect: Rect, exclude: list[Rect] = (), dpi: int = 450, field: str = "") -> tuple[str, float, list]:
        """Hücre içini (etiket hariç) yüksek çözünürlükte OCR'ler."""
        if not self.use_ocr:
            return "", 0.0, []
        key = (tuple(rect), field)
        if key not in self._ocr_cache:
            self._ocr_cache[key] = self._ocr_job(tuple(rect), list(exclude), field, dpi)
        return self._ocr_cache[key]

    # ------------------------------------------------------------ yardımcılar
    def words_in(self, rect: Rect, tol: float = 0.5, visible_only: bool = False) -> list[Word]:
        out = []
        for w in self.words:
            if visible_only and not w.visible:
                continue
            if r_contains_pt(rect, w.cx, w.cy, tol):
                out.append(w)
        return out

    def text_lines(self) -> dict[int, list[Word]]:
        d: dict[int, list[Word]] = {}
        for w in self.words:
            d.setdefault(w.line_id, []).append(w)
        for v in d.values():
            v.sort(key=lambda w: w.rect[0])
        return d

    def enclosing_cell(self, x: float, y: float, tol: float = 1.0, min_size: float = 4.0) -> Optional[Rect]:
        """Noktayı çevreleyen en yakın dört çizgiden hücre dikdörtgeni."""
        left = right = top = bottom = None
        for s in self.segments:
            if s.horizontal:
                if s.x0 - tol <= x <= s.x1 + tol:
                    if s.y0 < y - 0.3 and (top is None or s.y0 > top):
                        top = s.y0
                    if s.y0 > y + 0.3 and (bottom is None or s.y0 < bottom):
                        bottom = s.y0
            else:
                if s.y0 - tol <= y <= s.y1 + tol:
                    if s.x0 < x - 0.3 and (left is None or s.x0 > left):
                        left = s.x0
                    if s.x0 > x + 0.3 and (right is None or s.x0 < right):
                        right = s.x0
        if None in (left, right, top, bottom):
            return None
        if right - left < min_size or bottom - top < min_size:
            return None
        return (left, top, right, bottom)

    def paper_size(self) -> str:
        w_mm, h_mm = sorted((self.width * 25.4 / 72, self.height * 25.4 / 72))
        sizes = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "A1": (594, 841), "A0": (841, 1189)}
        for name, (a, b) in sizes.items():
            if abs(w_mm - a) < 6 and abs(h_mm - b) < 6:
                return name
        return ""


def remove_lines(img: np.ndarray) -> np.ndarray:
    """Hücre kırpımındaki uzun yatay/dikey çizgileri beyazlatır (OCR için)."""
    bw = (img < 150).astype(np.uint8) * 255
    out = img.copy()
    h, w = img.shape
    for horiz in (True, False):
        klen = max(30, int((w if horiz else h) * 0.6))
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (klen, 1) if horiz else (1, klen))
        m = cv2.morphologyEx(bw, cv2.MORPH_OPEN, k)
        m = cv2.dilate(m, np.ones((3, 3), np.uint8))
        out[m > 0] = 255
    return out


def crop_page_png(page: fitz.Page, rect: Rect, dpi: int = 300, margin: float = 0.0, rgb: bool = True) -> bytes:
    """Sayfanın bir bölgesinin PNG'si (görüntü koordinatı). Sayfa çözümlemesi gerektirmez; hızlıdır."""
    pr = page.rect
    r = fitz.Rect(rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
    r = r & fitz.Rect(0, 0, pr.width, pr.height)
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB if rgb else fitz.csGRAY, alpha=False, clip=r)
    return pix.tobytes("png")


def fold_line_text(words: list[Word]) -> str:
    return fold(" ".join(w.text for w in words))

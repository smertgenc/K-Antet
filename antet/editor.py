"""Antet düzeltme taslağı, PDF'e yazma ve yazılanın doğrulanması.

Kaynak dosyalar asla değiştirilmez; çıktı önce geçici dosyaya yazılır, yeniden açılıp
doğrulanır ve ancak tüm kontroller geçerse hedef klasöre taşınır.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pymupdf as fitz

from .catalog import Catalog, load_catalog
from .config import user_name
from .model import DocResult, ED_SOURCE, ED_MANUAL, FieldValue
from .pageanalysis import PageAnalysis, r_inset, r_inter, r_union, r_contains_pt, remove_lines
from .titleblock import locate_title_block, extract_value, FIELD_DEFS, LABEL_VOCAB, TOKEN_RE
from .textnorm import fold

FONT_NAME = "notos"


def _font(bold: bool = False) -> fitz.Font:
    from . import config
    custom = config.FONT_DIR / ("NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf")
    if custom.is_file():
        return fitz.Font(fontfile=str(custom))
    return fitz.Font("notosbo" if bold else FONT_NAME)


@dataclass
class Edit:
    doc_key: str
    page: int                         # 1'den başlar
    field_key: str                    # PARCA_NO ... veya MANUAL:<n>
    field_label: str
    cell: tuple                       # görüntü koordinatı
    label_rect: Optional[tuple]
    old: str
    new: str
    reason: str = ""
    user: str = ""
    time: str = ""
    verified_source: bool = False     # korumalı/boş kimlik alanı için doğrulanmış kaynak beyanı

    def key(self):
        return (self.doc_key, self.page, self.field_key)


class Draft:
    """Birden çok sayfada biriken düzeltmeler; geri alınabilir."""

    def __init__(self):
        self.edits: list[Edit] = []
        self._undo: list[list[Edit]] = []

    def _snapshot(self):
        self._undo.append([Edit(**asdict(e)) for e in self.edits])

    def add(self, e: Edit):
        if not e.time:
            e.time = dt.datetime.now().isoformat(timespec="seconds")
        if not e.user:
            try:
                e.user = user_name()
            except Exception:  # noqa: BLE001
                e.user = "kullanıcı"
        self._snapshot()
        self.edits = [x for x in self.edits if x.key() != e.key()] + [e]

    def remove(self, e: Edit):
        self._snapshot()
        self.edits = [x for x in self.edits if x.key() != e.key()]

    def undo(self) -> bool:
        if not self._undo:
            return False
        self.edits = self._undo.pop()
        return True

    def cancel(self):
        self._snapshot()
        self.edits = []

    def for_doc(self, doc_key: str) -> list[Edit]:
        return [e for e in self.edits if e.doc_key == doc_key]


@dataclass
class FitInfo:
    fits: bool
    size: float
    width: float
    available: float
    message: str


@dataclass
class EditOutcome:
    edit: Edit
    ok: bool
    method: str = ""
    message: str = ""
    fit: Optional[FitInfo] = None
    new_rect: Optional[tuple] = None
    old_rect: Optional[tuple] = None          # kaldırılan eski metnin kapladığı alan (taşan kısmı dahil)
    extra_rects: tuple = ()                   # silinip aynen geri yazılan, üst üste binen komşu sözcüklerin alanı


@dataclass
class WriteResult:
    ok: bool
    output_path: Optional[str] = None
    message: str = ""
    outcomes: list = field(default_factory=list)
    checks: list = field(default_factory=list)       # (ad, geçti, ayrıntı)
    sha_before: str = ""
    sha_after: str = ""
    resolved: list = field(default_factory=list)
    remaining: list = field(default_factory=list)
    new: list = field(default_factory=list)
    output_run: object = None
    history_file: Optional[str] = None
    suggested_filename: Optional[str] = None
    signed_note: str = ""
    new_in_edited: list = field(default_factory=list)
    revision_note: str = ""


# ------------------------------------------------------------------ yardımcılar

def source_bytes(res: DocResult) -> bytes:
    if res.data is not None:
        return res.data
    with open(res.source_path, "rb") as f:
        return f.read()


def _sha_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _field_on_page(pa: PageAnalysis, e: Edit, catalog: Catalog) -> FieldValue:
    """Düzenlenecek alanı kopya belge üzerinde yeniden bulur."""
    fv = None
    if not e.field_key.startswith("MANUAL"):
        tb = locate_title_block(pa, catalog.data)
        cand = tb.fields.get(e.field_key)
        if cand is not None and cand.found and cand.cell and r_inter(cand.cell, e.cell) and \
                abs(cand.cell[0] - e.cell[0]) < 2 and abs(cand.cell[3] - e.cell[3]) < 2:
            fv = cand
    if fv is None:
        fv = FieldValue(key=e.field_key, label=e.field_label, found=True, cell=tuple(e.cell),
                        label_rect=tuple(e.label_rect) if e.label_rect else None)
        lw = []
        if e.label_rect:
            lw = [w for w in pa.words_in(e.cell) if r_contains_pt(e.label_rect, w.cx, w.cy, 0.5)]
        else:
            lw = [w for w in pa.words_in(e.cell) if TOKEN_RE.findall(fold(w.text))
                  and all(t in LABEL_VOCAB for t in TOKEN_RE.findall(fold(w.text))) and w.size < 6.5]
        fv._label_words = lw  # type: ignore[attr-defined]
        if lw:
            r = None
            for w in lw:
                r = r_union(r, w.rect)
            fv.label_rect = r
        else:
            fv.label_rect = (e.cell[0], e.cell[1], e.cell[0], e.cell[1])
        extract_value(pa, fv, None)
    return fv


NEAR_MSG = "Bu değerin yazısı komşu metne (etiket veya yan hücre) çok yakın; komşu metni bozmadan silinemiyor. Kaynak çizim gerekli veya 'Elle alan seç' ile alanı daha dar seçin."


def _is_label_like(w) -> bool:
    toks = TOKEN_RE.findall(fold(w.text))
    return bool(toks) and all(t in LABEL_VOCAB for t in toks) and w.size < 6.5


def _mbox(c, grow: float = 0.0) -> tuple:
    """Karakterin MuPDF silme kutusu (yoksa normalize kutusu), isteğe bağlı büyütülmüş."""
    r = c.mbox or c.rect
    return (r[0] - grow, r[1] - grow, r[2] + grow, r[3] + grow)


def _spot(c, avoid: list) -> Optional[tuple]:
    """Glifin kendi kutusunun içinde, `avoid` kutularının hiçbirine değmeyen küçük bir silme bandı."""
    r = c.rect
    w_, h_ = r[2] - r[0], r[3] - r[1]
    if w_ <= 0 or h_ <= 0:
        return None
    near = [a for a in avoid if r_inter(a, r)]
    e = min(0.12, 0.1 * w_, 0.1 * h_)
    for fy in (0.5, 0.35, 0.65, 0.2, 0.8):
        for fx in (0.5, 0.3, 0.7, 0.15, 0.85):
            px, py = r[0] + fx * w_, r[1] + fy * h_
            b = (px - e, py - e, px + e, py + e)
            if not any(r_inter(b, a) for a in near):
                return b
    return None


def _plan_bands(pa: PageAnalysis, vec: dict, label_ids: set) -> tuple[list, set, list]:
    """Eski değer glifleri için silme bantları.

    MuPDF bir glifi, silme dikdörtgeni glifin yazı tipi kutusuna (ham ascender/descender) değerse kaldırır; bu kutu
    PyMuPDF'in gösterdiğinden büyüktür. Bu yüzden her glif için kendi kutusunun içinde, başka hiçbir metnin MuPDF
    kutusuna değmeyen küçük bir bant aranır. Bulunamazsa (metinler gerçekten üst üste) etiket olmayan, görünür komşu
    sözcük silinip aynen geri yazılabilir; etiketlere, görünmez metne ve karışık sözcüklere asla dokunulmaz.
    Dönen: (bantlar, yapılamayan düzenleme kimlikleri, geri yazılacak komşu sözcükler).
    """
    blocked: set = set()
    while True:
        active = {k: v for k, v in vec.items() if k not in blocked}
        own = {id(c) for cs in active.values() for c in cs}
        others, prot, word_boxes = [], [], []
        for w in pa.words:
            if w.source != "vector" or not w.chars:
                continue
            rest = [c for c in w.chars if id(c) not in own]
            if not rest:
                continue
            fixed = len(rest) < len(w.chars) or id(w) in label_ids or _is_label_like(w) or not w.visible
            boxes = [_mbox(c, 0.3) for c in rest]
            others.extend(boxes)
            if fixed:
                prot.extend(boxes)
            else:
                word_boxes.append((w, boxes))
        bands, hit, new_block = [], {}, set()
        for k, cs in active.items():
            for c in cs:
                b = _spot(c, others)
                if b is None:
                    b = _spot(c, prot)
                    if b is None:
                        if c.rect[2] > c.rect[0] and c.rect[3] > c.rect[1]:
                            new_block.add(k)
                        continue
                    for w, boxes in word_boxes:
                        if any(r_inter(b, a) for a in boxes):
                            hit.setdefault(id(w), (w, set()))[1].add(k)
                bands.append(b)
        # üst üste binen komşu sözcükler bütünüyle silinir (sonra aynen geri yazılır); başka metne değmemeli
        rest_boxes = [a for w, boxes in word_boxes if id(w) not in hit for a in boxes] + prot
        for _wid, (w, ks) in hit.items():
            for c in w.chars:
                if c.c.isspace():
                    continue
                b = _spot(c, rest_boxes)
                if b is None:
                    new_block |= ks
                    break
                bands.append(b)
        if not (new_block - blocked):
            return bands, blocked, [w for w, _ in hit.values()]
        blocked |= new_block


def _trace_keys(page: fitz.Page):
    """Sayfadaki boşluk dışı karakterler: (karakter, taban noktası) çokluğu."""
    from collections import Counter
    k = Counter()
    for sp in page.get_texttrace():
        for ch in sp.get("chars", ()):
            u = ch[0]
            t = chr(u) if isinstance(u, int) else str(u)
            if t.strip():
                k[(t, round(ch[2][0], 1), round(ch[2][1], 1))] += 1
    return k


def _char_keys(chars: list):
    from collections import Counter
    return Counter((c.c, round(c.uorigin[0], 1), round(c.uorigin[1], 1)) for c in chars if c.c.strip())


def _restore_words(page: fitz.Page, pa: PageAnalysis, words: list) -> list:
    """Silme sırasında kaldırılan komşu sözcükleri kendi başlangıç noktalarına, aynı boyut ve renkte geri yazar.

    Dönen: yazılan alanlar (görüntü koordinatı; doğrulamada izinli bölge).
    """
    rects = []
    for w in words:
        cs = sorted((c for c in w.chars if c.visible and not c.c.isspace()), key=lambda c: c.rect[0])
        if not cs:
            continue
        first = cs[0]
        fname = (first.font or "").lower()
        color = tuple(first.color) if isinstance(first.color, (list, tuple)) else first.color
        dx, dy = first.dir
        org = fitz.Point(*first.origin) * pa.derot
        font = _font("bold" in fname or "black" in fname)
        text = "".join(c.c for c in cs)
        tw = fitz.TextWriter(page.rect)
        tw.append(org, text, font=font, fontsize=first.size)
        rotated = abs(dx - 1) > 1e-3 or abs(dy) > 1e-3
        tw.write_text(page, morph=(org, fitz.Matrix(dx, -dy, dy, dx, 0, 0)) if rotated else None, color=color)
        span = max(w.rect[2] - w.rect[0], w.rect[3] - w.rect[1])
        grow = max(1.0, font.text_length(text, fontsize=first.size) - span)
        rects.append(r_inset(r_union(w.rect, _mbox(first)), -grow))
    return rects


def _value_chars(pa: PageAnalysis, fv: FieldValue):
    """Alanın kendi değer glifleri: komşu hücreden taşan sözcükler hariç, bu değerin taşan devamı dahil."""
    from .titleblock import continuation, split_overflow
    label_ids = {id(w) for w in getattr(fv, "_label_words", [])}
    label_spans = {sid for w in getattr(fv, "_label_words", []) for sid in w.span_ids}
    words = [w for w in pa.words_in(r_inset(fv.cell, 0.4)) if id(w) not in label_ids and w.source == "vector"]
    own, foreign = split_overflow(pa, fv.cell, words)
    own = own + continuation(pa, fv.cell, own)
    chars = [c for w in own for c in (w.chars or []) if not c.c.isspace()]
    if chars or not own:
        return chars
    spans = {sid for w in own for sid in w.span_ids} - label_spans - {sid for w in foreign for sid in w.span_ids}
    return [c for c in pa.chars if c.span_id in spans and not c.c.isspace()]


def _ink_bbox(pa: PageAnalysis, region, dpi=300, thresh=150) -> Optional[tuple]:
    img = pa.crop(region, dpi=dpi)
    img = remove_lines(img)
    m = img < thresh
    if m.sum() < 4:
        return None
    ys, xs = np.nonzero(m)
    s = dpi / 72.0
    return (region[0] + xs.min() / s, region[1] + ys.min() / s, region[0] + (xs.max() + 1) / s, region[1] + (ys.max() + 1) / s)


def fit_text(font: fitz.Font, text: str, size: float, x: float, value_rect, min_size: float = 4.0) -> FitInfo:
    lines = text.split("\n")
    avail = value_rect[2] - x - 1.2
    width = max(font.text_length(l, fontsize=size) for l in lines) if lines else 0
    height_needed = size * 1.15 * len(lines)
    v_avail = value_rect[3] - value_rect[1]
    s = size
    if width > avail or height_needed > v_avail:
        k = min(avail / width if width else 1, v_avail / height_needed if height_needed else 1)
        s = size * k
    if s < max(min_size, 0.6 * size):
        return FitInfo(False, s, width, avail, f"Yeni değer hücreye sığmıyor (gerekli {width:.0f} pt, kullanılabilir {avail:.0f} pt)")
    msg = "Sığıyor" if s == size else f"Sığması için yazı {size:.1f} → {s:.1f} pt küçültülür"
    return FitInfo(True, s, font.text_length(max(lines, key=len), fontsize=s), avail, msg)


# ------------------------------------------------------------------ uygulama

def apply_in_memory(doc: fitz.Document, edits: list[Edit], catalog: Catalog | None = None) -> list[EditOutcome]:
    catalog = catalog or load_catalog()
    # yazı küçültme alt sınırı: ayarlanabilir uygulama değeri, kurum standardı değildir (katalog settings.conversion)
    min_font = float(((catalog.settings or {}).get("conversion") or {}).get("min_font_pt", 4.0))
    outcomes: list[EditOutcome] = []
    by_page: dict[int, list[Edit]] = {}
    for e in edits:
        by_page.setdefault(e.page, []).append(e)
    for pno, pedits in sorted(by_page.items()):
        page = doc[pno - 1]
        pa = PageAnalysis(page)
        plans = []
        old_boxes: dict = {}
        vec_chars: dict = {}                      # düzenleme -> kaldırılacak eski değer glifleri (vektör metin)
        label_ids: set = set()                    # düzenlenen alanların etiket sözcükleri: asla silinmez
        redacts = []
        use_pixels = use_lineart = False
        for e in pedits:
            fv = _field_on_page(pa, e, catalog)
            vr = fv.value_rect or fv.cell
            vr = (max(vr[0], fv.cell[0] + 0.8), max(vr[1], fv.cell[1] + 0.8), min(vr[2], fv.cell[2] - 0.8), min(vr[3], fv.cell[3] - 0.8))
            # 1) form alanı
            widget_done = False
            for w in page.widgets() or []:
                wr = pa.to_display(w.rect)
                if r_inter(wr, fv.cell) and r_inter(wr, fv.cell) and (r_inter(wr, fv.cell)[2] - r_inter(wr, fv.cell)[0]) > 0.5 * (wr[2] - wr[0]):
                    w.field_value = e.new
                    w.update()
                    outcomes.append(EditOutcome(e, True, "form alanı (değer + görünüm)", "Form alanı güncellendi",
                                                FitInfo(True, w.text_fontsize or 9, 0, 0, "Form alanı"), wr))
                    widget_done = True
                    break
            if widget_done:
                continue
            chars = _value_chars(pa, fv)
            vis = [c for c in chars if c.visible]
            inv_words = [w for w in pa.words_in(vr) if w.source == "vector" and not w.visible]
            if vis:
                # 2) vektör metin: yalnız değer glifleri kaldırılır
                first = min(vis, key=lambda c: (round(c.origin[1] / 2), c.rect[0]))
                size = float(np.median([c.size for c in vis]))
                color = first.color
                dirv = first.dir
                bold = "bold" in first.font.lower() or "black" in first.font.lower()
                x0 = min(c.rect[0] for c in vis)
                base_y = first.origin[1]
                ob = None
                for c in chars:
                    ob = r_union(ob, c.rect)
                old_boxes[id(e)] = ob
                vec_chars[id(e)] = chars + [ch for w in inv_words for ch in w.chars]
                label_ids.update(id(w) for w in getattr(fv, "_label_words", []))
                method = "vektör metin değiştirildi"
                multiline = len({round(c.origin[1]) for c in vis}) > 1
            else:
                # 3) tarama / çizgiye dönüştürülmüş yazı: hücre içi yerel temizlik
                ink = _ink_bbox(pa, r_inset(vr, 0.6))
                dir_src = next((c for c in pa.chars if r_contains_pt(fv.cell, *c.origin)), None)
                dirv = dir_src.dir if dir_src else _default_dir(page)
                color = (0, 0, 0)
                bold = False
                if ink is not None:
                    touch = (ink[0] <= vr[0] + 0.9 or ink[2] >= vr[2] - 0.9 or ink[3] >= vr[3] - 0.9)
                    if touch:
                        outcomes.append(EditOutcome(e, False, "", "Değer hücre çizgilerine/geometriye değiyor; güvenle ayrıştırılamıyor. "
                                                     "Kaynak çizim gerekli veya alanı elle daha dar seçin."))
                        continue
                    pad = 0.8
                    rr = (max(vr[0] + 0.5, ink[0] - pad), max(vr[1] + 0.3, ink[1] - pad),
                          min(vr[2] - 0.5, ink[2] + pad), min(vr[3] - 0.5, ink[3] + pad))
                    redacts.append(rr)
                    size = max(4.0, (ink[3] - ink[1]) / 0.74)
                    x0 = ink[0]
                    base_y = ink[3]
                    use_pixels = use_pixels or any(r_inter(r, rr) for _, r in pa.images)
                    use_lineart = use_lineart or pa.vector_path_count > 0
                    method = "görüntü/çizgi hücre içi temizlendi"
                else:
                    sizes = [c.size for c in pa.chars if c.visible and c.size > 6]
                    size = float(np.median(sizes)) if sizes else 9.0
                    size = min(size, (vr[3] - vr[1]) * 0.6)
                    x0 = vr[0] + 3
                    base_y = vr[3] - max(2.0, (vr[3] - vr[1] - size * 0.72) / 2)
                    method = "boş hücreye yazıldı"
                for w in inv_words:
                    redacts.append(r_inset(w.rect, 0.2))
                multiline = False
            efont = _font(bold)
            fit = fit_text(efont, e.new, size, x0, vr, min_size=min_font)
            if not fit.fits:
                outcomes.append(EditOutcome(e, False, method, fit.message, fit))
                continue
            plans.append((e, fv, x0, base_y, fit, dirv, color, method, vr, multiline, efont))
        # vektör değerler: her eski glif için yalnız o glifin MuPDF kutusuna değen, komşu metne değmeyen küçük bant
        collateral: list = []
        if vec_chars:
            bands, blocked, collateral = _plan_bands(pa, vec_chars, label_ids)
            if blocked:
                for e in [x for x in pedits if id(x) in blocked]:
                    outcomes.append(EditOutcome(e, False, "", NEAR_MSG))
                plans = [pl for pl in plans if id(pl[0]) not in blocked]
            redacts.extend(bands)
            vec_chars = {k: v for k, v in vec_chars.items() if k not in blocked}
        removed = [c for cs in vec_chars.values() for c in cs] + [c for w in collateral for c in w.chars]
        before = _trace_keys(page) if removed else None
        if redacts:
            for r in redacts:
                page.add_redact_annot(pa.to_unrotated(r), fill=(1, 1, 1) if use_pixels else False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS if use_pixels else fitz.PDF_REDACT_IMAGE_NONE,
                                  graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED if use_lineart else fitz.PDF_REDACT_LINE_ART_NONE,
                                  text=fitz.PDF_REDACT_TEXT_REMOVE)
        if before is not None:
            # güvenlik: silinmesi planlanmayan hiçbir karakter kaybolmamalı (tahmin şaşarsa yazma yapılmaz)
            lost = before - _trace_keys(page)
            lost.subtract(_char_keys(removed))
            if any(n > 0 for n in lost.values()):
                for (e, *_rest) in plans:
                    outcomes.append(EditOutcome(e, False, "", "Silme sırasında komşu metne dokunulacaktı; bu sayfadaki "
                                                "değişiklik güvenle yapılamadı. Kaynak çizim gerekli veya 'Elle alan seç' "
                                                "ile alanı daha dar seçin."))
                plans = []
                collateral = []
        extra = tuple(_restore_words(page, pa, collateral) or ()) if collateral else ()
        for (e, fv, x0, base_y, fit, dirv, color, method, vr, multiline, efont) in plans:
            if not e.new:
                outcomes.append(EditOutcome(e, True, method + " (değer silindi)", "Değer kaldırıldı", fit, None,
                                            old_boxes.get(id(e)), extra))
                continue
            tw = fitz.TextWriter(page.rect)
            lines = e.new.split("\n")
            # görüntü koordinatındaki taban noktası -> döndürülmemiş koordinat
            org_disp = fitz.Point(x0, base_y)
            org = org_disp * pa.derot
            dx, dy = dirv
            line_step = fit.size * 1.15
            for i, ln in enumerate(lines):
                # satırlar yazının yerel ekseninde alt alta eklenir; döndürme pivot etrafında yapılır
                tw.append(fitz.Point(org.x, org.y + line_step * i), ln, font=efont, fontsize=fit.size)
            m = fitz.Matrix(dx, -dy, dy, dx, 0, 0)
            tw.color = color
            tw.write_text(page, morph=(org, m) if (abs(dx - 1) > 1e-3 or abs(dy) > 1e-3) else None, color=color)
            w = fit.width
            new_rect = (x0, base_y - fit.size * 0.8, x0 + w, base_y + fit.size * 0.25 + line_step * (len(lines) - 1))
            outcomes.append(EditOutcome(e, True, method, fit.message, fit, new_rect, old_boxes.get(id(e)), extra))
    return outcomes


def _default_dir(page: fitz.Page):
    # görüntüde düz yazı için döndürülmemiş uzaydaki yön
    v = fitz.Point(1, 0) * page.derotation_matrix - fitz.Point(0, 0) * page.derotation_matrix
    return (round(v.x, 6), round(v.y, 6))


# ------------------------------------------------------------------ doğrulama

def _render_gray(page: fitz.Page, dpi: int) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, annots=True)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(np.int16)


def verify_output(src: fitz.Document, out: fitz.Document, outcomes: list[EditOutcome], catalog: Catalog,
                  dpi: int = 100) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    thr = int(catalog.settings.get("pixel_diff_threshold", 48))
    ok = src.page_count == out.page_count
    checks.append(("Sayfa sayısı ve sırası", ok, f"{src.page_count} → {out.page_count}"))
    if not ok:
        return checks
    geo_ok = True
    for a, b in zip(src, out):
        if a.rotation != b.rotation or not _rect_eq(a.mediabox, b.mediabox) or not _rect_eq(a.cropbox, b.cropbox):
            geo_ok = False
    checks.append(("Kâğıt boyutu, döndürme, kırpma kutuları", geo_ok, "korundu" if geo_ok else "DEĞİŞTİ"))
    allowed: dict[int, list] = {}
    for oc in outcomes:
        if oc.ok:
            fv_rect = oc.edit.cell
            allowed.setdefault(oc.edit.page, []).append(r_inset(fv_rect, 0.9))
            if oc.old_rect:                            # eski değerin komşu hücreye taşan kısmı da kaldırılabilir
                allowed.setdefault(oc.edit.page, []).append(r_inset(oc.old_rect, -1.0))
            for r in oc.extra_rects:                  # silinip aynen geri yazılan üst üste binen komşu sözcükler
                allowed.setdefault(oc.edit.page, []).append(r_inset(r, -1.0))
    s = dpi / 72.0
    pix_ok, pix_detail = True, []
    for i, (a, b) in enumerate(zip(src, out), start=1):
        A, B = _render_gray(a, dpi), _render_gray(b, dpi)
        if A.shape != B.shape:
            pix_ok = False
            pix_detail.append(f"s.{i}: render boyutu farklı")
            continue
        diff = np.abs(A - B) > thr
        mask = np.zeros_like(diff)
        for r in allowed.get(i, []):
            x0, y0 = max(0, int(r[0] * s)), max(0, int(r[1] * s))
            x1, y1 = min(diff.shape[1], int(np.ceil(r[2] * s))), min(diff.shape[0], int(np.ceil(r[3] * s)))
            mask[y0:y1, x0:x1] = True
        outside = int((diff & ~mask).sum())
        limit = max(3, int(diff.size * float(catalog.settings.get("pixel_diff_max_ratio", 0.00002))))
        if outside > limit:
            pix_ok = False
            ys, xs = np.nonzero(diff & ~mask)
            pix_detail.append(f"s.{i}: izinli alan dışında {outside} piksel değişti (≈x {xs.min() / s:.0f}–{xs.max() / s:.0f}, y {ys.min() / s:.0f}–{ys.max() / s:.0f} pt)")
    checks.append(("Önce/sonra piksel farkı yalnız düzenlenen hücrelerde", pix_ok,
                   "; ".join(pix_detail) if pix_detail else f"tolerans: eşik {thr}, en fazla %{float(catalog.settings.get('pixel_diff_max_ratio', 0.00002)) * 100:.3f} piksel"))
    # değişen hücreyi yeniden oku, kalıntı ara
    for oc in outcomes:
        if not oc.ok:
            continue
        e = oc.edit
        page = out[e.page - 1]
        pa = PageAnalysis(page)
        fv = _field_on_page(pa, e, catalog)
        got = re.sub(r"\s+", " ", fv.raw or "").strip()
        want = re.sub(r"\s+", " ", e.new).strip()
        read_ok = (got == want) or (not want and fv.state in ("blank",))
        if not read_ok and fv.method.startswith("OCR"):
            read_ok = fold(got).replace(" ", "") == fold(want).replace(" ", "")
        checks.append((f"s.{e.page} {e.field_label}: yeni değer okunuyor", read_ok, f"okunan: '{got}'"))
        vis_ok = (not want) or bool(fv.ink_in_value)
        if not vis_ok and oc.new_rect:
            # büyük hücrede kısa değer: hücre geneli oranı düşük kalır; mürekkep yeni yazının kendi alanında aranır
            vis_ok = pa.ink_ratio(r_inset(oc.new_rect, -0.5), dpi=200) > 0.02
        checks.append((f"s.{e.page} {e.field_label}: yeni değer görünür", vis_ok, "mürekkep var" if vis_ok else "görüntüde değer yok"))
        # bağımsız eski metin kalıntısı (metin katmanı)
        old = (e.old or "").strip()
        remnant = False
        detail = "kalıntı yok"
        if old and old not in ("(boş)", "(okunamadı)"):
            layer = " ".join(w.text for w in pa.words_in(r_inset(e.cell, 0.4)) if w.source == "vector"
                             and id(w) not in {id(x) for x in getattr(fv, "_label_words", [])})
            n_old_in_new = want.count(old) if old else 0
            if layer.count(old) > n_old_in_new:
                remnant, detail = True, f"metin katmanında eski değer '{old}' kaldı"
        # görüntü kalıntısı: yeni metnin dışında mürekkep var mı
        vr = fv.value_rect or e.cell
        img = pa.crop(r_inset(vr, 0.8), dpi=200)
        img = remove_lines(img)
        sc = 200 / 72.0
        m = img < 140
        new_chars = [c for c in _value_chars(pa, fv) if c.visible]
        # komşu alandan taşan metin bu alanın kalıntısı değildir (ayrıca "dokunulmayan alanlar" denetlenir)
        new_chars += [c for w in getattr(fv, "_foreign_words", []) for c in (w.chars or [])]
        # merkezi hücrenin dışında olan komşu yazının hücreye giren kısmı da bu alanın kalıntısı değildir
        new_chars += [c for w in pa.words if w.source == "vector" and w.chars and r_inter(w.rect, vr)
                      and not r_contains_pt(e.cell, w.cx, w.cy) for c in w.chars]
        for c in new_chars:
            x0 = int((c.rect[0] - vr[0] - 0.8 - 1.0) * sc)
            x1 = int((c.rect[2] - vr[0] - 0.8 + 1.0) * sc) + 1
            y0 = int((c.rect[1] - vr[1] - 0.8 - 1.0) * sc)
            y1 = int((c.rect[3] - vr[1] - 0.8 + 1.0) * sc) + 1
            m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
        for w in page.widgets() or []:
            wr = pa.to_display(w.rect)
            x0, y0 = int((wr[0] - vr[0]) * sc), int((wr[1] - vr[1]) * sc)
            x1, y1 = int((wr[2] - vr[0]) * sc) + 1, int((wr[3] - vr[1]) * sc) + 1
            m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
        leftover = float(m.mean()) if m.size else 0.0
        if leftover > 0.002:
            remnant, detail = True, (detail + "; " if remnant else "") + f"hücrede yeni değer dışında mürekkep (%{leftover * 100:.2f})"
        checks.append((f"s.{e.page} {e.field_label}: eski değer kalıntısı", not remnant, detail))
    edited_pages = {oc.edit.page for oc in outcomes if oc.ok}
    for pno in sorted(edited_pages):
        checks.append(_untouched_fields_check(src[pno - 1], out[pno - 1], pno,
                                              {oc.edit.field_key for oc in outcomes if oc.ok and oc.edit.page == pno},
                                              catalog))
    if edited_pages:
        checks.append(overflow_check(src, out, edited_pages, catalog))
    return checks


def _untouched_fields_check(sp: fitz.Page, op: fitz.Page, pno: int, edited: set, catalog: Catalog):
    """Düzenlenmeyen antet alanlarının değeri yazmadan sonra aynı kalmalı (üst üste binen metinde sessiz bozulma olmasın)."""
    from .titleblock import locate_title_block
    a = locate_title_block(PageAnalysis(sp, use_ocr=False), catalog.data).fields
    b = locate_title_block(PageAnalysis(op, use_ocr=False), catalog.data).fields
    changed = []
    for k, fa in a.items():
        if k in edited or not fa.found or fa.state != "value" or not fa.method.startswith("metin"):
            continue
        fb = b.get(k)
        va = re.sub(r"\s+", " ", fa.raw or "").strip()
        vb = re.sub(r"\s+", " ", (fb.raw if fb else "") or "").strip()
        if va != vb:
            changed.append(f"{fa.label}: '{va}' → '{vb}'")
    detail = ("; ".join(changed) + ". Bu alanın metni düzenlenen hücreyle üst üste biniyor; önce o alanı düzeltin "
              "veya ikisini birlikte düzeltin.") if changed else "değişmedi"
    return (f"s.{pno} dokunulmayan antet alanları korunuyor", not changed, detail)


def overflow_check(src: fitz.Document, out: fitz.Document, pages: set, catalog: Catalog) -> tuple[str, bool, str]:
    """Yazılan yeni metin çizim alanında yeni bir taşma bulgusu üretmemeli (ek prompt A.6)."""
    from .overflow import detect
    from .titleblock import locate_title_block, locate_revision_block, locate_bom, frame_labels, supplier_blocks
    from .model import PageResult
    new_events = []

    def events(page):
        pa = PageAnalysis(page, use_ocr=False)
        tb = locate_title_block(pa, catalog.data)
        pr = PageResult(page=page.number + 1)
        pr.fields = tb.fields
        pr.title_block = tb.rect if tb.found else None
        pr.revision_block = locate_revision_block(pa, pr.title_block)[0]
        pr.bom = locate_bom(pa)
        pr.frame_labels = frame_labels(pa)
        pr.supplier_blocks = supplier_blocks(pa, catalog.data, [])
        return detect(pa, pr, catalog)[1]

    for pno in sorted(pages):
        before = {(e.rule_id, tuple(round(v / 6) for v in e.rect)) for e in events(src[pno - 1])}
        for e in events(out[pno - 1]):
            if (e.rule_id, tuple(round(v / 6) for v in e.rect)) not in before:
                new_events.append(f"s.{pno} {e.element}: {', '.join(e.types)}")
    return ("Çizim alanı taşma denetimi: yeni taşma yok", not new_events,
            "; ".join(new_events) if new_events else f"{len(pages)} sayfa yeniden denetlendi")


def _rect_eq(a, b, tol=0.01):
    return all(abs(x - y) < tol for x, y in zip(tuple(a), tuple(b)))


# ------------------------------------------------------------------ hedef yol

def output_relpath(doc_key: str, new_filename: Optional[str] = None) -> Path:
    parts = []
    for seg in re.split(r"!/", doc_key):
        parts.append(seg)
    rel = "/".join(p.replace(".zip", "_zip").replace(".ZIP", "_zip") if i < len(parts) - 1 else p
                   for i, p in enumerate(parts))
    rel = re.sub(r"\.pdf/", "_pdf/", rel, flags=re.I)  # portföy içi
    path = Path(rel)
    if new_filename:
        path = path.with_name(new_filename)
    return path


def choose_target(out_dir: Path, rel: Path) -> Path:
    target = out_dir / rel
    if not target.exists():
        return target
    n = 2
    while True:
        cand = out_dir / f"surum_{n:03d}" / rel
        if not cand.exists():
            return cand
        n += 1


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return False


# ------------------------------------------------------------------ ana işlem

def write_corrected(res: DocResult, edits: list[Edit], out_dir: str | Path, catalog: Catalog | None = None,
                    auditor=None, new_filename: Optional[str] = None, cancel: Callable[[], bool] = lambda: False,
                    _fail_save: bool = False) -> WriteResult:
    catalog = catalog or load_catalog()
    out_dir = Path(out_dir)
    wr = WriteResult(ok=False)
    if not edits:
        wr.message = "Taslakta bu belge için seçilmiş düzeltme yok"
        return wr
    src_path = res.source_path
    if src_path and os.path.isfile(src_path) and out_dir.resolve() == Path(src_path).resolve().parent and not res.member \
            and not new_filename:
        # aynı klasör: hedef ad kaynakla aynı olurdu
        wr.message = "Çıktı klasörü kaynak dosyanın klasörüyle aynı; kaynak üzerine yazılmaz. Başka klasör seçin."
        return wr
    wr.sha_before = _sha_file(src_path) if src_path and os.path.isfile(src_path) else ""
    data = source_bytes(res)
    src = fitz.open(stream=data, filetype="pdf")
    if src.needs_pass:
        wr.message = "Parola korumalı belge düzenlenemez"
        return wr
    work = fitz.open(stream=data, filetype="pdf")
    tmp: Optional[Path] = None
    try:
        outcomes = apply_in_memory(work, edits, catalog)
        wr.outcomes = outcomes
        if not any(o.ok for o in outcomes):
            wr.message = "Hiçbir düzeltme uygulanamadı: " + "; ".join(o.message for o in outcomes)
            return wr
        if cancel():
            wr.message = "İptal edildi; dosya yazılmadı"
            return wr
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp = out_dir / f".gecici_{uuid.uuid4().hex}.pdf"
        if _fail_save:
            raise OSError("Benzetilmiş yazma hatası")
        work.save(str(tmp), garbage=3, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP)
        out = fitz.open(str(tmp))
        try:
            checks = verify_output(src, out, outcomes, catalog)
        finally:
            out.close()
        if cancel():
            wr.message = "İptal edildi; dosya yazılmadı"
            return wr
        sha_now = _sha_file(src_path) if src_path and os.path.isfile(src_path) else ""
        checks.append(("Kaynak SHA-256 değişmedi", sha_now == wr.sha_before, wr.sha_before[:16] + "…"))
        wr.sha_after = sha_now
        # yeniden denetim
        if auditor is not None:
            from .model import InventoryItem
            item = InventoryItem(doc_key=res.doc_key, name=new_filename or res.name, source_path=str(tmp),
                                 member=None, kind="pdf", data=None)
            ores = auditor.audit_item(item)
            ores.doc_key = res.doc_key
            src_keys = {f.key(): f for f in res.findings}
            out_keys = {f.key(): f for f in ores.findings}
            wr.resolved = [f for k, f in src_keys.items() if k not in out_keys]
            wr.remaining = [f for k, f in out_keys.items() if k in src_keys]
            wr.new = [f for k, f in out_keys.items() if k not in src_keys]
            wr.output_run = ores
            touched = {(o.edit.page, o.edit.field_key) for o in outcomes if o.ok}
            bad_new = [f for f in wr.new if (f.page, f.field_key) in touched and f.status == "Hata"]
            wr.new_in_edited = bad_new
            checks.append(("Yeniden denetim tamamlandı", True,
                           f"giderilen {len(wr.resolved)}, kalan {len(wr.remaining)}, yeni {len(wr.new)}"
                           + (f" (düzenlenen alanda yeni: {'; '.join(f.field + ': ' + f.error for f in bad_new)})" if bad_new else "")))
        wr.checks = checks
        failed = [c for c in checks if not c[1]]
        if failed:
            wr.message = "Doğrulama başarısız; çıktı yayımlanmadı: " + "; ".join(f"{c[0]} ({c[2]})" for c in failed)
            return wr
        rel = output_relpath(res.doc_key, new_filename)
        target = choose_target(out_dir, rel)
        if src_path and _same_file(str(target), src_path):
            wr.message = "Hedef yol kaynak dosyayla aynı; reddedildi"
            return wr
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)
        tmp = None
        wr.ok = True
        wr.output_path = str(target)
        wr.message = "Düzeltilmiş PDF doğrulandı ve kaydedildi"
        if res.signed:
            wr.signed_note = ("Kaynak belge imzalı. Bu dosya türetilmiş bir kopyadır; eski imza bu kopyayı onaylamaz.")
        wr.history_file = _write_history(out_dir, res, outcomes, str(target))
        rev_re = re.compile(r"R([A-Z])$")
        for o in outcomes:
            e = o.edit
            if o.ok and e.field_key == "PARCA_NO":
                a, b = rev_re.search(e.old.strip()), rev_re.search(e.new.strip())
                if (a.group(1) if a else None) != (b.group(1) if b else None) and \
                        not any(x.edit.field_key.startswith("MANUAL") and x.ok for x in outcomes):
                    wr.revision_note = (f"Parça kodunun revizyon eki değişti ('{e.old}' → '{e.new}'). Sağ üst revizyon "
                                        "bloğu bu çıktıda değiştirilmedi; gerekiyorsa revizyon satırını 'Elle alan seç → "
                                        "Serbest bölge' ile ayrıca ve açıkça seçip düzenleyin. Dosya adı: "
                                        f"{e.new.strip()}.pdf")
        return wr
    except Exception as e:  # noqa: BLE001
        wr.message = f"Yazma hatası: {e}; yarım dosya bırakılmadı"
        return wr
    finally:
        work.close()
        src.close()
        if tmp is not None and tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def suggested_filename(edits: list[Edit], res: DocResult) -> Optional[str]:
    for e in edits:
        if e.field_key == "PARCA_NO" and e.new.strip() and e.new.strip() + ".pdf" != res.name:
            return e.new.strip() + ".pdf"
    return None


def _write_history(out_dir: Path, res: DocResult, outcomes: list[EditOutcome], target: str) -> str:
    hist = out_dir / "islem_gecmisi.jsonl"
    with open(hist, "a", encoding="utf-8") as f:
        for o in outcomes:
            e = o.edit
            f.write(json.dumps({"zaman": dt.datetime.now().isoformat(timespec="seconds"), "taslak_zamani": e.time,
                                "kullanici": e.user, "kaynak": res.doc_key, "sayfa": e.page, "alan": e.field_label,
                                "eski": e.old, "yeni": e.new, "gerekce": e.reason, "uygulandi": o.ok,
                                "yontem": o.method, "not": o.message, "cikti": target}, ensure_ascii=False) + "\n")
    return str(hist)


def preview(res: DocResult, edits: list[Edit], page_no: int, rect, dpi: int = 200, catalog=None) -> tuple[bytes, bytes, list]:
    """Önce/sonra yakın plan PNG'leri (bellekte, dosya yazmadan)."""
    data = source_bytes(res)
    a = fitz.open(stream=data, filetype="pdf")
    b = fitz.open(stream=data, filetype="pdf")
    try:
        outs = apply_in_memory(b, [e for e in edits if e.page == page_no], catalog)
        from .pageanalysis import crop_page_png
        return (crop_page_png(a[page_no - 1], rect, dpi=dpi, margin=6), crop_page_png(b[page_no - 1], rect, dpi=dpi, margin=6),
                outs)
    finally:
        a.close()
        b.close()

"""Hücre bazında taşma, kesilme, çakışma ve yazı boyutu kararları."""
from __future__ import annotations

import statistics

from .model import FieldValue, LayoutRow
from .pageanalysis import PageAnalysis, r_inter, r_area, r_contains_pt

YES, NO, NA = "Var", "Yok", "Değerlendirilemedi"


def _ink_box(ch):
    """Glif kutusundan görünür mürekkep yaklaşık kutusu (taban çizgisine göre)."""
    x0, y0, x1, y1 = ch.rect
    base = ch.origin[1]
    s = ch.size
    w = x1 - x0
    if y0 - 0.5 <= base <= y1 + 0.5 and s > 0:
        return (x0 + 0.06 * w, base - 0.70 * s, x1 - 0.06 * w, base + 0.12 * s)
    return (x0 + 0.1 * w, y0 + 0.2 * (y1 - y0), x1 - 0.1 * w, y1 - 0.2 * (y1 - y0))


def value_chars(pa: PageAnalysis, fv: FieldValue):
    """Hücrede başlayan değer span'lerinin tüm karakterleri (taşan kısım dahil)."""
    if not fv.cell:
        return []
    label_ids = {id(w) for w in getattr(fv, "_label_words", [])}
    words = [w for w in pa.words_in(fv.cell) if id(w) not in label_ids and w.source == "vector" and w.visible]
    spans = {sid for w in words for sid in w.span_ids}
    label_spans = {sid for w in getattr(fv, "_label_words", []) for sid in w.span_ids}
    spans -= label_spans
    return [c for c in pa.chars if c.span_id in spans and not c.c.isspace()]


def check_field(pa: PageAnalysis, fv: FieldValue, ctx: dict, settings: dict) -> LayoutRow:
    tol = float(settings.get("layout_tolerance_pt", 0.6))
    if not fv.found or not fv.cell:
        return LayoutRow(0, fv.label, NA, NA, NA, NA, NA, None, "Alan bulunamadı")
    if fv.state == "unreadable":
        return LayoutRow(0, fv.label, NA, NA, NA, NA, NA, fv.cell, "Değer okunamadı")
    cell = fv.cell
    chars = value_chars(pa, fv)
    if not chars:
        if fv.state in ("blank",):
            return LayoutRow(0, fv.label, NO, NO, NO, "Uygun", "Uygun", cell, "Boş hücre")
        # raster / OCR değeri
        boxes = getattr(fv, "_ocr_boxes", None)
        if fv.method.startswith("OCR") and fv.raw:
            fs = "Küçük" if (fv.font_size and fv.font_size < float(settings.get("min_font_pt", 4.5))) else "Uygun"
            res = "Hatalı" if fs == "Küçük" else "Değerlendirilemedi"
            return LayoutRow(0, fv.label, NA, NA, NA, fs, res, cell, "Taranmış/çizgiye dönüştürülmüş değer: taşma ve kesilme görüntüden kesin değerlendirilemedi")
        return LayoutRow(0, fv.label, NA, NA, NA, NA, NA, cell, "Metin kutusu yok")
    overflow = clipping = overlap = NO
    details = []
    # taşma: mürekkep kutusu hücre sınırını aşıyor mu
    for ch in chars:
        ib = _ink_box(ch)
        if ib[0] < cell[0] - tol or ib[2] > cell[2] + tol or ib[1] < cell[1] - tol or ib[3] > cell[3] + tol:
            overflow = YES
            details.append(f"'{ch.c}' hücre dışına taşıyor")
            break
    # kesilme: metin katmanında olan glif görüntüde yoksa
    img_missing = 0
    for ch in chars:
        ib = _ink_box(ch)
        if ib[2] - ib[0] < 0.3 or ib[3] - ib[1] < 0.3:
            continue
        if ib[0] > pa.width or ib[2] < 0 or ib[1] > pa.height or ib[3] < 0:
            img_missing += 1
            continue
        if ch.c in ".,:;'-_" or not ch.visible:
            continue
        if pa.ink_ratio(ib, dpi=300, thresh=200) < 0.02:
            img_missing += 1
    if img_missing:
        clipping = YES
        details.append(f"{img_missing} karakter görüntüde görünmüyor (kırpılmış/örtülmüş)")
    # çakışma: başka yazılar, çerçeve harfleri, tedarikçi blokları
    own_spans = {c.span_id for c in chars}
    ext = None
    for ch in chars:
        ib = _ink_box(ch)
        ext = ib if ext is None else (min(ext[0], ib[0]), min(ext[1], ib[1]), max(ext[2], ib[2]), max(ext[3], ib[3]))
    ext = (ext[0] - 15, ext[1] - 15, ext[2] + 15, ext[3] + 15)
    others = [c for c in pa.chars if c.span_id not in own_spans and c.visible and not c.c.isspace()
              and c.rect[2] > ext[0] and c.rect[0] < ext[2] and c.rect[3] > ext[1] and c.rect[1] < ext[3]]
    logo = ctx.get("logo_rect")
    frames = ctx.get("frame_labels", [])
    hit = None
    for ch in chars:
        ib = _ink_box(ch)
        for t, fr in frames:
            inter = r_inter(ib, fr)
            if inter and r_area(inter) > 0.1 * r_area(ib):
                hit = f"çerçeve harfi '{t}' ile çakışma"
                break
        if hit:
            break
        for t, sb in ctx.get("supplier_blocks", []):
            if r_inter(ib, sb):
                hit = f"tedarikçi bloğu ({t}) ile çakışma"
                break
        if hit:
            break
        for oc in others:
            ob = _ink_box(oc)
            inter = r_inter(ib, ob)
            if inter and r_area(inter) > 0.15 * min(r_area(ib), r_area(ob)):
                if logo and r_contains_pt(logo, (ob[0] + ob[2]) / 2, (ob[1] + ob[3]) / 2):
                    continue
                hit = f"'{''.join(c.c for c in chars)[:20]}' başka yazıyla çakışıyor ('{oc.c}')"
                break
        if hit:
            break
    if hit:
        overlap = YES
        details.append(hit)
    # yazı boyutu
    sizes = [c.size for c in chars if c.size > 0]
    size = statistics.median(sizes) if sizes else None
    min_pt = float(settings.get("min_font_pt", 4.5))
    ratio = float(settings.get("min_font_ratio", 0.6))
    ref = ctx.get("median_value_size")
    font = "Uygun"
    if size is not None and (size < min_pt or (ref and size < ratio * ref)):
        font = "Küçük"
        details.append(f"yazı {size:.1f} pt (uygulama eşiği {min_pt} pt / komşu medyanın %{int(ratio * 100)}'i)")
    bad = YES in (overflow, clipping, overlap) or font == "Küçük"
    return LayoutRow(0, fv.label, overflow, clipping, overlap, font, "Hatalı" if bad else "Uygun", cell,
                     "; ".join(details))

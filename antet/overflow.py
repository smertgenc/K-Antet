"""Çizim alanı taşma denetimi (ek prompt Bölüm A): T1 sayfa dışı, T2 çerçeve dışı, T3 ayrılmış bölgeye giriş,
T4 çakışma, T5 kırpılmış öğe, T6 maskelenmiş içerik; kriter 29 (BOM konumu) ve 33 (revizyon bloğu konumu).

Algılayıcı bölge bulma katmanının yanında çalışır; çizimi değiştirmez. Antet hücrelerinin kendi içindeki taşma
v2 Bölüm 5 / Tablo 4'e aittir ve burada sayılmaz.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from .layoutcheck import _ink_box
from .model import SEV_MAJOR, SEV_MINOR, ST_ERROR, ST_VERIFY
from .pageanalysis import PageAnalysis, r_inter, r_area, r_union, r_contains_pt, r_inset
from .textnorm import fold

PT_MM = 25.4 / 72

DEFAULTS = {
    "tolerance_mm": 0.3,          # çizgi kalınlığı / kenar yumuşatma toleransı (testle belirlendi, ayarlanabilir)
    "cluster_gap_pt": 8.0,        # görünüş kümelerini birleştiren boşluk
    "raster_dpi": 100,
    "raster_confident_mm": 1.0,   # bu miktarın altındaki raster tespitleri doğrulamaya gider
    "strip_template_max_mm": 6.0,  # şerit içinde tamamen kalan ince öğeler şablon sayılır
    "raster_t3_min_mm": 5.0,      # taranmış sayfada T3 için dıştaki bileşenin en küçük boyu (tek harf elenir)
    "severity": {"bilgi_kaybi": SEV_MAJOR, "okunurluk": SEV_MAJOR, "cerceve": SEV_MINOR, "konum": SEV_MINOR},
}

TYPE_NAMES = {"T1": "Sayfa dışı", "T2": "Çerçeve dışı", "T3": "Ayrılmış bölgeye giriş", "T4": "Çakışma",
              "T5": "Kırpılmış öğe", "T6": "Maskelenmiş içerik", "Konum": "Konum"}
RULE_BY_TYPE = {"T1": "R-OV-01", "T2": "R-OV-02", "T3": "R-OV-03", "T4": "R-OV-04", "T5": "R-OV-05", "T6": "R-OV-06"}
PRECEDENCE = ["T1", "T5", "T3", "T4", "T2"]
RASTER_UNSUPPORTED = ["T1", "T4", "T5", "T6"]   # piksel yolunda yalnız T2 ve T3 değerlendirilir
NUM_RE = re.compile(r"^[ØR⌀±∅]?\d+([.,]\d+)?([xX×]\d+([.,]\d+)?)*°?$")
CAPTION_KW = ("GORUNUS", "VIEW", "DETAY", "DETAIL", "KESIT", "SECTION", "ACINIM", "IZOMETRIK")


@dataclass
class OverflowEvent:
    element: str
    element_type: str
    types: list
    amounts: dict
    amount_mm: float
    status: str
    severity: Optional[str]
    rect: tuple
    detail: str
    suggestion: str
    rule_id: str
    parts: list = field(default_factory=list)   # taşan kısımlar (görüntü koordinatı)


@dataclass
class PageRegions:
    page: tuple
    frame: Optional[tuple]
    reserved: list            # (ad, rect)
    excluded: list            # analiz dışı (tedarikçi blokları)
    zone_labels: list         # (metin, rect)
    frame_note: str = ""
    unsupported: list = field(default_factory=list)   # bu sayfada değerlendirilemeyen taşma türleri


# ------------------------------------------------------------------ yardımcılar

def _settings(catalog) -> dict:
    s = dict(DEFAULTS)
    if catalog is not None:
        s.update((catalog.settings or {}).get("overflow", {}))
    return s


def _seg_rect_hit(a, b, r) -> bool:
    """Doğru parçası dikdörtgenin içinden geçiyor mu (Liang–Barsky)."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - r[0]), (dx, r[2] - x0), (-dy, y0 - r[1]), (dy, r[3] - y0)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def _seg_len_in_rect(a, b, r) -> float:
    (x0, y0), (x1, y1) = a, b
    n = 24
    inside = 0
    for i in range(n):
        t = (i + 0.5) / n
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        if r[0] <= x <= r[2] and r[1] <= y <= r[3]:
            inside += 1
    return math.hypot(x1 - x0, y1 - y0) * inside / n


def _path_segments(pa: PageAnalysis, path) -> list:
    """Bir çizim yolunun parçaları (görüntü koordinatı); eğriler kontrol çokgeniyle yaklaşık."""
    segs = []
    for it in path.get("items", ()):
        k = it[0]
        if k == "l":
            segs.append((pa.pt_display(it[1]), pa.pt_display(it[2])))
        elif k == "c":
            pts = [pa.pt_display(p) for p in it[1:5]]
            # kübik Bezier'i 8 parçaya böl
            prev = pts[0]
            for i in range(1, 9):
                t = i / 8
                mt = 1 - t
                x = mt ** 3 * pts[0][0] + 3 * mt * mt * t * pts[1][0] + 3 * mt * t * t * pts[2][0] + t ** 3 * pts[3][0]
                y = mt ** 3 * pts[0][1] + 3 * mt * mt * t * pts[1][1] + 3 * mt * t * t * pts[2][1] + t ** 3 * pts[3][1]
                segs.append((prev, (x, y)))
                prev = (x, y)
        elif k == "re":
            r = pa.to_display(it[1])
            c = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
            segs += [(c[i], c[(i + 1) % 4]) for i in range(4)]
        elif k == "qu":
            q = it[1]
            c = [pa.pt_display(q.ul), pa.pt_display(q.ur), pa.pt_display(q.lr), pa.pt_display(q.ll)]
            segs += [(c[i], c[(i + 1) % 4]) for i in range(4)]
    return segs


def _overshoot(rect, bound) -> float:
    return max(bound[0] - rect[0], rect[2] - bound[2], bound[1] - rect[1], rect[3] - bound[3], 0.0)


def _outside_parts(rect, bound) -> list:
    parts = []
    if rect[0] < bound[0]:
        parts.append((rect[0], rect[1], min(bound[0], rect[2]), rect[3]))
    if rect[2] > bound[2]:
        parts.append((max(bound[2], rect[0]), rect[1], rect[2], rect[3]))
    if rect[1] < bound[1]:
        parts.append((rect[0], rect[1], rect[2], min(bound[1], rect[3])))
    if rect[3] > bound[3]:
        parts.append((rect[0], max(bound[3], rect[1]), rect[2], rect[3]))
    return parts


# ------------------------------------------------------------------ referans sınırları

def find_frame(pa: PageAnalysis, zone_labels: list) -> tuple[Optional[tuple], str]:
    """Çerçeve iç sınırı: kenarlara yakın uzun çizgilerden kapalı en küçük büyük dikdörtgen;
    bölge işaretleri (harf/numara) bu dikdörtgenin dışında kalmalı."""
    W, H = pa.width, pa.height
    hs = [s for s in pa.segments if s.horizontal and (s.x1 - s.x0) >= 0.45 * W]
    vs = [s for s in pa.segments if not s.horizontal and (s.y1 - s.y0) >= 0.45 * H]
    tops = sorted({round(s.y0, 1) for s in hs if s.y0 < 0.3 * H}, reverse=True)
    bots = sorted({round(s.y0, 1) for s in hs if s.y0 > 0.7 * H})
    lefts = sorted({round(s.x0, 1) for s in vs if s.x0 < 0.3 * W}, reverse=True)
    rights = sorted({round(s.x0, 1) for s in vs if s.x0 > 0.7 * W})

    def coverage(segs, pos, lo, hi, horiz):
        iv = []
        for s in segs:
            if abs((s.y0 if horiz else s.x0) - pos) <= 1.5:
                a, b = (s.x0, s.x1) if horiz else (s.y0, s.y1)
                iv.append((max(a, lo), min(b, hi)))
        iv = sorted(i for i in iv if i[1] > i[0])
        cov, cur = 0.0, None
        for a, b in iv:
            if cur is None or a > cur[1]:
                if cur:
                    cov += cur[1] - cur[0]
                cur = [a, b]
            else:
                cur[1] = max(cur[1], b)
        if cur:
            cov += cur[1] - cur[0]
        return cov / max(1e-6, hi - lo)

    best = None
    for t in tops:
        for b in bots:
            for l in lefts:
                for r in rights:
                    if (r - l) * (b - t) < 0.5 * W * H:
                        continue
                    if min(coverage(hs, t, l, r, True), coverage(hs, b, l, r, True),
                           coverage(vs, l, t, b, False), coverage(vs, r, t, b, False)) < 0.9:
                        continue
                    rect = (l, t, r, b)
                    if zone_labels:
                        inside = sum(1 for _txt, zr in zone_labels
                                     if r_contains_pt(r_inset(rect, 1.0), (zr[0] + zr[2]) / 2, (zr[1] + zr[3]) / 2))
                        if inside > 0.5 * len(zone_labels):
                            continue
                    area = (r - l) * (b - t)
                    if best is None or area < best[0]:
                        best = (area, rect)
    if best is None:
        return None, "Çizim çerçevesi bulunamadı"
    note = "" if zone_labels else "bölge işaretleri bulunamadı; çerçeve yalnız çizgilerden doğrulandı"
    return best[1], note


def bom_table_rect(pa: PageAnalysis, header) -> Optional[tuple]:
    """BOM başlık satırından tablonun tamamını hücre çizgileriyle genişletir."""
    if header is None:
        return None
    cells = []
    for w in pa.words:
        if r_inter(w.rect, header):
            c = pa.enclosing_cell(w.cx, w.cy)
            if c and (c[2] - c[0]) < 0.5 * pa.width:
                cells.append(c)
    if not cells:
        return header
    rect = None
    for c in cells:
        rect = r_union(rect, c)
    xs = sorted({round((c[0] + c[2]) / 2, 1) for c in cells})
    for direction in (1, -1):
        y = rect[3] + 2 if direction > 0 else rect[1] - 2
        for _ in range(200):
            row = [pa.enclosing_cell(x, y) for x in xs]
            row = [c for c in row if c and (c[3] - c[1]) < 60 and c[0] >= rect[0] - 2 and c[2] <= rect[2] + 2]
            if not row:
                break
            for c in row:
                rect = r_union(rect, c)
            y = (max(c[3] for c in row) + 2) if direction > 0 else (min(c[1] for c in row) - 2)
    return rect


def page_regions(pa: PageAnalysis, pr, overrides: dict | None = None) -> PageRegions:
    from .titleblock import frame_labels
    overrides = overrides or {}
    zl = list(getattr(pr, "frame_labels", None) or frame_labels(pa))
    if "frame" in overrides:
        frame, note = tuple(overrides["frame"]), "çerçeve kullanıcı tarafından düzeltildi"
    else:
        if not any(s.source == "raster" for s in pa.segments) and (pa.scanned or getattr(pa, "vector_path_count", 1) < 5):
            pa.ensure_raster_segments()
        frame, note = find_frame(pa, zl)
    reserved = []
    tb = overrides.get("tb", getattr(pr, "title_block", None))
    if tb:
        reserved.append(("Antet", tuple(tb)))
    rev = overrides.get("rev", getattr(pr, "revision_block", None))
    if rev:
        reserved.append(("Revizyon bloğu", tuple(rev)))
    bom = overrides.get("bom") or bom_table_rect(pa, getattr(pr, "bom", None))
    if bom:
        reserved.append(("BOM", tuple(bom)))
    notes = None
    fields = getattr(pr, "fields", {}) or {}
    if "NOTLAR" in fields and fields["NOTLAR"].found and fields["NOTLAR"].cell:
        notes = tuple(fields["NOTLAR"].cell)
        if not (tb and r_area(r_inter(notes, tb) or (0, 0, 0, 0)) > 0.9 * r_area(notes)):
            reserved.append(("NOTLAR", notes))
    excluded = [tuple(r) for _t, r in (getattr(pr, "supplier_blocks", None) or [])]
    return PageRegions((0.0, 0.0, pa.width, pa.height), frame, reserved, excluded, zl, note)


# ------------------------------------------------------------------ öğe çıkarımı (vektör)

@dataclass
class _Text:
    name: str
    kind: str
    chars: list
    ink: tuple
    seq: int


@dataclass
class _Cluster:
    name: str
    paths: list
    rect: tuple
    segs: list


def _in_any(pt, rects, pad=0.0):
    return any(r_contains_pt(r, pt[0], pt[1], pad) for r in rects)


def _text_elements(pa: PageAnalysis, reg: PageRegions, masked_char_ids: set) -> list:
    skip = [r for _n, r in reg.reserved] + reg.excluded
    zone_ids = {id(w) for w in pa.words if any(r_inter(w.rect, zr) for _t, zr in reg.zone_labels)}
    lines: dict[int, list] = {}
    for w in pa.words:
        if w.source != "vector" or not w.visible or id(w) in zone_ids:
            continue
        if _in_any((w.cx, w.cy), skip):
            continue
        if reg.frame and not r_contains_pt(reg.frame, w.cx, w.cy) and \
                (w.rect[3] - w.rect[1]) <= DEFAULTS["strip_template_max_mm"] / PT_MM and \
                not r_inter(w.rect, r_inset(reg.frame, -0.5)) and \
                _overshoot(w.rect, reg.page) <= 0 and not NUM_RE.match(w.text):
            continue  # şerit içindeki şablon metni (ör. mülkiyet notu); sayfadan taşan veya ölçü değeri olan metin değil
        lines.setdefault(w.line_id, []).append(w)
    out = []
    for lid, ws in lines.items():
        ws.sort(key=lambda w: w.rect[0])
        chars = [c for w in ws for c in w.chars if not c.c.isspace() and id(c) not in masked_char_ids]
        if not chars:
            continue
        ink = None
        for c in chars:
            ink = r_union(ink, _ink_box(c))
        text = " ".join(w.text for w in ws)
        f = fold(text)
        if all(NUM_RE.match(w.text) for w in ws):
            kind = "Ölçü yazısı"
        elif any(k in f for k in CAPTION_KW):
            kind = "Görünüş adı"
        else:
            kind = "Not"
        out.append(_Text(f"{kind} '{text[:28]}'", kind, chars, ink, lid))
    return out


def _clusters(pa: PageAnalysis, reg: PageRegions, drawings: list, gap: float) -> list:
    skip = [r for _n, r in reg.reserved] + reg.excluded
    items = []
    for p in drawings:
        if p.get("_mask"):
            continue
        ptype = p.get("type") or ""
        scol, fcol = p.get("color"), p.get("fill")
        visible = (scol is not None and "s" in ptype and not all(c > 0.95 for c in scol)) or \
                  (fcol is not None and "f" in ptype and not all(c > 0.95 for c in fcol))
        if not visible or (p.get("stroke_opacity", 1) or 1) < 0.05:
            continue
        r = pa.to_display(p["rect"])
        w2 = (p.get("width") or 0) / 2
        r = (r[0] - w2, r[1] - w2, r[2] + w2, r[3] + w2)
        c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        if _in_any(c, skip) or any(r_area(r_inter(r, s) or (0, 0, 0, 0)) > 0.9 * max(r_area(r), 1e-6) for s in skip):
            continue
        if reg.frame:
            fr = reg.frame
            # çerçevenin kendisi ve şerit içindeki şablon çizgileri (bölge işaret çentikleri)
            if abs(r[0] - fr[0]) < 2.5 and abs(r[2] - fr[2]) < 2.5 and abs(r[1] - fr[1]) < 2.5 and abs(r[3] - fr[3]) < 2.5:
                continue
            # tamamen şerit içinde kalan ince öğeler (bölge işaret çentikleri) şablondur
            if r_inter(r, r_inset(fr, 0.5)) is None and min(r[2] - r[0], r[3] - r[1]) <= DEFAULTS["strip_template_max_mm"] / PT_MM:
                continue
            # yalnız çerçeve çizgisi üzerinde duran uzun yollar (çift çerçeve) şablondur
            if (r[2] - r[0]) > 0.8 * (fr[2] - fr[0]) or (r[3] - r[1]) > 0.8 * (fr[3] - fr[1]):
                continue
        items.append((p, r))
    # birleşim-bul
    n = len(items)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(n), key=lambda i: items[i][1][0])
    for ii, i in enumerate(order):
        ri = items[i][1]
        for j in order[ii + 1:]:
            rj = items[j][1]
            if rj[0] > ri[2] + gap:
                break
            if rj[1] <= ri[3] + gap and rj[3] >= ri[1] - gap:
                parent[find(i)] = find(j)
    groups: dict[int, list] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(items[i])
    out = []
    for k, g in enumerate(sorted(groups.values(), key=lambda g: (min(x[1][1] for x in g), min(x[1][0] for x in g))), 1):
        rect = None
        segs = []
        for p, r in g:
            rect = r_union(rect, r)
            segs += [(s, p) for s in _path_segments(pa, p)]
        out.append(_Cluster(f"Görünüş {k}", [p for p, _r in g], rect, segs))
    return out


def _name_clusters(clusters: list, texts: list):
    caps = [t for t in texts if t.kind == "Görünüş adı"]
    for cl in clusters:
        best = None
        for t in caps:
            cx, cy = (t.ink[0] + t.ink[2]) / 2, t.ink[1]
            if cl.rect[0] - 40 <= cx <= cl.rect[2] + 40 and -10 <= cy - cl.rect[3] <= 80:
                d = cy - cl.rect[3]
                if best is None or d < best[0]:
                    best = (d, t)
        if best:
            cl.name = "Görünüş: " + best[1].name.split("'")[1].split("(")[0].strip()


def _masks(pa: PageAnalysis, drawings: list) -> list:
    out = []
    pa_area = pa.width * pa.height
    for p in drawings:
        ptype = p.get("type") or ""
        fcol = p.get("fill")
        if fcol is None or "f" not in ptype or not all(c > 0.95 for c in fcol):
            continue
        if (p.get("fill_opacity", 1) or 1) < 0.95:
            continue
        r = pa.to_display(p["rect"])
        if r_area(r) < 12 or r_area(r) > 0.5 * pa_area:
            continue
        p["_mask"] = True
        out.append((p, r, p.get("seqno", 0)))
    return out


# ------------------------------------------------------------------ ana denetim

def detect(pa: PageAnalysis, pr, catalog=None, overrides: dict | None = None) -> tuple[PageRegions, list]:
    st = _settings(catalog)
    tol = st["tolerance_mm"] / PT_MM
    reg = page_regions(pa, pr, overrides)
    if pa.scanned or not any(w.source == "vector" and w.visible for w in pa.words) and len(pa.images) and \
            any(r_area(r) > 0.6 * pa.width * pa.height for _x, r in pa.images):
        reg.unsupported = list(RASTER_UNSUPPORTED)
        return reg, _detect_raster(pa, reg, st) + _position_events(pa, reg, st)
    try:
        drawings = pa.page.get_drawings()
    except Exception:  # noqa: BLE001
        drawings = []
    events: list[OverflowEvent] = []
    sev = st["severity"]
    # T6: maskeler ve altında kalan içerik
    masks = _masks(pa, drawings)
    masked_ids: set = set()
    span_seq = _span_seqnos(pa)
    for p, mr, mseq in masks:
        under_chars = [c for c in pa.chars if c.visible and not c.c.isspace() and span_seq.get(c.span_id, 0) < mseq
                       and r_contains_pt(mr, (c.rect[0] + c.rect[2]) / 2, (c.rect[1] + c.rect[3]) / 2)]
        under_paths = [q for q in drawings if q is not p and not q.get("_mask") and q.get("seqno", 0) < mseq
                       and q.get("color") is not None and r_contains_pt(mr, *_center(pa.to_display(q["rect"])))]
        if not under_chars and not under_paths:
            continue
        masked_ids |= {id(c) for c in under_chars}
        what = "".join(c.c for c in under_chars)[:24] or "çizim"
        events.append(OverflowEvent(f"Maskelenmiş içerik '{what}'", "Maskelenmiş içerik", ["T6"], {"T6": 0.0}, 0.0,
                                    ST_VERIFY, None, mr,
                                    f"T6 Maskelenmiş içerik: opak beyaz dolgunun altında {len(under_chars)} karakter ve "
                                    f"{len(under_paths)} çizim öğesi var (önceki beyaz kutu düzeltmesinin izi olabilir)",
                                    "Kaynak çizimde maskeyi kaldırıp gerçek değeri düzeltin; maskeli PDF onaya gönderilmemeli",
                                    "R-OV-06", [mr]))
    texts = _text_elements(pa, reg, masked_ids)
    clusters = _clusters(pa, reg, drawings, st["cluster_gap_pt"])
    _name_clusters(clusters, texts)
    reserved = reg.reserved
    all_segs = [s for cl in clusters for s in cl.segs]

    def judge(name, etype, rect, types, amounts, parts, detail_bits):
        if not types:
            return
        info_loss = any(t in types for t in ("T1", "T5"))
        if info_loss:
            sv = sev["bilgi_kaybi"]
        elif any(t in types for t in ("T3", "T4")):
            sv = sev["okunurluk"]
        else:
            sv = sev["cerceve"]
        prim = next(t for t in PRECEDENCE if t in types)
        amount = max(amounts.values()) if amounts else 0.0
        detail = "; ".join(detail_bits)
        events.append(OverflowEvent(name, etype, sorted(types, key=lambda t: PRECEDENCE.index(t)), amounts, amount,
                                    ST_ERROR, sv, rect, detail, _suggestion(types, etype), RULE_BY_TYPE[prim], parts))

    # metin öğeleri
    for t in texts:
        types, amounts, parts, bits = [], {}, [], []
        o1 = _overshoot(t.ink, reg.page)
        if o1 > tol:
            types.append("T1")
            amounts["T1"] = o1 * PT_MM
            parts += _outside_parts(t.ink, reg.page)
            bits.append(f"T1 Sayfa dışı: {o1 * PT_MM:.1f} mm görüntülemede/baskıda kesiliyor")
        if reg.frame:
            o2 = _overshoot(t.ink, reg.frame)
            if o2 > tol:
                types.append("T2")
                amounts["T2"] = o2 * PT_MM
                parts += _outside_parts(t.ink, reg.frame)
                bits.append(f"T2 Çerçeve dışı: çerçeve iç sınırını {o2 * PT_MM:.1f} mm aşıyor")
        if t.kind != "Not":
            for rname, rr in reserved:
                inter = r_inter(t.ink, r_inset(rr, tol))
                if inter and any(r_inter(_ink_box(c), r_inset(rr, tol)) for c in t.chars):
                    d = min(inter[2] - inter[0], inter[3] - inter[1])
                    types.append("T3")
                    amounts["T3"] = max(amounts.get("T3", 0), d * PT_MM)
                    parts.append(inter)
                    bits.append(f"T3 {rname} bölgesine {d * PT_MM:.1f} mm giriyor")
                    break
        # T4: yazı geometri çizgisinin üzerinde
        shrink = []
        for c in t.chars:
            ib = _ink_box(c)
            w, h = ib[2] - ib[0], ib[3] - ib[1]
            shrink.append((ib[0] + 0.15 * w, ib[1] + 0.2 * h, ib[2] - 0.15 * w, ib[3] - 0.2 * h))
        tb_ = None
        for r in shrink:
            tb_ = r_union(tb_, r)
        hit_len = 0.0
        for (a, b), _p in all_segs:
            if not (min(a[0], b[0]) <= tb_[2] and max(a[0], b[0]) >= tb_[0] and min(a[1], b[1]) <= tb_[3] and max(a[1], b[1]) >= tb_[1]):
                continue
            for r in shrink:
                if _seg_rect_hit(a, b, r):
                    hit_len += _seg_len_in_rect(a, b, tb_)
                    break
        if hit_len > tol:
            types.append("T4")
            amounts["T4"] = hit_len * PT_MM
            parts.append(t.ink)
            bits.append(f"T4 Çakışma: yazı geometri çizgisinin üzerinde ({hit_len * PT_MM:.1f} mm kesişim)")
        # T5: metin katmanında olan ama görünmeyen (kırpılmış) karakterler
        missing = []
        for c in t.chars:
            ib = _ink_box(c)
            if not r_contains_pt(reg.page, (ib[0] + ib[2]) / 2, (ib[1] + ib[3]) / 2):
                continue
            if c.c in ".,:;'-_°" or (ib[2] - ib[0]) < 0.4:
                continue
            if pa.ink_ratio(ib, dpi=200, thresh=200) < 0.02:
                missing.append(ib)
        if missing:
            hidden = sum(r[2] - r[0] for r in missing)
            types.append("T5")
            amounts["T5"] = hidden * PT_MM
            mr = None
            for r in missing:
                mr = r_union(mr, r)
            parts.append(mr)
            bits.append(f"T5 Kırpılmış öğe: {len(missing)} karakter görünmüyor (~{hidden * PT_MM:.1f} mm)")
        judge(t.name, t.kind, t.ink, types, amounts, parts, bits)

    # metin–metin çakışması
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            inter = r_inter(a.ink, b.ink)
            if not inter:
                continue
            hit = False
            for ca in a.chars:
                ia = _ink_box(ca)
                for cb in b.chars:
                    ib = _ink_box(cb)
                    x = r_inter(ia, ib)
                    if x and r_area(x) > 0.15 * min(r_area(ia), r_area(ib)):
                        hit = True
                        break
                if hit:
                    break
            if hit and not any(b.name == e.element for e in events):
                judge(b.name, b.kind, b.ink, ["T4"], {"T4": (inter[2] - inter[0]) * PT_MM}, [inter],
                      [f"T4 Çakışma: '{a.name}' ile üst üste"])

    # görünüş kümeleri
    for cl in clusters:
        types, amounts, parts, bits = [], {}, [], []
        o1 = _overshoot(cl.rect, reg.page)
        if o1 > tol:
            types.append("T1")
            amounts["T1"] = o1 * PT_MM
            parts += _outside_parts(cl.rect, reg.page)
            bits.append(f"T1 Sayfa dışı: geometri {o1 * PT_MM:.1f} mm kesiliyor")
        if reg.frame:
            o2 = _overshoot(cl.rect, reg.frame)
            if o2 > tol:
                types.append("T2")
                amounts["T2"] = o2 * PT_MM
                parts += _outside_parts(cl.rect, reg.frame)
                bits.append(f"T2 Çerçeve dışı: çerçeve iç sınırını {o2 * PT_MM:.1f} mm aşıyor")
        for rname, rr in reserved:
            inner = r_inset(rr, tol)
            if not r_inter(cl.rect, inner):
                continue
            if any(_seg_rect_hit(a, b, inner) for (a, b), _p in cl.segs):
                inter = r_inter(cl.rect, rr)
                d = min(inter[2] - inter[0], inter[3] - inter[1])
                types.append("T3")
                amounts["T3"] = max(amounts.get("T3", 0), d * PT_MM)
                parts.append(inter)
                bits.append(f"T3 {rname} bölgesine {d * PT_MM:.1f} mm giriyor")
        judge(cl.name, "Görünüş", cl.rect, types, amounts, parts, bits)

    # BOM / NOTLAR antede biniyor
    tb = next((r for n, r in reserved if n == "Antet"), None)
    for n, r in reserved:
        if n in ("BOM", "NOTLAR") and tb:
            inter = r_inter(r, r_inset(tb, tol))
            if inter:
                d = min(inter[2] - inter[0], inter[3] - inter[1])
                judge(n, "Tablo" if n == "BOM" else "Not", r, ["T3"], {"T3": d * PT_MM}, [inter],
                      [f"T3 {n} antede {d * PT_MM:.1f} mm biniyor"])
    events += _position_events(pa, reg, st)
    return reg, events


def _center(r):
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def _span_seqnos(pa: PageAnalysis) -> dict:
    try:
        trace = pa.page.get_texttrace()
    except Exception:  # noqa: BLE001
        return {}
    return {i: sp.get("seqno", 0) for i, sp in enumerate(trace, start=1)}


def _suggestion(types, etype) -> str:
    if "T1" in types:
        s = "CAD'de öğeyi sayfa/kırpma alanı içine alın"
    elif "T5" in types:
        s = "CAD'de kırpma (clip) sınırını kaldırın veya metni görünür alana taşıyın"
    elif "T3" in types:
        s = "CAD'de öğeyi antet/revizyon bloğu/BOM/NOTLAR bölgesinin dışına taşıyın"
    elif "T4" in types:
        s = "CAD'de ölçü yazısını veya notu geometri çizgisinden uzaklaştırın"
    else:
        s = "CAD'de öğeyi çerçeve iç sınırına alın"
    if etype == "Görünüş":
        s += ". Ölçek değişirse antetteki OLCEK ile görünüş ölçeklerini birlikte güncelleyin"
    return s + ". (Kaynak çizim gerekli — uygulama çizim geometrisini değiştirmez.)"


def _position_events(pa: PageAnalysis, reg: PageRegions, st) -> list:
    out = []
    tb = next((r for n, r in reg.reserved if n == "Antet"), None)
    bom = next((r for n, r in reg.reserved if n == "BOM"), None)
    rev = next((r for n, r in reg.reserved if n == "Revizyon bloğu"), None)
    tol = st["tolerance_mm"] / PT_MM
    if bom and tb:
        above = bom[3] <= tb[1] + max(tol, 2.0)
        right = (bom[0] + bom[2]) / 2 >= pa.width / 2
        if not (above and right):
            why = []
            if not above:
                why.append("antedin üstünde değil")
            if not right:
                why.append("sağ alt bölgede değil")
            out.append(OverflowEvent("BOM", "Tablo", ["Konum"], {}, 0.0, ST_ERROR, st["severity"]["konum"], bom,
                                     "Konum (TA100 kriter 29): parça listesi " + " ve ".join(why),
                                     "CAD'de parça listesini antedin hemen üstüne, sağ alta taşıyın. (Kaynak çizim gerekli.)",
                                     "R-PS-01", [bom]))
    if rev:
        cx, cy = _center(rev)
        if not (cx >= pa.width / 2 and cy <= pa.height / 2):
            out.append(OverflowEvent("Revizyon bloğu", "Tablo", ["Konum"], {}, 0.0, ST_ERROR, st["severity"]["konum"],
                                     rev, "Konum (TA100 kriter 33): revizyon bloğu sağ üst köşede değil",
                                     "CAD'de revizyon bloğunu sağ üst köşeye taşıyın. (Kaynak çizim gerekli.)",
                                     "R-PS-02", [rev]))
    return out


# ------------------------------------------------------------------ taranmış sayfa (piksel)

def _raster_entries(bw0, lab, stats, reserved, s, st) -> dict:
    """Taranmış sayfada T3: çizim alanındaki bir bileşenin çizgisi ayrılmış bölgenin içine sürüyor mu?

    Ayrılmış bölgeler silinmiş etiket görüntüsünde bölge sınırına değen bileşenlerden, silinmemiş görüntüde
    sınırdan içeri doğru kesintisiz mürekkep izi sürülür. Bölgenin kendi çizgileri (antet ızgarası) dıştaki
    bileşene bağlanmadığı için sayılmaz. Dönen: {bileşen: [(bölge adı, içeri giriş pt), ...]}.
    """
    H, W = bw0.shape
    min_px = st["raster_t3_min_mm"] / PT_MM * s
    gap = 2
    found: dict = {}

    def trace(r, c, dr, dc, limit):
        last, miss = None, 0
        for _k in range(limit):
            if not (0 <= r < H and 0 <= c < W):
                break
            if bw0[r, c]:
                last, miss = (r, c), 0
            else:
                miss += 1
                if miss > gap:
                    break
            r += dr
            c += dc
        return last

    for name, rr in reserved:
        x0, y0, x1, y1 = (int(round(v * s)) for v in rr)
        sides = (  # (dıştaki yoklama noktaları, iz yönü, giriş miktarı)
            ([(y0 - 3, c) for c in range(x0, x1 + 1)], (1, 0), lambda q: (q[0] + 1) / s - rr[1]),
            ([(y1 + 3, c) for c in range(x0, x1 + 1)], (-1, 0), lambda q: rr[3] - q[0] / s),
            ([(r, x0 - 3) for r in range(y0, y1 + 1)], (0, 1), lambda q: (q[1] + 1) / s - rr[0]),
            ([(r, x1 + 3) for r in range(y0, y1 + 1)], (0, -1), lambda q: rr[2] - q[1] / s),
        )
        for probes, (dr, dc), depth in sides:
            limit = (y1 - y0 if dr else x1 - x0) + 6
            for pr_, pc in probes:
                br, bc = pr_ - dr, pc - dc
                if not (0 <= pr_ < H and 0 <= pc < W and 0 <= br < H and 0 <= bc < W):
                    continue
                i = int(lab[pr_, pc] or lab[br, bc])
                if not i or not (bw0[pr_, pc] or bw0[br, bc]):
                    continue
                if max(stats[i][2], stats[i][3]) < min_px:
                    continue
                q = trace(br, bc, dr, dc, limit)
                if q is None:
                    continue
                pen = depth(q)
                lst = found.setdefault(i, {})
                if pen > lst.get(name, 0.0):
                    lst[name] = pen
    return {i: sorted(v.items(), key=lambda t: -t[1]) for i, v in found.items()}


def _detect_raster(pa: PageAnalysis, reg: PageRegions, st) -> list:
    out = []
    if reg.frame is None:
        return out
    dpi = int(st["raster_dpi"])
    s = dpi / 72.0
    img = pa.render(dpi)
    bw = (img < 128).astype(np.uint8)
    H, W = bw.shape
    fr = reg.frame
    band = max(2, int(round(1.6 * s)))
    fx0, fy0, fx1, fy1 = (int(round(v * s)) for v in fr)
    # çerçeve çizgilerini çıkar
    bw[max(0, fy0 - band):fy0 + band + 1, :] = 0
    bw[max(0, fy1 - band):fy1 + band + 1, :] = 0
    bw[:, max(0, fx0 - band):fx0 + band + 1] = 0
    bw[:, max(0, fx1 - band):fx1 + band + 1] = 0
    bw0 = bw.copy()   # ayrılmış bölgeler silinmeden (T3 izi için)
    for _n, r in reg.reserved:
        x0, y0, x1, y1 = (int(round(v * s)) for v in r)
        bw[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3] = 0
    n, lab, stats, _c = cv2.connectedComponentsWithStats(cv2.dilate(bw, np.ones((3, 3), np.uint8)), connectivity=8)
    entries = _raster_entries(bw0, lab, stats, reg.reserved, s, st)
    max_strip = st["strip_template_max_mm"] / PT_MM
    tol = st["tolerance_mm"] / PT_MM
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 6:
            continue
        r = (x / s, y / s, (x + w) / s, (y + h) / s)
        types, amounts, bits = [], {}, []
        o2 = _raster_t2(r, fr, band, s, tol, max_strip)
        if o2 is not None:
            types.append("T2")
            amounts["T2"] = o2 * PT_MM
            bits.append(f"T2 Çerçeve dışı (taranmış sayfa, piksel analizi): çerçeve iç sınırını {o2 * PT_MM:.1f} mm aşıyor")
        ent = [(nm, pen) for nm, pen in entries.get(i, []) if pen > tol]
        if ent:
            types.insert(0, "T3")
            amounts["T3"] = ent[0][1] * PT_MM
            bits.insert(0, "T3 Ayrılmış bölgeye giriş (taranmış sayfa, piksel analizi): " +
                        ", ".join(f"{nm} bölgesine {pen * PT_MM:.1f} mm giriyor" for nm, pen in ent))
        if not types:
            continue
        amt = amounts[types[0]]
        confident = amt >= st["raster_confident_mm"]
        sev = st["severity"]["okunurluk" if "T3" in types else "cerceve"]
        out.append(OverflowEvent(f"Görüntü öğesi ({int(r[0])},{int(r[1])})", "Görünüş (tarama)", types, amounts, amt,
                                 ST_ERROR if confident else ST_VERIFY, sev if confident else None, r,
                                 "; ".join(bits), _suggestion(types, "Görünüş"), RULE_BY_TYPE[types[0]],
                                 _outside_parts(r, fr) if "T2" in types else []))
    return out


def _raster_t2(r, fr, band, s, tol, max_strip):
    """Taranmış sayfada bir bileşenin çerçeve iç sınırını aşma miktarı (pt); aşmıyorsa None."""
    if r_contains_pt(r_inset(fr, -band / s), *_center(r)) and _overshoot(r, fr) <= band / s + tol:
        return None  # çerçeve içinde
    touches = (r[0] <= fr[2] + (band + 2) / s and r[2] >= fr[2] - band / s) or               (r[2] >= fr[0] - (band + 2) / s and r[0] <= fr[0] + band / s) or               (r[1] <= fr[3] + (band + 2) / s and r[3] >= fr[3] - band / s) or               (r[3] >= fr[1] - (band + 2) / s and r[1] <= fr[1] + band / s)
    thin = min(r[2] - r[0], r[3] - r[1]) <= max_strip
    if not touches and thin:
        return None  # şerit içindeki şablon öğesi (bölge işareti, not)
    o2 = _overshoot(r, fr)
    return o2 if o2 > tol else None

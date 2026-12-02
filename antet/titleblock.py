"""Alt antet, sağ üst revizyon bloğu, BOM, çerçeve harfleri ve tedarikçi bloklarının bulunması."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

import numpy as np

from .model import FieldValue
from .pageanalysis import PageAnalysis, Word, r_union, r_inter, r_area, r_contains_pt, r_inset
from .textnorm import fold

TOKEN_RE = re.compile(r"[A-Z0-9]+")

# alan anahtarı -> (arayüz adı, etiket belirteç dizileri)
FIELD_DEFS: dict[str, tuple[str, list[list[str]]]] = {
    "PARCA_NO": ("PARCA NO / PART NO", [["PARCA", "NO"], ["PART", "NO"], ["PART", "NUMBER"]]),
    "PARCA_ADI": ("PARCA ADI / PART NAME", [["PARCA", "ADI"], ["PART", "NAME"]]),
    "MALZEME": ("MALZEME / MATERIAL", [["MALZEME"], ["MATERIAL"]]),
    "EBATLAR": ("EBATLAR / DIMENSIONS", [["EBATLAR"], ["DIMENSIONS"]]),
    "KAPLAMA": ("BOYA/PAINTING–KAPLAMA COATING", [["KAPLAMA"], ["COATING"], ["BOYA"], ["PAINTING"]]),
    "YUZEY_ALANI": ("YUZEY ALANI / SURF.AREA(m2)", [["YUZEY", "ALANI"], ["SURF", "AREA"]]),
    "AGIRLIK": ("AGIRLIK / WEIGHT", [["AGIRLIK"], ["WEIGHT"]]),
    "TOLERANS": ("TOLERANS/TORK VE KAP.STD.", [["TOLERANS", "TORK"], ["TOLERANS"], ["TOLERANCE"], ["TORK", "VE", "KAP"]]),
    "TARIH": ("TARIH / DATE", [["TARIH"], ["DATE"]]),
    "CIZEN": ("CIZEN / DRAWN", [["CIZEN"], ["DRAWN"]]),
    "KONTROL": ("KONTROL / CHECKED", [["KONTROL"], ["CHECKED"]]),
    "ONAY": ("ONAY / APPROVED", [["ONAY"], ["APPROVED"]]),
    "SAYFA": ("SAYFA / SHEET", [["SAYFA"], ["SHEET"]]),
    "OLCEK": ("OLCEK / SCALE", [["OLCEK"], ["SCALE"]]),
    "BOYUT": ("BOYUT / SIZE", [["BOYUT"], ["SIZE"]]),
    "NOTLAR": ("NOTLAR / NOTES", [["NOTLAR"], ["NOTES"]]),
    "REFERANS": ("REFERANS / REFERENCE", [["REFERANS"], ["REFERENCE"]]),
}
FIELD_ORDER = list(FIELD_DEFS)
MANDATORY = ["PARCA_NO", "PARCA_ADI", "TARIH", "CIZEN", "KONTROL", "ONAY", "SAYFA", "OLCEK", "BOYUT", "TOLERANS"]
LABEL_VOCAB = {t for _, (_, pats) in FIELD_DEFS.items() for p in pats for t in p} | {
    "VE", "STD", "KAP", "M2", "SURF", "AREA", "TORQUE", "TOL", "AND", "COAT", "KG", "E", "K"}
PLACEHOLDERS = {"---", "--", "-", "—", "–", "----", "-----", "— — —", "- - -"}


@dataclass
class LabelHit:
    key: str
    words: list
    rect: tuple
    size: float


def _tokens_of_words(words: list[Word]):
    toks = []
    for wi, w in enumerate(words):
        for t in TOKEN_RE.findall(fold(w.text)):
            toks.append((t, wi))
    return toks


def find_label_hits(pa: PageAnalysis) -> list[LabelHit]:
    hits: list[LabelHit] = []
    for _lid, words in pa.text_lines().items():
        toks = _tokens_of_words(words)
        tnames = [t for t, _ in toks]
        used_tok = set()
        for key, (_name, patterns) in FIELD_DEFS.items():
            for pat in patterns:
                n = len(pat)
                for i in range(len(tnames) - n + 1):
                    if tnames[i:i + n] == pat and not (set(range(i, i + n)) & used_tok):
                        wis = sorted({toks[j][1] for j in range(i, i + n)})
                        # çift dilli etiketin diğer yarısını da etikete kat
                        j = i + n
                        while j < len(tnames) and tnames[j] in LABEL_VOCAB:
                            wis.append(toks[j][1])
                            used_tok.add(j)
                            j += 1
                        k = i - 1
                        while k >= 0 and tnames[k] in LABEL_VOCAB and k not in used_tok:
                            wis.append(toks[k][1])
                            used_tok.add(k)
                            k -= 1
                        used_tok.update(range(i, i + n))
                        lo, hi = min(wis), max(wis)
                        # aradaki ve bitişikteki noktalama kelimeleri ('/', '–') etikete aittir
                        while lo - 1 >= 0 and not TOKEN_RE.findall(fold(words[lo - 1].text)):
                            lo -= 1
                        while hi + 1 < len(words) and not TOKEN_RE.findall(fold(words[hi + 1].text)):
                            hi += 1
                        wis = list(range(lo, hi + 1))
                        ws = [words[x] for x in sorted(set(wis))]
                        rect = None
                        for w in ws:
                            rect = r_union(rect, w.rect)
                        hits.append(LabelHit(key, ws, rect, max(w.size for w in ws)))
    return hits


@dataclass
class TitleBlock:
    found: bool
    rect: Optional[tuple]
    fields: dict
    label_count: int
    logo: bool
    logo_rect: Optional[tuple]
    projection_symbol: bool
    mm_note: bool
    evidence: str


def _cell_ok(pa: PageAnalysis, cell, hit: LabelHit) -> bool:
    if cell is None:
        return False
    w, h = cell[2] - cell[0], cell[3] - cell[1]
    if w > 0.45 * pa.width or h > 0.35 * pa.height:
        return False
    lr = hit.rect
    return lr[0] >= cell[0] - 1 and lr[2] <= cell[2] + 1 and lr[1] >= cell[1] - 1 and lr[3] <= cell[3] + 1


def locate_title_block(pa: PageAnalysis, catalog: dict | None = None) -> TitleBlock:
    hits = find_label_hits(pa)
    if sum(1 for h in hits if h.key in MANDATORY) < 3 and pa.use_ocr:
        # metin katmanı yetersiz: sağ alt çeyrekten başlayarak OCR
        region = (pa.width * 0.35, pa.height * 0.55, pa.width, pa.height)
        pa.run_ocr(region, dpi=250)
        hits = find_label_hits(pa)
        if sum(1 for h in hits if h.key in MANDATORY) < 3:
            pa.run_ocr(None, dpi=200)
            hits = find_label_hits(pa)
    if hits and not any(s.source == "raster" for s in pa.segments):
        vec_count = sum(1 for s in pa.segments if s.source == "vector")
        if vec_count < 8 or pa.scanned:
            pa.ensure_raster_segments()
    cands: dict[str, list] = {}
    for h in hits:
        cx, cy = (h.rect[0] + h.rect[2]) / 2, (h.rect[1] + h.rect[3]) / 2
        cell = pa.enclosing_cell(cx, cy)
        if not _cell_ok(pa, cell, h):
            pa.ensure_raster_segments()
            cell = pa.enclosing_cell(cx, cy)
            if not _cell_ok(pa, cell, h):
                continue
        cands.setdefault(h.key, []).append((h, cell))
    # çapa: PARCA NO adayı, sağ alt köşeye en yakın
    def corner_dist(c):
        return math.hypot(pa.width - c[2], pa.height - c[3])

    anchor = None
    if cands.get("PARCA_NO"):
        anchor = min(cands["PARCA_NO"], key=lambda hc: corner_dist(hc[1]))[1]
    else:
        allc = [hc for v in cands.values() for hc in v]
        if allc:
            anchor = min(allc, key=lambda hc: corner_dist(hc[1]))[1]
    fields: dict[str, FieldValue] = {}
    tb_rect = None
    if anchor is not None:
        acx, acy = (anchor[0] + anchor[2]) / 2, (anchor[1] + anchor[3]) / 2
        limit = 0.55 * math.hypot(pa.width, pa.height)
        for key, lst in cands.items():
            best = min(lst, key=lambda hc: math.hypot((hc[1][0] + hc[1][2]) / 2 - acx, (hc[1][1] + hc[1][3]) / 2 - acy))
            h, cell = best
            d = math.hypot((cell[0] + cell[2]) / 2 - acx, (cell[1] + cell[3]) / 2 - acy)
            if d > limit:
                continue
            fv = FieldValue(key=key, label=FIELD_DEFS[key][0], found=True, cell=cell, label_rect=h.rect)
            fv._label_words = h.words  # type: ignore[attr-defined]
            fields[key] = fv
            tb_rect = r_union(tb_rect, cell)
    # aynı hücreyi paylaşan iki alan: etiketi hücre üstüne yakın olan kalır
    by_cell: dict = {}
    for k, fv in list(fields.items()):
        by_cell.setdefault(tuple(round(v, 1) for v in fv.cell), []).append(k)
    for cell, ks in by_cell.items():
        if len(ks) > 1:
            ks.sort(key=lambda k: fields[k].label_rect[1])
            for k in ks[1:]:
                fields[k].notes_shared = True  # type: ignore[attr-defined]
    for key in FIELD_ORDER:
        if key not in fields:
            fields[key] = FieldValue(key=key, label=FIELD_DEFS[key][0], found=False)
    label_count = sum(1 for k in MANDATORY if fields[k].found)
    found = label_count >= 5
    # OCR gerekecek hücreleri paralel ön-yükle
    jobs = []
    for key, fv in fields.items():
        if not fv.found:
            continue
        lab = {id(x) for x in getattr(fv, "_label_words", [])}
        vis = [w for w in pa.words_in(fv.cell) if w.source == "vector" and w.visible and id(w) not in lab]
        if pa.scanned or not vis:
            ex = [fv.label_rect] + [o.label_rect for o in fields.values()
                                    if o is not fv and o.found and o.label_rect and r_inter(o.label_rect, fv.cell)]
            jobs.append((fv.cell, ex, key))
    if jobs and pa.use_ocr:
        pa.prefetch_ocr(jobs)
    for key, fv in fields.items():
        if fv.found:
            extract_value(pa, fv, fields)
    logo, logo_rect, sym, mm = (False, None, False, False)
    if found and tb_rect:
        logo, logo_rect = _detect_logo(pa, tb_rect, fields, catalog or {})
        sym = _detect_projection_symbol(pa, tb_rect)
        mm = _detect_mm(pa, tb_rect, fields)
    ev = f"{label_count}/{len(MANDATORY)} zorunlu etiket, hücre çizgileriyle doğrulandı" if found else \
        f"{label_count} zorunlu etiket bulundu"
    return TitleBlock(found, tb_rect, fields, label_count, logo, logo_rect, sym, mm, ev)


def _contiguous(a: Word, b: Word) -> bool:
    """Aynı satırdaki iki sözcük arasında hücre boşluğu yok mu (metin kesintisiz mi sürüyor)?"""
    return b.rect[0] - a.rect[2] <= max(2.5, 0.6 * max(a.size, b.size))


def _line_words(pa: PageAnalysis, lid: int) -> list[Word]:
    return sorted((x for x in pa.words if x.line_id == lid and x.source == "vector"), key=lambda x: x.rect[0])


def _next_on_baseline(pa: PageAnalysis, w: Word, skip: set) -> Optional[Word]:
    """Aynı taban çizgisinde w'nin hemen sağından kesintisiz devam eden (üst üste binmeyen) sözcük."""
    cands = [x for x in pa.words if x.source == "vector" and id(x) not in skip and id(x) != id(w)
             and abs(x.cy - w.cy) < 0.35 * max(w.size, 1.0) and x.rect[0] >= w.rect[2] - 0.5 and _contiguous(w, x)]
    return min(cands, key=lambda x: x.rect[0]) if cands else None


def split_overflow(pa: PageAnalysis, cell, words: list[Word]) -> tuple[list[Word], list[Word]]:
    """Hücredeki vektör sözcüklerden, soldaki komşu hücreden sınırı kesintisiz aşarak gelenleri ayırır.

    Bir satır hücrenin sol kenarından önce başlıyorsa (ilk sözcüğü kenarın solunda başlıyorsa) komşudan gelir; o satırın
    kesintisiz zinciri ve aynı taban çizgisinde bitişik devamı bu hücreye ait değildir. Arada hücre boşluğu olan sözcük
    kendi hücresinde kalır. Dönen: (kendi sözcükleri, komşudan taşan sözcükler).
    """
    foreign_ids: set = set()
    for lid in {w.line_id for w in words if w.source == "vector"}:
        line = _line_words(pa, lid)
        if not line or line[0].rect[0] >= cell[0] - 0.5:
            continue                                   # satır bu hücrenin içinde başlıyor
        prev = line[0]
        if cell[0] <= prev.cx <= cell[2]:
            foreign_ids.add(id(prev))
        for x in line[1:]:
            if not _contiguous(prev, x):
                break                                  # zincir koptu: kalan sözcükler kendi hücresinde
            if cell[0] <= x.cx <= cell[2]:
                foreign_ids.add(id(x))
            prev = x
    # aynı taban çizgisinde bitişik devam (ör. ayrı yazılmış parçalar)
    for f in [w for w in words if id(w) in foreign_ids]:
        nxt = _next_on_baseline(pa, f, foreign_ids)
        while nxt is not None and cell[0] <= nxt.cx <= cell[2]:
            foreign_ids.add(id(nxt))
            nxt = _next_on_baseline(pa, nxt, foreign_ids)
    own = [w for w in words if id(w) not in foreign_ids]
    foreign = [w for w in words if id(w) in foreign_ids]
    return own, foreign


def continuation(pa: PageAnalysis, cell, own: list[Word]) -> list[Word]:
    """Kendi metninin hücrenin sağ kenarını kesintisiz aşan devamı (değerin taşan kısmı).

    Önce aynı satırın devamı alınır. Ayrıca kenarı aşan ilk sözcük bu hücrenin içinde başlıyorsa aynı taban
    çizgisindeki bitişik sözcüklerle sürdürülür; yan hücrenin kendi metni (kenardan sonra başlar) alınmaz.
    """
    own_ids = {id(w) for w in own}
    out: list = []
    for lid in {w.line_id for w in own if w.source == "vector"}:
        line = _line_words(pa, lid)
        mine = [i for i, x in enumerate(line) if id(x) in own_ids]
        if not mine:
            continue
        prev = line[mine[-1]]
        for x in line[mine[-1] + 1:]:
            if x.cx <= cell[2] or not _contiguous(prev, x):
                break
            out.append(x)
            prev = x
    taken = own_ids | {id(x) for x in out}
    vec = [w for w in own if w.source == "vector"]
    if vec:
        last = max(vec + out, key=lambda x: x.rect[2])
        nxt = _next_on_baseline(pa, last, taken)
        first = True
        while nxt is not None and nxt.cx > cell[2] and (not first or nxt.rect[0] < cell[2]):
            out.append(nxt)
            taken.add(id(nxt))
            first = False
            nxt = _next_on_baseline(pa, nxt, taken)
    return out


def _value_region(fv: FieldValue) -> tuple:
    c = fv.cell
    lr = fv.label_rect
    # etiket hücrenin üstündeyse değer bölgesi etiketin altı; solundaysa sağı
    if lr[3] - c[1] < (c[3] - c[1]) * 0.6:
        return (c[0] + 0.6, lr[3] + 0.2, c[2] - 0.6, c[3] - 0.6)
    return (lr[2] + 0.5, c[1] + 0.6, c[2] - 0.6, c[3] - 0.6)


def extract_value(pa: PageAnalysis, fv: FieldValue, fields: dict | None = None, manual_rect=None):
    """Hücre değerini metin katmanından ve görüntüden ayrı ayrı okur."""
    cell = manual_rect or fv.cell
    if manual_rect:
        fv.cell = manual_rect
        fv.manual = True
        if fv.label_rect is None or not r_inter(fv.label_rect, manual_rect):
            # elle seçilen hücrenin üst kısmındaki küçük puntolu satır etiket sayılır
            inside = [w for w in pa.words_in(manual_rect) if w.source == "vector"]
            h = manual_rect[3] - manual_rect[1]
            big = max((w.size for w in inside), default=0)
            lw = [w for w in inside if big and w.size <= 0.75 * big and w.cy < manual_rect[1] + 0.4 * h]
            if lw:
                rr = None
                for w in lw:
                    rr = r_union(rr, w.rect)
                fv.label_rect = rr
            else:
                fv.label_rect = (manual_rect[0], manual_rect[1], manual_rect[0], manual_rect[1])
            fv._label_words = lw  # type: ignore[attr-defined]
    label_words = getattr(fv, "_label_words", [])
    label_ids = {id(w) for w in label_words}
    other_label_rects = []
    if fields:
        for k, o in fields.items():
            if o is not fv and o.found and o.label_rect and r_inter(o.label_rect, cell):
                other_label_rects.append(o.label_rect)
    vr = _value_region(fv)
    fv.value_rect = vr
    inner = r_inset(cell, 0.4)
    ws = [w for w in pa.words_in(inner) if id(w) not in label_ids
          and not any(r_contains_pt(lr, w.cx, w.cy) for lr in other_label_rects)
          and (w.source == "vector" or not _is_label_word(w))]
    # komşudan taşan sözcükler bu alana ait değil; bu alanın taşan devamı ise bu alana aittir
    own_vec, foreign = split_overflow(pa, cell, [w for w in ws if w.source == "vector"])
    cont = continuation(pa, cell, own_vec)
    fv._foreign_words = foreign  # type: ignore[attr-defined]
    fv._cont_words = cont  # type: ignore[attr-defined]
    foreign_ids = {id(w) for w in foreign}
    ws = [w for w in ws if id(w) not in foreign_ids] + cont
    vec = [w for w in ws if w.source == "vector"]
    vis = [w for w in vec if w.visible]
    inv = [w for w in vec if not w.visible]
    fv.font_size = max((w.size for w in vis), default=None)
    fv.layer_text = _join(vec) if vec else None
    # görüntü kanıtı: değer bölgesinde mürekkep var mı (çizgiler hariç)
    ink = _value_ink(pa, vr)
    fv.ink_in_value = ink > 0.004
    need_ocr = pa.scanned or (not vis and fv.ink_in_value) or bool(inv)
    if vis and fv.ink_in_value:
        fv.raw = _join(vis)
        fv.method = "metin katmanı + görüntü"
        fv.trailing_faint = _faint_trailing_vector(pa, vis)
        if fv.raw and _covered(pa, vis):
            fv.method = "metin katmanı (görüntüde görünmüyor)"
            fv.state = "unreadable"
            fv.ocr_text = None
            return
    elif need_ocr and pa.use_ocr:
        exclude = [fv.label_rect] + other_label_rects if fv.label_rect else other_label_rects
        txt, conf, boxes = pa.ocr_cell(cell, exclude=exclude, field=fv.key)
        fv.ocr_text = txt
        fv.ocr_conf = conf
        fv.method = "OCR (görüntü)"
        fv.raw = txt.strip()
        if boxes:
            fv.font_size = float(np.median([(b[3] - b[1]) / 0.72 for b in boxes]))
            fv.trailing_faint = _faint_trailing_raster(pa, boxes, vr)
        if not fv.raw and fv.ink_in_value:
            fv.state = "unreadable"
            return
        if fv.raw and conf < 45:
            fv.state = "unreadable"
            return
    elif need_ocr:
        fv.method = "görüntü (OCR yok)"
        fv.state = "unreadable" if fv.ink_in_value else "blank"
        return
    else:
        fv.raw = _join(vis)
        fv.method = "metin katmanı"
    raw = fv.raw.strip()
    if not raw:
        fv.state = "unreadable" if fv.ink_in_value else "blank"
    elif raw in PLACEHOLDERS or re.fullmatch(r"[-—–\s]{2,}", raw):
        fv.state = "placeholder"
    else:
        fv.state = "value"


def _is_label_word(w: Word) -> bool:
    toks = TOKEN_RE.findall(fold(w.text))
    return bool(toks) and all(t in LABEL_VOCAB for t in toks) and w.size < 6


def _join(words: list[Word]) -> str:
    lines: dict[int, list[Word]] = {}
    for w in words:
        lines.setdefault(w.line_id, []).append(w)
    ordered = sorted(lines.values(), key=lambda ws: min(w.rect[1] for w in ws))
    # aynı yükseklikteki farklı satır kimliklerini birleştir
    out_lines: list[list[Word]] = []
    for ws in ordered:
        if out_lines and abs(min(w.cy for w in ws) - min(w.cy for w in out_lines[-1])) < 1.0:
            out_lines[-1].extend(ws)
        else:
            out_lines.append(list(ws))
    return "\n".join(" ".join(w.text for w in sorted(l, key=lambda w: w.rect[0])) for l in out_lines).strip()


def _value_ink(pa: PageAnalysis, vr) -> float:
    if vr[2] <= vr[0] or vr[3] <= vr[1]:
        return 0.0
    img = pa.crop(vr, dpi=200)
    from .pageanalysis import remove_lines
    img = remove_lines(img)
    # kenar piksellerini (hücre çizgisi kalıntısı) at
    if img.shape[0] > 6 and img.shape[1] > 6:
        img = img[2:-2, 2:-2]
    return float((img < 150).mean())


def _covered(pa: PageAnalysis, words: list[Word]) -> bool:
    """Metin katmanında görünür olan kelimelerin görüntüde mürekkebi yoksa True."""
    for w in words:
        if pa.ink_ratio(w.rect, dpi=150, thresh=200) > 0.01:
            return False
    return True


def _faint_trailing_vector(pa: PageAnalysis, words: list[Word]) -> bool:
    last = max(words, key=lambda w: (w.rect[1] // 3, w.rect[2]))
    if not last.chars:
        return False
    ch = last.chars[-1]
    img = pa.crop(ch.rect, dpi=300)
    dark = (img < 120).mean()
    faint = ((img >= 120) & (img < 235)).mean()
    return dark < 0.01 and faint > 0.02


def _faint_trailing_raster(pa: PageAnalysis, boxes, vr) -> bool:
    if not boxes:
        return False
    last = max(boxes, key=lambda b: b[2])
    h = last[3] - last[1]
    region = (last[2] + 0.2, last[1], min(vr[2], last[2] + 1.2 * h), last[3])
    if region[2] - region[0] < 1:
        return False
    img = pa.crop(region, dpi=300)
    dark = (img < 110).mean()
    faint = ((img >= 110) & (img < 238)).mean()
    return faint > 0.03 and dark < 0.02


def _detect_logo(pa: PageAnalysis, tb, fields, catalog) -> tuple[bool, Optional[tuple]]:
    logo_texts = {fold(t) for t in catalog.get("logo_texts", [])}
    region = (tb[0] - 2, tb[1] - 2, tb[2] + 2, tb[3] + 2)
    for w in pa.words_in(region):
        if fold(w.text) in logo_texts and w.size >= 8:
            return True, w.rect
    for xref, r in pa.images:
        if r_inter(r, region) and r_area(r) < 0.5 * r_area(region):
            return True, r
    # etiketsiz ve yoğun mürekkepli hücre
    label_cells = [fv.cell for fv in fields.values() if fv.found]
    seen = set()
    for s in pa.segments:
        pass
    xs = np.linspace(region[0] + 5, region[2] - 5, 24)
    ys = np.linspace(region[1] + 5, region[3] - 5, 8)
    for x in xs:
        for y in ys:
            c = pa.enclosing_cell(float(x), float(y))
            if not c or c in seen:
                continue
            seen.add(c)
            if any(r_inter(c, lc) and r_area(r_inter(c, lc)) > 0.5 * r_area(c) for lc in label_cells):
                continue
            if r_area(c) < 200 or r_area(c) > 0.4 * r_area(region):
                continue
            if pa.ink_ratio(r_inset(c, 1.5)) > 0.06 and not pa.words_in(c):
                return True, c
    return False, None


def _detect_projection_symbol(pa: PageAnalysis, tb) -> bool:
    try:
        paths = pa.page.get_drawings()
    except Exception:  # noqa: BLE001
        paths = []
    n = 0
    for p in paths:
        r = pa.to_display(p["rect"])
        if r_inter(r, tb) and any(it[0] == "c" for it in p.get("items", ())):
            n += 1
    if n >= 1:
        return True
    # raster: daire arama
    import cv2
    img = pa.crop(tb, dpi=150)
    circles = cv2.HoughCircles(cv2.GaussianBlur(img, (3, 3), 0), cv2.HOUGH_GRADIENT, dp=1.2, minDist=8,
                               param1=120, param2=22, minRadius=4, maxRadius=30)
    return circles is not None and len(circles[0]) >= 2


def _detect_mm(pa: PageAnalysis, tb, fields) -> bool:
    value_cells = [fv.cell for k, fv in fields.items() if fv.found and k in ("EBATLAR",)]
    for w in pa.words_in((tb[0] - 2, tb[1] - 2, tb[2] + 2, tb[3] + 2)):
        t = re.sub(r"[^a-zA-Z]", "", w.text)
        if t.lower() == "mm" and not any(r_contains_pt(c, w.cx, w.cy) for c in value_cells):
            return True
    return False


# ------------------------------------------------------------------ diğer bölgeler

def _same_baseline(pa: PageAnalysis, w: Word, dx: float = 320) -> list[Word]:
    return [o for o in pa.words if abs(o.cy - w.cy) < 2.2 and -dx * 0.3 <= o.rect[0] - w.rect[0] <= dx]


def locate_revision_block(pa: PageAnalysis, tb_rect=None) -> tuple[Optional[tuple], list[tuple[str, tuple]]]:
    for w0 in pa.words:
        if not re.fullmatch(r"REV\.?|REVIZYON|REV\.?NO\.?", fold(w0.text)):
            continue
        if w0.rect[1] > pa.height * 0.5 or (tb_rect and r_inter(w0.rect, tb_rect)):
            continue
        row = _same_baseline(pa, w0)
        toks = [fold(o.text) for o in row]
        if not any(t.startswith(("TARIH", "DATE", "ACIKLAMA", "DESCRIPTION", "DEGISIKLIK")) for t in toks):
            continue
        hdr = None
        for o in row:
            hdr = r_union(hdr, o.rect)
        col_x0, col_x1 = w0.rect[0] - 8, w0.rect[2] + 16
        letters = []
        rect = hdr
        for w in pa.words:
            if hdr[3] - 0.5 < w.rect[1] < hdr[3] + 200 and col_x0 <= w.cx <= col_x1:
                t = w.text.strip().upper()
                if re.fullmatch(r"R[A-Z]|[A-Z]", t):
                    letters.append((t, w.rect))
        for t, r in letters:
            for o in pa.words:
                if abs(o.cy - (r[1] + r[3]) / 2) < 2.5 and hdr[0] - 5 <= o.cx <= hdr[2] + 5:
                    rect = r_union(rect, o.rect)
            rect = r_union(rect, r)
        # tablo çizgileriyle genişlet
        cell = pa.enclosing_cell(w0.cx, w0.cy)
        if cell:
            rect = r_union(rect, cell)
        return rect, letters
    return None, []


def locate_bom(pa: PageAnalysis) -> Optional[tuple]:
    for w0 in pa.words:
        if fold(w0.text).strip(".:") not in ("POZ", "ITEM", "POS"):
            continue
        row = _same_baseline(pa, w0, 400)
        toks = {fold(o.text).strip(".:()") for o in row}
        if {"ADET", "QTY", "MIKTAR", "QUANTITY"} & toks:
            r = None
            for o in row:
                r = r_union(r, o.rect)
            return r
    t = " ".join(fold(w.text) for w in pa.words)
    if "PARCA LISTESI" in t or "PARTS LIST" in t or "BILL OF MATERIAL" in t:
        for w in pa.words:
            if fold(w.text) in ("LISTESI", "LIST"):
                return w.rect
    return None


def frame_labels(pa: PageAnalysis) -> list[tuple[str, tuple]]:
    out = []
    m = 28.0
    for w in pa.words:
        t = w.text.strip()
        if re.fullmatch(r"[A-H]|[1-9]|1[0-6]", t):
            r = w.rect
            if r[0] < m or r[1] < m or pa.width - r[2] < m or pa.height - r[3] < m:
                out.append((t, r))
    return out


def supplier_blocks(pa: PageAnalysis, catalog: dict, exclude_cells: list) -> list[tuple[str, tuple]]:
    names = [fold(n) for n in catalog.get("supplier_names", [])]
    out = []
    for w in pa.words:
        f = re.sub(r"[^A-Z0-9]", "", fold(w.text))
        if f and any(f == n or (len(n) >= 5 and f.startswith(n)) for n in names):
            if any(r_contains_pt(c, w.cx, w.cy) for c in exclude_cells):
                continue
            out.append((w.text, (w.rect[0] - 2, w.rect[1] - 2, w.rect[2] + 2, w.rect[3] + 2)))
    return out

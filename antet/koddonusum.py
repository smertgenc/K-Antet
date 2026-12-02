"""Excel ile toplu kod dönüşümü — eşleştirme ve önizleme (ek prompt B.3, B.4).

Eşleştirme, v2 Bölüm 3'te okunan alan değeri (`FieldValue.raw`) üzerinde, yalnız satırın alanında yapılır; sayfa
genelinde bul-değiştir yoktur. Varsayılan tam hücre eşleşmesidir. Kod başka metinle birlikte geçiyorsa yalnız kod
sınırında "Kısmi" eşleşme olur; daha uzun bir kodun içinde geçmek hiçbir zaman eşleşme değildir. Bütün değişiklikler
özgün değerlere göre hesaplanır, bu yüzden takas ve döngüler eşzamanlıdır. PDF'e yazma yalnız `editor` üzerinden.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Optional

from . import kodexcel as kx

PREVIEW_HEADERS = ["Excel Satırı", "PDF Dosya Adı", "Sayfa", "Alan", "Mevcut Değer (ham)", "Yeni Değer", "Eşleşme Türü",
                   "Sığma Tahmini", "Revizyon Notu", "Çıktı Dosya Adı", "İşlem"]
K_EXACT, K_PARTIAL, K_REV, K_OCR, K_MULTI = "Tam", "Kısmi", "Revizyon ekli", "OCR doğrulaması", "Çoklu"
S_OK, S_SETTING, S_VERIFY, S_NOFIT, S_FAIL = "Uygulanabilir", "Ayar gerekli", "Doğrulanması gerekiyor", "Sığmadı", "Yazılamaz"
REV_SUFFIX_RE = re.compile(r"R[A-Z]$")
REV_FIELDS = ("PARCA_NO", "REFERANS")
BOUND_L, BOUND_R = r"(?<![A-Za-z0-9-])", r"(?![A-Za-z0-9-])"


@dataclass
class ConvOptions:
    chain_mode: Optional[str] = None     # tek_adim | sonuna_kadar (seçilmezse zincir satırları uygulanmaz)
    rev_suffix: Optional[str] = None     # tasi | kaldir | excel (varsayılan yok; seçilmezse "Ayar gerekli")
    include_bom: bool = False
    change_type: str = ""                # Kod/isim dönüşümü | Teknik değişiklik
    policy: str = "tam_belge"            # tam_belge (varsayılan) | uygulanabilen
    min_conf: Optional[float] = None     # OCR güven eşiği; None → katalog ocr_error_min_conf
    update_rev_block: bool = False       # sağ üst revizyon bloğu güncellemesi istendi mi (B.5)


@dataclass
class Match:
    excel_rows: list
    doc_key: str
    doc_name: str
    page: int
    field: str
    field_label: str
    location: str
    current: str
    new_value: str
    kind: str
    status: str
    selected: bool
    fit: str = ""
    rev_note: str = ""
    output_name: str = ""
    note: str = ""
    cell: Optional[tuple] = None          # BOM hücresi gibi antet dışı konumlar için hücre dikdörtgeni


@dataclass
class Preview:
    rows: list
    issues: list
    matches: list = field(default_factory=list)
    unmatched_rows: list = field(default_factory=list)
    unmatched_docs: list = field(default_factory=list)
    options: ConvOptions = field(default_factory=ConvOptions)
    docs: dict = field(default_factory=dict)          # doc_key → DocResult


def _in_scope(scope: str, d) -> bool:
    scope = (scope or "").strip()
    if not scope:
        return True
    key = d.doc_key.replace("\\", "/").lower()
    name = (d.name or "").lower()
    for pat in re.split(r"[;,]", scope):
        pat = pat.strip().replace("\\", "/").lower()
        if not pat:
            continue
        if any(ch in pat for ch in "*?["):
            if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(name, pat + ".pdf") or fnmatch.fnmatch(key, pat) or \
                    fnmatch.fnmatch(key, "*/" + pat):
                return True
        elif name in (pat, pat + ".pdf") or key == pat or key.startswith(pat.rstrip("/") + "/") or \
                ("/" + pat.rstrip("/") + "/") in ("/" + key):
            return True
    return False


def _rev_value(new: str, suffix: str, mode: str) -> str:
    if mode == "tasi":
        return new if REV_SUFFIX_RE.search(new) else new + suffix
    if mode == "kaldir":
        return REV_SUFFIX_RE.sub("", new)
    return new


def _rev_note(change_type: str, st: dict | None = None) -> str:
    st = st or kx.DEFAULT_CONV
    if change_type == "Teknik değişiklik":
        return "Teknik değişiklik: parça resminde revizyon gerekir (TA100); revizyon ayrıca seçilmeden yazılmaz"
    if change_type == "Kod/isim dönüşümü":
        if st.get("code_change_requires_revision"):
            return "Kod/isim dönüşümü: ayara göre revizyon gerekir; revizyon ayrıca seçilmeden yazılmaz"
        return "Kod/isim dönüşümü: fiziksel özellik değişmez; revizyon gerekmez (kullanıcı şartı)"
    return "Değişiklik türü seçilmedi"


def build_preview(docs: list, rows: list, options: ConvOptions | None = None, catalog=None) -> Preview:
    from .catalog import load_catalog
    opt = options or ConvOptions()
    cat = catalog or load_catalog()
    st = kx.conv_settings(cat)
    allowed, identity = set(st["fields"]), set(st["identity_fields"])
    min_conf = opt.min_conf if opt.min_conf is not None else float(cat.settings.get("ocr_error_min_conf", 90))
    issues = kx.validate(rows, cat)
    valid = kx.applicable(rows, opt.chain_mode, cat)
    tgt = kx.targets(valid, opt.chain_mode)
    pv = Preview(rows, issues, options=opt, docs={d.doc_key: d for d in docs})
    by_field: dict = {}
    for r in valid:
        if r.field in allowed and r.field not in identity:
            by_field.setdefault(r.field, []).append(r)
    hit_rows: set = set()
    for d in docs:
        doc_hits = []
        for p in d.pages:
            if not getattr(p, "in_scope", True):
                continue
            for fk, fv in (p.fields or {}).items():
                cands = [r for r in by_field.get(fk, []) if _in_scope(r.scope, d)]
                if not cands or not fv.found or fv.state != "value":
                    continue
                m = _match_cell(d, p.page, fk, fv, cands, tgt, opt, min_conf, st)
                if m:
                    doc_hits.append(m)
                    hit_rows.update(m.excel_rows)
        if opt.include_bom and by_field.get("PARCA_NO"):
            doc_hits += _bom_matches(d, [r for r in by_field["PARCA_NO"] if _in_scope(r.scope, d)], tgt, opt, min_conf, st)
            hit_rows.update(i for m in doc_hits for i in m.excel_rows)
        _finish_doc(d, doc_hits, opt)
        pv.matches.extend(doc_hits)
        if not doc_hits:
            pv.unmatched_docs.append(d.doc_key)
    pv.unmatched_rows = [r for r in valid if r.row not in hit_rows]
    return pv


def _match_cell(d, page, fk, fv, cands, tgt, opt, min_conf, st=None) -> Optional[Match]:
    cell = fv.raw or ""
    cs = cell.strip(" ")
    label = fv.label or fk.replace("_", " ")
    low_ocr = "OCR" in (fv.method or "") and (fv.ocr_conf is None or fv.ocr_conf < min_conf)

    def mk(rows, new, kind, status, selected, note=""):
        if low_ocr:
            kind, status, selected = K_OCR, S_VERIFY, False
            note = (note + "; " if note else "") + f"OCR güveni düşük ({fv.ocr_conf if fv.ocr_conf is not None else '?'})"
        rn = _rev_note(opt.change_type or rows[0].change_type, st)
        sug = "; ".join(sorted({r.rev_note.strip() for r in rows if r.rev_note.strip()}))
        if sug:
            rn += f"; Önerilen revizyon açıklaması (yazılmadı): {sug}"
        if opt.update_rev_block:
            rn += ("; Sağ üst revizyon bloğu güncellemesi seçildi: Kaynak çizim gerekli — blok bu sürümde güvenle "
                   "düzenlenemiyor (TA100 kriter 34: eski açıklama kaldırılır, yenisi eklenir)")
        return Match([r.row for r in rows], d.doc_key, d.name, page, fk, label, "Antet", cell, new, kind, status,
                     selected, rev_note=rn, note=note)

    exact = [r for r in cands if kx._key(r.old) == cs]
    if exact:
        r = exact[0]
        note = "Hücredeki baştaki/sondaki boşluk farkı yok sayıldı" if cell != cs else ""
        return mk([r], tgt[(r.field, kx._key(r.old))], K_EXACT, S_OK, True, note)
    if fk in REV_FIELDS:
        for r in cands:
            mm = re.fullmatch(re.escape(kx._key(r.old)) + r"(R[A-Z])", cs)
            if mm:
                new = tgt[(r.field, kx._key(r.old))]
                if not opt.rev_suffix:
                    return mk([r], new, K_REV, S_SETTING, False,
                              f"Revizyon eki {mm.group(1)}: taşıma/kaldırma/Excel değeri ayarı seçilmeli")
                return mk([r], _rev_value(new, mm.group(1), opt.rev_suffix), K_REV, S_OK, True,
                          f"Revizyon eki {mm.group(1)}, ayar: {opt.rev_suffix}")
    parts = [r for r in cands if re.search(BOUND_L + re.escape(kx._key(r.old)) + BOUND_R, cell)]
    if not parts:
        return None
    pats = {kx._key(r.old): tgt[(r.field, kx._key(r.old))] for r in parts}
    rx = re.compile(BOUND_L + "(" + "|".join(re.escape(k) for k in sorted(pats, key=len, reverse=True)) + ")" + BOUND_R)
    new = rx.sub(lambda m_: pats[m_.group(1)], cell)          # tek geçişte eşzamanlı
    kind = K_PARTIAL if len(parts) == 1 else K_MULTI
    return mk(parts, new, kind, S_OK, False, "Kod hücrede başka metinle birlikte geçiyor; ayrıca onaylayın")


def _finish_doc(d, hits: list, opt: ConvOptions) -> None:
    """Çıktı dosya adı: PARCA NO değişince yeni kodla aynı ad (TA100 kriter 2)."""
    pn = [m for m in hits if m.field == "PARCA_NO" and m.status == S_OK]
    name = (pn[0].new_value.strip() + ".pdf") if pn else (d.name or "")
    for m in hits:
        m.output_name = name


def preview_rows(pv: Preview) -> list:
    return [[", ".join(str(x) for x in m.excel_rows), m.doc_key, m.page, m.field_label, m.current, m.new_value, m.kind,
             m.fit or "—", m.rev_note, m.output_name, "Uygula" if m.selected else "Atla"] for m in pv.matches]


class _CellValue:
    """Antet dışı hücre (BOM) için FieldValue benzeri okuma; metin katmanından."""
    method, ocr_conf, label = "metin katmanı", None, "BOM satırı"

    def __init__(self, raw):
        self.raw = raw


def bom_cells(d) -> dict:
    """BOM tablosundaki hücreler {sayfa: [(hücre, metin)]}; hücre sınırı çizilmiş dikdörtgenlerden ya da
    çizgilerden bulunur. Döndürülmüş sayfa ve metin katmanı olmayan sayfa atlanır."""
    import fitz
    from .editor import source_bytes
    out: dict = {}
    try:
        doc = fitz.open(stream=source_bytes(d), filetype="pdf")
    except Exception:  # noqa: BLE001
        return out
    with doc:
        for p in d.pages:
            regs = dict(getattr(p, "regions", None) or [])
            bom = regs.get("BOM") or p.bom
            if not bom or not (0 < p.page <= doc.page_count) or not getattr(p, "in_scope", True):
                continue
            pg = doc[p.page - 1]
            if pg.rotation:
                continue
            br = fitz.Rect(bom) + (-2, -2, 2, 2)
            rects, xs, ys = [], set(), set()
            for dr in pg.get_drawings():
                if not fitz.Rect(dr["rect"]).intersects(br):
                    continue
                for it in dr["items"]:
                    if it[0] == "re":
                        rects.append(fitz.Rect(it[1]))
                    elif it[0] == "l":
                        a, b = it[1], it[2]
                        if abs(a.x - b.x) < 0.5:
                            xs.add(round(a.x, 1))
                        elif abs(a.y - b.y) < 0.5:
                            ys.add(round(a.y, 1))
            cells: dict = {}
            for w in pg.get_text("words", clip=br):
                cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
                inside = [r for r in rects if r.contains(fitz.Point(cx, cy)) and r.width < br.width * 0.95]
                if inside:
                    c = min(inside, key=lambda r: r.width * r.height)
                    key = (round(c.x0, 1), round(c.y0, 1), round(c.x1, 1), round(c.y1, 1))
                else:
                    lx = [x for x in xs if x <= w[0] + 0.5]
                    rx = [x for x in xs if x >= w[2] - 0.5]
                    ty = [y for y in ys if y <= w[1] + 0.5]
                    by = [y for y in ys if y >= w[3] - 0.5]
                    if not (lx and rx and ty and by):
                        continue
                    key = (max(lx), max(ty), min(rx), min(by))
                cells.setdefault(key, []).append(w)
            out[p.page] = [(k, " ".join(x[4] for x in sorted(ws, key=lambda x: (round(x[1]), x[0]))))
                           for k, ws in cells.items()]
    return out


def _bom_matches(d, rows, tgt, opt, min_conf, st) -> list:
    out = []
    for page, cells in bom_cells(d).items():
        for k, (rect, text) in enumerate(cells):
            m = _match_cell(d, page, "PARCA_NO", _CellValue(text), rows, tgt, opt, min_conf, st)
            if m is None:
                continue
            m.field, m.field_label, m.location, m.cell = f"MANUAL:BOM:{page}:{k}", "BOM satırı", "BOM", rect
            m.rev_note = "Parça listesi değişikliği bu montaj resminde revizyon gerektirir (TA100); " + m.rev_note
            out.append(m)
    return out


def _edit(m: Match, d):
    from .editor import Edit
    if m.location != "Antet":
        return Edit(m.doc_key, m.page, m.field, m.field_label, m.cell, None, m.current, m.new_value,
                    f"Kod dönüşümü, {m.location} (Excel satırı {', '.join(str(x) for x in m.excel_rows)})")
    p = next(pp for pp in d.pages if pp.page == m.page)
    fv = p.fields[m.field]
    return Edit(m.doc_key, m.page, m.field, fv.label, fv.cell, fv.label_rect, fv.raw, m.new_value,
                f"Kod dönüşümü (Excel satırı {', '.join(str(x) for x in m.excel_rows)})")


def edits_for(pv: Preview, doc_key: str, docs: list | None = None) -> list:
    """Seçilmiş ve uygulanabilir eşleşmelerden editör düzeltmeleri (yazma editor.write_corrected ile)."""
    d = _find_doc(pv, doc_key, docs)
    return [_edit(m, d) for m in pv.matches if m.doc_key == doc_key and m.selected and m.status == S_OK]


def _find_doc(pv, doc_key, docs):
    if docs:
        return next(d for d in docs if d.doc_key == doc_key)
    return pv.docs[doc_key]


def estimate_fit(pv: Preview, docs: list, catalog=None) -> None:
    """Sığma tahmini: düzeltmeler belgenin bellekteki kopyasına mevcut yazı tipiyle uygulanır (diske yazılmaz).
    Kesin karar yazma sonrası doğrulamadadır."""
    import fitz
    from .editor import apply_in_memory, source_bytes
    for d in docs:
        ms = [m for m in pv.matches if m.doc_key == d.doc_key and m.status in (S_OK, S_NOFIT)]
        if not ms:
            continue
        doc = fitz.open(stream=source_bytes(d), filetype="pdf")
        try:
            outs = apply_in_memory(doc, [_edit(m, d) for m in ms], catalog)
        finally:
            doc.close()
        by_key = {(o.edit.page, o.edit.field_key): o for o in outs}
        for m in ms:
            o = by_key.get((m.page, m.field))
            if o is None:
                m.fit, m.status, m.selected = "Yazılamaz: düzeltme sonucu alınamadı", S_FAIL, False
            elif o.ok:
                m.fit = f"Sığar ({o.fit.size:.1f} pt)" if o.fit else "Sığar"
            elif o.fit is not None and not o.fit.fits:
                m.fit, m.status, m.selected = "Sığmadı – elle karar", S_NOFIT, False
            else:
                m.fit, m.status, m.selected = f"Yazılamaz: {o.message}", S_FAIL, False


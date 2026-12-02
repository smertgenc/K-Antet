"""Denetim iş akışı: envanter → sayfa analizi → kurallar → belge sonucu.

Arayüz, komut satırı ve testler aynı yolu kullanır.
"""
from __future__ import annotations

import hashlib
import re
import statistics
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import pymupdf as fitz

from .catalog import Catalog, load_catalog
from .inventory import Inventory, build_inventory
from .layoutcheck import check_field
from .model import (DocResult, Finding, InventoryItem, PageResult, ST_ERROR, ST_VERIFY, ST_INFO,
                    RES_OK, RES_FAIL, RES_VERIFY, RES_UNREAD, RES_OUT, PT_PART, PT_ASSY, PT_BOUGHT,
                    PT_SUPPLIER_STD, PT_SUPPLIER, PT_COVER, PT_UNKNOWN, PT_STD_UNKNOWN,
                    ED_OK, ED_MANUAL, ED_PROTECTED, ED_SOURCE, SEV_MAJOR, SEV_MINOR, BlankRow)
from .pageanalysis import PageAnalysis, r_inset, r_inter
from .rules import RuleEngine, PageCtx, type_code, stem_of, dedupe
from .scale import analyze_scale
from .textnorm import fold
from .titleblock import (locate_title_block, locate_revision_block, locate_bom, frame_labels,
                         supplier_blocks, extract_value, FIELD_DEFS)

COVER_KW = ("SERTIFIKA", "CERTIFICATE", "KAPAK", "ICINDEKILER", "CONTENTS", "UYGUNLUK BEYANI",
            "DECLARATION", "MUAYENE RAPORU", "PAKET")

Progress = Callable[[dict], None]


@dataclass
class AuditRun:
    docs: list = field(default_factory=list)
    inventory: Optional[Inventory] = None
    catalog_version: str = ""
    references: str = ""
    started: float = 0.0
    finished: float = 0.0
    cancelled: bool = False
    cancelled_at: str = ""
    label: str = "Kaynak"


def _overrides_path():
    from . import config
    return config.user_data_dir() / "bolge_duzeltmeleri.json"


def load_region_overrides(sha256: str) -> dict:
    """Kullanıcının bu belge (SHA-256) için elle düzelttiği çerçeve/bölgeler."""
    import json
    try:
        data = json.loads(_overrides_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {int(k): {kk: tuple(vv) for kk, vv in v.items()} for k, v in data.get(sha256, {}).items()}


def save_region_override(sha256: str, page: int, key: str, rect) -> None:
    import json
    pth = _overrides_path()
    try:
        data = json.loads(pth.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        data = {}
    data.setdefault(sha256, {}).setdefault(str(page), {})[key] = [round(float(v), 2) for v in rect]
    pth.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def open_item(item) -> fitz.Document:
    data = getattr(item, "data", None)
    if data is not None:
        return fitz.open(stream=data, filetype="pdf")
    return fitz.open(item.source_path)


def item_bytes(item) -> bytes:
    if getattr(item, "data", None) is not None:
        return item.data
    with open(item.source_path, "rb") as f:
        return f.read()


class Auditor:
    def __init__(self, catalog: Catalog | None = None, use_ocr: bool = True):
        self.cat = catalog or load_catalog()
        self.engine = RuleEngine(self.cat)
        self.use_ocr = use_ocr

    # ------------------------------------------------------------------
    def audit_inventory(self, inv: Inventory, cancel=lambda: False, progress: Progress | None = None,
                        label: str = "Kaynak") -> AuditRun:
        run = AuditRun(inventory=inv, catalog_version=self.cat.version, references=self.cat.reference_label(),
                       started=time.time(), label=label)
        state = {"discovered": len(inv.items), "pages_known": 0, "pages_total": 0, "pages_inspected": 0,
                 "failed": 0, "pending": len(inv.items), "current": "", "docs_done": 0}
        for item in inv.items:
            if cancel():
                run.cancelled = True
                run.cancelled_at = item.doc_key
                break
            state["current"] = item.doc_key
            if progress:
                progress(dict(state))
            doc = self.audit_item(item, cancel=cancel, progress=progress, state=state)
            run.docs.append(doc)
            state["pending"] -= 1
            state["docs_done"] += 1
            if progress:
                progress(dict(state))
            if doc.status == RES_UNREAD and doc.page_count is None:
                state["failed"] += 1
        run.finished = time.time()
        return run

    def audit_paths(self, paths, reference_hashes=(), output_dirs=(), cancel=lambda: False, progress=None,
                    label="Kaynak") -> AuditRun:
        inv = build_inventory(paths, reference_hashes, output_dirs, cancel)
        return self.audit_inventory(inv, cancel, progress, label)

    # ------------------------------------------------------------------
    def audit_item(self, item: InventoryItem, cancel=lambda: False, progress: Progress | None = None,
                   state: dict | None = None) -> DocResult:
        res = DocResult(doc_key=item.doc_key, name=item.name, source_path=item.source_path, member=item.member,
                        kind=item.kind, data=item.data)
        if item.error:
            res.error = item.error
            res.status = RES_UNREAD
            res.control = "İncelenemedi: " + item.error
            return res
        try:
            raw = item_bytes(item)
            res.sha256 = hashlib.sha256(raw).hexdigest()
            doc = fitz.open(stream=raw, filetype="pdf")
        except Exception as e:  # noqa: BLE001
            res.error = f"PDF açılamadı (bozuk dosya): {str(e)[:120]}"
            res.status = RES_UNREAD
            res.control = "İncelenemedi: bozuk dosya"
            return res
        try:
            if doc.needs_pass:
                res.encrypted = True
                res.error = "Parola korumalı PDF; parola olmadan açılamadı"
                res.status = RES_UNREAD
                res.control = "İncelenemedi: parola gerekli"
                return res
            res.encrypted = bool(doc.is_encrypted) or bool(doc.metadata and doc.metadata.get("encryption"))
            try:
                res.signed = doc.get_sigflags() > 0
            except Exception:  # noqa: BLE001
                res.signed = False
            res.is_portfolio = doc.embfile_count() > 0
            res.region_overrides = load_region_overrides(res.sha256)
            if doc.page_count == 0:
                res.error = "PDF'te okunabilir sayfa yok (bozuk veya onarılamayan dosya)"
                res.status = RES_UNREAD
                res.control = "İncelenemedi: sayfa okunamadı; sayfa sayısı bilinmiyor"
                return res
            res.page_count = doc.page_count
            if getattr(doc, "is_repaired", False):
                res.control = "Dosya onarılarak açıldı"
            if state is not None:
                state["pages_known"] += doc.page_count
                state["pages_total"] += doc.page_count
            ctxs = []
            for pno in range(doc.page_count):
                if cancel():
                    res.error = f"İptal edildi: {pno}/{doc.page_count} sayfa işlendi"
                    break
                pr = PageResult(page=pno + 1)
                pr.seg_count = 0
                pr.tb_flags = {}
                try:
                    ctx = self.analyze_page(res, doc[pno], pr)
                    ctxs.append(ctx)
                    pr.visually_inspected = True
                    if state is not None:
                        state["pages_inspected"] += 1
                except Exception as e:  # noqa: BLE001
                    pr.error = f"Sayfa işlenemedi: {str(e)[:160]}"
                    pr.visually_inspected = False
                    if state is not None:
                        state["failed"] += 1
                res.pages.append(pr)
                if progress and state is not None:
                    state["current"] = f"{item.doc_key} s.{pno + 1}"
                    progress(dict(state))
            self.finish_doc(res, ctxs)
        finally:
            doc.close()
        return res

    # ------------------------------------------------------------------
    def analyze_page(self, res: DocResult, page: fitz.Page, pr: PageResult) -> Optional[PageCtx]:
        pa = PageAnalysis(page, use_ocr=self.use_ocr)
        pa.render()  # piksel analizi her sayfada yapılır
        pr.rotation = page.rotation
        pr.width, pr.height = pa.width, pa.height
        pr.mediabox = tuple(page.mediabox)
        pr.cropbox = tuple(page.cropbox)
        pr.paper = "" if pa.scanned and not pa.paper_size() else pa.paper_size()
        pr.scanned = pa.scanned
        tb = locate_title_block(pa, self.cat.data)
        pr.fields = tb.fields
        pr.title_block = tb.rect if tb.found else None
        pr.revision_block, letters = locate_revision_block(pa, pr.title_block)
        pr.revision_letters = [t for t, _ in letters]
        pr.bom = locate_bom(pa)
        pr.frame_labels = frame_labels(pa)
        value_cells = [fv.cell for k, fv in tb.fields.items() if fv.found and k in ("MALZEME", "PARCA_ADI", "REFERANS")]
        pr.supplier_blocks = supplier_blocks(pa, self.cat.data, value_cells)
        pr.notes.extend(pa.notes)
        part_no = tb.fields["PARCA_NO"].raw.strip() if tb.found and tb.fields["PARCA_NO"].state == "value" else ""
        pr.part_no = part_no
        kind = type_code(part_no) or type_code(stem_of(res.name))
        # sayfa türü
        if tb.found:
            pr.page_type = {"P00": PT_PART, "K00": PT_ASSY, "S00": PT_ASSY, "A00": PT_BOUGHT}.get(kind, PT_STD_UNKNOWN)
            if pr.supplier_blocks:
                pr.page_type = PT_SUPPLIER_STD
            pr.type_evidence = tb.evidence + (f"; parça kodu {kind}" if kind else "; parça kodu türü belirsiz")
            pr.in_scope = True
        else:
            alltext = fold(" ".join(w.text for w in pa.words))
            if any(k in alltext for k in COVER_KW) and len(pa.segments) < 400:
                pr.page_type, pr.in_scope = PT_COVER, False
                pr.type_evidence = "Kapak/sertifika anahtar sözcükleri; teknik çizim antedi yok"
            elif pr.supplier_blocks:
                pr.page_type, pr.in_scope = PT_SUPPLIER, False
                pr.type_evidence = f"Tedarikçi işareti ({pr.supplier_blocks[0][0]}); standart antet yok"
            else:
                pr.page_type, pr.in_scope = PT_UNKNOWN, True
                pr.type_evidence = tb.evidence
        pr.seg_count = len(pa.segments)
        pr.tb_flags = {"logo": tb.logo, "proj": tb.projection_symbol, "mm": tb.mm_note, "logo_rect": tb.logo_rect}
        if pr.in_scope:
            self.run_overflow(res, pa, pr)
        if not tb.found:
            return PageCtx(res.doc_key, res.name, pr, tb.fields, self.cat, kind, tb_found=False)
        excl = [pr.title_block, pr.revision_block, pr.bom] + [r for _, r in pr.frame_labels]
        sc = analyze_scale(pa, excl)
        thick, trect = None, None
        for w in pa.words:
            if pr.title_block and r_inter(w.rect, pr.title_block):
                continue
            m = re.fullmatch(r"[tT]\s*=\s*(\d+(?:[.,]\d+)?)(?:mm)?", w.text)
            if m:
                thick, trect = float(m.group(1).replace(",", ".")), w.rect
                break
        # yerleşim (Tablo 4)
        sizes = [fv.font_size for k, fv in tb.fields.items() if fv.found and fv.font_size and fv.state == "value"
                 and k not in ("NOTLAR",)]
        lctx = {"frame_labels": pr.frame_labels, "supplier_blocks": pr.supplier_blocks, "logo_rect": tb.logo_rect,
                "median_value_size": statistics.median(sizes) if sizes else None}
        for key, fv in tb.fields.items():
            if not fv.found:
                continue
            row = check_field(pa, fv, lctx, self.cat.settings)
            row.page = pr.page
            pr.layout.append(row)
            fv.editability, fv.edit_reason = self.editability(pa, fv, key)
        pr.thickness = (thick, trect)
        ctx = PageCtx(res.doc_key, res.name, pr, tb.fields, self.cat, kind, tb_found=True, scale=sc,
                      logo=tb.logo, proj=tb.projection_symbol, mm=tb.mm_note, revision_letters=letters,
                      revision_rect=pr.revision_block, thickness=thick, thickness_rect=trect, bom=pr.bom,
                      is_supplier=bool(pr.supplier_blocks),
                      raster=pa.scanned or not any(w.source == "vector" and w.visible for w in pa.words))
        return ctx

    def run_overflow(self, res: DocResult, pa: PageAnalysis, pr: PageResult):
        """Çizim alanı taşma denetimi (ek prompt Bölüm A); bölge düzeltmeleri yalnız bu belge için uygulanır."""
        from .overflow import detect
        ov = (getattr(res, "region_overrides", None) or {}).get(pr.page, {})
        try:
            reg, events = detect(pa, pr, self.cat, ov)
        except Exception as e:  # noqa: BLE001
            pr.overflow, pr.overflow_checked = [], False
            pr.overflow_note = f"Taşma denetimi çalışmadı: {str(e)[:120]}"
            return
        pr.frame = reg.frame
        pr.regions = list(reg.reserved)
        pr.overflow = events
        pr.overflow_note = reg.frame_note
        pr.overflow_unsupported = list(getattr(reg, "unsupported", []))
        pr.overflow_checked = True

    def overflow_findings(self, res: DocResult, pr: PageResult) -> list[Finding]:
        out = []
        for ev in pr.overflow:
            out.append(Finding(res.doc_key, pr.page, f"Çizim alanı – {ev.element}",
                               f"{', '.join(ev.types)}" + (f" · {ev.amount_mm:.1f} mm" if ev.amount_mm else ""),
                               ev.detail, ev.suggestion, ev.severity if ev.status == ST_ERROR else None, ev.status,
                               ev.rule_id, self.cat.basis(ev.rule_id), "çizim alanı geometrisi (vektör/piksel)",
                               rect=ev.rect, needed_evidence="Kaynak çizim gerekli" if ev.status == ST_ERROR else
                               "Maskenin altındaki içeriğin kaynak çizimde doğrulanması",
                               root_key=f"{pr.page}:OV:{ev.element}", field_key=f"OV:{ev.element}"))
        return out

    def recheck_overflow(self, res: DocResult, page_no: int, overrides: dict | None = None):
        """Kullanıcının elle düzelttiği çerçeve/bölgelerle sayfayı yeniden denetler."""
        if overrides is not None:
            if getattr(res, "region_overrides", None) is None:
                res.region_overrides = {}
            res.region_overrides.setdefault(page_no, {}).update(overrides)
        doc = self._open_doc(res)
        pa = PageAnalysis(doc[page_no - 1], use_ocr=self.use_ocr)
        pr = res.pages[page_no - 1]
        self.run_overflow(res, pa, pr)
        res.findings = [f for f in res.findings if not (f.page == page_no and f.field_key.startswith("OV:"))]
        res.findings = dedupe(res.findings + self.overflow_findings(res, pr))
        self.decide(res)

    def editability(self, pa: PageAnalysis, fv, key) -> tuple[str, str]:
        if not fv.found or not fv.cell:
            return ED_MANUAL, "Hücre otomatik bulunamadı; çizimde alanı elle seçin"
        if key in ("CIZEN", "KONTROL", "ONAY") and fv.state == "value":
            return ED_PROTECTED, "İlk çizen/kontrol/onay kaydı korunur (TA100, madde 21)"
        if fv.state == "unreadable":
            return ED_MANUAL, "Değer okunamadı; hücreyi elle doğrulayın"
        inner = r_inset(fv.value_rect or fv.cell, 1.5)
        for s in pa.segments:
            if s.source != "vector":
                continue
            if s.horizontal and inner[1] < s.y0 < inner[3] and s.x0 < inner[2] and s.x1 > inner[0] and (min(s.x1, inner[2]) - max(s.x0, inner[0])) > 4:
                return ED_SOURCE, "Hücre içinde çizim geometrisi var; değer güvenle ayrıştırılamıyor"
            if not s.horizontal and inner[0] < s.x0 < inner[2] and s.y0 < inner[3] and s.y1 > inner[1] and (min(s.y1, inner[3]) - max(s.y0, inner[1])) > 4:
                return ED_SOURCE, "Hücre içinde çizim geometrisi var; değer güvenle ayrıştırılamıyor"
        if key == "PARCA_NO":
            return ED_OK, "Kimlik alanı: dosya adı ve revizyon bloğu birlikte değerlendirilmeli"
        return ED_OK, "Hücre ve değer ayrıştırıldı"

    # ------------------------------------------------------------------
    def finish_doc(self, res: DocResult, ctxs: list):
        part_nos = [c.page.part_no for c in ctxs if c and c.tb_found]
        # çizim grupları: ardışık ve aynı parça numaralı sayfalar
        groups: list[list] = []
        for c in ctxs:
            if c and c.tb_found and c.page.part_no and groups and groups[-1][0].page.part_no == c.page.part_no:
                groups[-1].append(c)
            elif c and c.tb_found:
                groups.append([c])
        for g in groups:
            for i, c in enumerate(g, start=1):
                c.group_index, c.group_size = i, len(g)
        findings: list[Finding] = []
        for c in ctxs:
            if c is None:
                continue
            c.doc_part_nos = part_nos
            pr = c.page
            if c.tb_found:
                findings += self.engine.run(c)
                findings += self.layout_findings(res, c)
                findings += self.overflow_findings(res, pr)
                if not pr.blanks or all(b.status == "Şablonda alan yok" for b in pr.blanks):
                    pr.blanks.append(BlankRow(pr.page, "—", "Boş alan yok"))
            else:
                findings += self.overflow_findings(res, pr)
                if pr.page_type == PT_UNKNOWN:
                    if type_code(stem_of(res.name)) and getattr(pr, "seg_count", 0) > 30:
                        findings.append(Finding(res.doc_key, pr.page, "Alt antet", "(bulunamadı)",
                                                "Standart antet beklenen çizimde antet bulunamadı",
                                                "Standart alt anteti ekleyin veya antet bölgesini elle gösterin",
                                                self.cat.severity("R-PT-01"), ST_ERROR, "R-PT-01",
                                                self.cat.basis("R-PT-01"), "bölge arama",
                                                root_key=f"{pr.page}:TB:missing", field_key="TB"))
                    else:
                        findings.append(Finding(res.doc_key, pr.page, "Sayfa türü", "(belirsiz)",
                                                "Sayfa türü belirlenemedi; standart antet bulunamadı",
                                                "Sayfayı inceleyin; gerekirse anteti elle gösterin", None, ST_VERIFY,
                                                "R-PT-02", self.cat.basis("R-PT-02"), "sınıflama",
                                                needed_evidence="Sayfa türü kararı", root_key=f"{pr.page}:type",
                                                field_key="TYPE"))
        res.findings = dedupe(findings)
        self.decide(res)

    def layout_findings(self, res: DocResult, c: PageCtx) -> list[Finding]:
        out = []
        for row in c.page.layout:
            fv = next((f for f in c.fields.values() if f.label == row.field), None)
            for attr, rid, what in (("overflow", "R-LY-01", "Taşma"), ("clipping", "R-LY-02", "Kesilme"),
                                    ("overlap", "R-LY-03", "Çakışma")):
                if getattr(row, attr) == "Var":
                    out.append(Finding(res.doc_key, row.page, row.field, fv.raw if fv else "",
                                       f"{what}: {row.detail}", "Değeri kısaltın/hücreye sığdırın veya kaynak çizimde düzeltin",
                                       self.cat.severity(rid), ST_ERROR, rid, self.cat.basis(rid), "geometri + piksel",
                                       rect=row.rect, raw=fv.raw if fv else "", root_key=f"{row.page}:{row.field}:{rid}",
                                       field_key=fv.key if fv else row.field))
            if row.font == "Küçük":
                out.append(Finding(res.doc_key, row.page, row.field, fv.raw if fv else "",
                                   f"Küçük punto: {row.detail}", "Yazı boyutunu okunabilir seviyeye getirin",
                                   self.cat.severity("R-LY-04"), ST_ERROR, "R-LY-04", self.cat.basis("R-LY-04"),
                                   "ölçü", rect=row.rect, raw=fv.raw if fv else "",
                                   root_key=f"{row.page}:{row.field}:R-LY-04", field_key=fv.key if fv else row.field))
        return out

    def decide(self, res: DocResult):
        n = res.page_count or 0
        inspected = sum(1 for p in res.pages if p.visually_inspected)
        failed = [p for p in res.pages if not p.visually_inspected]
        in_scope = [p for p in res.pages if p.in_scope and p.visually_inspected]
        tb_pages = sum(1 for p in res.pages if p.title_block)
        out_scope = [p for p in res.pages if not p.in_scope]
        errs = len(res.errors)
        ver = len(res.verifications)
        parts = [f"{inspected}/{n} sayfa görsel incelendi", f"{tb_pages} sayfada antet bulundu"]
        if failed or len(res.pages) < n:
            parts.append(f"{len(failed) + (n - len(res.pages))} sayfa incelenemedi")
        if out_scope:
            parts.append(f"{len(out_scope)} sayfa kapsam dışı")
        if ver:
            parts.append(f"{ver} açık doğrulama")
        if res.signed:
            parts.append("imzalı belge (türetilen kopya eski imzayla onaylı sayılmaz)")
        if res.encrypted:
            parts.append("şifreli belge (sahip parolası; düzeltilmiş kopya aynı şifrelemeyle yazılır)")
        res.control = "; ".join(parts)
        if res.error and not res.pages:
            res.status = RES_UNREAD
        elif errs:
            res.status = RES_FAIL
        elif n and inspected == 0:
            res.status = RES_UNREAD
        elif not in_scope and not failed and len(res.pages) == n:
            res.status = RES_OUT
        elif ver or failed or len(res.pages) < n:
            res.status = RES_VERIFY
        else:
            res.status = RES_OK

    # ------------------------------------------------------------------
    def reanalyze_field(self, res: DocResult, page_no: int, key: str, rect) -> list[Finding]:
        """Kullanıcının elle işaretlediği hücreyi yeniden inceler ve sayfa bulgularını yeniler."""
        doc = self._open_doc(res)
        pa = PageAnalysis(doc[page_no - 1], use_ocr=self.use_ocr)
        pr = res.pages[page_no - 1]
        fv = pr.fields[key]
        fv.found = True
        extract_value(pa, fv, pr.fields, manual_rect=tuple(rect))
        fv.editability, fv.edit_reason = self.editability(pa, fv, key)
        if fv.editability == ED_MANUAL and fv.state != "unreadable":
            fv.editability, fv.edit_reason = ED_OK, "Elle seçilen hücre"
        fv.manual = True
        # sayfanın bulgularını yeniden üret
        res.findings = [f for f in res.findings if f.page != page_no]
        pr.blanks = []
        pr.layout = []
        ctx = self._ctx_from_page(res, pa, pr)
        new = []
        if ctx:
            ctx.doc_part_nos = [p.part_no for p in res.pages if p.part_no]
            sizes = [f.font_size for f in pr.fields.values() if f.found and f.font_size]
            lctx = {"frame_labels": pr.frame_labels, "supplier_blocks": pr.supplier_blocks,
                    "logo_rect": getattr(pr, "tb_flags", {}).get("logo_rect"),
                    "median_value_size": statistics.median(sizes) if sizes else None}
            for k, f in pr.fields.items():
                if f.found:
                    row = check_field(pa, f, lctx, self.cat.settings)
                    row.page = page_no
                    pr.layout.append(row)
            new = self.engine.run(ctx) + self.layout_findings(res, ctx)
            if not pr.blanks:
                pr.blanks.append(BlankRow(page_no, "—", "Boş alan yok"))
        res.findings = dedupe(res.findings + new)
        self.decide(res)
        return new

    def add_free_region(self, res: DocResult, page_no: int, rect, label: str = "") -> str:
        """Açıkça seçilen serbest bölgeyi (ör. sağ üst revizyon bloğu hücresi) düzenlenebilir alan olarak ekler."""
        from .model import FieldValue
        doc = self._open_doc(res)
        pa = PageAnalysis(doc[page_no - 1], use_ocr=self.use_ocr)
        pr = res.pages[page_no - 1]
        n = 1 + sum(1 for k in pr.fields if k.startswith("MANUAL:"))
        key = f"MANUAL:{n}"
        fv = FieldValue(key=key, label=label or f"Serbest bölge {n}", found=True)
        extract_value(pa, fv, None, manual_rect=tuple(rect))
        fv.editability, fv.edit_reason = self.editability(pa, fv, key)
        if fv.editability == ED_MANUAL and fv.state != "unreadable":
            fv.editability, fv.edit_reason = ED_OK, "Kullanıcının açıkça seçtiği bölge"
        pr.fields[key] = fv
        return key

    def _open_doc(self, res: DocResult) -> fitz.Document:
        key = res.doc_key
        cached = getattr(self, "_doc_cache", None)
        if cached and cached[0] == key:
            return cached[1]
        if cached:
            cached[1].close()
        doc = fitz.open(stream=res.data, filetype="pdf") if res.data is not None else fitz.open(res.source_path)
        self._doc_cache = (key, doc)
        return doc

    def _ctx_from_page(self, res, pa, pr) -> Optional[PageCtx]:
        if not pr.title_block and not any(f.manual for f in pr.fields.values()):
            return None
        pn = pr.fields["PARCA_NO"]
        pr.part_no = pn.raw.strip() if pn.state == "value" else ""
        kind = type_code(pr.part_no) or type_code(stem_of(res.name))
        excl = [pr.title_block, pr.revision_block, pr.bom]
        letters = locate_revision_block(pa, pr.title_block)[1]
        idx = [p.page for p in res.pages if p.part_no and p.part_no == pr.part_no]
        flags = getattr(pr, "tb_flags", {}) or {}
        th = getattr(pr, "thickness", (None, None)) or (None, None)
        ctx = PageCtx(res.doc_key, res.name, pr, pr.fields, self.cat, kind, tb_found=True,
                      scale=analyze_scale(pa, excl), revision_letters=letters, revision_rect=pr.revision_block,
                      bom=pr.bom, logo=flags.get("logo", True), proj=flags.get("proj", True), mm=flags.get("mm", True),
                      thickness=th[0], thickness_rect=th[1], is_supplier=bool(pr.supplier_blocks))
        ctx.group_index = (idx.index(pr.page) + 1) if pr.page in idx else 1
        ctx.group_size = max(1, len(idx))
        return ctx


def audit_files(paths, catalog=None, use_ocr=True, reference_hashes=(), output_dirs=(), label="Kaynak") -> AuditRun:
    return Auditor(catalog, use_ocr).audit_paths(paths, reference_hashes, output_dirs, label=label)

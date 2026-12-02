"""Antet kural motoru. Her bulgu kural kimliği ve dayanakla üretilir."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Optional

from .catalog import Catalog
from .model import (Finding, FieldValue, BlankRow, PageResult, ST_ERROR, ST_VERIFY, ST_INFO,
                    SEV_KRITIK, SEV_MAJOR, SEV_MINOR, SEVERITIES)
from .scale import ScaleEvidence, parse_scale, scale_label
from .textnorm import fold, fold_compact, tr_upper
from .titleblock import FIELD_DEFS, MANDATORY

REV_SUFFIX = re.compile(r"R([A-Z])$")
# kararı OCR karakter okumasına bağlı olmayan kurallar (boşluk mürekkepten, eksik ek boş alandan anlaşılır)
OCR_ROBUST = {"R-MF-01", "R-MF-02", "R-MF-03", "R-TY-01", "R-ID-02"}
RASTER_TEMPLATE = {"R-TB-02", "R-TB-03", "R-TB-04"}
_CONF = str.maketrans("OIZSBQ$", "01258O5")


def canon(x: str) -> str:
    """OCR'da karışan karakterleri eşleyerek karşılaştırma anahtarı."""
    return x.upper().translate(_CONF).replace("O", "0")
TYPE_RE = re.compile(r"-([PKSA])00-")
GRADE_RE = re.compile(r"\bS\s?(\d{3})\s?([A-Z0-9]{0,3})(?=$|[\s+/,;()-])")
VALID_QUALITY = {"JR", "J0", "J2", "K2", "JRC", "J0C", "J2C", "K2C"}


def stem_of(name: str) -> str:
    return name[:-4] if name.lower().endswith(".pdf") else name


def type_code(s: str) -> Optional[str]:
    m = TYPE_RE.search(s or "")
    return f"{m.group(1)}00" if m else None


@dataclass
class PageCtx:
    doc_key: str
    name: str
    page: PageResult
    fields: dict
    catalog: Catalog
    kind: Optional[str]              # P00 / K00 / S00 / A00 / None
    doc_part_nos: list = field(default_factory=list)
    group_index: int = 1
    group_size: int = 1
    scale: Optional[ScaleEvidence] = None
    tb_found: bool = False
    logo: bool = True
    proj: bool = True
    mm: bool = True
    revision_letters: list = field(default_factory=list)
    revision_rect: Optional[tuple] = None
    thickness: Optional[float] = None
    thickness_rect: Optional[tuple] = None
    bom: Optional[tuple] = None
    is_supplier: bool = False
    raster: bool = False


class RuleEngine:
    def __init__(self, catalog: Catalog):
        self.cat = catalog

    # -------------------------------------------------------------- yardımcılar
    def _f(self, ctx: PageCtx, fv: Optional[FieldValue], rid: str, error: str, suggestion: str = "",
           status: str = ST_ERROR, severity: Optional[str] = None, field_name: str = "", current: str | None = None,
           needed: str = "", rect=None, root: str = "") -> Finding:
        sev = severity if severity is not None else (self.cat.severity(rid) if status == ST_ERROR else None)
        if status == ST_ERROR and sev not in SEVERITIES:
            sev = SEV_MINOR
        needed_extra = ""
        min_conf = float(self.cat.settings.get("ocr_error_min_conf", 90))
        if (status == ST_ERROR and fv is not None and fv.method.startswith("OCR") and rid not in OCR_ROBUST
                and (fv.ocr_conf or 0) < min_conf):
            status = ST_VERIFY
            needed_extra = (f"Değer görüntüden okundu (OCR güveni %{(fv.ocr_conf or 0):.0f}); düşük güvenli OCR "
                            "kesin hata üretmez — yakın planda doğrulayın")
            error = error + " [OCR — doğrulanmalı]"
        if status == ST_ERROR and fv is None and ctx.raster and rid in RASTER_TEMPLATE:
            status = ST_VERIFY
            needed_extra = "Taranmış/çizgiye dönüştürülmüş sayfada şablon öğesi görüntüden kesin ayırt edilemedi"
        name = field_name or (fv.label if fv else "")
        cur = current if current is not None else (_show(fv) if fv else "")
        return Finding(doc_key=ctx.doc_key, page=ctx.page.page, field=name, current=cur, error=error,
                       suggestion=suggestion, severity=sev if status == ST_ERROR else None, status=status,
                       rule_id=rid, basis=self.cat.basis(rid), method=(fv.method if fv else "geometri"),
                       rect=rect or (fv.cell if fv else None), raw=(fv.raw if fv else ""),
                       layer_text=(fv.layer_text if fv else None), ocr_text=(fv.ocr_text if fv else None),
                       needed_evidence=(needed + ("; " if needed and needed_extra else "") + needed_extra), root_key=root or f"{ctx.page.page}:{fv.key if fv else name}:{rid}",
                       field_key=fv.key if fv else name)

    # -------------------------------------------------------------- ana giriş
    def run(self, ctx: PageCtx) -> list[Finding]:
        out: list[Finding] = []
        if not ctx.tb_found:
            return out
        F = ctx.fields
        out += self.identity(ctx)
        out += self.mandatory(ctx)
        out += self.material(ctx, F["MALZEME"])
        out += self.dimensions(ctx, F["EBATLAR"])
        out += self.coating(ctx, F["KAPLAMA"])
        out += self.notes(ctx, F["NOTLAR"], F["TOLERANS"])
        out += self.tolerance(ctx, F["TOLERANS"])
        out += self.date(ctx, F["TARIH"])
        out += self.scale_rules(ctx, F["OLCEK"])
        out += self.sheet(ctx, F["SAYFA"])
        out += self.size(ctx, F["BOYUT"])
        out += self.spelling(ctx, F["PARCA_ADI"])
        out += self.template(ctx)
        out += self.bom_rule(ctx)
        return dedupe(out)

    # -------------------------------------------------------------- kimlik
    def identity(self, ctx: PageCtx) -> list[Finding]:
        fv = ctx.fields["PARCA_NO"]
        out = []
        if fv.state != "value":
            return out
        stem = stem_of(ctx.name)
        pn = fv.raw.strip()
        multi = len({p for p in ctx.doc_part_nos if p}) > 1
        ocr_based = fv.method.startswith("OCR")
        if pn != stem:
            st, rs = REV_SUFFIX.search(stem), REV_SUFFIX.search(pn)
            if multi:
                out.append(self._f(ctx, fv, "R-ID-04",
                                   f"Birleşik belgede bu sayfanın parça numarası dosya adından farklı ('{stem}'); "
                                   "iç belge sınırı güvenilir değil", "Sayfanın ait olduğu parça kodunu doğrulayın",
                                   status=ST_VERIFY, needed="Belge sınırı/parça listesi veya ayrı PDF"))
            elif ocr_based and canon(pn) == canon(stem):
                out.append(self._f(ctx, fv, "R-SP-02",
                                   f"Görüntüden okunan '{pn}' dosya adı '{stem}' ile yalnız benzer karakterlerde (0/O, 1/I, 2/Z, 5/S) ayrışıyor",
                                   stem, status=ST_VERIFY, needed="Yakın plan görüntünün insan tarafından okunması"))
            elif st and (pn == stem[:-2] or (ocr_based and canon(pn) == canon(stem[:-2]))):
                note = "" if pn == stem[:-2] else " (görüntüden okundu; benzer karakterler yakın planda doğrulanmalı)"
                out.append(self._f(ctx, fv, "R-ID-02",
                                   f"Antetteki parça numarasında revizyon eki ('R{st.group(1)}') eksik{note}", stem,
                                   root=f"{ctx.page.page}:PARCA_NO:rev"))
            elif rs and stem == pn[:-2]:
                out.append(self._f(ctx, fv, "R-ID-02",
                                   f"Dosya adında revizyon eki ('R{rs.group(1)}') eksik; antet '{pn}'",
                                   f"Dosya adı: {pn}.pdf", root=f"{ctx.page.page}:PARCA_NO:rev"))
            else:
                out.append(self._f(ctx, fv, "R-ID-01",
                                   f"PARCA NO dosya adıyla aynı değil (dosya adı: '{stem}')",
                                   f"{stem}  (veya dosya adını doğrulayın)"))
        if re.search(r"R[A-Z]{2}$", pn) and re.search(r"\d", pn[-6:-3] if len(pn) > 6 else pn):
            out.append(self._f(ctx, fv, "R-ID-05", "Revizyon eki RZ sonrası biçimde; yeni parça kodu gerekir",
                               "Yeni parça kodu açın (TA100)"))
        # sağ üst revizyon bloğu
        file_rev = REV_SUFFIX.search(stem)
        pn_rev = REV_SUFFIX.search(pn)
        letters = [t for t, _ in ctx.revision_letters]
        if letters:
            latest = max(letters, key=_rev_order)
            latest_l = latest[-1]
            for src, m in (("dosya adı", file_rev), ("antet parça no", pn_rev)):
                if m and m.group(1) != latest_l:
                    out.append(self._f(ctx, None, "R-ID-03",
                                       f"Sağ üst revizyon bloğundaki son revizyon '{latest}', {src} eki 'R{m.group(1)}'",
                                       "Hangi revizyonun geçerli olduğunu doğrulayın; parça kodu, dosya adı ve revizyon kaydı birlikte güncellenmeli",
                                       status=ST_VERIFY, field_name="Revizyon bloğu", current=", ".join(letters),
                                       needed="Revizyon kaydı (ECO/PDM)", rect=ctx.revision_rect,
                                       root=f"{ctx.page.page}:REV:{src}"))
                    break
            if not file_rev and not pn_rev and latest_l != "A":
                out.append(self._f(ctx, None, "R-ID-03",
                                   f"Revizyon bloğunda '{latest}' var ama dosya adında/parça noda revizyon eki yok",
                                   "Revizyon durumunu doğrulayın (revizyonsuz çizime RA eklenmez)",
                                   status=ST_VERIFY, field_name="Revizyon bloğu", current=", ".join(letters),
                                   needed="Revizyon kaydı", rect=ctx.revision_rect))
        elif file_rev and file_rev.group(1) > "A":
            out.append(self._f(ctx, None, "R-ID-03",
                               f"Dosya adı R{file_rev.group(1)} gösteriyor; sağ üst revizyon bloğu bulunamadı",
                               "Revizyon bloğunu elle gösterin veya doğrulayın", status=ST_VERIFY,
                               field_name="Revizyon bloğu", current="(bulunamadı)", needed="Revizyon bloğu"))
        return out

    # -------------------------------------------------------------- zorunlu alanlar
    def mandatory(self, ctx: PageCtx) -> list[Finding]:
        out = []
        for key in MANDATORY:
            fv = ctx.fields[key]
            if not fv.found:
                continue
            if fv.state == "unreadable":
                out.append(self._f(ctx, fv, "R-MF-04", "Hücrede iz var ancak değer güvenle okunamadı",
                                   "Yakın planı inceleyin veya hücreyi elle seçip yeniden okutun",
                                   status=ST_VERIFY, needed="Okunaklı görüntü / insan okuması"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Doğrulanması gerekiyor (okunamadı)"))
                continue
            if fv.state not in ("blank", "placeholder"):
                continue
            if key == "PARCA_NO":
                rid, sev = "R-MF-02", None
            elif key == "BOYUT":
                rid, sev = "R-MF-03", None
            else:
                rid, sev = "R-MF-01", None
            if fv.state == "blank":
                msg, st = "Zorunlu alan boş", "Zorunlu alan boş"
            else:
                msg, st = f"Zorunlu alanda geçersiz yer tutucu ('{fv.raw.strip()}')", "Zorunlu alan boş (geçersiz yer tutucu)"
            sugg = {"BOYUT": ctx.page.paper or "Kâğıt formatı (A0–A4)",
                    "SAYFA": f"{ctx.group_index}/{ctx.group_size}",
                    "PARCA_NO": stem_of(ctx.name)}.get(key, "Değeri doğrulanmış kaynaktan girin")
            if key in ("CIZEN", "KONTROL", "ONAY"):
                sugg = "İlk kayıt yalnız doğrulanmış kaynaktan tamamlanabilir (TA100 madde 21)"
            if key == "TARIH":
                sugg = "GG.AA.YYYY — tasarım onayına gönderilme tarihi (otomatik bugünün tarihi yazılmaz)"
            out.append(self._f(ctx, fv, rid, msg, sugg))
            ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, st))
        return out

    # -------------------------------------------------------------- malzeme
    def material(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        out = []
        if not fv.found:
            return out
        kind = ctx.kind
        if fv.state in ("blank", "placeholder"):
            if kind == "P00":
                out.append(self._f(ctx, fv, "R-TY-01",
                                   "P00 parça resminde MALZEME zorunlu" + (" ('---' yeterli değil)" if fv.state == "placeholder" else ""),
                                   "Standart + kalite kodu (ör. EN 10025-2 S355J2) — gerçek kalite resimden/kayıttan alınmalı"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Zorunlu alan boş" if fv.state == "blank" else "Zorunlu alan boş (geçersiz yer tutucu)"))
            elif kind in ("K00", "S00", "A00"):
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "İzinli boş" if fv.state == "blank" else "İzinli yer tutucu ('---')"))
            else:
                out.append(self._f(ctx, fv, "R-TY-03", "Sayfa türü belirlenemediği için MALZEME boşluğu değerlendirilemedi (P00 kuralı varsayılmadı)",
                                   "Parça türünü doğrulayın", status=ST_VERIFY, needed="Parça kodu (P00/K00/S00/A00)"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Doğrulanması gerekiyor"))
            return out
        if fv.state != "value":
            return out
        val = fv.raw
        f = fold(val)
        sup = [n for n in self.cat.get("supplier_names", []) if re.search(rf"\b{re.escape(fold(n))}\b", f)]
        desc = bool(re.search(r"TEMSIL|\b3D\b|\b3B\b|BKZ\.?|SEE DRAWING|REFERANS", f))
        if sup or desc:
            what = f"üretici adı ({sup[0]})" if sup else "açıklama metni"
            out.append(self._f(ctx, fv, "R-MT-02", f"MALZEME hücresinde gerçek malzeme tanımı yerine {what}",
                               "Gerçek malzeme standardı ve kalitesini yazın; üretici/açıklama ilgili alana"))
            return out
        m = GRADE_RE.search(f)
        if not m and fv.method.startswith("OCR"):
            m = re.search(r"(?:\b|(?<=\s))[S5$]\s?(\d{3})\s?([A-Z0-9]{0,3})(?=$|[\s+/,;()-])", f)
        if m:
            q = m.group(2)
            base = f"S{m.group(1)}"
            if fv.trailing_faint:
                out.append(self._f(ctx, fv, "R-MT-03",
                                   f"'{base}{q}' sonrası silik/okunamayan karakter izi var; kalite kodu kesinleştirilemedi",
                                   "Yakın planı inceleyin; kalite tahminle yazılmaz", status=ST_VERIFY,
                                   needed="Okunaklı kaynak çizim veya insan okuması"))
            elif q in VALID_QUALITY:
                pass
            elif fv.method.startswith("OCR") and re.search(r"[OZI]", q):
                out.append(self._f(ctx, fv, "R-SP-02",
                                   f"Kalite kodu '{q}' görüntüde 0/O, 2/Z veya 1/I karışabilir",
                                   "Yakın planı inceleyin", status=ST_VERIFY, needed="İnsan okuması"))
            elif q in ("", "J", "K"):
                if kind in ("P00", None) or kind:
                    out.append(self._f(ctx, fv, "R-MT-01",
                                       f"Malzeme kalite kodu eksik: '{base}{q}' (ör. TA200: S235JR, S355J2, S355J0)",
                                       "Gerçek kaliteyi doğrulanmış kaynaktan girin (J0/J2 tahmin edilmez)"))
            return out
        if any(fold(k) in f.split() or fold(k) in f for k in self.cat.get("non_metal_keywords", [])):
            if not re.search(r"SHORE|RENK|SERTLIK|YOGUNLUK|\bDIN\b|\bISO\b|\bEN\b|ASTM|\d", f):
                out.append(self._f(ctx, fv, "R-MT-04", "Metal dışı malzeme: özellikler (sertlik, renk, standart) TA100'ye göre doğrulanmalı",
                                   "Malzeme özelliklerini ekleyin", status=ST_VERIFY, needed="Malzeme şartnamesi"))
        return out

    # -------------------------------------------------------------- ebat
    def dimensions(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        out = []
        if not fv.found:
            return out
        kind = ctx.kind
        if fv.state in ("blank", "placeholder"):
            if kind == "P00":
                out.append(self._f(ctx, fv, "R-TY-01",
                                   "P00 parça resminde EBATLAR zorunlu" + (" ('---' yeterli değil)" if fv.state == "placeholder" else " (boş)"),
                                   "Kalınlık x en x boy, ör. 4x270x1068"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Zorunlu alan boş" if fv.state == "blank" else "Zorunlu alan boş (geçersiz yer tutucu)"))
            elif kind in ("K00", "S00", "A00"):
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "İzinli boş" if fv.state == "blank" else "İzinli yer tutucu ('---')"))
            else:
                out.append(self._f(ctx, fv, "R-TY-03", "Sayfa türü belirlenemediği için EBATLAR boşluğu değerlendirilemedi",
                                   "Parça türünü doğrulayın", status=ST_VERIFY, needed="Parça kodu"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Doğrulanması gerekiyor"))
            return out
        if fv.state != "value" or kind != "P00":
            return out
        name = fold(ctx.fields["PARCA_ADI"].raw + " " + ctx.fields["MALZEME"].raw)
        if any(fold(k) in name.split() for k in self.cat.get("non_sheet_keywords", [])):
            return out  # boru/profil: sac ebat şablonu uygulanmaz
        val = fv.raw.strip()
        nums = re.findall(r"\d+(?:[.,]\d+)?", val)
        if len(nums) < 2:
            return out
        fixed = val
        problems = []
        if re.search(r"\s*mm\.?\s*$", fixed, re.I):
            out.append(self._f(ctx, fv, "R-DM-02", "EBATLAR sonunda birim ('mm') olmamalı",
                               re.sub(r"\s*mm\.?\s*$", "", fixed, flags=re.I), root=f"{ctx.page.page}:EBATLAR:mm"))
            fixed = re.sub(r"\s*mm\.?\s*$", "", fixed, flags=re.I)
        if re.search(r"\dX\d|\d\s+X\s+\d|\s+x\s+", fixed):
            sug = re.sub(r"\s*[xX]\s*", "x", fixed)
            what = "büyük 'X'" if "X" in fixed else "ayraç çevresinde boşluk"
            out.append(self._f(ctx, fv, "R-DM-01", f"EBATLAR ayracı küçük 'x' olmalı ({what})", sug,
                               root=f"{ctx.page.page}:EBATLAR:x"))
            fixed = sug
        if ctx.thickness is not None:
            vals = [float(n.replace(",", ".")) for n in nums]
            if abs(vals[0] - ctx.thickness) > 1e-6:
                if any(abs(v - ctx.thickness) < 1e-6 for v in vals):
                    idx = next(i for i, v in enumerate(vals) if abs(v - ctx.thickness) < 1e-6)
                    order = [nums[idx]] + [n for i, n in enumerate(nums) if i != idx]
                    out.append(self._f(ctx, fv, "R-DM-03",
                                       f"EBATLAR ilk değeri kalınlık olmalı (resimde t={ctx.thickness:g})",
                                       "x".join(order), root=f"{ctx.page.page}:EBATLAR:order"))
                else:
                    out.append(self._f(ctx, fv, "R-DM-03",
                                       f"Resimdeki kalınlık t={ctx.thickness:g} EBATLAR değerleri arasında yok",
                                       "Kalınlığı doğrulayın", status=ST_VERIFY, needed="Kesit/ölçü"))
        return out

    # -------------------------------------------------------------- kaplama
    def coating(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        out = []
        if not fv.found:
            return out
        kind = ctx.kind
        if fv.state in ("blank", "placeholder"):
            if kind in ("K00", "S00", "A00"):
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "İzinli boş" if fv.state == "blank" else "İzinli yer tutucu ('---')"))
            else:
                out.append(self._f(ctx, fv, "R-CT-01",
                                   "Boya/kaplama boş: kaplama gerekip gerekmediği PDF'den belirlenemiyor (KRİTİK değildir)",
                                   "Kaplama gerekiyorsa TA200 kodu ve açıklaması; boş hücreye otomatik kod yazılmaz",
                                   status=ST_VERIFY, needed="Ürün/kaplama şartı"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, fv.label, "Doğrulanması gerekiyor"))
            return out
        if fv.state != "value" or kind not in ("P00", None):
            return out
        val = fv.raw
        codes = re.findall(r"\bYK\s?(\d{2,3})\b", fold(val))
        table = self.cat.coating_codes()
        legacy = self.cat.get("coating_legacy_examples", {})
        if not codes:
            out.append(self._f(ctx, fv, "R-CT-02", "Kaplama hücresinde TA200 kodu bulunamadı",
                               "TA200 tablosundaki kod + açıklama", status=ST_VERIFY, needed="Kaplama şartı"))
            return out
        for c in codes:
            code = "YK" + c
            if code in table:
                rest = re.sub(r"\bYK\s?\d{2,3}\b", "", fold(val)).strip(" -–:/")
                if len(rest) < 3:
                    out.append(self._f(ctx, fv, "R-CT-02", f"{code} için açıklama yok (kod ve açıklama birlikte yazılmalı)",
                                       f"{code} - {table[code].split('(')[0].strip()}", severity=SEV_MINOR))
            elif code in legacy:
                out.append(self._f(ctx, fv, "R-CT-03",
                                   f"'{code}' gösterimi TA100 örneğinde var, TA200 tablosunda yok "
                                   "(sıcak daldırma galvaniz: YK01/YK02; YK04 başka kaplama)",
                                   "TA200'ten doğru kodu seçin; baştaki sıfır silinerek eşitleme yapılmaz",
                                   status=ST_VERIFY, needed="Kaplama şartı ve TA200 tablosu"))
            else:
                complete = len(table) >= 10
                out.append(self._f(ctx, fv, "R-CT-02", f"'{code}' TA200 tablosunda yok",
                                   "TA200 tablosundaki geçerli kodu kullanın",
                                   status=ST_ERROR if complete else ST_VERIFY))
        return out

    # -------------------------------------------------------------- notlar ve tolerans
    def notes(self, ctx: PageCtx, fv: FieldValue, tol: FieldValue) -> list[Finding]:
        out = []
        if not fv.found:
            return out
        if fv.state == "unreadable":
            return out  # mandatory değil; okunamadı bilgisi
        text = fold_compact(fv.raw)
        expected = self.cat.get("notes_lines", [])
        for i, line in enumerate(expected, start=1):
            exp = fold_compact(line)
            score = _coverage(exp, text)
            rid = "R-NT-01" if i == 1 else "R-NT-02"
            if score >= 0.97:
                continue
            if score >= 0.80:
                out.append(self._f(ctx, fv, "R-NT-03", f"NOTLAR {i}. satırında yazım/karakter farkı (benzerlik %{score * 100:.0f})",
                                   line, root=f"{ctx.page.page}:NOTLAR:{i}"))
            else:
                extra = ""
                if i == 2 and "TA200" in fold_compact(tol.raw if tol.found else ""):
                    extra = " (TA200 komşu tolerans hücresinde geçiyor; NOTLAR satırının yerini tutmaz)"
                out.append(self._f(ctx, fv, rid, f"NOTLAR {i}. satırı eksik{extra}", line,
                                   root=f"{ctx.page.page}:NOTLAR:{i}"))
        return out

    def tolerance(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        if not fv.found or fv.state != "value":
            return []
        t = fold_compact(fv.raw)
        if "TA200" in t:
            return []
        if fv.method.startswith("OCR") and re.search(r"TA[O0][1I]{2}", t):
            return [self._f(ctx, fv, "R-SP-02", "TA200 atfı görüntüde belirsiz (0/O, 1/I)", "TA200",
                            status=ST_VERIFY, needed="İnsan okuması")]
        return [self._f(ctx, fv, "R-TL-01", "Tolerans/tork/kaplama standardı kutusunda TA200 atfı yok", "TA200")]

    # -------------------------------------------------------------- tarih
    def date(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        if not fv.found or fv.state != "value":
            return []
        v = fv.raw.strip()
        m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", v)
        if not m:
            return [self._f(ctx, fv, "R-DT-01", "TARIH GG.AA.YYYY biçiminde değil", "GG.AA.YYYY")]
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        fixed = f"{d:02d}.{mo:02d}.{y:04d}"
        try:
            dt.date(y, mo, d)
        except ValueError:
            return [self._f(ctx, fv, "R-DT-02", f"Takvimde olmayan tarih ({v})", "Geçerli tarihi kayıttan girin")]
        if v != fixed:
            why = "tek haneli gün/ay" if (len(m.group(1)) < 2 or len(m.group(2)) < 2) else "ayraç nokta olmalı"
            return [self._f(ctx, fv, "R-DT-01", f"TARIH biçim hatası ({why})", fixed)]
        return []

    # -------------------------------------------------------------- ölçek
    def scale_rules(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        out = []
        if not fv.found or fv.state != "value":
            return out
        v = fv.raw.strip()
        tb = parse_scale(v)
        if tb is None or not re.fullmatch(r"\d+(?:[.,]\d+)?\s*:\s*\d+(?:[.,]\d+)?", v):
            sug = re.sub(r"\s*/\s*", ":", v) if re.fullmatch(r"\d+\s*/\s*\d+", v) else "1:n veya n:1"
            out.append(self._f(ctx, fv, "R-SC-03", "OLCEK biçimi tanınmadı", sug))
            if tb is None:
                return out
        ev = ctx.scale
        if ev is None:
            return out
        tol = 0.04
        main = ev.main
        if main and main.scale is not None and abs(main.scale - tb) / tb > 0.01:
            corroborated = ev.main_ratio is not None and ev.main_ratio_n >= 1 and abs(ev.main_ratio - main.scale) / main.scale < tol
            contradicts = ev.main_ratio is not None and abs(ev.main_ratio - tb) / tb < tol
            if corroborated:
                out.append(self._f(ctx, fv, "R-SC-01",
                                   f"Antet ölçeği {v}, ana görünüş '{main.text}' {scale_label(main.scale)}; "
                                   f"ölçü/çizgi oranı da {scale_label(ev.main_ratio)} gösteriyor",
                                   scale_label(main.scale), rect=fv.cell))
            else:
                why = "çizgi oranı antedi destekliyor" if contradicts else "ikinci kanıt yok"
                out.append(self._f(ctx, fv, "R-SC-02",
                                   f"Ana görünüş başlığı {scale_label(main.scale)}, antet {v} ({why})",
                                   "Ana görünüş ile antet ölçeğini doğrulayın", status=ST_VERIFY,
                                   needed="Ölçülü ana görünüş"))
        elif main and main.scale is None and ev.main_ratio is not None and ev.main_ratio_n >= 2:
            if abs(ev.main_ratio - tb) / tb > 0.08:
                out.append(self._f(ctx, fv, "R-SC-02",
                                   f"Ana görünüş ölçü/çizgi oranı ≈{scale_label(ev.main_ratio)}, antet {v}; görünüşte ölçek yazmıyor",
                                   "Ana görünüş ölçeğini doğrulayın", status=ST_VERIFY,
                                   needed="Görünüş ölçeği ifadesi (piksel ölçümü tek başına yeterli değil)"))
        return out

    # -------------------------------------------------------------- sayfa ve boyut
    def sheet(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        if not fv.found or fv.state != "value":
            return []
        m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", fv.raw)
        exp = f"{ctx.group_index}/{ctx.group_size}"
        if not m:
            return [self._f(ctx, fv, "R-PG-01", "SAYFA biçimi 'sıra/toplam' değil", exp, severity=SEV_MINOR)]
        i, n = int(m.group(1)), int(m.group(2))
        if (i, n) != (ctx.group_index, ctx.group_size):
            return [self._f(ctx, fv, "R-PG-01",
                            f"SAYFA {i}/{n}, ancak bu çizim belgede {ctx.group_size} sayfa ve bu sayfa {ctx.group_index}. sırada", exp)]
        return []

    def size(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        if not fv.found or fv.state != "value":
            return []
        v = fold(fv.raw).replace(" ", "")
        paper = ctx.page.paper
        if not paper:
            if ctx.page.scanned:
                return [self._f(ctx, fv, "R-SZ-01", "Ölçeksiz tarama: kâğıt boyutu sayfa ölçüsünden doğrulanamıyor",
                                "", status=ST_VERIFY, needed="Orijinal kâğıt formatı")]
            return []
        if re.fullmatch(r"A[0-4]", v) and v != paper:
            return [self._f(ctx, fv, "R-SZ-01", f"BOYUT {v}, sayfa ölçüsü {paper}", paper)]
        if not re.fullmatch(r"A[0-4]", v):
            return [self._f(ctx, fv, "R-SZ-01", "BOYUT kâğıt formatı değil (EBATLAR ile karıştırılmış olabilir)", paper)]
        return []

    # -------------------------------------------------------------- yazım
    def spelling(self, ctx: PageCtx, fv: FieldValue) -> list[Finding]:
        if not fv.found or fv.state != "value" or fv.method.startswith("OCR"):
            return []
        out = []
        v = fv.raw
        protected = set(self.cat.get("protected_terms", []))
        if v.count("(") != v.count(")"):
            sug = v + ")" if v.count("(") > v.count(")") else v.replace(")", "", 1)
            out.append(self._f(ctx, fv, "R-SP-01", "Parantez kapanmamış/eşleşmiyor", sug.strip(),
                               root=f"{ctx.page.page}:{fv.key}:paren"))
        if re.search(r"\d\.[A-ZÇĞİÖŞÜ]", v):
            out.append(self._f(ctx, fv, "R-SP-01", "Sıra sayısından sonra boşluk yok",
                               re.sub(r"(\d)\.([A-ZÇĞİÖŞÜ])", r"\1. \2", v), root=f"{ctx.page.page}:{fv.key}:dot"))
        if "  " in v:
            out.append(self._f(ctx, fv, "R-SP-01", "Çift boşluk", re.sub(r" {2,}", " ", v),
                               root=f"{ctx.page.page}:{fv.key}:space"))
        letters = [c for c in v if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
            bad = []
            for w in re.findall(r"[^\s()\[\],;/]+", v):
                core = w.strip(".:-")
                if any(c.islower() for c in core) and core not in protected and not re.fullmatch(r"\d+[a-z]{1,2}", core):
                    bad.append(core)
            if bad:
                sug = v
                for b in bad:
                    sug = sug.replace(b, tr_upper(b))
                out.append(self._f(ctx, fv, "R-SP-01", f"Büyük harf metinde küçük harf: {', '.join(bad)} (Türkçe İ/I ayrımı dahil)",
                                   sug, root=f"{ctx.page.page}:{fv.key}:case"))
        return out

    # -------------------------------------------------------------- şablon
    def template(self, ctx: PageCtx) -> list[Finding]:
        out = []
        for key in MANDATORY + ["MALZEME", "EBATLAR", "NOTLAR"]:
            fv = ctx.fields[key]
            if not fv.found:
                out.append(self._f(ctx, None, "R-TB-05", f"Basılı şablonda '{FIELD_DEFS[key][0]}' alanı bulunamadı",
                                   "Hücreyi elle gösterip yeniden inceleyin", status=ST_VERIFY,
                                   field_name=FIELD_DEFS[key][0], current="(alan yok)", needed="Antet şablonu",
                                   root=f"{ctx.page.page}:{key}:absent"))
                ctx.page.blanks.append(BlankRow(ctx.page.page, FIELD_DEFS[key][0], "Şablonda alan yok"))
        if not ctx.logo:
            out.append(self._f(ctx, None, "R-TB-02", "Antette firma logosu bulunamadı", "Standart antet şablonunu kullanın",
                               field_name="Logo", current="(yok)"))
        if not ctx.proj:
            out.append(self._f(ctx, None, "R-TB-03", "Birinci açı izdüşüm simgesi bulunamadı", "Standart antet şablonundaki simge",
                               field_name="İzdüşüm simgesi", current="(yok)"))
        if not ctx.mm:
            out.append(self._f(ctx, None, "R-TB-04", "Antette 'mm' birim ifadesi bulunamadı", "mm",
                               field_name="Birim (mm)", current="(yok)"))
        return out

    def bom_rule(self, ctx: PageCtx) -> list[Finding]:
        if ctx.kind in ("K00", "S00") and ctx.bom is None:
            return [self._f(ctx, None, "R-BM-01", "Montaj resminde parça listesi (BOM) bulunamadı",
                            "BOM'u elle gösterin veya SAP kaydıyla doğrulayın", status=ST_VERIFY,
                            field_name="Parça listesi (BOM)", current="(bulunamadı)", needed="SAP BOM kaydı")]
        return []


# ------------------------------------------------------------------ yardımcılar

def _show(fv: FieldValue) -> str:
    if not fv.found:
        return "(alan yok)"
    if fv.state == "blank":
        return "(boş)"
    if fv.state == "unreadable":
        return "(okunamadı)"
    return fv.raw


def _rev_order(t: str):
    return (len(t), t)


def _coverage(exp: str, text: str) -> float:
    import difflib
    if not exp:
        return 1.0
    if not text:
        return 0.0
    sm = difflib.SequenceMatcher(None, exp, text, autojunk=False)
    matched = sum(b.size for b in sm.get_matching_blocks() if b.size >= 3)
    return matched / len(exp)


def _ocr_confusable(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    pairs = {frozenset("0O"), frozenset("1I"), frozenset("2Z"), frozenset("5S"), frozenset("8B"), frozenset("İI")}
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return bool(diff) and all(frozenset((x, y)) in pairs for x, y in diff)


def dedupe(findings: list[Finding]) -> list[Finding]:
    """Aynı kök olay bir kez sayılır; en yüksek seviyeli kayıt kalır."""
    order = {SEV_KRITIK: 0, SEV_MAJOR: 1, SEV_MINOR: 2, None: 3}
    best: dict[str, Finding] = {}
    for f in findings:
        k = f.root_key or f"{f.page}:{f.field}:{f.rule_id}:{f.error}"
        cur = best.get(k)
        if cur is None:
            best[k] = f
        else:
            a = (0 if f.status == ST_ERROR else 1, order[f.severity])
            b = (0 if cur.status == ST_ERROR else 1, order[cur.severity])
            if a < b:
                best[k] = f
    return list(best.values())

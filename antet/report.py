"""Dört tablo, sonuç değerlendirmesi ve XLSX / PDF dışa aktarımı."""
from __future__ import annotations

import datetime as dt
import html
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import Catalog, load_catalog
from .model import (ST_ERROR, ST_VERIFY, SEV_KRITIK, SEV_MAJOR, SEV_MINOR, RESULT_GROUPS, RES_OK, RES_FAIL,
                    RES_VERIFY, RES_UNREAD, RES_OUT)

T1_TITLE = "Tablo 1 – Genel Doküman Kontrol Listesi"
T2_TITLE = "Tablo 2 – Tespit Edilen Hatalar"
T3_TITLE = "Tablo 3 – Boş Alan Kontrolü"
T4_TITLE = "Tablo 4 – Sığma ve Görsel Yerleşim Kontrolü"
T1_HEADERS = ["Sıra", "PDF Dosya Adı", "Sayfa Sayısı", "Alt Antet Kontrolü", "Hata Sayısı", "Sonuç"]
T2_HEADERS = ["PDF Dosya Adı", "Sayfa", "Antet Alanı", "Mevcut Durum", "Tespit Edilen Hata", "Önerilen Düzeltme", "Hata Seviyesi"]
T3_HEADERS = ["PDF Dosya Adı", "Sayfa", "Boş Alan", "Durum"]
T4_HEADERS = ["PDF Dosya Adı", "Sayfa", "Alan", "Taşma", "Kesilme", "Çakışma", "Yazı Boyutu", "Sonuç"]
T5_TITLE = "Tablo 5 – Çizim Alanı Taşma Kontrolü"
T5_HEADERS = ["PDF Dosya Adı", "Sayfa", "Öğe", "Öğe Türü", "Taşma Türü", "Taşan Miktar (mm)", "Sonuç", "Hata Seviyesi"]
SHEETS = {"t1": "Tablo 1 – Genel Kontrol", "t2": "Tablo 2 – Hatalar", "t3": "Tablo 3 – Boş Alan",
          "t4": "Tablo 4 – Sığma ve Yerleşim", "t5": "Tablo 5 – Çizim Alanı Taşma", "sum": "Sonuç Değerlendirmesi", "ver": "Doğrulanması Gerekenler",
          "cov": "Kapsam Matrisi"}


@dataclass
class Report:
    label: str
    t1: list = field(default_factory=list)
    t2: list = field(default_factory=list)
    t3: list = field(default_factory=list)
    t4: list = field(default_factory=list)
    t5: list = field(default_factory=list)
    t2_findings: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    verifications: list = field(default_factory=list)
    coverage: list = field(default_factory=list)


def build_report(run, catalog: Catalog | None = None) -> Report:
    cat = catalog or load_catalog()
    rep = Report(label=getattr(run, "label", "Kaynak"))
    docs = run.docs
    for i, d in enumerate(docs, start=1):
        rep.t1.append([i, d.doc_key, d.page_count if d.page_count is not None else "Bilinmiyor",
                       d.control or d.error, len(d.errors), d.status])
        errs = sorted(d.errors, key=lambda f: (f.page, {SEV_KRITIK: 0, SEV_MAJOR: 1, SEV_MINOR: 2}[f.severity], f.field))
        for f in errs:
            rep.t2.append([d.doc_key, f.page, f.field, f.current, f.error, f.suggestion, f.severity])
            rep.t2_findings.append(f)
        for p in d.pages:
            if not p.title_block and not any(fv.manual for fv in p.fields.values()):
                continue
            for b in p.blanks:
                rep.t3.append([d.doc_key, p.page, b.field, b.status])
            for r in p.layout:
                rep.t4.append([d.doc_key, p.page, r.field, r.overflow, r.clipping, r.overlap, r.font, r.result])
        for p in d.pages:
            if not (p.in_scope and p.visually_inspected):
                continue
            if not getattr(p, "overflow_checked", False):
                rep.t5.append([d.doc_key, p.page, "Çizim alanı", "—", "—", "", "Değerlendirilemedi",
                               p.overflow_note or "—"])
                continue
            if p.frame is None:
                rep.t5.append([d.doc_key, p.page, "Çizim çerçevesi", "Çerçeve", "T2", "", "Değerlendirilemedi",
                               p.overflow_note or "Çerçeve bulunamadı"])
            if getattr(p, "overflow_unsupported", None):
                rep.t5.append([d.doc_key, p.page, "Çizim alanı (taranmış sayfa)", "—", ", ".join(p.overflow_unsupported),
                               "", "Değerlendirilemedi", "Piksel analizinde desteklenmiyor"])
            for ev in p.overflow:
                sonuc = "Doğrulanması gerekiyor" if ev.status == ST_VERIFY else "Hatalı"
                amt = f"{ev.amount_mm:.1f}".replace(".", ",") if ev.amount_mm else ""
                rep.t5.append([d.doc_key, p.page, ev.element, ev.element_type, ", ".join(ev.types), amt, sonuc,
                               ev.severity or ("Doğrulanması gerekiyor" if ev.status == ST_VERIFY else "—")])
            if not p.overflow:
                rep.t5.append([d.doc_key, p.page, "—", "—", "—", "", "Taşma yok", "—"])
        for f in d.verifications:
            rep.verifications.append([d.doc_key, f.page, f.field, f.error, f.needed_evidence or f.suggestion, f.rule_id])
    sev = Counter(f.severity for d in docs for f in d.errors)
    groups = Counter(d.status for d in docs)
    rule_counts = Counter(cat.rule(f.rule_id).get("title", f.rule_id) for d in docs for f in d.errors)
    prio = sorted([d for d in docs if d.errors],
                  key=lambda d: (-sum(f.severity == SEV_KRITIK for f in d.errors),
                                 -sum(f.severity == SEV_MAJOR for f in d.errors),
                                 -sum(f.severity == SEV_MINOR for f in d.errors), d.doc_key))
    inv = getattr(run, "inventory", None)
    unknown_pages = sum(1 for d in docs if d.page_count is None)
    rep.summary = {
        "etiket": rep.label,
        "tarih": dt.datetime.now().strftime("%d.%m.%Y %H:%M"),
        "katalog": f"{cat.version} — {cat.reference_label()}",
        "toplam_pdf": len(docs),
        "toplam_sayfa": sum(d.page_count or 0 for d in docs),
        "sayfa_sayisi_bilinmeyen_pdf": unknown_pages,
        "gruplar": {g: groups.get(g, 0) for g in RESULT_GROUPS},
        "toplam_hata": sum(len(d.errors) for d in docs),
        "seviye": {s: sev.get(s, 0) for s in (SEV_KRITIK, SEV_MAJOR, SEV_MINOR)},
        "en_sik": rule_counts.most_common(10),
        "oncelik": [(d.doc_key, sum(f.severity == SEV_KRITIK for f in d.errors), sum(f.severity == SEV_MAJOR for f in d.errors),
                     sum(f.severity == SEV_MINOR for f in d.errors)) for d in prio],
        "hatasiz": [d.doc_key for d in docs if d.status == RES_OK],
        "incelenemeyen": [(d.doc_key, d.error or d.control) for d in docs if d.status == RES_UNREAD],
        "kapsam_disi": [(d.doc_key, "; ".join(sorted({p.type_evidence or p.page_type for p in d.pages if not p.in_scope})))
                        for d in docs if d.status == RES_OUT],
        "kapsam_disi_sayfalar": [(d.doc_key, p.page, p.page_type) for d in docs for p in d.pages if not p.in_scope and d.status != RES_OUT],
        "girdi_sorunlari": list(inv.problems) if inv else [],
        "referans_ayrilan": list(inv.skipped_refs) if inv else [],
        "iptal": getattr(run, "cancelled_at", "") if getattr(run, "cancelled", False) else "",
        "dogrulama_sayisi": len(rep.verifications),
        "harici": cat.get("external_checks", []),
    }
    rep.coverage = cat.coverage_matrix()
    return rep


def check_totals(rep: Report) -> list[str]:
    """Rapor toplamlarının tutarlılığı (testler ve dışa aktarım öncesi)."""
    s = rep.summary
    probs = []
    if sum(s["gruplar"].values()) != s["toplam_pdf"]:
        probs.append("Grup toplamı toplam PDF'e eşit değil")
    if sum(s["seviye"].values()) != s["toplam_hata"]:
        probs.append("Seviye toplamı toplam hataya eşit değil")
    if len(rep.t2) != s["toplam_hata"]:
        probs.append("Tablo 2 satır sayısı toplam hataya eşit değil")
    if len(rep.t1) != s["toplam_pdf"]:
        probs.append("Tablo 1 her PDF'i içermiyor")
    if sum(r[4] for r in rep.t1) != s["toplam_hata"]:
        probs.append("Tablo 1 hata sayıları toplamı tutmuyor")
    return probs


# ------------------------------------------------------------------ XLSX

def export_xlsx(rep: Report, path: str | Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    wb = Workbook()
    wb.remove(wb.active)
    FONT = "Arial"
    bold = Font(name=FONT, bold=True)
    plain = Font(name=FONT)
    head_fill = PatternFill("solid", fgColor="DDE4EE")

    def sheet(name, title, headers, rows, widths):
        ws = wb.create_sheet(name)
        ws.append([title])
        ws["A1"].font = Font(name=FONT, bold=True, size=12)
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=2, column=c)
            cell.font = bold
            cell.fill = head_fill
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        for r in rows:
            ws.append(list(r))
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=3):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                cell.font = plain
        ws.freeze_panes = "A3"
        if rows:
            ws.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{len(rows) + 2}"
        return ws

    sheet(SHEETS["t1"], T1_TITLE, T1_HEADERS, rep.t1, [6, 48, 12, 50, 11, 22])
    sheet(SHEETS["t2"], T2_TITLE, T2_HEADERS, rep.t2, [44, 7, 26, 30, 50, 40, 12])
    sheet(SHEETS["t3"], T3_TITLE, T3_HEADERS, rep.t3, [44, 7, 30, 36])
    sheet(SHEETS["t4"], T4_TITLE, T4_HEADERS, rep.t4, [44, 7, 30, 16, 16, 16, 16, 16])
    sheet(SHEETS["t5"], T5_TITLE, T5_HEADERS, rep.t5, [44, 7, 34, 18, 14, 14, 22, 20])
    ws = wb.create_sheet(SHEETS["sum"])
    for line in summary_lines(rep):
        ws.append(line)
    for row in ws.iter_rows():
        for cell in row:
            cell.font = bold if (cell.column == 1 and not str(cell.value or "").startswith("  ")) else plain
    # Çapraz kontrol: denetim anlık görüntüsündeki toplamlar tablolardan formülle yeniden hesaplanır
    n1, n2 = len(rep.t1) + 2, len(rep.t2) + 2
    t1, t2 = f"'{SHEETS['t1']}'", f"'{SHEETS['t2']}'"
    ws.append([])
    start = ws.max_row + 1
    ws.append(["Çapraz kontrol (formül; Tablo 1 ve 2'den hesaplanır)", ""])
    checks = [("Toplam PDF (Tablo 1 satırı)", f"=COUNTA({t1}!B3:B{max(n1, 3)})"),
              ("Toplam kesin hata (Tablo 1 Hata Sayısı toplamı)", f"=SUM({t1}!E3:E{max(n1, 3)})"),
              ("Tablo 2 satır sayısı", f"=COUNTA({t2}!A3:A{max(n2, 3)})")]
    for sev in (SEV_KRITIK, SEV_MAJOR, SEV_MINOR):
        checks.append((f"  {sev} (Tablo 2)", f'=COUNTIF({t2}!G3:G{max(n2, 3)},"{sev}")'))
    for g in RESULT_GROUPS:
        checks.append((f"  {g} (Tablo 1 Sonuç)", f'=COUNTIF({t1}!F3:F{max(n1, 3)},"{g}")'))
    for label, formula in checks:
        ws.append([label, formula])
        ws.cell(row=ws.max_row, column=2).number_format = "0"
    ws.append(["Not", "Üstteki değerler denetim anındaki sabit sonuçlardır; çapraz kontrol formülleri aynı sayıları vermelidir."])
    ws.cell(row=start, column=1).font = bold
    for r in range(start + 1, ws.max_row + 1):
        for c in (1, 2):
            ws.cell(row=r, column=c).font = plain
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 60
    sheet(SHEETS["ver"], "Doğrulanması gerekiyor (kesin hata sayısına katılmaz)",
          ["PDF Dosya Adı", "Sayfa", "Alan", "Neden", "Gerekli kanıt", "Kural"], rep.verifications, [44, 7, 26, 60, 40, 10])
    sheet(SHEETS["cov"], "TA100 38 kriter kapsam matrisi",
          ["No", "Denetim", "Kurallar", "Harici kayıt", "Not", "Dayanak", "Eşleme kaynağı"],
          [[r["no"], r["check"], ", ".join(r["rules"]), r["external"], r["note"], r["basis"], r["source"]] for r in rep.coverage],
          [5, 26, 30, 36, 40, 32, 30])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def summary_lines(rep: Report) -> list[list]:
    s = rep.summary
    out = [["Sonuç Değerlendirmesi", s["etiket"]], ["Rapor tarihi", s["tarih"]], ["Kural kataloğu / referanslar", s["katalog"]],
           ["Toplam PDF", s["toplam_pdf"]],
           ["Toplam sayfa", f"{s['toplam_sayfa']}" + (f" (+{s['sayfa_sayisi_bilinmeyen_pdf']} PDF'te bilinmiyor)" if s["sayfa_sayisi_bilinmeyen_pdf"] else "")]]
    for g, n in s["gruplar"].items():
        out.append([f"  {g}", n])
    out.append(["Toplam kesin hata", s["toplam_hata"]])
    for k, v in s["seviye"].items():
        out.append([f"  {k}", v])
    out.append(["Açık doğrulama kaydı (hata sayılmaz)", s["dogrulama_sayisi"]])
    out.append(["En sık hata türleri", ""])
    for t, n in s["en_sik"]:
        out.append([f"  {t}", n])
    out.append(["Düzeltme önceliği (KRİTİK, MAJOR, MINOR)", ""])
    for k, a, b, c in s["oncelik"]:
        out.append([f"  {k}", f"{a} / {b} / {c}"])
    out.append(["Hatasız dosyalar (Uygun)", len(s["hatasiz"])])
    for k in s["hatasiz"]:
        out.append([f"  {k}", ""])
    out.append(["İncelenemeyen dosyalar", len(s["incelenemeyen"])])
    for k, why in s["incelenemeyen"]:
        out.append([f"  {k}", why])
    out.append(["Kapsam dışı dosyalar", len(s["kapsam_disi"])])
    for k, why in s["kapsam_disi"]:
        out.append([f"  {k}", why])
    if s["kapsam_disi_sayfalar"]:
        out.append(["Kapsam dışı sayfalar (diğer belgelerde)", ""])
        for k, p, t in s["kapsam_disi_sayfalar"]:
            out.append([f"  {k} s.{p}", t])
    if s["girdi_sorunlari"]:
        out.append(["PDF dışı / okunamayan girdiler", ""])
        for pth, kind, why in s["girdi_sorunlari"]:
            out.append([f"  {pth}", f"{kind}: {why}"])
    if s["referans_ayrilan"]:
        out.append(["Referans olarak ayrılan dosyalar", len(s["referans_ayrilan"])])
    if s["iptal"]:
        out.append(["Tarama iptal edildi", f"kaldığı dosya: {s['iptal']}"])
    out.append(["Kapsam notu", "Antet açısından uygun bulunan PDF, SAP/CAD/LS129 kontrollerinin tamamlandığı anlamına gelmez."])
    for e in s["harici"]:
        out.append([f"  Harici: {e['topic']}", e["record"]])
    return out


# ------------------------------------------------------------------ PDF

def _esc(v) -> str:
    return html.escape("" if v is None else str(v))


def _html_table(headers, rows, sevcol=None):
    h = "<table><tr>" + "".join(f"<th>{_esc(x)}</th>" for x in headers) + "</tr>"
    for r in rows:
        h += "<tr>"
        for i, c in enumerate(r):
            cls = ""
            if sevcol is not None and i == sevcol:
                cls = {"KRİTİK": "k", "MAJOR": "m", "MINOR": "n"}.get(str(c), "")
            h += f"<td class='{cls}'>{_esc(c)}</td>"
        h += "</tr>"
    return h + "</table>"


def _html_to_pdf(body: str, path: Path) -> Path:
    """HTML gövdesinden A4 yatay PDF (gömülü Noto fontları, sayfa numarası)."""
    import pymupdf as fitz
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arch = fitz.Archive()
    arch.add(fitz.Font("notos").buffer, "nr.ttf")
    arch.add(fitz.Font("notosbo").buffer, "nb.ttf")
    css = """
    @font-face {font-family: N; src: url(nr.ttf);}
    @font-face {font-family: N; src: url(nb.ttf); font-weight: bold;}
    body {font-family: N; font-size: 7.5pt;}
    h1 {font-size: 14pt;} h2 {font-size: 11pt; margin-top: 10pt;}
    table {border-collapse: collapse; width: 100%;}
    th, td {border: 0.5pt solid #777; padding: 2pt; vertical-align: top;}
    th {background-color: #dde4ee; font-weight: bold;}
    .k {color: #a00000; font-weight: bold;} .m {color: #a05000;} .n {color: #305070;}
    """
    import io
    story = fitz.Story(html=f"<body>{body}</body>", user_css=css, archive=arch)
    mediabox = fitz.paper_rect("a4-l")
    where = mediabox + (28, 28, -28, -36)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = True
    pno = 0
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
        pno += 1
        if pno > 2000:
            break
    writer.close()
    doc = fitz.open("pdf", buf.getvalue())
    font_buf = fitz.Font("notos").buffer
    for i, p in enumerate(doc, start=1):
        p.insert_font(fontname="nr", fontbuffer=font_buf)
        p.insert_text((mediabox.width - 120, mediabox.height - 16), f"Sayfa {i}/{doc.page_count}", fontname="nr", fontsize=7)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    path.write_bytes(data)
    return path


def export_pdf(rep: Report, path: str | Path) -> Path:
    import pymupdf as fitz
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    table = _html_table

    s = rep.summary
    body = f"<h1>Antet Denetim Raporu — {_esc(rep.label)}</h1><p>{_esc(s['tarih'])} · Katalog {_esc(s['katalog'])}</p>"
    body += "<h2>Sonuç Değerlendirmesi</h2>" + table(["Başlık", "Değer"], summary_lines(rep)[1:])
    body += f"<h2>{T1_TITLE}</h2>" + table(T1_HEADERS, rep.t1)
    body += f"<h2>{T2_TITLE}</h2>" + (table(T2_HEADERS, rep.t2, sevcol=6) if rep.t2 else "<p>Kesin hata yok.</p>")
    body += "<h2>Doğrulanması gerekiyor</h2>" + (table(["PDF Dosya Adı", "Sayfa", "Alan", "Neden", "Gerekli kanıt", "Kural"], rep.verifications)
                                                if rep.verifications else "<p>Açık doğrulama yok.</p>")
    body += f"<h2>{T3_TITLE}</h2>" + table(T3_HEADERS, rep.t3)
    body += f"<h2>{T4_TITLE}</h2>" + table(T4_HEADERS, rep.t4)
    body += f"<h2>{T5_TITLE}</h2>" + table(T5_HEADERS, rep.t5, sevcol=7)
    body += "<h2>TA100 kapsam matrisi</h2>" + table(["No", "Denetim", "Kurallar", "Harici kayıt", "Not"],
                                                         [[r["no"], r["check"], ", ".join(r["rules"]), r["external"], r["note"]] for r in rep.coverage])
    return _html_to_pdf(body, path)



# ------------------------------------------------------------------ kod dönüşümü raporu (ek prompt B.7)
# Ayrı rapordur; denetim sayımlarına (Tablo 1–5) girmez.

T6_TITLE = "Tablo 6 – Kod Dönüşüm Sonuçları"
T6_HEADERS = ["Excel Satırı", "Alan", "Eski Değer", "Yeni Değer", "PDF Dosya Adı", "Sayfa", "Eşleşme Türü", "Mevcut Değer",
              "Yazılan Değer", "Sığma", "Sonuç", "Çıktı Dosya Adı"]
T7_TITLE = "Tablo 7 – Excel Doğrulama ve Eşleşmeyen Satırlar"
T7_HEADERS = ["Excel Satırı", "Alan", "Eski Değer", "Yeni Değer", "Sorun", "Durum"]
T8_TITLE = "Tablo 8 – Nerede Kullanılıyor"
T8_HEADERS = ["Eski Kod", "PDF Dosya Adı", "Sayfa", "Konum", "Değiştirildi mi", "Revizyon Notu"]
CONV_SHEETS = {"sum": "Dönüşüm Özeti", "t6": "Tablo 6 – Kod Dönüşüm Sonuçları", "t7": "Tablo 7 – Excel Doğrulama",
               "t8": "Tablo 8 – Nerede Kullanılıyor"}


def export_conversion_xlsx(cr, path) -> Path:
    import os
    import tempfile
    from openpyxl import Workbook
    from openpyxl.styles import Font
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet(CONV_SHEETS["sum"])
    ws.append(["Kod dönüşümü özeti"])
    ws["A1"].font = Font(bold=True)
    for a, b in cr.lines:
        ws.append([a, "" if b is None else str(b)])
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 90
    for key, title, headers in (("t6", T6_TITLE, T6_HEADERS), ("t7", T7_TITLE, T7_HEADERS), ("t8", T8_TITLE, T8_HEADERS)):
        ws = wb.create_sheet(CONV_SHEETS[key])
        ws.append([title])
        ws["A1"].font = Font(bold=True)
        ws.append(headers)
        for c in ws[2]:
            c.font = Font(bold=True)
        for row in getattr(cr, key):
            ws.append(["" if v is None else v for v in row])
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".gecici_", suffix=".xlsx")
    os.close(fd)
    wb.save(tmp)
    os.replace(tmp, path)
    return path


def export_conversion_pdf(cr, path) -> Path:
    body = "<h1>Kod dönüşümü raporu</h1>" + _html_table(["Özet", "Değer"], cr.lines)
    for key, title, headers in (("t6", T6_TITLE, T6_HEADERS), ("t7", T7_TITLE, T7_HEADERS), ("t8", T8_TITLE, T8_HEADERS)):
        rows = getattr(cr, key)
        body += f"<h2>{_esc(title)}</h2>" + (_html_table(headers, rows) if rows else "<p>Kayıt yok.</p>")
    return _html_to_pdf(body, path)

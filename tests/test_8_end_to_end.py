"""Kabul testi: Uçtan uca teslim (a): klasör → bulgu → düzeltme → yeni PDF → yeniden denetim → Tablo 1–5 ve özet."""
import time

import pymupdf as fitz
from openpyxl import load_workbook

from antet.editor import Edit, write_corrected
from antet.report import (build_report, check_totals, export_xlsx, export_pdf, SHEETS, T1_HEADERS, T2_HEADERS,
                          T3_HEADERS, T4_HEADERS, T5_HEADERS, T1_TITLE, T2_TITLE, T3_TITLE, T4_TITLE, T5_TITLE)
from antet.model import RES_OK, RES_FAIL
from tests import synth


def test_end_to_end(work, auditor):
    root = work / "uctan_uca"
    synth.drawing(root / "girdi" / "TR002-P00-00222RA.pdf")
    synth.drawing(root / "girdi" / "hat1" / "TR002-P00-00300RA.pdf",
                  values={"PARCA_NO": "TR002-P00-00300", "TARIH": "7.03.2026"})
    synth.drawing(root / "girdi" / "hat2" / "TR002-P00-00400RA.pdf", values={"MALZEME": "EN 10025-2 S355J"})
    synth.drawing(root / "girdi" / "hat3" / "TR002-P00-00500RA.pdf", values={"PARCA_NO": "TR002-P00-00500RA"},
                  shapes=[{"kind": "rect", "r": (1000, 150, 1175, 230)}])          # çerçeveyi aşan görünüş (T2)
    run = auditor.audit_paths([str(root / "girdi")])
    rep = build_report(run)
    assert check_totals(rep) == []
    assert rep.summary["gruplar"][RES_OK] == 1 and rep.summary["gruplar"][RES_FAIL] == 3
    ov = next(d for d in run.docs if d.doc_key.endswith("TR002-P00-00500RA.pdf"))
    assert len([r for r in rep.t2 if r[0] == ov.doc_key and r[2].startswith("Çizim alanı – ")]) == 1
    assert any(r[0] == ov.doc_key and "T2" in r[4] for r in rep.t5)
    target = next(d for d in run.docs if d.doc_key.endswith("TR002-P00-00300RA.pdf"))
    # bulgudan hücreye: bulgunun dikdörtgeni alan hücresidir
    f_ra = next(f for f in target.errors if f.rule_id == "R-ID-02")
    assert f_ra.rect == target.pages[0].fields["PARCA_NO"].cell
    edits = []
    for f in target.errors:
        fv = target.pages[f.page - 1].fields[f.field_key]
        edits.append(Edit(target.doc_key, f.page, f.field_key, fv.label, fv.cell, fv.label_rect, fv.raw,
                          f.suggestion.split("  ")[0], f"{f.rule_id}"))
    wr = write_corrected(target, edits, root / "cikti", auditor=auditor)
    assert wr.ok, wr.message
    # ilgili bulgular kapandı, dokunulmayan dosyanın bulguları kaldı
    assert {f.rule_id for f in wr.resolved} == {"R-ID-02", "R-DT-01"}
    assert not wr.remaining and not wr.new
    untouched = next(d for d in run.docs if d.doc_key.endswith("TR002-P00-00400RA.pdf"))
    assert any(f.rule_id == "R-MT-01" for f in untouched.errors)
    assert any(f.rule_id == "R-OV-02" for f in ov.errors)                # dokunulmayan taşma bulgusu kalır
    assert "hat1" in wr.output_path                                     # göreli yol korunur
    # yeniden denetim: düzeltilmiş kopya ayrı rapor
    run2 = auditor.audit_paths([wr.output_path], label="Düzeltilmiş kopya")
    assert run2.docs[0].status == RES_OK
    rep2 = build_report(run2)
    assert rep2.label == "Düzeltilmiş kopya" and rep2.summary["toplam_hata"] == 0
    # dışa aktarım ve yeniden açma
    x = export_xlsx(rep, root / "rapor" / "antet_raporu.xlsx")
    p = export_pdf(rep, root / "rapor" / "antet_raporu.pdf")
    wb = load_workbook(x)
    assert wb.sheetnames[:5] == [SHEETS["t1"], SHEETS["t2"], SHEETS["t3"], SHEETS["t4"], SHEETS["t5"]]
    for key, title, headers in (("t1", T1_TITLE, T1_HEADERS), ("t2", T2_TITLE, T2_HEADERS),
                                ("t3", T3_TITLE, T3_HEADERS), ("t4", T4_TITLE, T4_HEADERS),
                                ("t5", T5_TITLE, T5_HEADERS)):
        ws = wb[SHEETS[key]]
        assert ws["A1"].value == title
        assert [c.value for c in ws[2]][:len(headers)] == headers
        assert ws.max_row - 2 == len(getattr(rep, key))
    ws2 = wb[SHEETS["t2"]]
    sev = [ws2.cell(row=r, column=7).value for r in range(3, ws2.max_row + 1)]
    assert len(sev) == rep.summary["toplam_hata"] == sum(rep.summary["seviye"].values())
    # çapraz kontrol formülleri doğru aralıkları sayıyor mu (LibreOffice olmadan küçük değerlendirici)
    import re as _re
    ws_sum = wb[SHEETS["sum"]]

    def rng(ref):
        m = _re.fullmatch(r"'(.+)'!([A-Z])(\d+):([A-Z])(\d+)", ref)
        sh, c, r0, _c2, r1 = m.groups()
        return [wb[sh][f"{c}{r}"].value for r in range(int(r0), int(r1) + 1)]

    def ev(f):
        m = _re.fullmatch(r"=(COUNTA|SUM)\((.+)\)", f)
        if m:
            vals = [v for v in rng(m.group(2)) if v not in (None, "")]
            return len(vals) if m.group(1) == "COUNTA" else sum(vals)
        m = _re.fullmatch(r'=COUNTIF\((.+),"(.+)"\)', f)
        return sum(1 for v in rng(m.group(1)) if v == m.group(2))

    formulas = {ws_sum.cell(row=r, column=1).value.strip(): ws_sum.cell(row=r, column=2).value
                for r in range(1, ws_sum.max_row + 1)
                if isinstance(ws_sum.cell(row=r, column=2).value, str) and ws_sum.cell(row=r, column=2).value.startswith("=")}
    assert ev(formulas["Toplam PDF (Tablo 1 satırı)"]) == rep.summary["toplam_pdf"]
    assert ev(formulas["Toplam kesin hata (Tablo 1 Hata Sayısı toplamı)"]) == rep.summary["toplam_hata"]
    assert ev(formulas["Tablo 2 satır sayısı"]) == len(rep.t2)
    for k, v in rep.summary["seviye"].items():
        assert ev(formulas[f"{k} (Tablo 2)"]) == v
    for g, v in rep.summary["gruplar"].items():
        assert ev(formulas[f"{g} (Tablo 1 Sonuç)"]) == v
    assert ws_sum["A1"].font.name == "Arial" and wb[SHEETS["t2"]]["A3"].font.name == "Arial"
    with fitz.open(p) as pdf:
        text = "".join(pg.get_text() for pg in pdf)
        assert pdf.page_count >= 2
        text = " ".join(text.split())
        for t in (T1_TITLE, T2_TITLE, T3_TITLE, T4_TITLE, T5_TITLE, "Sonuç Değerlendirmesi"):
            assert t in text
        assert "FRM" not in text

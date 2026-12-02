"""Ek prompt Bölüm D — çizim alanı taşma denetimi (T1–T6) kabul testleri."""
import pytest

from antet.editor import Edit, write_corrected
from antet.model import SEV_MAJOR, SEV_MINOR, ST_VERIFY, ST_ERROR
from antet.report import build_report, T5_HEADERS
from tests import synth
from tests.conftest import audit_one

MM = 25.4 / 72
W, H = synth.A3
FRAME_R = W - 10 * synth.MM
TB_TOP = H - 10 * synth.MM - 175

# beklenen örnekler: (ad, spec seçenekleri)
CASE_T2 = dict(shapes=[{"kind": "rect", "r": (1000, 150, 1175, 230)}])
CASE_T1 = dict(shapes=[{"kind": "text", "p": (1178, 400), "t": "1068", "size": 10}])
CASE_T3_TB = dict(shapes=[{"kind": "rect", "r": (700, 560, 800, 680)}])
CASE_T3_BOM = dict(bom=True, shapes=[{"kind": "rect", "r": (820, 430, 930, 495)}])
CASE_T4 = dict(shapes=[{"kind": "rect", "r": (300, 520, 500, 600)}, {"kind": "text", "p": (390, 524), "t": "250", "size": 9}])
CASE_T5 = dict(shapes=[{"kind": "clip_text", "p": (150, 540), "t": "NOT: TÜM KENARLAR 1x45° PAH KIRILACAK", "size": 9,
                        "clip": (140, 525, 230, 550)}])
CASE_T6 = dict(shapes=[{"kind": "text", "p": (450, 470), "t": "350", "size": 9}, {"kind": "mask", "r": (440, 455, 480, 476)}])


def _audit(work, auditor, name, **kw):
    return audit_one(auditor, synth.drawing(work / "tasma" / name / "TR002-P00-00222RA.pdf", **kw))


def _events(d, page=1):
    return d.pages[page - 1].overflow


def _one(d, typ):
    evs = [e for e in _events(d) if typ in e.types]
    assert len(evs) == 1, [(e.element, e.types, e.amount_mm) for e in _events(d)]
    return evs[0]


def test_clean_drawings_no_false_alarm(work, auditor):
    for name, kw in (("temiz", {}), ("temiz_bom", {"bom": True}), ("uzatma_degiyor", {"ext_touch": True}),
                     ("mulkiyet_notu", {"strip_note": "MÜLKİYET NOTU: İZİNSİZ ÇOĞALTILAMAZ"})):
        d = _audit(work, auditor, name, **kw)
        assert d.pages[0].frame is not None
        assert _events(d) == [], (name, [(e.element, e.types) for e in _events(d)])
        assert not [f for f in d.findings if f.rule_id.startswith(("R-OV", "R-PS"))], name


def test_T2_view_beyond_frame(work, auditor):
    d = _audit(work, auditor, "t2", **CASE_T2)
    e = _one(d, "T2")
    assert e.types == ["T2"]
    assert e.amount_mm == pytest.approx((1175 + 0.45 - FRAME_R) * MM, abs=0.4)
    assert e.severity == SEV_MINOR and e.status == ST_ERROR


def test_T1_text_cut_by_page_is_single_root_event(work, auditor):
    d = _audit(work, auditor, "t1", **CASE_T1)
    e = _one(d, "T1")
    assert set(e.types) == {"T1", "T2"}
    assert e.amounts["T1"] == pytest.approx(3.4, abs=0.6)
    assert e.severity == SEV_MAJOR
    rows = [f for f in d.errors if f.field.startswith("Çizim alanı")]
    assert len(rows) == 1 and rows[0].field.startswith("Çizim alanı – ")
    assert rows[0].suggestion and "CAD" in rows[0].suggestion


def test_T3_view_into_title_block_and_bom(work, auditor):
    d = _audit(work, auditor, "t3_antet", **CASE_T3_TB)
    e = _one(d, "T3")
    assert e.amount_mm == pytest.approx((680 + 0.45 - TB_TOP) * MM, abs=0.5)
    assert e.severity == SEV_MAJOR and "Antet" in e.detail
    d2 = _audit(work, auditor, "t3_bom", **CASE_T3_BOM)
    e2 = _one(d2, "T3")
    assert e2.severity == SEV_MAJOR and "BOM" in e2.detail
    assert e2.amount_mm == pytest.approx(25.45 * MM, abs=0.5)


def test_T4_dimension_text_over_geometry(work, auditor):
    d = _audit(work, auditor, "t4", **CASE_T4)
    e = _one(d, "T4")
    assert e.severity == SEV_MAJOR and e.element_type == "Ölçü yazısı" and e.amount_mm > 0


def test_T5_clipped_note(work, auditor):
    d = _audit(work, auditor, "t5", **CASE_T5)
    e = _one(d, "T5")
    assert e.severity == SEV_MAJOR and e.element_type == "Not"
    assert e.amount_mm > 10


def test_T6_masked_dimension_needs_verification(work, auditor):
    d = _audit(work, auditor, "t6", **CASE_T6)
    e = _one(d, "T6")
    assert e.status == ST_VERIFY and e.severity is None
    assert not [f for f in d.errors if f.field.startswith("Çizim alanı")]
    assert [f for f in d.verifications if f.rule_id == "R-OV-06"]


def test_missing_frame_is_not_evaluated(work, auditor):
    d = _audit(work, auditor, "cercevesiz", frame=False, **CASE_T1)
    assert d.pages[0].frame is None
    e = _one(d, "T1")
    assert "T2" not in e.types
    rep = build_report(type("R", (), {"docs": [d], "label": "x", "inventory": None})())
    assert any(r[6] == "Değerlendirilemedi" for r in rep.t5)


def test_rotated_and_scanned_overflow(work, auditor):
    rot = synth.to_rotated(synth.make_doc([synth.spec(**CASE_T2)]))
    d = audit_one(auditor, synth.save(rot, work / "tasma" / "donuk" / "TR002-P00-00222RA.pdf"))
    e = _one(d, "T2")
    assert e.amount_mm == pytest.approx((1175 + 0.45 - FRAME_R) * MM, abs=0.5)
    scan = synth.to_scanned(synth.make_doc([synth.spec(**CASE_T2)]), noise=False)
    d2 = audit_one(auditor, synth.save(scan, work / "tasma" / "tarama" / "TR002-P00-00222RA.pdf"))
    assert d2.pages[0].scanned
    e2 = _one(d2, "T2")
    assert e2.amount_mm == pytest.approx((1175 + 0.45 - FRAME_R) * MM, abs=1.0)
    assert e2.status in (ST_ERROR, ST_VERIFY)


def test_bom_position_criterion_29(work, auditor):
    d = _audit(work, auditor, "bom_sol_ust", bom=True, bom_at=(80, 60))
    assert [f for f in d.errors if f.rule_id == "R-PS-01" and f.severity == SEV_MINOR]


def test_table5_rows_and_table2_integration(work, auditor):
    clean = _audit(work, auditor, "tablo5_temiz")
    bad = _audit(work, auditor, "tablo5_t3", **CASE_T3_TB)
    run = type("R", (), {"docs": [clean, bad], "label": "x", "inventory": None})()
    rep = build_report(run)
    assert T5_HEADERS == ["PDF Dosya Adı", "Sayfa", "Öğe", "Öğe Türü", "Taşma Türü", "Taşan Miktar (mm)", "Sonuç",
                          "Hata Seviyesi"]
    assert any(r[0] == clean.doc_key and r[6] == "Taşma yok" for r in rep.t5)
    t3 = [r for r in rep.t5 if r[0] == bad.doc_key and "T3" in r[4]]
    assert len(t3) == 1 and t3[0][7] == SEV_MAJOR
    t2_rows = [r for r in rep.t2 if r[0] == bad.doc_key and r[2].startswith("Çizim alanı – ")]
    assert len(t2_rows) == 1
    assert rep.summary["toplam_hata"] == len(rep.t2)


def test_table5_export_xlsx_and_pdf(work, auditor):
    import fitz
    from openpyxl import load_workbook
    from antet.report import export_xlsx, export_pdf, SHEETS, T5_TITLE
    clean = _audit(work, auditor, "t5_disa_temiz")
    bad = _audit(work, auditor, "t5_disa_t3", **CASE_T3_TB)
    rep = build_report(type("R", (), {"docs": [clean, bad], "label": "x", "inventory": None})())
    x = export_xlsx(rep, work / "tasma" / "rapor" / "rapor.xlsx")
    ws = load_workbook(x)[SHEETS["t5"]]
    assert ws["A1"].value == T5_TITLE
    assert [c.value for c in ws[2]][:len(T5_HEADERS)] == T5_HEADERS
    assert ws.max_row - 2 == len(rep.t5) >= 2
    assert [ws.cell(row=r, column=7).value for r in range(3, ws.max_row + 1)] == [r[6] for r in rep.t5]
    assert [ws.cell(row=r, column=8).value for r in range(3, ws.max_row + 1)] == [r[7] for r in rep.t5]
    p = export_pdf(rep, work / "tasma" / "rapor" / "rapor.pdf")
    with fitz.open(p) as doc:
        text = " ".join(" ".join(pg.get_text() for pg in doc).split())
    assert T5_TITLE in text


def test_scanned_T3_and_unsupported_types(work, auditor):
    scan = synth.to_scanned(synth.make_doc([synth.spec(**CASE_T3_TB)]), noise=False)
    d = audit_one(auditor, synth.save(scan, work / "tasma" / "tarama_t3" / "TR002-P00-00222RA.pdf"))
    assert d.pages[0].scanned
    e = _one(d, "T3")
    assert e.amount_mm == pytest.approx((680 + 0.45 - TB_TOP) * MM, abs=1.0)
    assert e.status in (ST_ERROR, ST_VERIFY) and "Antet" in e.detail
    rep = build_report(type("R", (), {"docs": [d], "label": "x", "inventory": None})())
    un = [r for r in rep.t5 if r[6] == "Değerlendirilemedi"]
    assert len(un) == 1 and all(t in un[0][4] for t in ("T1", "T4", "T5", "T6")), rep.t5
    # temiz tarama (gürültülü) yanlış alarm vermez
    clean = synth.to_scanned(synth.make_doc([synth.spec(bom=True)]))
    d2 = audit_one(auditor, synth.save(clean, work / "tasma" / "tarama_temiz" / "TR002-P00-00222RA.pdf"))
    assert d2.pages[0].scanned and d2.pages[0].frame is not None
    assert _events(d2) == [], [(e.element, e.types, e.amount_mm) for e in _events(d2)]


def test_editor_write_checks_new_overflow(work, auditor):
    d = _audit(work, auditor, "editor", values={"TARIH": "7.03.2026"})
    fv = d.pages[0].fields["TARIH"]
    e = Edit(d.doc_key, 1, "TARIH", fv.label, fv.cell, fv.label_rect, fv.raw, "07.03.2026", "test")
    wr = write_corrected(d, [e], work / "tasma" / "editor_cikti", auditor=auditor)
    assert wr.ok, wr.message
    assert any(c[0].startswith("Çizim alanı taşma denetimi") and c[1] for c in wr.checks)

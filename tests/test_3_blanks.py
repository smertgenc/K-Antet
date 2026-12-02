"""Kabul testi: Şartlı boşluklar."""
from antet.model import SEV_MAJOR, SEV_MINOR, SEV_KRITIK
from antet.report import build_report
from tests import synth
from tests.conftest import audit_one, errors, verifs


def test_p00_dimensions_placeholder_major(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "bos_p00" / "TR002-P00-00222RA.pdf", values={"EBATLAR": "---"}))
    e = errors(d, "R-TY-01", "EBATLAR")
    assert len(e) == 1 and e[0].severity == SEV_MAJOR
    assert any(b.field.startswith("EBATLAR") and "geçersiz" in b.status for b in d.pages[0].blanks)


def test_assembly_allowed_blanks_no_error(work, auditor):
    vals = {"PARCA_NO": "TR002-K00-00100RA", "MALZEME": "", "EBATLAR": "", "KAPLAMA": "", "AGIRLIK": ""}
    d = audit_one(auditor, synth.drawing(work / "bos_k00" / "TR002-K00-00100RA.pdf", values=vals, bom=True))
    assert not d.errors, [(f.rule_id, f.error) for f in d.errors]
    statuses = {b.field.split(" ")[0]: b.status for b in d.pages[0].blanks}
    assert statuses.get("MALZEME") == "İzinli boş" and statuses.get("EBATLAR") == "İzinli boş"


def test_a00_allowed_placeholder(work, auditor):
    vals = {"PARCA_NO": "TR002-A00-00042RA", "MALZEME": "---", "EBATLAR": "---"}
    d = audit_one(auditor, synth.drawing(work / "bos_a00" / "TR002-A00-00042RA.pdf", values=vals))
    assert not errors(d, "R-TY-01")
    assert any("İzinli yer tutucu" in b.status for b in d.pages[0].blanks)


def test_surface_area_blank_not_counted(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "bos_yuzey" / "TR002-P00-00222RA.pdf", values={"YUZEY_ALANI": ""}))
    rep = build_report(type("R", (), {"docs": [d], "label": "x", "inventory": None})())
    assert not any("YÜZEY" in r[2] or "YUZEY" in r[2] for r in rep.t3)
    assert not any(f.field_key == "YUZEY_ALANI" for f in d.findings)


def test_coating_blank_never_kritik(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "bos_kaplama" / "TR002-P00-00222RA.pdf", values={"KAPLAMA": ""}))
    assert not [f for f in d.findings if f.field_key == "KAPLAMA" and f.severity == SEV_KRITIK]
    assert not errors(d, field="KAPLAMA")
    assert verifs(d, "R-CT-01")


def test_size_blank_minor(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "bos_boyut" / "TR002-P00-00222RA.pdf", values={"BOYUT": ""}))
    e = errors(d, "R-MF-03")
    assert len(e) == 1 and e[0].severity == SEV_MINOR and e[0].suggestion == "A3"

"""Kabul testi: Kimlik ve revizyon."""
from antet.model import RES_OK, SEV_KRITIK, ST_VERIFY
from tests import synth
from tests.conftest import audit_one, errors, verifs


def test_correct_drawing_passes_clean(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "kimlik_ok" / "TR002-P00-00222RA.pdf"))
    assert d.status == RES_OK, [(f.rule_id, f.error) for f in d.findings]
    assert not d.findings


def test_missing_ra_is_single_kritik(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "kimlik_ra" / "TR002-P00-00222RA.pdf",
                                         values={"PARCA_NO": "TR002-P00-00222"}))
    assert len(d.errors) == 1, [(f.rule_id, f.error) for f in d.errors]
    f = d.errors[0]
    assert f.severity == SEV_KRITIK and f.rule_id == "R-ID-02"
    assert f.suggestion == "TR002-P00-00222RA"
    assert f.rect and abs(f.rect[0] - synth.cells_for()["PARCA_NO"][0]) < 1.5


def test_revision_block_conflict_shown(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "kimlik_rb" / "TR002-P00-00222RA.pdf",
                                         rev_rows=[("RA", "12.03.2026", "İLK YAYIN", "C.D."),
                                                   ("RB", "02.05.2026", "DELİK EKLENDİ", "C.D.")]))
    v = verifs(d, "R-ID-03")
    assert v and "RB" in v[0].error and "RA" in v[0].error
    assert not d.errors


def test_underscore_suffix_is_not_revision(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "kimlik_01" / "TR002-P00-00222_01.pdf",
                                         values={"PARCA_NO": "TR002-P00-00222_01"}))
    assert not errors(d, "R-ID-02") and not errors(d, "R-ID-01")
    assert not verifs(d, "R-ID-03")
    assert d.status == RES_OK, [(f.rule_id, f.error) for f in d.findings]


def test_wrong_part_number_kritik(work, auditor):
    d = audit_one(auditor, synth.drawing(work / "kimlik_yanlis" / "TR002-P00-00222RA.pdf",
                                         values={"PARCA_NO": "TR002-P00-00223RA"}))
    e = errors(d, "R-ID-01")
    assert len(e) == 1 and e[0].severity == SEV_KRITIK


def test_merged_pdf_inner_identity_needs_verification(work, auditor):
    doc = synth.make_doc([synth.spec(), synth.spec(values={"PARCA_NO": "TR002-P00-00999RA"})])
    d = audit_one(auditor, synth.save(doc, work / "kimlik_birlesik" / "TR002-P00-00222RA.pdf"))
    assert not errors(d, "R-ID-01")
    assert verifs(d, "R-ID-04") and verifs(d, "R-ID-04")[0].page == 2

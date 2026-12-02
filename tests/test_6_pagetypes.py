"""Kabul testi: Sayfa türü ve kanıt (dijital, taranmış, çizgiye dönüştürülmüş, karma, 90° döndürülmüş)."""
import pytest

from antet.model import SEV_KRITIK
from tests import synth
from tests.conftest import audit_one, errors, verifs

BAD = {"PARCA_NO": "TR002-P00-00222"}
CELL = synth.cells_for()["PARCA_NO"]


def _near(a, b, tol=2.5):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


@pytest.fixture(scope="module")
def variants(work, auditor):
    out = {}
    root = work / "turler"
    out["dijital"] = audit_one(auditor, synth.drawing(root / "dijital" / "TR002-P00-00222RA.pdf", values=BAD))
    out["tarama"] = audit_one(auditor, synth.save(synth.to_scanned(synth.make_doc([synth.spec(values=BAD)])),
                                                  root / "tarama" / "TR002-P00-00222RA.pdf"))
    out["cizgi"] = audit_one(auditor, synth.save(synth.to_outlined(synth.make_doc([synth.spec(values=BAD)])),
                                                 root / "cizgi" / "TR002-P00-00222RA.pdf"))
    out["donuk"] = audit_one(auditor, synth.save(synth.to_rotated(synth.make_doc([synth.spec(values=BAD)])),
                                                 root / "donuk" / "TR002-P00-00222RA.pdf"))
    mixed = synth.make_doc([synth.spec(values={**BAD, "SAYFA": "1/2"})])
    scan2 = synth.to_scanned(synth.make_doc([synth.spec(values={**BAD, "SAYFA": "2/2"})]))
    mixed.insert_pdf(scan2)
    out["karma"] = audit_one(auditor, synth.save(mixed, root / "karma" / "TR002-P00-00222RA.pdf"))
    return out


@pytest.mark.parametrize("kind", ["dijital", "tarama", "cizgi", "donuk"])
def test_visual_analysis_runs_and_locates_cell(variants, kind):
    d = variants[kind]
    p = d.pages[0]
    assert p.visually_inspected and p.title_block, d.control
    f = errors(d, "R-ID-02")
    assert len(f) == 1 and f[0].severity == SEV_KRITIK, [(x.rule_id, x.current, x.error) for x in d.findings]
    assert _near(f[0].rect, CELL), f[0].rect      # bulguya tıklanınca doğru hücre (görüntü koordinatı)
    if kind == "tarama":
        assert p.scanned and p.fields["PARCA_NO"].method.startswith("OCR")
    if kind == "donuk":
        assert p.rotation in (90, 270)


def test_mixed_document_both_pages(variants):
    d = variants["karma"]
    assert len(d.pages) == 2 and all(p.visually_inspected and p.title_block for p in d.pages)
    assert not d.pages[0].scanned and d.pages[1].scanned
    assert {f.page for f in errors(d, "R-ID-02")} == {1, 2}


def test_manual_cell_selection_reanalysis(work, auditor):
    path = synth.drawing(work / "elle" / "TR002-P00-00222RA.pdf", labels={"PARCA_NO": "KOD / CODE"})
    d = audit_one(auditor, path)
    assert not d.pages[0].fields["PARCA_NO"].found
    assert any(f.rule_id == "R-TB-05" and "PARCA NO" in f.field for f in d.verifications)
    auditor.reanalyze_field(d, 1, "PARCA_NO", CELL)
    fv = d.pages[0].fields["PARCA_NO"]
    assert fv.found and fv.manual and fv.raw == "TR002-P00-00222RA", (fv.raw, fv.state)
    assert not [f for f in d.findings if f.rule_id == "R-TB-05" and "PARCA NO" in f.field]
    assert not errors(d, "R-ID-01") and not errors(d, "R-ID-02")

"""Kabul testi: Ölçek ve görsel yerleşim."""
import pymupdf as fitz

from antet.model import SEV_KRITIK, SEV_MAJOR, SEV_MINOR
from tests import synth
from tests.conftest import audit_one, errors, verifs


def _d(work, auditor, name, **kw):
    return audit_one(auditor, synth.drawing(work / name / "TR002-P00-00222RA.pdf", **kw))


def _row(d, prefix):
    return next(r for r in d.pages[0].layout if r.field.startswith(prefix))


def test_main_view_scale_conflict_kritik(work, auditor):
    d = _d(work, auditor, "olcek_celiski", geom_scale=1 / 10, main_caption="ÖN GÖRÜNÜŞ (1:10)")
    e = errors(d, "R-SC-01")
    assert len(e) == 1 and e[0].severity == SEV_KRITIK


def test_local_detail_scale_is_valid(work, auditor):
    d = _d(work, auditor, "olcek_detay", detail_caption="DETAY B (2:1)")
    assert not [f for f in d.findings if f.rule_id.startswith("R-SC")]


def test_single_evidence_scale_goes_to_verification(work, auditor):
    d = _d(work, auditor, "olcek_tek", main_caption="ÖN GÖRÜNÜŞ (1:10)")  # geometri 1:5
    assert not errors(d, "R-SC-01")
    assert verifs(d, "R-SC-02")


def test_overflow(work, auditor):
    d = _d(work, auditor, "tasma", values={"PARCA_ADI": "ÇOK UZUN BİR PARÇA ADI HÜCREYİ AŞAR ŞEKİLDE YAZILMIŞ DEĞER"})
    r = _row(d, "PARCA ADI")
    assert r.overflow == "Var" and r.result == "Hatalı"
    assert errors(d, "R-LY-01")[0].severity == SEV_MAJOR


def test_clipping(work, auditor):
    d = _d(work, auditor, "kesilme", clip=["PARCA_ADI"])
    r = _row(d, "PARCA ADI")
    assert r.clipping == "Var"
    assert errors(d, "R-LY-02")


def test_small_font(work, auditor):
    d = _d(work, auditor, "kucuk", value_style={"AGIRLIK": {"size": 3.4}})
    r = _row(d, "AGIRLIK")
    assert r.font == "Küçük"
    assert errors(d, "R-LY-04")[0].severity == SEV_MINOR


def test_frame_letter_overlap(work, auditor):
    d = _d(work, auditor, "cerceve", values={"TOLERANS": "TA200 / ISO 2768-mK EK-STANDART"},
           extra_texts=[(1166, 736.5, "D", 8)])
    r = _row(d, "TOLERANS")
    assert r.overlap == "Var" and "çerçeve" in r.detail


def test_supplier_block_overlap(work, auditor):
    d = _d(work, auditor, "tedarikci_cakisma", supplier=("TEDARIKCI1", 700, 662, 14))
    r = _row(d, "NOTLAR")
    assert r.overlap == "Var" and "tedarikçi" in r.detail


def test_text_at_border_is_clean(work, auditor):
    cells = synth.cells_for()
    c = cells["PARCA_ADI"]
    val = "SINIRDA DURAN DÜZGÜN METİN DEĞERİ"
    w = fitz.Font("notos").text_length(val, fontsize=9)
    dx = (c[2] - 0.5) - w - (c[0] + 4)
    d = _d(work, auditor, "sinir", values={"PARCA_ADI": val}, value_style={"PARCA_ADI": {"dx": dx}})
    r = _row(d, "PARCA ADI")
    assert (r.overflow, r.clipping, r.overlap, r.font, r.result) == ("Yok", "Yok", "Yok", "Uygun", "Uygun"), r.detail


def test_table4_covers_clean_fields(work, auditor):
    d = _d(work, auditor, "tablo4", )
    fields = {r.field.split(" ")[0] for r in d.pages[0].layout}
    assert {"PARCA", "MALZEME", "TARIH", "NOTLAR", "OLCEK"} <= fields
    assert all(r.result in ("Uygun", "Değerlendirilemedi") for r in d.pages[0].layout)

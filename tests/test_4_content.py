"""Kabul testi: İçerik ve yanlış alarm."""
import pytest

from antet.model import SEV_KRITIK, SEV_MAJOR, SEV_MINOR, PT_SUPPLIER_STD
from tests import synth
from tests.conftest import audit_one, errors, verifs


def _d(work, auditor, name, **kw):
    return audit_one(auditor, synth.drawing(work / name / "TR002-P00-00222RA.pdf", **kw))


def test_notes_second_line_missing_and_tolerance_separate(work, auditor):
    d = _d(work, auditor, "not_eksik", notes=[synth.NOTE1], values={"TOLERANS": "ISO 2768-mK"})
    nt = errors(d, "R-NT-02")
    tl = errors(d, "R-TL-01")
    assert len(nt) == 1 and nt[0].severity == SEV_MAJOR
    assert len(tl) == 1 and tl[0].field_key == "TOLERANS"
    assert not errors(d, "R-NT-01")


def test_notes_missing_even_if_ta200_in_neighbor(work, auditor):
    d = _d(work, auditor, "not_komsu", notes=[synth.NOTE1])
    e = errors(d, "R-NT-02")
    assert len(e) == 1 and "komşu" in e[0].error
    assert not errors(d, "R-TL-01")


def test_notes_cad_font_variation_tolerated(work, auditor):
    ascii_note = "(*) Ile Belirtilen Olculer Kritik Olculerdir."
    d = _d(work, auditor, "not_ascii", notes=[ascii_note, synth.NOTE2])
    assert not errors(d, "R-NT-01") and not errors(d, "R-NT-03")


def test_notes_wrapped_line_tolerated(work, auditor):
    d = _d(work, auditor, "not_kayma", notes=[synth.NOTE1, "Genel Toleranslar, Tork Tablosu, Yüzey Kaplama Kodları ve",
                                                "Sınıfları İçin TA200 Nolu Talimatı Dikkate Alınız."])
    assert not errors(d, "R-NT-02") and not errors(d, "R-NT-01")


def test_material_incomplete_quality_kritik(work, auditor):
    d = _d(work, auditor, "malz_s355j", values={"MALZEME": "EN 10025-2 S355J"})
    e = errors(d, "R-MT-01")
    assert len(e) == 1 and e[0].severity == SEV_KRITIK
    assert "J0" in e[0].suggestion or "tahmin" in e[0].suggestion


def test_material_faint_last_char_scan_goes_to_verification(work, auditor):
    doc = synth.make_doc([synth.spec(faint_last=["MALZEME"])])
    scan = synth.to_scanned(doc, noise=False)
    d = audit_one(auditor, synth.save(scan, work / "malz_silik" / "TR002-P00-00222RA.pdf"))
    assert d.pages[0].scanned
    assert not errors(d, "R-MT-01"), [(f.rule_id, f.current) for f in d.errors]
    assert [f for f in d.verifications if f.field_key == "MALZEME"], [(f.rule_id, f.current, f.error) for f in d.findings]


def test_material_not_in_table_is_not_error(work, auditor):
    d = _d(work, auditor, "malz_diger", values={"MALZEME": "EN 10025-2 S275JR"})
    assert not [f for f in d.findings if f.field_key == "MALZEME"]


def test_tedarikci1_material_vs_logo(work, auditor):
    a = _d(work, auditor, "tedarikci1_malz", values={"MALZEME": "TEDARIKCI1"})
    e = errors(a, "R-MT-02")
    assert len(e) == 1 and e[0].severity == SEV_MAJOR
    b = _d(work, auditor, "tedarikci1_logo", supplier=("TEDARIKCI1", 150, 120, 18))
    assert not errors(b, "R-MT-02")
    assert not [f for f in b.errors if f.rule_id.startswith("R-LY")]
    assert b.pages[0].page_type == PT_SUPPLIER_STD
    c = _d(work, auditor, "temsili", values={"MALZEME": "3D TEMSILIDIR."})
    assert errors(c, "R-MT-02")


@pytest.mark.parametrize("value,rule,sev,sug", [
    ("7.03.2026", "R-DT-01", SEV_MINOR, "07.03.2026"),
    ("31.02.2026", "R-DT-02", SEV_MAJOR, None),
    ("12/03/2026", "R-DT-01", SEV_MINOR, "12.03.2026"),
])
def test_date_rules(work, auditor, value, rule, sev, sug):
    d = _d(work, auditor, f"tarih_{value.replace('/', '-')}", values={"TARIH": value})
    e = errors(d, rule, "TARIH")
    assert len(e) == 1 and e[0].severity == sev
    if sug:
        assert e[0].suggestion == sug


@pytest.mark.parametrize("value,rule,sug", [
    ("4X270X1068", "R-DM-01", "4x270x1068"),
    ("4x270x1068mm", "R-DM-02", "4x270x1068"),
    ("270x4x1068", "R-DM-03", "4x270x1068"),
])
def test_dimension_rules(work, auditor, value, rule, sug):
    d = _d(work, auditor, f"ebat_{value}", values={"EBATLAR": value})
    e = errors(d, rule, "EBATLAR")
    assert len(e) == 1 and e[0].severity == SEV_MINOR and e[0].suggestion == sug


def test_thickness_order_needs_evidence(work, auditor):
    d = _d(work, auditor, "ebat_kanitsiz", values={"EBATLAR": "270x4x1068"}, thickness_note=None)
    assert not errors(d, "R-DM-03")


def test_turkish_letters_and_protected_terms(work, auditor):
    d = _d(work, auditor, "yazim_i", values={"PARCA_ADI": "MONTAJ PLAKASi"})
    e = errors(d, "R-SP-01", "PARCA_ADI")
    assert e and e[0].suggestion == "MONTAJ PLAKASİ"
    d2 = _d(work, auditor, "yazim_ilvl", values={"PARCA_ADI": "iLVL VALF BAĞLANTISI"})
    assert not errors(d2, "R-SP-01")
    d3 = _d(work, auditor, "yazim_tedarikci2", values={"PARCA_ADI": "TEDARIKCI2( BRAKET"})
    assert errors(d3, "R-SP-01")
    d4 = _d(work, auditor, "yazim_modul", values={"PARCA_ADI": "3.MODULATOR TUTUCU"})
    e4 = errors(d4, "R-SP-01")
    assert e4 and e4[0].suggestion == "3. MODULATOR TUTUCU"


def test_coating_source_difference_yk004(work, auditor):
    d = _d(work, auditor, "kaplama_yk004", values={"KAPLAMA": "YK004 - SICAK DALDIRMA GALVANİZ"})
    v = verifs(d, "R-CT-03")
    assert v and "YK01" in v[0].error
    assert not errors(d, field="KAPLAMA")
    d2 = _d(work, auditor, "kaplama_yk01", values={"KAPLAMA": "YK01 - SICAK DALDIRMA GALVANİZ"})
    assert not [f for f in d2.findings if f.field_key == "KAPLAMA"]

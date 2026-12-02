"""Ek prompt Bölüm D — kod eşleştirme (B.3) ve önizleme (B.4). Sentetik PDF ve Excel ile."""
import copy

import fitz
import pytest
from openpyxl import Workbook

from antet import kodexcel as kx
from antet import koddonusum as kd
from antet.editor import write_corrected
from tests import synth


def _rows(tmp, data, headers=("Alan", "Eski Değer", "Yeni Değer", "Kapsam")):
    wb = Workbook()
    ws = wb.active
    ws.append(list(headers))
    for r in data:
        ws.append(list(r) + [""] * (len(headers) - len(r)))
    p = tmp / "liste.xlsx"
    wb.save(p)
    t = kx.read_table(p)
    return kx.build_rows(t, kx.suggest_mapping(t.headers))


@pytest.fixture(scope="module")
def run(work, auditor):
    root = work / "kod_eslestirme" / "girdi"
    synth.drawing(root / "TR002-P00-00222RA.pdf")                       # MALZEME: EN 10025-2 S355J2
    synth.drawing(root / "TR002-P00-00230RA.pdf", values={"PARCA_NO": "TR002-P00-00230RA", "MALZEME": "EN 10025-2 S235JR"})
    two = synth.make_doc([synth.spec(values={"PARCA_NO": "TR002-P00-00240RA", "MALZEME": "AISI 304", "SAYFA": "1/2"}),
                          synth.spec(values={"PARCA_NO": "TR002-P00-00240RA", "MALZEME": "AISI 316", "SAYFA": "2/2"})])
    synth.save(two, root / "TR002-P00-00240RA.pdf")
    synth.drawing(root / "TR002-P00-00250RA.pdf", values={"PARCA_NO": "TR002-P00-00250RA", "MALZEME": "C45"})
    return auditor.audit_paths([str(root)])


def _doc(run, part):
    return next(d for d in run.docs if part in d.name)


def _ms(pv, row):
    return [m for m in pv.matches if row in m.excel_rows]


def test_longer_code_never_matches_and_partial_is_listed(tmp_path, run):
    rows = _rows(tmp_path, [("MALZEME", "S355J", "S420M"), ("MALZEME", "S235JR", "S355J2"),
                            ("MALZEME", "X5CrNi18-10", "X2CrNi18-9")])
    pv = kd.build_preview(run.docs, rows)
    assert _ms(pv, 2) == []                                              # S355J, S355J2 hücresini değiştirmez
    (m,) = _ms(pv, 3)
    assert m.kind == "Kısmi" and m.current == "EN 10025-2 S235JR" and m.new_value == "EN 10025-2 S355J2"
    assert m.doc_key == _doc(run, "00230").doc_key and m.field == "MALZEME" and m.location == "Antet"
    assert m.selected is False                                           # kısmi eşleşme ayrıca onaylanır
    assert {r.row for r in pv.unmatched_rows} == {2, 4}
    assert _doc(run, "00250").doc_key in pv.unmatched_docs
    assert kd.PREVIEW_HEADERS == ["Excel Satırı", "PDF Dosya Adı", "Sayfa", "Alan", "Mevcut Değer (ham)", "Yeni Değer",
                                  "Eşleşme Türü", "Sığma Tahmini", "Revizyon Notu", "Çıktı Dosya Adı", "İşlem"]
    assert len(kd.preview_rows(pv)) == len(pv.matches)


def test_revision_suffix_match_needs_setting(tmp_path, run):
    rows = _rows(tmp_path, [("PARCA NO", "TR002-P00-00222", "TR002-P00-00333")])
    d = _doc(run, "00222")
    pv = kd.build_preview(run.docs, rows)
    (m,) = _ms(pv, 2)
    assert m.kind == "Revizyon ekli" and m.status == "Ayar gerekli" and not m.selected
    assert kd.edits_for(pv, d.doc_key) == []
    pv2 = kd.build_preview(run.docs, rows, kd.ConvOptions(rev_suffix="tasi"))
    (m2,) = _ms(pv2, 2)
    assert m2.new_value == "TR002-P00-00333RA" and m2.selected and m2.output_name == "TR002-P00-00333RA.pdf"
    (m3,) = _ms(kd.build_preview(run.docs, rows, kd.ConvOptions(rev_suffix="kaldir")), 2)
    assert m3.new_value == "TR002-P00-00333"
    (e,) = kd.edits_for(pv2, d.doc_key)
    assert e.field_key == "PARCA_NO" and e.old == "TR002-P00-00222RA" and e.new == "TR002-P00-00333RA"
    # kullanıcı kararı (2026-11-23): kod/isim dönüşümü revizyon gerektirmez; teknik değişiklik gerektirir
    (mk,) = _ms(kd.build_preview(run.docs, rows, kd.ConvOptions(rev_suffix="tasi", change_type="Kod/isim dönüşümü")), 2)
    assert "revizyon gerekmez" in mk.rev_note.lower()
    (mt,) = _ms(kd.build_preview(run.docs, rows, kd.ConvOptions(rev_suffix="tasi", change_type="Teknik değişiklik")), 2)
    assert "revizyon gerekir" in mt.rev_note.lower()


def test_low_confidence_ocr_goes_to_verification(tmp_path, run):
    d = copy.deepcopy(_doc(run, "00230"))
    fv = d.pages[0].fields["PARCA_NO"]
    fv.method, fv.ocr_conf = "OCR", 40.0
    rows = _rows(tmp_path, [("PARCA NO", "TR002-P00-00230RA", "TR002-P00-00231RA")])
    (m,) = _ms(kd.build_preview([d], rows), 2)
    assert m.kind == "OCR doğrulaması" and m.status == "Doğrulanması gerekiyor" and not m.selected
    fv.ocr_conf = 96.0
    (m2,) = _ms(kd.build_preview([d], rows), 2)
    assert m2.kind == "Tam" and m2.selected


def test_scope_limits_matching(tmp_path, run):
    rows = _rows(tmp_path, [("PARCA NO", "TR002-P00-00230RA", "TR002-P00-00231RA", "TR002-P00-0024*"),
                            ("PARCA NO", "TR002-P00-00250RA", "TR002-P00-00251RA", "TR002-P00-0025*")])
    pv = kd.build_preview(run.docs, rows)
    assert _ms(pv, 2) == [] and len(_ms(pv, 3)) == 1
    assert 2 in {r.row for r in pv.unmatched_rows}


def test_swap_in_same_document_is_simultaneous(tmp_path, run, work, auditor):
    rows = _rows(tmp_path, [("MALZEME", "AISI 304", "AISI 316"), ("MALZEME", "AISI 316", "AISI 304")])
    d = _doc(run, "00240")
    pv = kd.build_preview(run.docs, rows)
    got = sorted((m.page, m.new_value, m.kind) for m in pv.matches if m.doc_key == d.doc_key)
    assert got == [(1, "AISI 316", "Tam"), (2, "AISI 304", "Tam")]
    kd.estimate_fit(pv, run.docs)
    assert all(m.fit.startswith("Sığar") for m in pv.matches if m.doc_key == d.doc_key)
    edits = kd.edits_for(pv, d.doc_key)
    assert len(edits) == 2
    wr = write_corrected(d, edits, work / "kod_eslestirme" / "takas_cikti")
    assert wr.ok, wr.message
    with fitz.open(wr.output_path) as out:
        p1, p2 = out[0].get_text(), out[1].get_text()
    assert "AISI 316" in p1 and "AISI 304" not in p1
    assert "AISI 304" in p2 and "AISI 316" not in p2


def test_value_that_does_not_fit_is_not_selected(tmp_path, run):
    long = "EN 10025-2 S355J2 + EN 10204 3.1 SERTİFİKALI, KUMLANMIŞ VE ASTARLI, ÖZEL PAKETLEME"
    rows = _rows(tmp_path, [("MALZEME", "C45", long)])
    pv = kd.build_preview(run.docs, rows)
    (m,) = _ms(pv, 2)
    kd.estimate_fit(pv, run.docs)
    assert m.fit.startswith("Sığmadı") and m.status == "Sığmadı" and not m.selected


def test_min_font_setting_from_catalog_is_used(tmp_path, run):
    from antet.catalog import Catalog, load_catalog
    base = load_catalog()
    cat2 = Catalog(copy.deepcopy(base.data), base.extract)
    cat2.settings["conversion"]["min_font_pt"] = 50.0
    rows = _rows(tmp_path, [("MALZEME", "C45", "C45E")])
    pv = kd.build_preview(run.docs, rows, catalog=cat2)
    kd.estimate_fit(pv, run.docs, cat2)
    (m,) = _ms(pv, 2)
    assert m.fit.startswith("Sığmadı") and not m.selected
    pv2 = kd.build_preview(run.docs, rows)
    kd.estimate_fit(pv2, run.docs)
    assert _ms(pv2, 2)[0].fit.startswith("Sığar")


def test_revision_block_option_and_suggested_text(tmp_path, run):
    rows = _rows(tmp_path, [("MALZEME", "C45", "C45E", "", "Malzeme kodu güncellendi")],
                 headers=("Alan", "Eski Değer", "Yeni Değer", "Kapsam", "Revizyon Açıklaması"))
    (m,) = _ms(kd.build_preview(run.docs, rows, kd.ConvOptions(change_type="Teknik değişiklik")), 2)
    assert "Önerilen revizyon açıklaması (yazılmadı): Malzeme kodu güncellendi" in m.rev_note
    assert "Kaynak çizim gerekli" not in m.rev_note
    (m2,) = _ms(kd.build_preview(run.docs, rows, kd.ConvOptions(change_type="Teknik değişiklik", update_rev_block=True)), 2)
    assert "Kaynak çizim gerekli" in m2.rev_note and "kriter 34" in m2.rev_note

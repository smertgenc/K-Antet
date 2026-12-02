"""Kabul testi: Düzenleme ve yeniden açma."""
import hashlib
import os

import numpy as np
import pymupdf as fitz
import pytest

from antet.editor import Edit, Draft, write_corrected, apply_in_memory
from antet.pageanalysis import PageAnalysis
from tests import synth
from tests.conftest import audit_one, errors


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def edit_for(d, page, key, new, reason="test"):
    fv = d.pages[page - 1].fields[key]
    return Edit(d.doc_key, page, key, fv.label, fv.cell, fv.label_rect, fv.raw, new, reason)


def render(path, pno, dpi=100):
    with fitz.open(path) as doc:
        pix = doc[pno].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(int)


def checks_ok(wr):
    assert wr.ok, (wr.message, [c for c in wr.checks if not c[1]], [(o.ok, o.message) for o in wr.outcomes])


def test_vector_edit_turkish_prefix_and_other_pages(work, auditor):
    doc = synth.make_doc([synth.spec(values={"MALZEME": "EN 10025-2 S355J", "SAYFA": "1/2"}),
                          synth.spec(values={"SAYFA": "2/2"})])
    src = synth.save(doc, work / "duz_vek" / "girdi" / "TR002-P00-00222RA.pdf")
    h0 = sha(src)
    d = audit_one(auditor, src)
    assert errors(d, "R-MT-01")
    edits = [edit_for(d, 1, "MALZEME", "EN 10025-2 S355J2"),
             edit_for(d, 1, "PARCA_ADI", "ÇİFT TARAFLI BAĞLANTI ŞASESİ ĞÜŞÖÇİI")]
    wr = write_corrected(d, edits, work / "duz_vek" / "cikti", auditor=auditor)
    checks_ok(wr)
    assert sha(src) == h0
    out = wr.output_path
    assert os.path.basename(out) == "TR002-P00-00222RA.pdf"          # parça kodu doğru: özgün ad korunur
    with fitz.open(out) as o:
        pa = PageAnalysis(o[0], use_ocr=False)
        cell = d.pages[0].fields["PARCA_ADI"].cell
        txt = " ".join(w.text for w in pa.words_in(cell) if w.size > 6)
        assert "ÇİFT TARAFLI BAĞLANTI ŞASESİ ĞÜŞÖÇİI" in txt
        mtxt = " ".join(w.text for w in pa.words_in(d.pages[0].fields["MALZEME"].cell) if w.size > 6)
        assert mtxt == "EN 10025-2 S355J2"                             # S355J ön eki kalıntı sayılmadı
        assert o.page_count == 2
    # ikinci sayfa piksel olarak aynı
    assert np.abs(render(src, 1) - render(out, 1)).max() <= 2
    # ızgara: hücre sınır çizgileri korunur
    a, b = render(src, 0, 150), render(out, 0, 150)
    c = d.pages[0].fields["MALZEME"].cell
    s = 150 / 72
    row = int(c[1] * s)
    assert np.abs(a[row - 1:row + 2, int(c[0] * s):int(c[2] * s)] - b[row - 1:row + 2, int(c[0] * s):int(c[2] * s)]).max() < 60
    assert {f.rule_id for f in wr.resolved} >= {"R-MT-01"}
    assert not [f for f in wr.new if f.status == "Hata"]


def test_new_finding_in_edited_field_is_reported_not_blocking(work, auditor):
    src = synth.drawing(work / "duz_yeni" / "girdi" / "TR002-P00-00222RA.pdf")
    d = audit_one(auditor, src)
    wr = write_corrected(d, [edit_for(d, 1, "PARCA_ADI", "BAĞLANTI PLAKASi")], work / "duz_yeni" / "cikti", auditor=auditor)
    checks_ok(wr)
    assert [f for f in wr.new if f.rule_id == "R-SP-01"]          # yeni oluşan bulgu ayrı gösterilir
    assert wr.new_in_edited


def test_scanned_edit(work, auditor):
    scan = synth.to_scanned(synth.make_doc([synth.spec(values={"TARIH": "7.03.2026"})]), noise=False, ocr_layer=True)
    src = synth.save(scan, work / "duz_tarama" / "girdi" / "TR002-P00-00222RA.pdf")
    h0 = sha(src)
    d = audit_one(auditor, src)
    wr = write_corrected(d, [edit_for(d, 1, "TARIH", "07.03.2026")], work / "duz_tarama" / "cikti", auditor=auditor)
    checks_ok(wr)
    assert sha(src) == h0
    m = next(o for o in wr.outcomes if o.edit.field_key == "TARIH")
    assert "görüntü" in m.method
    with fitz.open(wr.output_path) as o:
        pa = PageAnalysis(o[0], use_ocr=False)
        cell = d.pages[0].fields["TARIH"].cell
        layer = " ".join(w.text for w in pa.words_in(cell))
        assert "07.03.2026" in layer.split() and "7.03.2026" not in layer.split()   # eski görünmez OCR metni de kaldırıldı


def test_shared_xobject_only_selected_page_changes(work, auditor):
    src = synth.shared_xobject_doc(work / "duz_ortak" / "girdi" / "TR002-P00-00222RA.pdf",
                                   values={"TARIH": "7.03.2026"})
    d = audit_one(auditor, src)
    wr = write_corrected(d, [edit_for(d, 1, "TARIH", "07.03.2026")], work / "duz_ortak" / "cikti", auditor=auditor)
    checks_ok(wr)
    assert np.abs(render(src, 1) - render(wr.output_path, 1)).max() <= 2


def test_form_field_edit(work, auditor):
    src = synth.with_form_field(work / "duz_form" / "girdi" / "TR002-P00-00222RA.pdf")
    d = audit_one(auditor, src)
    assert d.pages[0].fields["PARCA_ADI"].raw == "FORM ALANLI PLAKA"
    wr = write_corrected(d, [edit_for(d, 1, "PARCA_ADI", "FORM ALANI GÜNCELLENDİ")], work / "duz_form" / "cikti", auditor=auditor)
    checks_ok(wr)
    with fitz.open(wr.output_path) as o:
        vals = [w.field_value for w in o[0].widgets()]
        assert "FORM ALANI GÜNCELLENDİ" in vals


def test_rotated_edit(work, auditor):
    rot = synth.to_rotated(synth.make_doc([synth.spec(values={"PARCA_NO": "TR002-P00-00222"})]))
    src = synth.save(rot, work / "duz_donuk" / "girdi" / "TR002-P00-00222RA.pdf")
    d = audit_one(auditor, src)
    wr = write_corrected(d, [edit_for(d, 1, "PARCA_NO", "TR002-P00-00222RA")], work / "duz_donuk" / "cikti", auditor=auditor)
    checks_ok(wr)
    assert {f.rule_id for f in wr.resolved} == {"R-ID-02"}


def test_name_conflict_cancel_and_failed_save(work, auditor):
    src = synth.drawing(work / "duz_cakisma" / "girdi" / "TR002-P00-00222RA.pdf", values={"TARIH": "7.03.2026"})
    d = audit_one(auditor, src)
    e = [edit_for(d, 1, "TARIH", "07.03.2026")]
    out = work / "duz_cakisma" / "cikti"
    w1 = write_corrected(d, e, out, auditor=auditor)
    checks_ok(w1)
    h1 = sha(w1.output_path)
    w2 = write_corrected(d, e, out, auditor=auditor)
    checks_ok(w2)
    assert w2.output_path != w1.output_path and "surum_002" in w2.output_path
    assert sha(w1.output_path) == h1                                 # var olan dosyanın üzerine yazılmadı
    before = sorted(p.name for p in out.rglob("*"))
    w3 = write_corrected(d, e, out, auditor=auditor, cancel=lambda: True)
    assert not w3.ok and "İptal" in w3.message
    w4 = write_corrected(d, e, out, auditor=auditor, _fail_save=True)
    assert not w4.ok and "yarım dosya bırakılmadı" in w4.message
    assert sorted(p.name for p in out.rglob("*")) == before          # iptal/hata: yeni/yarım dosya yok
    assert not list(out.rglob(".gecici_*"))
    # kaynakla aynı klasör reddedilir
    w5 = write_corrected(d, e, src.parent, auditor=auditor)
    assert not w5.ok and "kaynak" in w5.message.lower()


def test_unfittable_value_reported(work, auditor):
    src = synth.drawing(work / "duz_sigma" / "TR002-P00-00222RA.pdf")
    d = audit_one(auditor, src)
    e = edit_for(d, 1, "OLCEK", "1:5 (ANA GÖRÜNÜŞ) VE 2:1 (DETAY B) ÖLÇEKLERİ")
    with fitz.open(src) as doc:
        outs = apply_in_memory(doc, [e])
    assert not outs[0].ok and "sığmıyor" in outs[0].message


def test_draft_undo_cancel():
    dr = Draft()
    a = Edit("x.pdf", 1, "TARIH", "TARIH", (0, 0, 1, 1), None, "7.03.2026", "07.03.2026")
    b = Edit("x.pdf", 2, "TARIH", "TARIH", (0, 0, 1, 1), None, "7.03.2026", "07.03.2026")
    dr.add(a)
    dr.add(b)
    assert len(dr.edits) == 2 and dr.edits[0].page == 1          # sayfaya özel; diğer sayfaya yayılmaz
    dr.undo()
    assert len(dr.edits) == 1
    dr.cancel()
    assert dr.edits == []
    dr.undo()
    assert len(dr.edits) == 1


def test_revision_block_explicit_free_region_edit(work, auditor):
    src = synth.drawing(work / "duz_rev" / "girdi" / "TR002-P00-00222RA.pdf",
                        values={"PARCA_NO": "TR002-P00-00222RA"})
    d = audit_one(auditor, src)
    W = synth.A3[0]
    rx1 = W - 10 * synth.MM
    rx0 = rx1 - 300
    ry0 = 10 * synth.MM
    rect = (rx0, ry0 + 14, rx0 + 40, ry0 + 28)              # revizyon bloğunun ilk satırındaki REV hücresi
    key = auditor.add_free_region(d, 1, rect, "Revizyon bloğu — REV")
    fv = d.pages[0].fields[key]
    assert fv.raw == "RA", fv.raw
    e = Edit(d.doc_key, 1, key, fv.label, fv.cell, fv.label_rect, fv.raw, "RB", "Revizyon bloğu açıkça seçildi")
    wr = write_corrected(d, [e], work / "duz_rev" / "cikti", auditor=auditor)
    checks_ok(wr)
    with fitz.open(wr.output_path) as o:
        pa = PageAnalysis(o[0], use_ocr=False)
        assert [w.text for w in pa.words_in(rect)] == ["RB"]
    # parça kodu revizyonu değişip blok seçilmezse gereken işlem bildirilir
    d2 = audit_one(auditor, synth.drawing(work / "duz_rev2" / "girdi" / "TR002-P00-00222RA.pdf"))
    wr2 = write_corrected(d2, [edit_for(d2, 1, "PARCA_NO", "TR002-P00-00222RB")], work / "duz_rev2" / "cikti",
                          auditor=auditor, new_filename="TR002-P00-00222RB.pdf")
    checks_ok(wr2)
    assert wr2.output_path.endswith("TR002-P00-00222RB.pdf")
    assert "revizyon" in wr2.revision_note.lower()

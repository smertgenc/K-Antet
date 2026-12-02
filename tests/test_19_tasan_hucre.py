"""Kullanıcı hatası (2026-11-25): komşu hücreye taşan metin varken düzeltme yazılamıyordu.

PARCA ADI metni MALZEME hücresine taşıyor. Taşan sözcükler kendi alanına (PARCA ADI) ait sayılmalı; MALZEME
düzeltmesi MALZEME hücresine yazılmalı; PARCA ADI düzeltmesi eski metnin taşan kısmını da kaldırmalı; dokunulmayan
bir alan hiçbir zaman sessizce bozulmamalı.
"""
import pymupdf as fitz
import pytest

from antet.editor import Edit, write_corrected
from tests import synth
from tests.conftest import audit_one

LONG = "ÇOK UZUN BİR PARÇA ADI HÜCREYİ AŞAR ŞEKİLDE YAZILMIŞ DEĞER"
MAT = "EN 10025-2 S355J2"


@pytest.fixture(scope="module")
def doc(work, auditor):
    p = synth.drawing(work / "tasan_hucre" / "girdi" / "TR002-P00-00500RA.pdf",
                      values={"PARCA_NO": "TR002-P00-00500RA", "PARCA_ADI": LONG, "MALZEME": MAT})
    return audit_one(auditor, p)


def _edit(d, key, new):
    fv = d.pages[0].fields[key]
    return Edit(d.doc_key, 1, key, fv.label, fv.cell, fv.label_rect, fv.raw, new, "test")


def _fields(auditor, path):
    f = audit_one(auditor, path).pages[0].fields
    return f["PARCA_ADI"].raw, f["MALZEME"].raw


def test_overflowing_words_belong_to_their_own_field(doc):
    f = doc.pages[0].fields
    assert f["MALZEME"].raw == MAT
    assert f["PARCA_ADI"].raw == LONG


@pytest.mark.parametrize("name,changes", [
    ("parca_adi", {"PARCA_ADI": "AYŞE ÖRNEK"}),
    ("ikisi", {"PARCA_ADI": "AYŞE ÖRNEK", "MALZEME": "EN 10025-2 S275JR"}),
])
def test_edit_replaces_overflowing_text(doc, work, auditor, name, changes):
    wr = write_corrected(doc, [_edit(doc, k, v) for k, v in changes.items()], work / "tasan_hucre" / f"cikti_{name}")
    assert wr.ok, wr.message
    pa, mal = _fields(auditor, wr.output_path)
    assert pa == changes["PARCA_ADI"] and mal == changes.get("MALZEME", MAT)
    with fitz.open(wr.output_path) as o:
        assert "YAZILMIŞ" not in o[0].get_text()                      # eski metnin taşan kısmı da kalktı


def test_edit_next_to_foreign_overflow_keeps_it(doc, work, auditor):
    """Yalnız MALZEME düzeltilir: üst üste binen PARCA ADI taşması silinip aynen geri yazılır, bozulmaz."""
    wr = write_corrected(doc, [_edit(doc, "MALZEME", "EN 10025-2 S275JR")], work / "tasan_hucre" / "cikti_malzeme")
    assert wr.ok, wr.message
    pa, mal = _fields(auditor, wr.output_path)
    assert mal == "EN 10025-2 S275JR" and pa == LONG


def test_untouched_field_damage_is_never_published(doc, work, monkeypatch):
    """Güvenlik ağı: komşu metin geri yazılamazsa dokunulmayan alan denetimi yakalar, PDF yayımlanmaz."""
    from antet import editor
    monkeypatch.setattr(editor, "_restore_words", lambda *a, **k: None)
    wr = write_corrected(doc, [_edit(doc, "PARCA_ADI", "AYŞE ÖRNEK")], work / "tasan_hucre" / "cikti_ag")
    assert not wr.ok and not wr.output_path
    assert "dokunulmayan antet alanları" in wr.message and "MALZEME" in wr.message, wr.message


def test_short_value_in_large_cell_passes_visibility(work, auditor):
    """Tarama bulgusu (2026-11-25): büyük NOTLAR hücresine kısa değer yazılınca 'görüntüde değer yok' diye reddediliyordu."""
    d = audit_one(auditor, synth.drawing(work / "tasan_hucre" / "notlar" / "TR002-P00-00222RA.pdf"))
    fv = d.pages[0].fields["NOTLAR"]
    assert fv.found and fv.state == "value"
    wr = write_corrected(d, [_edit(d, "NOTLAR", "NOT: DENEME")], work / "tasan_hucre" / "cikti_notlar")
    assert wr.ok, wr.message
    with fitz.open(wr.output_path) as o:
        assert "NOT: DENEME" in o[0].get_text()


def test_neighbor_text_outside_cell_is_never_rewritten(work, auditor):
    """Kullanıcı hatası (2026-11-25 21:10): gerçek çizimde komşu etiketler ('TARİH / DATE', 'ÖLÇEK / SCALE') silinip başka
    yazı tipiyle yeniden yazılıyor, zincirleme yayılıyordu. Kural: düzenlenen hücrenin dışındaki metne asla dokunulmaz."""
    from antet.pageanalysis import PageAnalysis
    base = synth.drawing(work / "komsu" / "a" / "TR002-P00-00222RA.pdf")
    fv = audit_one(auditor, base).pages[0].fields["SAYFA"]
    with fitz.open(base) as doc:
        pa = PageAnalysis(doc[0], use_ocr=False)
        vch = [c for c in pa.chars if fv.cell[0] <= c.origin[0] <= fv.cell[2] and fv.cell[1] <= c.origin[1] <= fv.cell[3]
               and c.size > 6 and not c.c.isspace()]
    oy, size, x0 = vch[0].origin[1], vch[0].size, min(c.rect[0] for c in vch)
    band_low = oy - 0.1 * size                       # editörün ilk bandının alt kenarı
    S = 20.0                                         # komşu yazı: kutusunun üstü banda girer, merkezi hücrenin altında
    probe = synth.drawing(work / "komsu" / "b" / "p.pdf", shapes=[{"kind": "text", "p": (x0, 500), "t": "KOMSU", "size": S}])
    with fitz.open(probe) as doc:
        kc = [c for c in PageAnalysis(doc[0], use_ocr=False).chars if c.c == "K" and abs(c.size - S) < 0.5][0]
    asc = kc.origin[1] - kc.rect[1]
    base_y = band_low - 0.5 + asc
    p2 = synth.drawing(work / "komsu" / "c" / "TR002-P00-00222RA.pdf",
                       shapes=[{"kind": "text", "p": (x0, base_y), "t": "KOMSU", "size": S}])
    d = audit_one(auditor, p2)
    with fitz.open(p2) as doc:
        before = [(w.text, tuple(round(v, 1) for v in w.rect)) for w in PageAnalysis(doc[0], use_ocr=False).words
                  if w.text == "KOMSU"]
    assert before and before[0][1][1] < band_low < before[0][1][3]       # ön koşul: komşu kutusu banda değiyor
    assert before[0][1][1] + before[0][1][3] > 2 * fv.cell[3] - 2        # merkezi hücrenin dışında (altında)
    wr = write_corrected(d, [_edit(d, "SAYFA", "2/2")], work / "komsu" / "cikti")
    # MuPDF kutusu (ham yazı tipi yüksekliği) hesaba katıldığı için komşuya değmeyen bant bulunur: yazma başarılı
    assert wr.ok, wr.message
    with fitz.open(wr.output_path) as o:
        after = [(w.text, tuple(round(v, 1) for v in w.rect)) for w in PageAnalysis(o[0], use_ocr=False).words
                 if w.text == "KOMSU"]
    assert after == before                                              # komşu yazı birebir yerinde, yeniden yazılmadı


def test_user_case_edit_set_changes_nothing_else(work, auditor):
    """Kullanıcı hatası (2026-11-25 21:10), aynı düzenleme kümesi: PARCA NO '---' → 'test 1', MALZEME '---' → '' (boş),
    SAYFA → '1/1'. Yazma başarılı olmalı ve sayfada eski/yeni değer sözcükleri dışında HİÇBİR sözcük (etiketler dahil)
    yer, metin veya boyut olarak değişmemeli."""
    from collections import Counter

    from antet.pageanalysis import PageAnalysis
    p = synth.drawing(work / "kullanici" / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "---", "MALZEME": "---"})
    d = audit_one(auditor, p)
    old_sayfa = d.pages[0].fields["SAYFA"].raw

    def words(path):
        with fitz.open(path) as doc:
            return Counter((w.text, tuple(round(v, 1) for v in w.rect), round(w.size, 1))
                           for w in PageAnalysis(doc[0], use_ocr=False).words if w.source == "vector")

    before = words(p)
    edits = [_edit(d, "PARCA_NO", "test 1"), _edit(d, "MALZEME", ""), _edit(d, "SAYFA", "1/1")]
    wr = write_corrected(d, edits, work / "kullanici" / "cikti")
    assert wr.ok, wr.message
    after = words(wr.output_path)
    gone = {t for (t, _r, _s) in (before - after)}
    new = {t for (t, _r, _s) in (after - before)}
    assert gone <= {"---", *old_sayfa.split()}, gone                 # yalnız eski değerler kalktı
    assert new <= {"test", "1", "1/1"}, new                           # yalnız yeni değerler eklendi
    f = audit_one(auditor, wr.output_path).pages[0].fields
    assert f["PARCA_NO"].raw == "test 1" and f["SAYFA"].raw == "1/1" and not (f["MALZEME"].raw or "").strip()

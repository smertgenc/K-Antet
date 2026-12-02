"""Ek prompt Bölüm D — toplu dönüşüm (B.4–B.7, C: Tablo 6–8). Sentetik PDF ve Excel ile gerçek işlem yolu."""
import hashlib
import re

import fitz
import pytest
from openpyxl import Workbook, load_workbook

from antet import kodexcel as kx
from antet import koddonusum as kd
from antet import kodtoplu as kt
from antet.report import export_conversion_xlsx, export_conversion_pdf, T6_TITLE, T7_TITLE, T8_TITLE, CONV_SHEETS
from tests import synth

LONG = "EN 10025-2 S355J2 + EN 10204 3.1 SERTİFİKALI, KUMLANMIŞ VE ASTARLI, ÖZEL PAKETLEME"
EXCEL = [("PARCA NO", "TR002-P00-00222RA", "TR002-P00-00522RA"),    # 2: dosya adı önerisi, BOM'da geçiyor
         ("MALZEME", "S235JR", "S355J2"),                            # 3: çok belge
         ("MALZEME", "C45", "C45E"),                                 # 4: kullanıcı atlar
         ("MALZEME", "AISI 304", LONG),                              # 5: sığmaz
         ("PARCA ADI", "BAĞLANTI PLAKASI", "BAĞLANTI LAMASI"),       # 6: üçüncü alan türü
         ("MALZEME", "X5CrNi18-10", "X2CrNi18-9")]                   # 7: hiçbir PDF'de yok


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


@pytest.fixture(scope="module")
def setup(work, auditor):
    root = work / "toplu"
    g = root / "girdi"
    v = lambda pn, **kw: {"PARCA_NO": pn, **kw}  # noqa: E731
    synth.drawing(g / "TR002-P00-00222RA.pdf")
    synth.drawing(g / "TR002-P00-00223RA.pdf", values=v("TR002-P00-00223RA", MALZEME="S235JR"))
    synth.drawing(g / "TR002-P00-00224RA.pdf", values=v("TR002-P00-00224RA", MALZEME="S235JR", PARCA_ADI="MİL"))
    synth.drawing(g / "TR002-P00-00225RA.pdf", values=v("TR002-P00-00225RA", MALZEME="C45", PARCA_ADI="PİM"))
    synth.drawing(g / "TR002-P00-00226RA.pdf", values=v("TR002-P00-00226RA", MALZEME="AISI 304"))
    synth.save(synth.to_scanned(synth.make_doc([synth.spec(values=v("TR002-P00-00227RA", MALZEME="S235JR"))]), noise=False),
               g / "TR002-P00-00227RA.pdf")
    synth.save(synth.make_doc([synth.spec(values=v("TR002-P00-00228RA", MALZEME="S235JR", SAYFA="1/2")),
                               synth.spec(values=v("TR002-P00-00228RA", MALZEME="S235JR", SAYFA="2/2"))]),
               g / "TR002-P00-00228RA.pdf")
    synth.zip_package(g / "paket.zip", {"TR002-P00-00229RA.pdf": synth.pdf_bytes(values=v("TR002-P00-00229RA", MALZEME="S235JR"))})
    synth.drawing(g / "TR002-A00-00300RA.pdf", bom=True, values=v("TR002-A00-00300RA", MALZEME="", PARCA_ADI="MONTAJ"))
    synth.drawing(g / "TR002-P00-00231RA.pdf", values=v("TR002-P00-00231RA", MALZEME="S275JR"))
    synth.drawing(g / "TR002-P00-00232RA.pdf", values=v("TR002-P00-00232RA", MALZEME="S275JR", PARCA_ADI="PİM"))
    wb = Workbook()
    ws = wb.active
    ws.append(["Alan", "Eski Değer", "Yeni Değer"])
    for r in EXCEL:
        ws.append(list(r))
    xl = root / "excel" / "donusum.xlsx"
    xl.parent.mkdir(parents=True, exist_ok=True)
    wb.save(xl)
    run = auditor.audit_paths([str(g)])
    srcs = sorted(p for p in g.rglob("*") if p.is_file())
    return root, run, xl, {p: _sha(p) for p in srcs}


def _preview(run, xl):
    tbl = kx.read_table(xl)
    mp = kx.suggest_mapping(tbl.headers)
    pv = kd.build_preview(run.docs, kx.build_rows(tbl, mp), kd.ConvOptions(change_type="Kod/isim dönüşümü"))
    kd.estimate_fit(pv, run.docs)
    return tbl, mp, pv


def _doc(run, part):
    return next(d for d in run.docs if part in d.doc_key)


def test_batch_conversion_end_to_end(setup, auditor):
    root, run, xl, shas = setup
    assert len(run.docs) >= 10
    xl_sha = _sha(xl)
    tbl, mp, pv = _preview(run, xl)
    for m in pv.matches:
        if 4 in m.excel_rows:
            m.selected = False                                           # kullanıcı atladı
    m5 = [m for m in pv.matches if 5 in m.excel_rows]
    assert m5 and all(m.status == kd.S_NOFIT and not m.selected for m in m5)
    assert {m.field for m in pv.matches} >= {"PARCA_NO", "MALZEME", "PARCA_ADI"}
    br = kt.run_batch(pv, root / "cikti", auditor=auditor, table=tbl, mapping=mp, user="test")
    assert re.fullmatch(r"Kod_Donusumu_\d{8}_\d{6}", br.out_dir.name) and not br.cancelled
    res = {(r.match.doc_key, r.match.page, r.match.field): r for r in br.results}
    # onaylananlar yazıldı ve doğrulandı; PARCA NO değişen belge yeni kodla adlandırıldı
    d1 = _doc(run, "00222RA")
    r1 = res[(d1.doc_key, 1, "PARCA_NO")]
    assert r1.result == "Uygulandı ve doğrulandı" and r1.output.endswith("TR002-P00-00522RA.pdf"), (r1.result, r1.output)
    with fitz.open(r1.output) as o:
        t = o[0].get_text()
    assert "TR002-P00-00522RA" in t and "BAĞLANTI LAMASI" in t
    for f in ("CIZEN", "KONTROL", "ONAY", "TARIH"):                     # kimlik alanları değişmez
        assert d1.pages[0].fields[f].raw in t, f
    d7 = _doc(run, "00228RA")
    assert [res[(d7.doc_key, p, "MALZEME")].result for p in (1, 2)] == ["Uygulandı ve doğrulandı"] * 2
    dz = _doc(run, "paket.zip!/")
    assert res[(dz.doc_key, 1, "MALZEME")].result == "Uygulandı ve doğrulandı"
    # atlanan ve sığmayan yazılmaz; yalnız tam uygulanabilen belgeler üretilir
    d4, d5 = _doc(run, "00225RA"), _doc(run, "00226RA")
    assert res[(d4.doc_key, 1, "MALZEME")].result == "Atlandı (kullanıcı)" and not res[(d4.doc_key, 1, "MALZEME")].output
    assert res[(d5.doc_key, 1, "MALZEME")].result == "Sığmadı" and not res[(d5.doc_key, 1, "MALZEME")].output
    r5b = res[(d5.doc_key, 1, "PARCA_ADI")]                              # uygulanabilir ama belge tam değil
    assert r5b.result.startswith("Hata") and "uygulanamayan" in r5b.result and not r5b.output
    produced = {p.name for p in br.out_dir.rglob("*.pdf")}
    assert "TR002-P00-00225RA.pdf" not in produced and "TR002-P00-00226RA.pdf" not in produced
    assert not list(br.out_dir.rglob(".gecici_*"))
    # kaynaklar ve Excel değişmedi
    assert {p: _sha(p) for p in shas} == shas and _sha(xl) == xl_sha
    # manifest
    man = br.manifest_data()
    assert man["excel"]["sha256"] == xl_sha and man["docs"][d1.doc_key]["source_sha256"] == d1.sha256
    assert man["docs"][d1.doc_key]["durum"] == "tamam"
    # rapor: Tablo 6–8 toplamları önizlemeyle tutar
    cr = kt.conversion_report(pv, br)
    assert len(cr.t6) == len(pv.matches)
    assert sum(cr.summary["sonuc"].values()) == len(cr.t6)
    assert cr.summary["sonuc"]["Uygulandı ve doğrulandı"] == sum(1 for r in br.results if r.result == "Uygulandı ve doğrulandı")
    assert any(r[0] == 7 and "bulunamadı" in r[4] for r in cr.t7)
    bom = [r for r in cr.t8 if r[3] == "BOM"]
    assert bom and bom[0][0] == "TR002-P00-00222RA" and "00300RA" in bom[0][1] and bom[0][4].startswith("Hayır")
    assert "montaj" in bom[0][5].lower()
    assert any(r[3] == "Dosya adı" and "00222RA" in r[1] for r in cr.t8)
    # Excel kopyası
    wc = load_workbook(br.excel_copy).active
    hdr = [c.value for c in wc[1]]
    assert hdr[-3:] == ["Durum", "Eşleşen Sayfa Sayısı", "Not"]
    col = {h: i + 1 for i, h in enumerate(hdr)}
    st = {r: wc.cell(row=r, column=col["Durum"]).value for r in range(2, 8)}
    assert st[3] == "Uygulandı" and st[4] == "Atlandı (kullanıcı)" and st[5] == "Sığmadı" and st[7] == "Eşleşmedi"
    assert wc.cell(row=3, column=col["Eşleşen Sayfa Sayısı"]).value >= 5
    # dışa aktarım
    x = export_conversion_xlsx(cr, br.out_dir / "rapor" / "donusum_raporu.xlsx")
    wbx = load_workbook(x)
    for key, title in (("t6", T6_TITLE), ("t7", T7_TITLE), ("t8", T8_TITLE)):
        assert wbx[CONV_SHEETS[key]]["A1"].value == title
        assert wbx[CONV_SHEETS[key]].max_row - 2 == len(getattr(cr, key))
    pdf = export_conversion_pdf(cr, br.out_dir / "rapor" / "donusum_raporu.pdf")
    with fitz.open(pdf) as doc:
        text = " ".join(" ".join(p.get_text() for p in doc).split())
    assert T6_TITLE in text and T8_TITLE in text


def test_cancel_and_resume_leave_no_partial_files(setup, auditor):
    root, run, xl, shas = setup
    docs = [d for d in run.docs if any(k in d.doc_key for k in ("00223RA", "00224RA", "00231RA"))]
    tbl = kx.read_table(xl)
    mp = kx.suggest_mapping(tbl.headers)
    pv = kd.build_preview(docs, kx.build_rows(tbl, mp))
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 1                                            # ilk belgeden sonra iptal

    br = kt.run_batch(pv, root / "cikti_iptal", auditor=None, table=tbl, mapping=mp, cancel=cancel)
    assert br.cancelled
    done = [p for p in br.out_dir.rglob("*.pdf")]
    assert len(done) == 1 and not list(br.out_dir.rglob(".gecici_*"))
    man = br.manifest_data()
    assert man["iptal"] and man["kalinan"]
    mtime = done[0].stat().st_mtime_ns
    br2 = kt.run_batch(pv, root / "cikti_iptal", auditor=None, table=tbl, mapping=mp, resume=br.out_dir)
    assert not br2.cancelled and br2.out_dir == br.out_dir
    assert len(list(br2.out_dir.rglob("*.pdf"))) == 3                    # 00223, 00224 (MALZEME) ve 00231 (PARCA ADI)
    assert done[0].stat().st_mtime_ns == mtime                           # doğrulanmış çıktı yeniden üretilmedi
    assert {p: _sha(p) for p in shas} == shas


def test_bom_rows_written_only_when_selected(setup):
    root, run, xl, shas = setup
    mon = _doc(run, "00300RA")
    tbl = kx.read_table(xl)
    mp = kx.suggest_mapping(tbl.headers)
    rows = kx.build_rows(tbl, mp)
    assert not [m for m in kd.build_preview([mon], rows).matches if m.location == "BOM"]
    pv = kd.build_preview([mon], rows, kd.ConvOptions(include_bom=True))
    (m,) = [m for m in pv.matches if m.location == "BOM"]
    assert m.current == "TR002-P00-00222RA" and m.new_value == "TR002-P00-00522RA" and m.kind == "Tam" and m.selected
    assert "montaj" in m.rev_note.lower()
    kd.estimate_fit(pv, [mon])
    assert m.fit.startswith("Sığar")
    br = kt.run_batch(pv, root / "cikti_bom", table=tbl, mapping=mp)
    (r,) = [x for x in br.results if x.match is m]
    assert r.result == "Uygulandı ve doğrulandı", r.result
    with fitz.open(r.output) as o:
        t = o[0].get_text()
    assert "TR002-P00-00522RA" in t and "TR002-P00-00223RA" in t and "TR002-P00-00222RA" not in t
    assert any(w[3] == "BOM" and w[4] == "Evet" for w in br.where_used)
    assert {p: _sha(p) for p in shas} == shas

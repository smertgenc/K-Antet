"""Kabul testi: Envanter."""
from antet.inventory import build_inventory
from antet.model import RES_UNREAD, RES_OUT
from antet.report import build_report, check_totals
from tests import synth
from tests.conftest import audit_one


def _tree(root):
    synth.drawing(root / "a" / "b" / "TR002-P00-00222RA.PDF")              # büyük harfli uzantı, iç içe klasör
    same = synth.pdf_bytes(values={"PARCA_NO": "TR002-P00-00500RA"})
    (root / "a").mkdir(parents=True, exist_ok=True)
    (root / "c").mkdir(parents=True, exist_ok=True)
    (root / "a" / "TR002-P00-00500RA.pdf").write_bytes(same)               # aynı ad, farklı klasör
    (root / "c" / "TR002-P00-00500RA.pdf").write_bytes(same)               # aynı bayt + aynı ad
    (root / "c" / "kopya.pdf").write_bytes(same)                           # aynı bayt, farklı ad
    member = synth.pdf_bytes()
    inner = synth.zip_bytes({"ic/TR002-P00-00222RA.pdf": member})
    synth.zip_package(root / "paket.zip", {
        "hat2/TR002-P00-00222RA.pdf": member,
        "hat3/TR002-P00-00222RA.pdf": member,
        "alt/ic.zip": inner,
        "../kacak.pdf": member,
        "beni_oku.txt": b"metin",
    })
    synth.portfolio(root / "portfoy.pdf", {"TR002-P00-00222RA.pdf": member,
                                           "TR002-P00-00500RA.pdf": same})
    merged = synth.make_doc([synth.spec(values={"SAYFA": f"{i}/3"}) for i in (1, 2, 3)])
    synth.save(merged, root / "birlesik.pdf")
    synth.corrupt(root / "bozuk.pdf")
    synth.encrypted(root / "sifreli.pdf")
    (root / "arsiv.7z").write_bytes(b"7z\xbc\xaf\x27\x1c")


def test_inventory_counts_and_paths(work):
    root = work / "envanter"
    _tree(root)
    inv = build_inventory([str(root), str(root / "a" / "TR002-P00-00500RA.pdf")])
    keys = [i.doc_key for i in inv.items]
    # klasör + aynı dosya ayrıca seçildi: tek mantıksal girdi
    assert sum(k.endswith("a/TR002-P00-00500RA.pdf") for k in keys) == 1
    # farklı klasörlerde aynı ad / aynı bayt ayrı satır
    assert any(k.endswith("c/TR002-P00-00500RA.pdf") for k in keys)
    assert any(k.endswith("c/kopya.pdf") for k in keys)
    # büyük harfli uzantı
    assert any(k.endswith("b/TR002-P00-00222RA.PDF") for k in keys)
    # ZIP üyeleri sanal yolla, ZIP'in kendisi PDF sayılmaz
    assert any(k.endswith("paket.zip!/hat2/TR002-P00-00222RA.pdf") for k in keys)
    assert any(k.endswith("paket.zip!/hat3/TR002-P00-00222RA.pdf") for k in keys)
    assert any(k.endswith("paket.zip!/alt/ic.zip!/ic/TR002-P00-00222RA.pdf") for k in keys)
    assert not any(k.endswith("paket.zip") for k in keys)
    # arşiv dışına çıkan yol ve tanınan ama desteklenmeyen kapsayıcı görünür
    probs = {(p[1], p[2]) for p in inv.problems}
    assert any("dışına" in why for _k, why in probs)
    assert any("7z" in kind for kind, _w in probs)
    # portföy: dış PDF + 2 gömülü PDF
    assert any(k.endswith("portfoy.pdf") for k in keys)
    assert sum("portfoy.pdf!/" in k for k in keys) == 2
    # toplam mantıksal PDF: 4 + 3 (zip) + 3 (portföy) + birlesik + bozuk + sifreli
    assert len(keys) == 13, keys


def test_inventory_audit_pages_and_broken(work, auditor):
    root = work / "envanter"
    run = auditor.audit_paths([str(root)])
    by = {d.doc_key.split("/")[-1] if "!/" not in d.doc_key else d.doc_key: d for d in run.docs}
    merged = next(d for d in run.docs if d.doc_key.endswith("birlesik.pdf"))
    assert merged.page_count == 3 and len(merged.pages) == 3 and all(p.visually_inspected for p in merged.pages)
    broken = next(d for d in run.docs if d.doc_key.endswith("bozuk.pdf"))
    assert broken.status == RES_UNREAD and broken.page_count is None and broken.error
    enc = next(d for d in run.docs if d.doc_key.endswith("sifreli.pdf"))
    assert enc.status == RES_UNREAD and enc.encrypted and "Parola" in enc.error
    outer = next(d for d in run.docs if d.doc_key.endswith("portfoy.pdf"))
    assert outer.status == RES_OUT and outer.pages[0].in_scope is False
    rep = build_report(run)
    assert check_totals(rep) == []
    assert any(r[2] == "Bilinmiyor" for r in rep.t1)
    total_pages = sum(d.page_count or 0 for d in run.docs)
    assert rep.summary["toplam_sayfa"] == total_pages
    # birleştirilmiş belgede her sayfa kendi antediyle; doğru sayfa numaraları hata üretmez
    assert not [f for f in merged.errors if f.rule_id == "R-PG-01"], [f.error for f in merged.errors]

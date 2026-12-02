"""Özellik taraması: bir klasördeki bütün çizimlerde uygulamanın temel özelliklerini gerçek işlem yoluyla dener.

Denenenler: denetim; düzenlenebilir her antet alanının tek tek düzeltilip yazılması ve doğrulanması; Excel/PDF rapor;
Excel ile kod dönüşümü (eşleştirme, önizleme, toplu uygulama, Tablo 6–8, Excel kopyası). Kaynak dosyalara yazılmaz;
çıktılar geçici klasöre gider. Yalnız özet ve başarısızlar yazdırılır.

Kullanım: .venv\\Scripts\\python.exe tools\\ozellik_tarama.py [klasör]   (varsayılan: ornekler)
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openpyxl import Workbook  # noqa: E402

from antet import kodexcel as kx  # noqa: E402
from antet import koddonusum as kd  # noqa: E402
from antet import kodtoplu as kt  # noqa: E402
from antet.audit import Auditor  # noqa: E402
from antet.editor import Edit, write_corrected  # noqa: E402
from antet.model import ED_OK  # noqa: E402
from antet.report import build_report, check_totals, export_conversion_pdf, export_conversion_xlsx, export_pdf, export_xlsx  # noqa: E402

NEW_VALUES = {"TARIH": "01.02.2026", "SAYFA": "1/1", "OLCEK": "1:2", "BOYUT": "A3", "AGIRLIK": "1,25",
              "YUZEY_ALANI": "0,0500", "PARCA_NO": None, "MALZEME": "EN 10025-2 S275JR", "KAPLAMA": "YK01",
              "TOLERANS": "ISO 2768-mK", "EBATLAR": "10x20x30", "REFERANS": "TR002-P00-09999RA", "NOTLAR": "NOT: DENEME",
              "PARCA_ADI": "DENEME PARCASI"}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "ornekler"
    shas = {p: _sha(p) for p in src.rglob("*") if p.is_file()}
    tmp = Path(tempfile.mkdtemp(prefix="ozellik_tarama_"))
    fails: list[str] = []
    n_ok = 0
    aud = Auditor()
    run = aud.audit_paths([str(src)])
    print(f"Denetim: {len(run.docs)} belge, {sum(len(d.pages) for d in run.docs)} sayfa")
    for d in run.docs:
        if d.error:
            fails.append(f"DENETİM {d.doc_key}: {d.error}")
    # 1) her düzenlenebilir alan tek tek
    for d in run.docs:
        for p in d.pages:
            for key, fv in (p.fields or {}).items():
                if not fv.found or fv.editability != ED_OK or not fv.cell or key.startswith("MANUAL"):
                    continue
                new = NEW_VALUES.get(key)
                if key == "PARCA_NO":
                    new = (fv.raw or "TR002-P00-00000RA").replace("0", "9", 1) if fv.state == "value" else "TR002-P00-09990RA"
                if not new or new == fv.raw:
                    continue
                e = Edit(d.doc_key, p.page, key, fv.label, fv.cell, fv.label_rect, fv.raw, new, "tarama")
                out = tmp / "duzeltme" / f"{Path(d.doc_key).stem}_{p.page}_{key}"
                try:
                    wr = write_corrected(d, [e], out, auditor=None)
                except Exception as ex:  # noqa: BLE001
                    fails.append(f"YAZMA {d.doc_key} s.{p.page} {key}: istisna {type(ex).__name__}: {ex}")
                    continue
                if wr.ok:
                    n_ok += 1
                else:
                    fails.append(f"YAZMA {d.doc_key} s.{p.page} {key} ('{fv.raw}' → '{new}'): {wr.message[:300]}")
    print(f"Alan düzeltmeleri: {n_ok} başarılı, {sum(1 for f in fails if f.startswith('YAZMA'))} başarısız")
    # 2) raporlar
    try:
        rep = build_report(run)
        probs = check_totals(rep)
        if probs:
            fails.append("RAPOR toplam tutarsızlığı: " + "; ".join(probs))
        export_xlsx(rep, tmp / "rapor" / "rapor.xlsx")
        export_pdf(rep, tmp / "rapor" / "rapor.pdf")
        print(f"Rapor: Tablo 1–5 dışa aktarıldı ({len(rep.t2)} hata satırı, {len(rep.t5)} taşma satırı)")
    except Exception as ex:  # noqa: BLE001
        fails.append(f"RAPOR istisna {type(ex).__name__}: {ex}")
    # 3) kod dönüşümü
    try:
        wb = Workbook()
        ws = wb.active
        ws.append(["Alan", "Eski Değer", "Yeni Değer"])
        mats = sorted({p.fields["MALZEME"].raw for d in run.docs for p in d.pages
                       if p.fields.get("MALZEME") is not None and p.fields["MALZEME"].state == "value"})
        for m in mats[:3]:
            ws.append(["MALZEME", m, m + " +Z"])
        ws.append(["MALZEME", "YOK-BU-KOD", "X"])
        xl = tmp / "liste.xlsx"
        wb.save(xl)
        tbl = kx.read_table(xl)
        mp = kx.suggest_mapping(tbl.headers)
        pv = kd.build_preview(run.docs, kx.build_rows(tbl, mp), kd.ConvOptions(change_type="Kod/isim dönüşümü"))
        kd.estimate_fit(pv, run.docs)
        br = kt.run_batch(pv, tmp / "donusum", table=tbl, mapping=mp, user="tarama")
        cr = kt.conversion_report(pv, br)
        export_conversion_xlsx(cr, tmp / "donusum_rapor.xlsx")
        export_conversion_pdf(cr, tmp / "donusum_rapor.pdf")
        bad = [r for r in br.results if r.result.startswith("Hata")]
        for r in bad:
            fails.append(f"DÖNÜŞÜM {r.match.doc_key} s.{r.match.page} {r.match.field}: {r.result[:300]}")
        print(f"Kod dönüşümü: {len(pv.matches)} eşleşme, sonuç {cr.summary['sonuc']}")
    except Exception as ex:  # noqa: BLE001
        fails.append(f"DÖNÜŞÜM istisna {type(ex).__name__}: {ex}")
    # 4) kaynaklar değişmedi
    changed = [str(p) for p, h in shas.items() if _sha(p) != h]
    if changed:
        fails.append("KAYNAK DEĞİŞTİ: " + ", ".join(changed))
    print(f"Kaynak dosyalar: {'değişmedi' if not changed else 'DEĞİŞTİ'}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"SONUÇ: {'BAŞARILI' if not fails else f'{len(fails)} sorun'}")
    for f in fails:
        print("  - " + f)
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Giriş noktası: arayüz (varsayılan) veya komut satırı denetimi.

  K-Antet.exe                             → arayüz
  K-Antet.exe --denetle KLASÖR --rapor ÇIKTI_KLASÖRÜ
  K-Antet.exe --kendini-sina              → kurulum testi (OCR, font, katalog)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cli(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="K-Antet", description="Teknik resim antet denetimi")
    ap.add_argument("--denetle", nargs="+", help="Klasör/PDF/ZIP yolları")
    ap.add_argument("--rapor", help="Raporların yazılacağı klasör")
    ap.add_argument("--kendini-sina", "--self-test", dest="kendini_sina", nargs="?", const="-",
                    metavar="SONUC_DOSYASI",
                    help="Dağıtım bileşenlerini sına (sonuç isteğe bağlı dosyaya yazılır); çıkış kodu 0 = başarılı")
    args = ap.parse_args(argv)
    if args.kendini_sina:
        return self_test(None if args.kendini_sina == "-" else args.kendini_sina)
    if not args.denetle:
        from .gui import main
        return main()
    from .audit import Auditor
    from .report import build_report, export_xlsx, export_pdf, check_totals
    from .refstore import RefStore
    from .catalog import load_catalog
    cat = load_catalog()
    refs = RefStore(cat)
    run = Auditor(cat).audit_paths(args.denetle, reference_hashes=refs.hashes(),
                                   progress=lambda s: print(f"\r{s['pages_inspected']}/{s['pages_total']} sayfa · {s['current'][:60]}", end="", flush=True))
    print()
    rep = build_report(run, cat)
    for d in run.docs:
        print(f"{d.status:24} {len(d.errors):3} hata  {d.doc_key}")
    probs = check_totals(rep)
    if probs:
        print("TUTARSIZLIK:", probs)
    if args.rapor:
        out = Path(args.rapor)
        print("XLSX:", export_xlsx(rep, out / "antet_raporu.xlsx"))
        print("PDF :", export_pdf(rep, out / "antet_raporu.pdf"))
    return 0


def self_test(out_file: str | None = None) -> int:
    import pymupdf as fitz
    from . import config, ocr
    from .catalog import load_catalog
    lines = []

    def say(*a):
        line = " ".join(str(x) for x in a)
        lines.append(line)
        if sys.stdout is not None:
            try:
                print(line)
            except Exception:  # noqa: BLE001
                pass

    ok = True
    cat = load_catalog()
    say("Katalog:", cat.version, cat.reference_label())
    say("Tesseract:", config.tesseract_cmd(), "| tessdata:", config.tessdata_dir())
    try:
        doc = fitz.open()
        p = doc.new_page(width=420, height=80)
        p.insert_font(fontname="n", fontbuffer=fitz.Font("notos").buffer)
        p.insert_text((10, 50), "ÇİZEN KONTROL 12.03.2026", fontname="n", fontsize=20)
        png = p.get_pixmap(dpi=300, colorspace=fitz.csGRAY).tobytes("png")
        txt = ocr.ocr_text(png, psm=7).strip()
        say("OCR (tur+eng):", txt)
        ok &= "ÇİZEN" in txt and "12.03.2026" in txt
    except Exception as e:  # noqa: BLE001
        say("OCR HATASI:", e)
        ok = False
    try:
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")       # öz test pencere açmaz
        os.environ.setdefault("K_ANTET_ANIMASYON", "0")
        import tempfile as _tf
        os.environ["K_ANTET_AYAR_DIZINI"] = _tf.mkdtemp(prefix="k_antet_sina_ayar_")   # kullanıcı ayarına dokunmaz
        from PySide6.QtGui import QFont, QFontInfo
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        say("Qt: PySide6 yüklendi")
        from .ui_theme import load_fonts
        for fam in load_fonts():
            got = QFontInfo(QFont(fam)).family()
            say(f"Yazı tipi {fam}:", "✓" if got == fam else f"✗ (çözülen: {got})")
            ok &= got == fam
        from . import gui
        from tests.ui.layout_check import PAGES, check_widgets
        gui.setup_app(app)
        w = gui.MainWindow()
        w.resize(1366, 728)
        w.show()
        app.processEvents()
        probs = {}
        for pg in PAGES:
            w.navigate(pg)
            for _ in range(3):
                app.processEvents()
            bad = check_widgets(w)
            if bad:
                probs[pg] = bad
        w.close()
        if probs:
            say("Yerleşim:", f"{len(probs)} sayfada sorun:", "; ".join(f"{k}: {v[0]}" for k, v in probs.items()))
            ok = False
        else:
            say("Yerleşim:", f"{len(PAGES)} sayfa, sorun yok")
    except Exception as e:  # noqa: BLE001
        say("Qt/YERLEŞİM HATASI:", e)
        ok = False
    say("Font: Noto Sans", "✓" if fitz.Font("notos").has_glyph(ord("ş")) else "✗")
    # uçtan uca: sentetik çizim → denetim → düzeltme → yeni PDF → yeniden denetim → rapor
    try:
        import tempfile
        from tests import synth
        from .audit import Auditor
        from .editor import Edit, write_corrected
        from .report import build_report, export_xlsx, export_pdf, check_totals
        tmp = Path(tempfile.mkdtemp(prefix="antet_sina_"))
        src = synth.drawing(tmp / "girdi" / "TR002-P00-00222RA.pdf",
                            values={"PARCA_NO": "TR002-P00-00222", "TARIH": "7.03.2026"})
        aud = Auditor(cat)
        run = aud.audit_paths([str(tmp / "girdi")])
        d = run.docs[0]
        say("Denetim:", d.status, [f"{f.severity} {f.rule_id}" for f in d.errors])
        edits = []
        for f in d.errors:
            fv = d.pages[f.page - 1].fields[f.field_key]
            edits.append(Edit(d.doc_key, f.page, f.field_key, fv.label, fv.cell, fv.label_rect, fv.raw,
                              f.suggestion.split("  ")[0], f.rule_id))
        wr = write_corrected(d, edits, tmp / "cikti", auditor=aud)
        say("Düzeltilmiş PDF:", "yazıldı" if wr.ok else "YAZILMADI", wr.output_path or wr.message)
        say("Kontroller:", sum(1 for c in wr.checks if c[1]), "/", len(wr.checks), "geçti; giderilen",
            len(wr.resolved), "kalan", len(wr.remaining), "yeni", len(wr.new))
        rep = build_report(run, cat)
        x = export_xlsx(rep, tmp / "rapor" / "antet_raporu.xlsx")
        pdf = export_pdf(rep, tmp / "rapor" / "antet_raporu.pdf")
        say("Rapor:", x.name, x.stat().st_size, "bayt;", pdf.name, pdf.stat().st_size, "bayt; toplam tutarlılığı:",
            "tamam" if not check_totals(rep) else check_totals(rep))
        ok &= wr.ok and len(wr.resolved) == len(edits) and not check_totals(rep)
        say("Örnek klasör:", tmp)
    except Exception as e:  # noqa: BLE001
        import traceback
        say("UÇTAN UCA HATA:", e, traceback.format_exc()[-600:])
        ok = False
    say("SONUÇ:", "BAŞARILI" if ok else "BAŞARISIZ")
    if out_file:
        Path(out_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(cli())

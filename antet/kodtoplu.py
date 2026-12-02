"""Excel ile toplu kod dönüşümü — uygulama, nerede kullanılıyor, dönüşüm raporu ve Excel kopyası (ek prompt B.3,
B.5–B.7). PDF'e yazma yalnız `editor.write_corrected` üzerinden yapılır; bu modül yazma kodu içermez."""
from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import hashlib
import io
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .config import user_name
from . import kodexcel as kx
from .koddonusum import (BOUND_L, BOUND_R, S_FAIL, S_NOFIT, S_OK, S_SETTING, S_VERIFY, Match, Preview, _edit,
                         _in_scope)

R_OK, R_SKIP, R_NOFIT, R_VERIFY, R_ERR = ("Uygulandı ve doğrulandı", "Atlandı (kullanıcı)", "Sığmadı",
                                          "Doğrulanması gerekiyor", "Hata")


@dataclass
class ConvResult:
    match: Match
    result: str
    written: str = ""
    output: str = ""


@dataclass
class BatchResult:
    out_dir: Path
    results: list
    where_used: list = field(default_factory=list)
    cancelled: bool = False
    manifest: Path | None = None
    excel_copy: Path | None = None
    user: str = ""

    def manifest_data(self) -> dict:
        return json.loads(self.manifest.read_text(encoding="utf-8")) if self.manifest else {}


def _base_result(m: Match) -> str:
    if m.status == S_NOFIT:
        return R_NOFIT
    if m.status == S_FAIL:
        return f"{R_ERR}: {m.fit}"
    if m.status == S_VERIFY:
        return R_VERIFY
    if m.status == S_SETTING:
        return f"{R_ERR}: revizyon eki ayarı seçilmedi"
    return R_SKIP


def _basename(p: str) -> str:
    return p.replace("\\", "/").rsplit("/", 1)[-1] if p else ""


def run_batch(pv: Preview, out_root, auditor=None, catalog=None, table=None, mapping=None, user: str = "",
              cancel=lambda: False, resume=None) -> BatchResult:
    """Onaylanan değişiklikleri belge belge yazar (geçici dosya → doğrulama → yerine koyma, editor.write_corrected).
    Manifest her belgeden sonra güncellenir; iptal belgeler arasında yapılır, yarım belge kalmaz; aynı girdilerle
    yeniden başlatmada doğrulanmış çıktılar yeniden üretilmez."""
    from .catalog import load_catalog
    from .editor import suggested_filename, write_corrected
    cat = catalog or load_catalog()
    identity = set(kx.conv_settings(cat)["identity_fields"])
    user = user or user_name()
    now = dt.datetime.now()
    if resume:
        out = Path(resume)
    else:
        out = Path(out_root) / f"Kod_Donusumu_{now:%Y%m%d_%H%M%S}"
        n = 2
        while out.exists():
            out = Path(out_root) / f"Kod_Donusumu_{now:%Y%m%d_%H%M%S}_{n}"
            n += 1
    out.mkdir(parents=True, exist_ok=True)
    mpath = out / "manifest.json"
    settings = dataclasses.asdict(pv.options)
    excel = {"ad": Path(table.path).name, "sha256": table.sha256} if table is not None else {}
    man = {"excel": excel, "ayarlar": settings, "sutun_esleme": dict(mapping or {}), "kullanici": user,
           "baslangic": now.isoformat(timespec="seconds"), "docs": {}, "iptal": False, "kalinan": None}
    if resume and mpath.exists():
        old = json.loads(mpath.read_text(encoding="utf-8"))
        if old.get("excel") != excel or old.get("ayarlar") != settings:
            raise ValueError("Yeniden başlatma için aynı Excel dosyası ve aynı ayarlar gerekir.")
        man["docs"], man["baslangic"] = dict(old.get("docs", {})), old.get("baslangic", man["baslangic"])

    def save():
        kx._atomic_write_text(mpath, json.dumps(man, ensure_ascii=False, indent=1))

    by_doc: dict = {}
    for m in pv.matches:
        by_doc.setdefault(m.doc_key, []).append(m)
    results, cancelled = [], False
    for dk, ms in by_doc.items():
        d = pv.docs[dk]
        if not cancelled and cancel():
            cancelled, man["iptal"], man["kalinan"] = True, True, dk
        if cancelled:
            results += [ConvResult(m, f"{R_ERR}: işlem iptal edildi, belge işlenmedi") for m in ms]
            continue
        rec = man["docs"].get(dk)
        if rec and rec.get("durum") == "tamam" and rec.get("source_sha256") == d.sha256 and Path(rec["cikti"]).exists():
            done = {(p, f) for p, f in rec.get("uygulanan", [])}
            results += [ConvResult(m, R_OK, m.new_value, rec["cikti"]) if (m.page, m.field) in done
                        else ConvResult(m, _base_result(m)) for m in ms]
            continue
        sel = [m for m in ms if m.selected and m.status == S_OK and m.field not in identity]
        bad = [m for m in ms if m.status in (S_NOFIT, S_FAIL)]
        if not sel:
            results += [ConvResult(m, _base_result(m)) for m in ms]
            man["docs"][dk] = {"durum": "uretilmedi", "source_sha256": d.sha256, "neden": "uygulanacak değişiklik yok"}
            save()
            continue
        if bad and pv.options.policy == "tam_belge":
            why = f"{R_ERR}: belgede uygulanamayan değişiklik var (yalnız tüm değişiklikleri uygulanabilen belgeler üretilir)"
            results += [ConvResult(m, why if m in sel else _base_result(m)) for m in ms]
            man["docs"][dk] = {"durum": "uretilmedi", "source_sha256": d.sha256, "neden": "uygulanamayan değişiklik"}
            save()
            continue
        edits = [_edit(m, d) for m in sel]
        wr = write_corrected(d, edits, out, catalog=cat, auditor=auditor, new_filename=suggested_filename(edits, d))
        if wr.ok:
            results += [ConvResult(m, R_OK, m.new_value, wr.output_path) if m in sel else ConvResult(m, _base_result(m))
                        for m in ms]
            man["docs"][dk] = {"durum": "tamam", "source_sha256": d.sha256, "cikti": wr.output_path,
                               "cikti_sha256": hashlib.sha256(Path(wr.output_path).read_bytes()).hexdigest(),
                               "uygulanan": [[m.page, m.field] for m in sel]}
        else:
            outs = {(o.edit.page, o.edit.field_key): o for o in (wr.outcomes or [])}
            for m in ms:
                if m not in sel:
                    results.append(ConvResult(m, _base_result(m)))
                    continue
                o = outs.get((m.page, m.field))
                nofit = o is not None and not o.ok and o.fit is not None and not o.fit.fits
                results.append(ConvResult(m, R_NOFIT if nofit else f"{R_ERR}: {wr.message}"))
            man["docs"][dk] = {"durum": "hata", "source_sha256": d.sha256, "neden": wr.message}
        save()
    man["bitis"] = dt.datetime.now().isoformat(timespec="seconds")
    save()
    br = BatchResult(out, results, cancelled=cancelled, manifest=mpath, user=user)
    br.where_used = find_where_used(pv, results)
    if table is not None:
        br.excel_copy = write_excel_copy(table, pv, results, out)
    return br


# ------------------------------------------------------------------ nerede kullanılıyor (B.3)

def _region_texts(d) -> dict:
    import fitz
    from .editor import source_bytes
    out = {}
    try:
        doc = fitz.open(stream=source_bytes(d), filetype="pdf")
    except Exception:  # noqa: BLE001
        return out
    with doc:
        for p in d.pages:
            regs = dict(getattr(p, "regions", None) or [])
            for loc, rect in (("BOM", regs.get("BOM") or p.bom),
                              ("Revizyon bloğu", regs.get("Revizyon bloğu") or p.revision_block)):
                if rect and 0 < p.page <= doc.page_count:
                    pg = doc[p.page - 1]
                    out[(p.page, loc)] = pg.get_text("text", clip=fitz.Rect(rect) * pg.derotation_matrix)
    return out


def find_where_used(pv: Preview, results: list | None = None) -> list:
    """PARCA NO dönüşümünde eski kodun geçişleri: [Eski Kod, PDF, Sayfa, Konum, Değiştirildi mi, Revizyon Notu].
    Taranmış sayfada metin katmanı yoksa BOM ve revizyon bloğu aranamaz."""
    rows = [r for r in kx.applicable(pv.rows, pv.options.chain_mode) if r.field == "PARCA_NO"]
    if not rows:
        return []
    applied = {(x.match.doc_key, x.match.page, x.match.field): x for x in results or [] if x.result == R_OK}
    texts = {dk: _region_texts(d) for dk, d in pv.docs.items()}
    out = []
    for r in rows:
        code = kx._key(r.old)
        rx = re.compile(BOUND_L + re.escape(code) + r"(R[A-Z])?" + BOUND_R)
        for dk, d in pv.docs.items():
            if not _in_scope(r.scope, d):
                continue
            if rx.search(d.name or ""):
                pn = [x for (k, _p, f), x in applied.items() if k == dk and f == "PARCA_NO"]
                ch = f"Evet (yeni ad: {_basename(pn[0].output)})" if pn else "Hayır"
                out.append([code, dk, "—", "Dosya adı", ch, "Dosya adı yeni kodla aynı olmalı (TA100 kriter 2)"])
            for p in d.pages:
                for fk, loc in (("PARCA_NO", "Antet"), ("REFERANS", "Antet"), ("NOTLAR", "NOTLAR")):
                    fv = (p.fields or {}).get(fk)
                    if fv is not None and fv.found and fv.raw and rx.search(fv.raw):
                        ch = "Evet" if (dk, p.page, fk) in applied else "Hayır"
                        out.append([code, dk, p.page, loc, ch, f"{fv.label or fk} hücresi"])
                for loc in ("BOM", "Revizyon bloğu"):
                    t = texts.get(dk, {}).get((p.page, loc), "")
                    if not (t and rx.search(t)):
                        continue
                    if loc == "BOM":
                        done = [x for (k, pg_, f), x in applied.items() if k == dk and pg_ == p.page
                                and f.startswith("MANUAL:BOM") and rx.search(x.match.current)]
                        ch = ("Evet" if done else "Hayır (seçilmedi veya uygulanamadı)") if pv.options.include_bom                             else "Hayır (BOM satırını değiştir seçilmedi; yalnız raporlandı)"
                        note = "Parça listesi değişikliği bu montaj resminde revizyon gerektirir (TA100)"
                    else:
                        ch = "Hayır (sağ üst blok kaydı ayrıca seçilmeden yazılmaz)"
                        note = "Blok güncellenirse eski revizyon açıklaması kaldırılır, yenisi eklenir (TA100 kriter 34)"
                    out.append([code, dk, p.page, loc, ch, note])
    return out


# ------------------------------------------------------------------ dönüşüm raporu (B.7, Tablo 6–8)

@dataclass
class ConvReport:
    t6: list
    t7: list
    t8: list
    summary: dict
    lines: list


def _bucket(result: str) -> str:
    return result if result in (R_OK, R_SKIP, R_NOFIT, R_VERIFY) else R_ERR


def settings_text(st: dict) -> str:
    """Dönüşüm ayarlarının okunur Türkçe özeti (rapor ve ekran için)."""
    chain = {None: "seçilmedi (zincir satırları uygulanmaz)", "tek_adim": "yalnız tek adım",
             "sonuna_kadar": "zinciri sonuna kadar uygula"}
    rev = {None: "seçilmedi (revizyon ekli eşleşmeler uygulanmaz)", "tasi": "eski eki yeni koda taşı",
           "kaldir": "eki kaldır", "excel": "Excel'deki değeri kullan"}
    pol = {"tam_belge": "yalnız tüm değişiklikleri uygulanabilen belgeler", "uygulanabilen": "uygulanabilenlerle üret"}
    parts = [f"Değişiklik türü: {st.get('change_type') or 'seçilmedi'}",
             f"Zincir satırları: {chain.get(st.get('chain_mode'), st.get('chain_mode'))}",
             f"Revizyon eki: {rev.get(st.get('rev_suffix'), st.get('rev_suffix'))}",
             f"BOM satırları: {'değiştirilir' if st.get('include_bom') else 'değiştirilmez (yalnız raporlanır)'}",
             f"Sağ üst revizyon bloğu: {'güncelleme istendi (Kaynak çizim gerekli)' if st.get('update_rev_block') else 'güncellenmez'}",
             f"Yarım belge: {pol.get(st.get('policy'), st.get('policy'))}"]
    if st.get("min_conf") is not None:
        parts.append(f"OCR güven eşiği: {st['min_conf']}")
    return " · ".join(parts)


def conversion_report(pv: Preview, br: BatchResult) -> ConvReport:
    rowmap = {r.row: r for r in pv.rows}

    def xl(rows, attr):
        return " | ".join(getattr(rowmap[i], attr).text for i in rows if i in rowmap)

    t6 = [[", ".join(str(i) for i in x.match.excel_rows), x.match.field_label, xl(x.match.excel_rows, "old"),
           xl(x.match.excel_rows, "new"), x.match.doc_key, x.match.page, x.match.kind, x.match.current, x.written,
           x.match.fit or "—", x.result, _basename(x.output)] for x in br.results]
    t7 = [[i.row, i.field, i.old, i.new, i.problem, i.status] for i in pv.issues]
    t7 += [[r.row, r.field_label, r.old.text, r.new.text, "Hiçbir PDF'de bulunamadı", "Eşleşmedi"] for r in pv.unmatched_rows]
    t7.sort(key=lambda r: r[0])
    sonuc = {k: 0 for k in (R_OK, R_SKIP, R_NOFIT, R_VERIFY, R_ERR)}
    for x in br.results:
        sonuc[_bucket(x.result)] += 1
    blocked = {i.row for i in pv.issues if i.blocking and not (i.kind == "Zincir" and pv.options.chain_mode)}
    matched = {i for m in pv.matches for i in m.excel_rows}
    man = br.manifest_data()
    docs = man.get("docs", {})
    summary = {"excel_satir": len(pv.rows), "gecerli": len(pv.rows) - len(blocked), "gecersiz": len(blocked),
               "eslesen_satir": len(matched), "eslesmeyen_satir": len(pv.unmatched_rows), "sonuc": sonuc,
               "uretilen_pdf": len({x.output for x in br.results if x.output}), "excel": man.get("excel", {}),
               "sutun_esleme": man.get("sutun_esleme", {}), "ayarlar": man.get("ayarlar", {}), "kullanici": br.user,
               "kaynak_sha256": {k: v.get("source_sha256") for k, v in docs.items()},
               "cikti_sha256": {v["cikti"]: v.get("cikti_sha256") for v in docs.values() if v.get("cikti")},
               "zaman": dt.datetime.now().isoformat(timespec="seconds"), "iptal": br.cancelled}
    ex = summary["excel"]
    lines = [["Excel dosyası", f"{ex.get('ad', '—')} (SHA-256 {ex.get('sha256', '—')})"],
             ["Excel satır sayısı", summary["excel_satir"]],
             ["Geçerli / geçersiz satır", f"{summary['gecerli']} / {summary['gecersiz']}"],
             ["Eşleşen / eşleşmeyen satır", f"{summary['eslesen_satir']} / {summary['eslesmeyen_satir']}"]]
    lines += [[f"  {k}", v] for k, v in sonuc.items()]
    lines += [["Üretilen PDF", summary["uretilen_pdf"]],
              ["Sütun eşlemesi", ", ".join(f"{kx.ROLE_LABELS.get(k, k)} ← {v}" for k, v in summary["sutun_esleme"].items())],
              ["Ayarlar", settings_text(summary["ayarlar"])],
              ["İşlem zamanı / kullanıcı", f"{summary['zaman']} / {summary['kullanici']}"],
              ["İptal", "Evet" if br.cancelled else "Hayır"]]
    lines += [[f"  Kaynak {k}", v] for k, v in summary["kaynak_sha256"].items()]
    lines += [[f"  Çıktı {k}", v] for k, v in summary["cikti_sha256"].items()]
    return ConvReport(t6, t7, list(br.where_used), summary, lines)


# ------------------------------------------------------------------ Excel kopyası (durum sütunları)

def _row_status(r, pv: Preview, results: list) -> tuple:
    probs = [i.problem for i in pv.issues if i.row == r.row and i.blocking
             and not (i.kind == "Zincir" and pv.options.chain_mode)]
    ms = [x for x in results if r.row in x.match.excel_rows]
    pages = len({(x.match.doc_key, x.match.page) for x in ms})
    if probs:
        return "Geçersiz", 0, "; ".join(probs)
    if not ms:
        return "Eşleşmedi", 0, "Hiçbir PDF'de bulunamadı"
    res = [x.result for x in ms]
    if R_OK in res:
        st = "Uygulandı"
    elif all(x == R_SKIP for x in res):
        st = R_SKIP
    elif R_NOFIT in res:
        st = R_NOFIT
    elif R_VERIFY in res:
        st = R_VERIFY
    else:
        st = R_ERR
    return st, pages, "; ".join(sorted({x for x in res if x != R_OK}))


def write_excel_copy(table, pv: Preview, results: list, out_dir) -> Path:
    """Kullanıcının Excel'inin KOPYASINA her satırın sonucunu ek sütunlarla yazar; özgün dosyaya yazılmaz."""
    src = Path(table.path)
    status = {r.row: _row_status(r, pv, results) for r in pv.rows}
    extra = ["Durum", "Eşleşen Sayfa Sayısı", "Not"]
    target = Path(out_dir) / f"{src.stem}_sonuclu{'.csv' if table.fmt == 'csv' else src.suffix}"
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=".gecici_", suffix=target.suffix)
    os.close(fd)
    if table.fmt == "csv":
        text = src.read_bytes().decode("utf-8-sig")
        first = text.splitlines()[0] if text else ""
        delim = ";" if first.count(";") >= first.count(",") else ","
        grid = list(csv.reader(io.StringIO(text), delimiter=delim))
        for i, row in enumerate(grid, start=1):
            if i == table.header_row:
                row += extra
            elif i in status:
                row += [str(v) for v in status[i]]
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=delim).writerows(grid)
    else:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(src.read_bytes()), keep_vba=table.fmt == "xlsm")
        ws = wb[table.sheet]
        c0 = len(table.headers) + 1
        for j, h in enumerate(extra):
            ws.cell(row=table.header_row, column=c0 + j, value=h)
        for rn, vals in status.items():
            for j, v in enumerate(vals):
                ws.cell(row=rn, column=c0 + j, value=v)
        for rn in {r.row for r in table.rows} - set(status):
            ws.cell(row=rn, column=c0, value="Gizli satır – dahil edilmedi")
        wb.save(tmp)
    os.replace(tmp, target)
    return target

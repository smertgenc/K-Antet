"""Ek prompt Bölüm D — Excel okuma ve doğrulama (B.1, B.2). Sentetik Excel dosyaları testte üretilir."""
import datetime as dt

import pytest
from openpyxl import Workbook, load_workbook

from antet import kodexcel as kx

H = ["Alan Adı", "Old Part No", "New Part No", "Açıklama"]


def _wb(path, rows, headers=H, title_rows=2):
    """title_rows=2: 1. satır başlık yazısı, 2. satır sütun başlıkları, veri 3. satırdan başlar."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Dönüşüm"
    for i in range(title_rows - 1):
        ws.append([f"Kod dönüşüm listesi {i + 1}"])
    ws.append(headers)
    for r in rows:
        ws.append(r)
    wb.save(path)
    return wb, ws


def _sample(path):
    rows = [
        ["PARCA NO", "TR002-P00-00222RA", "TR002-P00-00500RA", "geçerli"],      # 3
        ["PARCA NO", 222, "TR002-P00-00501RA", "baştaki sıfır kaybı"],          # 4
        ["PARCA NO", 123000.0, "TR002-P00-00502RA", "bilimsel"],                # 5
        ["PARCA NO", dt.datetime(2022, 3, 1), "TR002-P00-00503RA", "tarih"],    # 6
        ["MALZEME", "S235JR ", "S355J2", "bölünemez boşluk"],              # 7
        ["PARCA NO", "TR002–P00-00300RA", "TR002-P00-00504RA", "farklı tire"],  # 8
        ["PARCA NO", "=B3&\"X\"", "TR002-P00-00505RA", "formül"],              # 9
        ["MALZEME", "S275JR", "S275J0", "gizli satır"],                         # 10
        ["MALZEME", "C45", "C45E", "birleşik"],                                 # 11
        ["MALZEME", "C45", "42CrMo4", "birleşik / çelişki"],                    # 12
        ["PARCA NO", "TR002-P00-00600RA", "TR002-P00-00601RA", "zincir 1"],     # 13
        ["PARCA NO", "TR002-P00-00601RA", "TR002-P00-00602RA", "zincir 2"],     # 14
        ["MALZEME", "AISI 304", "AISI 316", "takas 1"],                         # 15
        ["MALZEME", "AISI 316", "AISI 304", "takas 2"],                         # 16
        ["REFERANS", "TR002-P00-00700RA", "TR002-P00-00700RA", "eski=yeni"],    # 17
        ["PARCA NO", "TR002-P00-00222RA", "TR002-P00-00500RA", "birebir tekrar"],  # 18
    ]
    wb, ws = _wb(path, rows)
    ws["B5"].number_format = "0.00E+00"
    ws.row_dimensions[10].hidden = True
    ws.merge_cells("D11:D12")
    wb.save(path)
    return path


def _by_row(issues):
    out = {}
    for i in issues:
        out.setdefault(i.row, []).append(i.problem)
    return out


def test_suspicious_cells_reported_with_row_numbers_not_corrected(tmp_path):
    src = _sample(tmp_path / "liste.xlsx")
    before = src.read_bytes()
    tbl = kx.read_table(src)
    assert tbl.header_row == 2 and tbl.headers == H
    mp = kx.suggest_mapping(tbl.headers)
    assert mp["alan"] == "Alan Adı" and mp["eski"] == "Old Part No" and mp["yeni"] == "New Part No"
    rows = kx.build_rows(tbl, mp, include_hidden=True)
    by = {r.row: r for r in rows}
    # ham ve görünen değer ayrı; hiçbiri düzeltilmez
    assert by[4].old.raw == 222 and by[4].old.text == "222"
    assert by[5].old.shown == "1.23E+05" and by[5].old.text == "123000"
    assert by[7].old.text == "S235JR "
    assert by[8].old.text == "TR002–P00-00300RA"
    assert by[9].old.formula and by[9].old.raw is None
    iss = _by_row(kx.validate(rows))
    assert any("baştaki sıfır" in p for p in iss[4])
    assert any("Bilimsel gösterim" in p for p in iss[5])
    assert any("Tarihe dönüşmüş" in p for p in iss[6])
    assert any("Bölünemez boşluk" in p for p in iss[7])
    assert any("Farklı tire" in p for p in iss[8])
    assert any("Değer okunamadı" in p for p in iss[9])
    assert any("Gizli satır" in p for p in iss[10])
    assert any("Birleşik hücre" in p for p in iss[11]) and any("Birleşik hücre" in p for p in iss[12])
    assert any("Çelişki" in p for p in iss[11]) and any("Çelişki" in p for p in iss[12])
    assert any("Zincir" in p for p in iss[13]) and any("Zincir" in p for p in iss[14])
    assert any("Takas" in p for p in iss[15]) and any("Takas" in p for p in iss[16])
    assert not any("Zincir" in p for p in iss[15] + iss[16])
    assert any("Etkisiz satır" in p for p in iss[17])
    assert any("Tekrarlanan satır" in p for p in iss[18])
    assert 3 not in iss
    # kaynak Excel'e yazılmadı
    assert src.read_bytes() == before
    # uygulanabilirlik: şüpheli, okunamayan, çelişkili, zincir (seçimsiz) ve etkisiz satırlar uygulanmaz
    ok = {r.row for r in kx.applicable(rows)}
    assert 3 in ok and 15 in ok and 16 in ok
    assert not ok & {4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 17, 18}
    ok_chain = {r.row for r in kx.applicable(rows, chain_mode="tek_adim")}
    assert {13, 14} <= ok_chain


def test_hidden_rows_excluded_unless_selected(tmp_path):
    src = _sample(tmp_path / "liste.xlsx")
    tbl = kx.read_table(src)
    assert 10 in tbl.hidden_rows and "D11:D12" in tbl.merged
    rows = kx.build_rows(tbl, kx.suggest_mapping(tbl.headers))
    assert 10 not in {r.row for r in rows}


def test_user_correction_is_logged(tmp_path):
    src = _sample(tmp_path / "liste.xlsx")
    tbl = kx.read_table(src)
    rows = kx.build_rows(tbl, kx.suggest_mapping(tbl.headers), include_hidden=True)
    r4 = next(r for r in rows if r.row == 4)
    log = tmp_path / "islem_gecmisi.jsonl"
    kx.correct(r4, "eski", "TR002-P00-00222RA", user="test", log_path=log)
    assert r4.old.text == "TR002-P00-00222RA" and r4.old.corrected_from == "222"
    assert "222" in log.read_text(encoding="utf-8")
    assert 4 not in {i.row for i in kx.validate([r4]) if i.blocking}


def test_header_row_detection_mapping_profile_and_field_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(kx, "_profiles_path", lambda: tmp_path / "profiller.json")
    p = tmp_path / "farkli.xlsx"
    _wb(p, [["S235JR", "S355J2"], ["TR002-P00-00222RA", "TR002-P00-00500RA"]], headers=["Mevcut Kod", "Yeni Kod"],
        title_rows=3)
    tbl = kx.read_table(p)
    assert tbl.header_row == 3
    mp = kx.suggest_mapping(tbl.headers)
    assert mp.get("eski") == "Mevcut Kod" and mp.get("yeni") == "Yeni Kod" and "alan" not in mp
    # Alan sütunu yoksa kullanıcı bütün dosya için alan seçer
    with pytest.raises(ValueError):
        kx.build_rows(tbl, mp)
    rows = kx.build_rows(tbl, mp, default_field="MALZEME")
    assert {r.field for r in rows} == {"MALZEME"} and [r.row for r in rows] == [4, 5]
    # onaylanan eşleme profil olarak kaydedilir ve aynı başlıklarda önerilir
    kx.save_profile("Tedarikçi listesi", tbl.headers, mp)
    assert kx.find_profile(["Mevcut Kod", "Yeni Kod"])[0] == "Tedarikçi listesi"
    assert kx.find_profile(["Başka", "Başlık"]) is None


def test_identity_fields_and_unknown_field_rejected(tmp_path):
    p = tmp_path / "kimlik.xlsx"
    _wb(p, [["ÇİZEN", "A. Yılmaz", "B. Kaya", ""], ["TARIH", "01.01.2026", "02.01.2026", ""],
            ["RENK", "Kırmızı", "Mavi", ""]])
    tbl = kx.read_table(p)
    iss = _by_row(kx.validate(kx.build_rows(tbl, kx.suggest_mapping(tbl.headers))))
    assert any("değiştirilemez" in x for x in iss[3]) and any("değiştirilemez" in x for x in iss[4])
    assert any("Dönüştürülemeyen alan" in x for x in iss[5])


def test_new_value_format_warnings(tmp_path):
    p = tmp_path / "bicim.xlsx"
    _wb(p, [["PARCA NO", "TR002-P00-00222RA", "ABC-123", ""], ["PARCA NO", "TR002-P00-00223RA", "TR002-P00-00224RA_01", ""],
            ["MALZEME", "S235JR", "TEDARIKCI4 0123456789", ""]])
    tbl = kx.read_table(p)
    issues = kx.validate(kx.build_rows(tbl, kx.suggest_mapping(tbl.headers)))
    iss = _by_row(issues)
    assert any("biçim" in x.lower() for x in iss[3])                  # uyarı, engel değil
    assert all(not i.blocking for i in issues if i.row == 3)
    assert 4 not in iss                                                # _01 dummy eki geçerli
    assert any("malzeme tanımı" in x.lower() for x in iss[5])


def test_csv_and_xls_detection(tmp_path):
    c = tmp_path / "liste.csv"
    c.write_text("Alan;Eski Değer;Yeni Değer\nMALZEME;S235JR;S355J2\nPARCA NO;00222;TR002-P00-00500RA\n", encoding="utf-8")
    tbl = kx.read_table(c)
    rows = kx.build_rows(tbl, kx.suggest_mapping(tbl.headers))
    assert [r.old.text for r in rows] == ["S235JR", "00222"]           # CSV'de baştaki sıfır korunur
    x = tmp_path / "eski.xls"
    x.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504)
    assert kx.detect_format(x) == "xls"
    with pytest.raises(kx.ExcelError, match=r"\.xlsx olarak kaydedin"):
        kx.read_table(x)


def test_template_download(tmp_path):
    p = kx.write_template(tmp_path / "Kod_Donusum_Sablonu.xlsx")
    ws = load_workbook(p).active
    hdr = [c.value for c in ws[1]]
    assert hdr == ["Alan", "Eski Değer", "Yeni Değer", "Eski Parça Adı", "Yeni Parça Adı", "Kapsam", "Değişiklik Türü",
                   "Revizyon Açıklaması", "Değişiklik No", "Not"]
    dv = [d for d in ws.data_validations.dataValidation if "A2" in str(d.sqref)]
    assert dv and all(f in dv[0].formula1 for f in ("PARCA NO", "MALZEME", "REFERANS", "PARCA ADI"))
    mp = kx.suggest_mapping(hdr)
    assert mp["eski"] == "Eski Değer" and mp["eski_ad"] == "Eski Parça Adı" and mp["tur"] == "Değişiklik Türü"

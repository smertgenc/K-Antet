"""Excel ile toplu kod dönüşümü — girdi okuma ve doğrulama (ek prompt B.1, B.2).

Excel bir referans girdisidir; çizim envanterine ve denetim sayımlarına girmez. Kaynak Excel salt okunur açılır
(bayt olarak okunur, dosyaya hiç yazılmaz). Kodlar kendiliğinden düzeltilmez: şüpheli hücre ham değeri ve olası
nedeniyle raporlanır; kullanıcı düzeltirse düzeltme işlem geçmişine yazılır.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .textnorm import fold


class ExcelError(Exception):
    """Excel dosyası okunamadı veya desteklenmeyen biçimde."""


ROLES = ("alan", "eski", "yeni", "eski_ad", "yeni_ad", "kapsam", "tur", "rev_aciklama", "degisiklik_no", "not")
ROLE_LABELS = {"alan": "Alan", "eski": "Eski Değer", "yeni": "Yeni Değer", "eski_ad": "Eski Parça Adı",
               "yeni_ad": "Yeni Parça Adı", "kapsam": "Kapsam", "tur": "Değişiklik Türü",
               "rev_aciklama": "Revizyon Açıklaması", "degisiklik_no": "Değişiklik No", "not": "Not"}
TEMPLATE_HEADERS = [ROLE_LABELS[r] for r in ROLES]

# başlık önerisi: önce özel (ad, açıklama) roller, sonra kod rolleri; eşleme kullanıcı onayına sunulur
_SYNONYMS = [
    ("eski_ad", ["ESKI PARCA ADI", "ESKI AD", "MEVCUT PARCA ADI", "OLD PART NAME", "OLD NAME"]),
    ("yeni_ad", ["YENI PARCA ADI", "YENI AD", "NEW PART NAME", "NEW NAME"]),
    ("rev_aciklama", ["REVIZYON ACIKLAMASI", "REVIZYON NOTU", "REV ACIKLAMA", "REVISION DESCRIPTION", "REVISION NOTE"]),
    ("degisiklik_no", ["DEGISIKLIK NO", "DEGISIKLIK NUMARASI", "CHANGE NO", "CHANGE NUMBER", "ECN", "ECO"]),
    ("tur", ["DEGISIKLIK TURU", "CHANGE TYPE"]),
    ("kapsam", ["KAPSAM", "SCOPE"]),
    ("eski", ["ESKI KOD", "ESKI DEGER", "ESKI MALZEME NO", "ESKI MALZEME", "ESKI PARCA NO", "MEVCUT KOD",
              "MEVCUT DEGER", "OLD PART NO", "OLD PART NUMBER", "OLD CODE", "OLD VALUE", "ESKI", "OLD"]),
    ("yeni", ["YENI KOD", "YENI DEGER", "YENI MALZEME NO", "YENI MALZEME", "YENI PARCA NO", "NEW PART NO",
              "NEW PART NUMBER", "NEW CODE", "NEW VALUE", "YENI", "NEW"]),
    ("alan", ["ALAN", "ALAN ADI", "ALAN TURU", "FIELD", "FIELD NAME"]),
    ("not", ["NOT", "NOTLAR", "NOTE", "NOTES", "ACIKLAMA"]),
]

DASHES = {"‐": "U+2010", "‑": "U+2011 bölünemez tire", "‒": "U+2012", "–": "U+2013 –",
          "—": "U+2014 —", "―": "U+2015", "−": "U+2212 eksi"}
INVISIBLE = {"​", "‌", "‍", "‎", "‏", "⁠", "﻿", "­"}

DEFAULT_CONV = {"fields": ["PARCA_NO", "MALZEME", "REFERANS", "PARCA_ADI"],
                "identity_fields": ["CIZEN", "KONTROL", "ONAY", "TARIH"],
                "part_no_regex": r"^TR\d{3}-[A-Z]\d{2}-\d{5}(R[A-Z])?(_\d{2})?$",
                "material_part_no_digits": 8, "min_font_pt": 4.0,
                "change_types": ["Kod/isim dönüşümü", "Teknik değişiklik"],
                "code_change_requires_revision": False}   # kullanıcı kararı 2026-11-23


def conv_settings(catalog=None) -> dict:
    s = dict(DEFAULT_CONV)
    if catalog is None:
        try:
            from .catalog import load_catalog
            catalog = load_catalog()
        except Exception:  # noqa: BLE001
            catalog = None
    if catalog is not None:
        s.update((catalog.settings or {}).get("conversion", {}))
    return s


# ------------------------------------------------------------------ veri yapıları

@dataclass
class Cell:
    raw: Any = None                 # ham değer (formülde önbellekteki değer; yoksa None)
    shown: str = ""                 # Excel'de görünen değer (sayı biçimiyle)
    text: str = ""                  # eşleşmede kullanılan metin: ham değerin dokunulmamış metni
    formula: Optional[str] = None
    number_format: str = "General"
    corrected_from: Optional[str] = None


@dataclass
class RawRow:
    row: int                        # Excel satır numarası (1 tabanlı)
    cells: dict                     # başlık → Cell
    hidden: bool = False


@dataclass
class Table:
    path: str
    fmt: str
    sha256: str
    sheet: str
    sheets: list
    header_row: int
    headers: list
    rows: list
    hidden_rows: list = field(default_factory=list)
    hidden_cols: list = field(default_factory=list)
    merged: list = field(default_factory=list)
    filter_ref: Optional[str] = None


@dataclass
class ConvRow:
    row: int
    field: str                      # alan anahtarı (PARCA_NO …) veya tanınmayan ham ad
    field_label: str
    old: Cell
    new: Cell
    old_name: str = ""
    new_name: str = ""
    scope: str = ""
    change_type: str = ""
    rev_note: str = ""
    change_no: str = ""
    note: str = ""
    hidden: bool = False
    merged: list = field(default_factory=list)


@dataclass
class Issue:
    row: int
    field: str
    old: str
    new: str
    problem: str
    kind: str                       # Hata | Şüpheli | Uyarı | Bilgi | Zincir
    blocking: bool

    @property
    def status(self) -> str:
        return "Uygulanmaz" if self.blocking else self.kind


# ------------------------------------------------------------------ okuma

def detect_format(path) -> str:
    p = Path(path)
    head = p.read_bytes()[:8]
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    if head.startswith(b"PK"):
        return "xlsm" if p.suffix.lower() == ".xlsm" else "xlsx"
    if p.suffix.lower() in (".csv", ".txt"):
        return "csv"
    return "?"


def _raw_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "DOĞRU" if v else "YANLIŞ"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    return str(v)


def _display(v, fmt: str) -> str:
    """Görünen değerin yalın tahmini (yalnız raporlama için; eşleşmede kullanılmaz)."""
    if v is None:
        return ""
    f = (fmt or "General").strip()
    if isinstance(v, (dt.datetime, dt.date)):
        d = v.date() if isinstance(v, dt.datetime) else v
        return d.strftime("%d.%m.%Y")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "E+" in f.upper():
            dec = len(f.split(".")[1].upper().split("E")[0]) if "." in f else 0
            return f"{v:.{dec}E}"
        if re.fullmatch(r"0+", f):
            return f"{int(round(v)):0{len(f)}d}"
        return _raw_text(v)
    return str(v)


def _header_row(rows: list[list], limit: int = 30) -> int:
    for i, r in enumerate(rows[:limit]):
        vals = [v for v in r if v not in (None, "")]
        if len(vals) >= 2 and all(isinstance(v, str) for v in vals):
            return i
    raise ExcelError("Başlık satırı bulunamadı; başlık satırını elle seçin.")


def read_table(path, sheet: str | None = None, header_row: int | None = None) -> Table:
    """Excel/CSV tablosunu okur. header_row 1 tabanlıdır; verilmezse önerilir."""
    p = Path(path)
    fmt = detect_format(p)
    if fmt == "xls":
        raise ExcelError("Eski .xls biçimi desteklenmiyor. Dosyayı Excel'de açıp .xlsx olarak kaydedin.")
    if fmt == "?":
        raise ExcelError("Desteklenmeyen dosya türü. .xlsx, .xlsm veya .csv seçin.")
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if fmt == "csv":
        return _read_csv(p, data, sha, header_row)
    from openpyxl import load_workbook
    wb_f = load_workbook(io.BytesIO(data), data_only=False, keep_vba=False)
    wb_v = load_workbook(io.BytesIO(data), data_only=True, keep_vba=False)
    names = wb_f.sheetnames
    sh = sheet or wb_f.active.title
    if sh not in names:
        raise ExcelError(f"Sayfa bulunamadı: {sh}")
    wf, wv = wb_f[sh], wb_v[sh]
    grid = [[c.value for c in r] for r in wv.iter_rows()]
    if not grid:
        raise ExcelError("Sayfa boş.")
    hi = (header_row - 1) if header_row else _header_row([[c.value for c in r] for r in wf.iter_rows()])
    hdr_cells = list(wf.iter_rows(min_row=hi + 1, max_row=hi + 1))[0]
    headers = _headers([c.value for c in hdr_cells])
    hidden_rows = sorted(r for r, d in wf.row_dimensions.items() if d.hidden)
    hidden_cols = sorted(k for k, d in wf.column_dimensions.items() if d.hidden)
    merged = [str(m) for m in wf.merged_cells.ranges]
    rows = []
    for rf, rv in zip(wf.iter_rows(min_row=hi + 2), wv.iter_rows(min_row=hi + 2)):
        cells = {}
        for j, h in enumerate(headers):
            cf = rf[j] if j < len(rf) else None
            cv = rv[j] if j < len(rv) else None
            raw = cv.value if cv is not None else None
            formula = cf.value if cf is not None and cf.data_type == "f" else None
            nf = cf.number_format if cf is not None else "General"
            cells[h] = Cell(raw, _display(raw, nf), _raw_text(raw), formula, nf)
        if all(c.raw in (None, "") and not c.formula for c in cells.values()):
            continue
        rn = rf[0].row
        rows.append(RawRow(rn, cells, rn in hidden_rows))
    return Table(str(p), fmt, sha, sh, names, hi + 1, headers, rows, hidden_rows, hidden_cols, merged,
                 wf.auto_filter.ref if wf.auto_filter is not None else None)


def _headers(vals) -> list:
    out = []
    while vals and vals[-1] in (None, ""):
        vals = vals[:-1]
    for j, v in enumerate(vals):
        h = str(v).strip() if v not in (None, "") else f"Sütun {j + 1}"
        while h in out:
            h += " (2)"
        out.append(h)
    return out


def _read_csv(p: Path, data: bytes, sha: str, header_row: int | None) -> Table:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ExcelError("CSV UTF-8 değil. Dosyayı UTF-8 CSV olarak kaydedin.") from e
    first = text.splitlines()[0] if text else ""
    delim = ";" if first.count(";") >= first.count(",") else ","
    grid = list(csv.reader(io.StringIO(text), delimiter=delim))
    hi = (header_row - 1) if header_row else _header_row(grid)
    headers = _headers(grid[hi])
    rows = []
    for i, r in enumerate(grid[hi + 1:], start=hi + 2):
        if not any(x.strip() for x in r):
            continue
        cells = {h: Cell(r[j] if j < len(r) else "", r[j] if j < len(r) else "", r[j] if j < len(r) else "", None, "@")
                 for j, h in enumerate(headers)}
        rows.append(RawRow(i, cells))
    return Table(str(p), "csv", sha, p.name, [p.name], hi + 1, headers, rows)


# ------------------------------------------------------------------ sütun eşleme ve profiller

def _norm(h: str) -> str:
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", fold(str(h))).split())


def suggest_mapping(headers: list) -> dict:
    """Başlık adlarından rol önerisi {rol: başlık}. Kullanıcı onaylamadan uygulanmaz."""
    out: dict = {}
    used = set()
    for exact in (True, False):
        for h in headers:
            if h in used:
                continue
            n = _norm(h)
            best = None
            for role, keys in _SYNONYMS:
                if role in out:
                    continue
                for k in keys:
                    hit = (n == k) if exact else re.search(rf"(^| ){re.escape(k)}( |$)", n)
                    if hit and (best is None or len(k) > best[1]):
                        best = (role, len(k))
                if best and exact:
                    break
            if best:
                out[best[0]] = h
                used.add(h)
    return out


def _profiles_path() -> Path:
    from . import config
    return config.user_data_dir() / "excel_profilleri.json"


def _signature(headers) -> str:
    return "|".join(_norm(h) for h in headers)


def save_profile(name: str, headers: list, mapping: dict) -> None:
    p = _profiles_path()
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    data[name] = {"signature": _signature(headers), "headers": list(headers), "mapping": dict(mapping)}
    _atomic_write_text(p, json.dumps(data, ensure_ascii=False, indent=1))


def find_profile(headers: list) -> Optional[tuple]:
    p = _profiles_path()
    if not p.exists():
        return None
    sig = _signature(headers)
    for name, prof in json.loads(p.read_text(encoding="utf-8")).items():
        if prof.get("signature") == sig:
            return name, dict(prof.get("mapping", {}))
    return None


def _atomic_write_text(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".gecici_", suffix=p.suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, p)


# ------------------------------------------------------------------ satırlar

def field_key(name: str) -> Optional[str]:
    """Excel'deki alan adını anten alan anahtarına çevirir (PARCA NO → PARCA_NO); tanınmazsa None."""
    from .titleblock import FIELD_DEFS
    n = _norm(name)
    if not n:
        return None
    for key, (label, _pats) in FIELD_DEFS.items():
        cands = {_norm(key.replace("_", " "))} | {_norm(x) for x in str(label).split("/")}
        if n in cands:
            return key
    return None


def _label(key: str) -> str:
    return key.replace("_", " ")


def build_rows(tbl: Table, mapping: dict, default_field: str | None = None, include_hidden: bool = False) -> list:
    if "eski" not in mapping or "yeni" not in mapping:
        raise ValueError("Eski Değer ve Yeni Değer sütunları eşlenmeli.")
    if "alan" not in mapping and not default_field:
        raise ValueError("Excel'de Alan sütunu yok; bütün dosya için alanı seçin.")
    merged = []
    for m in tbl.merged:
        mm = re.fullmatch(r"[A-Z]+(\d+):[A-Z]+(\d+)", m)
        if mm:
            merged.append((m, int(mm.group(1)), int(mm.group(2))))

    def get(r, role):
        h = mapping.get(role)
        return r.cells.get(h, Cell()) if h else Cell()

    out = []
    for r in tbl.rows:
        if r.hidden and not include_hidden:
            continue
        fname = get(r, "alan").text.strip() if "alan" in mapping else default_field
        key = field_key(fname) or fname
        out.append(ConvRow(r.row, key, _label(key) if field_key(fname) else fname, get(r, "eski"), get(r, "yeni"),
                           get(r, "eski_ad").text, get(r, "yeni_ad").text, get(r, "kapsam").text,
                           get(r, "tur").text, get(r, "rev_aciklama").text, get(r, "degisiklik_no").text,
                           get(r, "not").text, r.hidden, [m for m, a, b in merged if a <= r.row <= b]))
    return out


def correct(row: ConvRow, role: str, value: str, user: str = "", log_path=None) -> None:
    """Kullanıcının şüpheli hücre düzeltmesi; işlem geçmişine yazılır."""
    cell = row.old if role == "eski" else row.new
    prev = cell.text
    cell.corrected_from = prev
    cell.raw, cell.text, cell.shown, cell.formula, cell.number_format = value, value, value, None, "@"
    rec = {"zaman": dt.datetime.now().isoformat(timespec="seconds"), "kullanici": user, "excel_satiri": row.row,
           "sutun": ROLE_LABELS.get(role, role), "eski": prev, "yeni": value, "islem": "Excel hücresi kullanıcı düzeltmesi"}
    lp = Path(log_path) if log_path else _profiles_path().parent / "excel_duzeltmeleri.jsonl"
    lp.parent.mkdir(parents=True, exist_ok=True)
    with open(lp, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ doğrulama

def cell_issues(c: Cell) -> list:
    """(sorun, tür, engelleyici) listesi. Hiçbir şey düzeltilmez."""
    out = []
    if c.formula and c.raw is None:
        return [(f"Değer okunamadı: formülün önbellek değeri yok ({c.formula})", "Hata", True)]
    v = c.raw
    if isinstance(v, (dt.datetime, dt.date)):
        out.append((f"Tarihe dönüşmüş kod (görünen: {c.shown}, ham: {c.text})", "Şüpheli", True))
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        if "E+" in (c.number_format or "").upper() or "E+" in c.shown.upper():
            out.append((f"Bilimsel gösterim (görünen: {c.shown}, ham: {c.text})", "Şüpheli", True))
        else:
            extra = f", görünen: {c.shown}" if c.shown != c.text else ""
            out.append((f"Sayı olarak saklanmış kod: baştaki sıfır kaybolmuş olabilir (ham: {c.text}{extra})",
                        "Şüpheli", True))
    elif isinstance(v, str):
        t = v
        if " " in t:
            out.append(("Bölünemez boşluk (U+00A0)", "Şüpheli", True))
        if "\t" in t:
            out.append(("Sekme karakteri", "Şüpheli", True))
        if "\n" in t or "\r" in t:
            out.append(("Satır sonu karakteri", "Şüpheli", True))
        inv = sorted({f"U+{ord(ch):04X}" for ch in t if ch in INVISIBLE})
        if inv:
            out.append((f"Görünmez karakter ({', '.join(inv)})", "Şüpheli", True))
        ds = sorted({DASHES[ch] for ch in t if ch in DASHES})
        if ds:
            out.append((f"Farklı tire ({', '.join(ds)}); kod kendiliğinden değiştirilmez", "Şüpheli", True))
        if t != t.strip(" "):
            out.append(("Baştaki/sondaki boşluk (eşleşmede yok sayılır, raporlanır)", "Uyarı", False))
        if re.fullmatch(r"\d+", t.strip()) and t.strip().startswith("0"):
            out.append(("Sayı biçimli metin (baştaki sıfır metin olarak korunmuş)", "Bilgi", False))
    if c.corrected_from is not None:
        out.append((f"Kullanıcı düzeltti (önceki: {c.corrected_from})", "Bilgi", False))
    return out


def _key(c: Cell) -> str:
    return c.text.strip(" ")


def validate(rows: list, catalog=None) -> list:
    st = conv_settings(catalog)
    allowed = set(st["fields"])
    identity = set(st["identity_fields"])
    issues: list = []

    def add(r, problem, kind, blocking):
        issues.append(Issue(r.row, r.field_label, r.old.text, r.new.text, problem, kind, blocking))

    blocked = set()
    for r in rows:
        if r.hidden:
            add(r, "Gizli satır (kullanıcı seçimiyle dahil edildi)", "Bilgi", False)
        for m in r.merged:
            add(r, f"Birleşik hücre ({m})", "Uyarı", False)
        if r.field in identity:
            add(r, f"{r.field_label} toplu dönüşümle değiştirilemez (v2 Bölüm 6 madde 3, TA100 kriter 21)", "Hata", True)
        elif r.field not in allowed:
            add(r, f"Dönüştürülemeyen alan: {r.field_label or '(boş)'}", "Hata", True)
        for role, c in (("Eski", r.old), ("Yeni", r.new)):
            for prob, kind, blk in cell_issues(c):
                add(r, f"{role} değer: {prob}", kind, blk)
        if not _key(r.old):
            add(r, "Eski değer eksik", "Hata", True)
        if not _key(r.new):
            add(r, "Yeni değer eksik", "Hata", True)
        if _key(r.old) and _key(r.old) == _key(r.new):
            add(r, "Etkisiz satır (eski = yeni)", "Hata", True)
        if _key(r.new):
            _format_checks(r, st, catalog, add)
        if any(i.blocking for i in issues if i.row == r.row):
            blocked.add(r.row)
    # tablo bütünü: tekrar, çelişki, zincir, döngü/takas (alan bazında)
    seen: dict = {}
    by_old: dict = {}
    for r in rows:
        if r.row in blocked:
            continue
        k3 = (r.field, _key(r.old), _key(r.new))
        if k3 in seen:
            add(r, f"Tekrarlanan satır (satır {seen[k3]} ile aynı; bir kez sayılır)", "Hata", True)
            blocked.add(r.row)
            continue
        seen[k3] = r.row
        by_old.setdefault((r.field, _key(r.old)), []).append(r)
    edges: dict = {}
    for (fld, old), rs in by_old.items():
        if len({_key(x.new) for x in rs}) > 1:
            nums = ", ".join(str(x.row) for x in rs)
            for x in rs:
                add(x, f"Çelişki: aynı eski değer için farklı yeni değerler (satır {nums})", "Hata", True)
                blocked.add(x.row)
            continue
        edges[(fld, old)] = rs[0]
    for (fld, old), r in edges.items():
        cyc = _cycle(edges, fld, old)
        if cyc:
            add(r, f"Takas/döngü (satır {', '.join(str(x.row) for x in cyc)}): değişiklikler eşzamanlı uygulanır",
                "Bilgi", False)
            continue
        nxt = edges.get((fld, _key(r.new)))
        prv = [x for (f2, _o), x in edges.items() if f2 == fld and _key(x.new) == old and x is not r]
        if nxt or prv:
            parts = ([f"önceki satır {', '.join(str(x.row) for x in prv)}"] if prv else []) + \
                    ([f"sonraki satır {nxt.row}"] if nxt else [])
            add(r, f"Zincir ({'; '.join(parts)}): 'yalnız tek adım' veya 'zinciri sonuna kadar uygula' seçilmeden "
                   f"uygulanmaz", "Zincir", True)
    issues.sort(key=lambda i: i.row)
    return issues


def _cycle(edges: dict, fld: str, start: str) -> list:
    seq, cur, seen = [], start, set()
    while (fld, cur) in edges and cur not in seen:
        seen.add(cur)
        r = edges[(fld, cur)]
        seq.append(r)
        cur = _key(r.new)
        if cur == start:
            return seq
    return []


def _format_checks(r: ConvRow, st: dict, catalog, add) -> None:
    new = _key(r.new)
    if r.field == "PARCA_NO" and not re.fullmatch(st["part_no_regex"], new):
        add(r, "Yeni PARCA NO beklenen biçime uymuyor (kullanıcı şartı: TR002-P00-00222RA yapısı, isteğe bağlı _01 eki); "
               "uyarıdır, engel değildir", "Uyarı", False)
    if r.field == "MALZEME":
        from .catalog import load_catalog
        cat = catalog or load_catalog()
        f = fold(new)
        sup = [n for n in cat.get("supplier_names", []) if re.search(rf"\b{re.escape(fold(n))}\b", f)]
        digits = re.search(rf"\d{{{int(st['material_part_no_digits'])},}}", new)
        if sup or digits:
            add(r, "Yeni MALZEME değerinde gerçek malzeme tanımı yerine üretici adı veya parça numarası var "
                   "(v2 Bölüm 4 MALZEME kuralı)", "Uyarı", False)
        elif not any(re.search(rf"(^|[^A-Z0-9]){re.escape(fold(g))}([^A-Z0-9]|$)", f) for g in cat.material_grades()):
            add(r, "Yeni MALZEME, TA200 malzeme tablosunda yok (bilgi notu, hata değil)", "Bilgi", False)


def applicable(rows: list, chain_mode: str | None = None, catalog=None) -> list:
    """Doğrulamayı geçen satırlar. Zincir satırları yalnız chain_mode seçilince ('tek_adim' / 'sonuna_kadar')."""
    bad = set()
    for i in validate(rows, catalog):
        if i.blocking and not (i.kind == "Zincir" and chain_mode in ("tek_adim", "sonuna_kadar")):
            bad.add(i.row)
    return [r for r in rows if r.row not in bad]


def targets(rows: list, chain_mode: str | None = None) -> dict:
    """(alan, eski) → yeni. 'sonuna_kadar' zinciri son değere götürür; takas/döngü eşzamanlı uygulanır."""
    m = {(r.field, _key(r.old)): _key(r.new) for r in rows}
    if chain_mode != "sonuna_kadar":
        return m
    out = {}
    for (fld, old), new in m.items():
        cur, seen = new, {old}
        while (fld, cur) in m and cur not in seen:
            seen.add(cur)
            cur = m[(fld, cur)]
        out[(fld, old)] = new if cur in seen and cur != new else cur
    return out


# ------------------------------------------------------------------ şablon

def write_template(path, catalog=None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.worksheet.datavalidation import DataValidation
    st = conv_settings(catalog)
    p = Path(path)
    wb = Workbook()
    ws = wb.active
    ws.title = "Kod Dönüşümü"
    ws.append(TEMPLATE_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for col, w in zip("ABCDEFGHIJ", (14, 24, 24, 24, 24, 22, 20, 30, 14, 24)):
        ws.column_dimensions[col].width = w
    dv = DataValidation(type="list", formula1='"' + ",".join(_label(f) for f in st["fields"]) + '"', allow_blank=True)
    dv.add("A2:A1000")
    ws.add_data_validation(dv)
    dv2 = DataValidation(type="list", formula1='"' + ",".join(st["change_types"]) + '"', allow_blank=True)
    dv2.add("G2:G1000")
    ws.add_data_validation(dv2)
    for r in range(2, 1001):
        for col in "BCDE":
            ws[f"{col}{r}"].number_format = "@"   # kodlar metin olarak saklansın (baştaki sıfır korunur)
    info = wb.create_sheet("Açıklama")
    for line in ("Her satır bir alan değerini eskiden yeniye dönüştürür; sayfa genelinde bul-değiştir yapılmaz.",
                 "Alan: açılır listeden seçin. ÇİZEN, KONTROL, ONAY ve TARIH toplu dönüşümle değiştirilemez.",
                 "Eski/Yeni Değer: kodları metin olarak girin; baştaki sıfırlar ve tireler olduğu gibi kullanılır.",
                 "Kapsam (isteğe bağlı): dosya adı, klasör veya * desen (ör. TR002-P00-*).",
                 "Değişiklik Türü: Kod/isim dönüşümü veya Teknik değişiklik.",
                 "Revizyon Açıklaması yalnız önerilen metindir; ayrıca seçilmeden yazılmaz."):
        info.append([line])
    info.column_dimensions["A"].width = 110
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".gecici_", suffix=".xlsx")
    os.close(fd)
    wb.save(tmp)
    os.replace(tmp, p)
    return p

"""Referans talimat PDF'lerinin tanınması ve yerel kural verisi çıkarımı.

Talimat içeriği yalnız yerelde işlenir; dışarıya yalnız kimlik alanları
(doküman no, revizyon, tarih, sayfa sayısı, SHA-256) raporlanır.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict, field
from pathlib import Path

import pymupdf as fitz

from . import ocr
from .textnorm import fold

DOC_RE = re.compile(r"\bTA\s*[-.]?\s*(\d{3})\b")
REV_RE = re.compile(r"\bREV(?:IZYON)?\s*(?:NO)?\s*[.:]?\s*(\d{1,2})\b")
DATE_RE = re.compile(r"\b(\d{2})[./](\d{2})[./](\d{4})\b")


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ReferenceInfo:
    path: str
    doc_no: str | None = None
    revision: str | None = None
    date: str | None = None
    page_count: int = 0
    sha256: str = ""
    method: str = ""  # "metin katmanı" | "OCR"
    filename_doc_no: str | None = None
    filename_revision: str | None = None
    consistent_with_filename: bool | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def page_text(page: fitz.Page, dpi: int = 220, force_ocr: bool = False) -> tuple[str, str]:
    txt = "" if force_ocr else page.get_text("text")
    if len(txt.strip()) > 40:
        return txt, "metin katmanı"
    if not ocr.available():
        return txt, "metin yok, OCR yok"
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    return ocr.ocr_text(pix.tobytes("png"), psm=3), "OCR"


HDR_REV_RE = re.compile(r"REV\.?\s*NO\.?\s*/?\s*TARIH\w*\s*:?\s*(\d{1,2})\s*/\s*(\d{2}\.\d{2}\.\d{4})")


def _band_rows_text(page: fitz.Page, band: fitz.Rect) -> str:
    """Üst bant kelimelerini satır satır, soldan sağa birleştirir."""
    ws = [w for w in page.get_text("words") if fitz.Rect(w[:4]).intersects(band)]
    rows: list[list] = []
    for w in sorted(ws, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        cy = (w[1] + w[3]) / 2
        if rows and abs(rows[-1][0] - cy) < 3:
            rows[-1][1].append(w)
        else:
            rows.append([cy, [w]])
    return "\n".join(fold(" ".join(x[4] for x in sorted(r[1], key=lambda x: x[0]))) for r in rows)


def identify(path: str | Path) -> ReferenceInfo:
    path = Path(path)
    info = ReferenceInfo(path=str(path), sha256=sha256_file(path))
    fm = DOC_RE.search(fold(path.name))
    if fm:
        info.filename_doc_no = "TA" + fm.group(1)
    rm = re.search(r"REV\.?\s*(\d{1,2})", fold(path.name))
    if rm:
        info.filename_revision = rm.group(1)
    with fitz.open(path) as doc:
        info.page_count = doc.page_count
        page = doc[0]
        band = fitz.Rect(0, 0, page.rect.width, page.rect.height * 0.12)
        layer = _band_rows_text(page, band)
        sources = [("metin katmanı", layer)]
        if ocr.available():
            pix = page.get_pixmap(dpi=300, colorspace=fitz.csGRAY, clip=band)
            sources.append(("OCR", fold(ocr.ocr_text(pix.tobytes("png"), psm=6))))
        results = {}
        for name, txt in sources:
            dm = DOC_RE.search(txt)
            rv = HDR_REV_RE.search(txt)
            results[name] = (("TA" + dm.group(1)) if dm else None,
                             str(int(rv.group(1))) if rv else None, rv.group(2) if rv else None)
        vals = [v for v in results.values() if v[0] or v[1]]
        if vals:
            info.doc_no = next((v[0] for v in vals if v[0]), None)
            info.revision = next((v[1] for v in vals if v[1]), None)
            info.date = next((v[2] for v in vals if v[2]), None)
        agree = None
        if len(results) > 1:
            agree = all(len({v[i] for v in results.values() if v[i]}) <= 1 for i in range(3))
        info.method = " + ".join(results) + ("" if agree is None else (" (uyumlu)" if agree else " (UYUŞMAZ)"))
        if agree is False:
            info.notes.append("Metin katmanı ve görüntü farklı kimlik verdi: " + repr(results))
    if info.doc_no and info.filename_doc_no:
        info.consistent_with_filename = (
            info.doc_no == info.filename_doc_no
            and (info.filename_revision is None or info.revision is None
                 or int(info.revision) == int(info.filename_revision)))
    return info


# ---------------------------------------------------------------- çıkarım

YK_RE = re.compile(r"\bYK\s?(\d{2,3})\b")
GRADE_RE = re.compile(r"\b(S\s?\d{3}\s?[A-Z0-9]{1,3})\b")


def all_pages_text(path: str | Path, ocr_if_needed: bool = True) -> list[tuple[str, str]]:
    out = []
    with fitz.open(path) as doc:
        for p in doc:
            if ocr_if_needed:
                out.append(page_text(p))
            else:
                out.append((p.get_text("text"), "metin katmanı"))
    return out


def extract_coating_codes(pages: list[tuple[str, str]], page_range=(7, 9)) -> dict:
    """TA200: kod -> satır metni (yalnız yerel katalogda saklanır)."""
    codes: dict[str, dict] = {}
    for pno in range(page_range[0], page_range[1] + 1):
        if pno - 1 >= len(pages):
            break
        text, method = pages[pno - 1]
        for line in text.splitlines():
            for m in YK_RE.finditer(line):
                code = "YK" + m.group(1)
                codes.setdefault(code, {"page": pno, "line": line.strip(), "method": method})
    return codes


def extract_grades(pages: list[tuple[str, str]], page_no: int = 4) -> list[str]:
    if page_no - 1 >= len(pages):
        return []
    text = pages[page_no - 1][0]
    grades = []
    for m in GRADE_RE.finditer(text.upper()):
        g = re.sub(r"\s", "", m.group(1))
        if g not in grades:
            grades.append(g)
    return grades


def extract_grades_from_images(path: str | Path, page_no: int = 4, dpis=(400, 600)) -> list[str]:
    """Tablo görselleri için yüksek çözünürlüklü yerel OCR."""
    found: list[str] = []
    if not ocr.available():
        return found
    pat = re.compile(r"S\s?[235][0-9O]{2}\s?[A-Z0-9]{1,3}")
    with fitz.open(path) as doc:
        if page_no - 1 >= doc.page_count:
            return found
        pg = doc[page_no - 1]
        for info in pg.get_image_info():
            r = fitz.Rect(info["bbox"])
            for dpi in dpis:
                pix = pg.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, clip=r)
                for g in pat.findall(ocr.ocr_text(pix.tobytes("png"), psm=6).upper()):
                    g = g.replace(" ", "")
                    g = g[:4].replace("O", "0") + g[4:]
                    if g not in found:
                        found.append(g)
    return found


def extract_criteria_positional(path: str | Path, page_range=(11, 12)) -> dict[int, str]:
    """TA100: sol sütundaki 1..38 numaralarına göre satır gruplama."""
    crit: dict[int, str] = {}
    with fitz.open(path) as doc:
        for pno in range(page_range[0], page_range[1] + 1):
            if pno - 1 >= doc.page_count:
                continue
            ws = doc[pno - 1].get_text("words")
            nums = [w for w in ws if re.fullmatch(r"\d{1,2}\.?", w[4]) and 1 <= int(w[4].rstrip(".")) <= 38]
            if not nums:
                continue
            col = sorted(round(w[0]) for w in nums)[len(nums) // 2]
            nums = sorted([w for w in nums if abs(w[0] - col) < 12], key=lambda w: w[1])
            # sayfa altbilgisi (hazırlayan/kontrol/onay tablosu, güncellik notu) madde metnine katılmaz
            footer_kw = ("HAZIRLAYAN", "ONAYLAYAN", "DOKUMANIN", "CIKTISI")
            foot = [w[1] for w in ws if any(k in fold(w[4]) for k in footer_kw) and w[1] > nums[-1][1]]
            page_bottom = min(foot) - 2 if foot else doc[pno - 1].rect.height * 0.88
            for i, nw in enumerate(nums):
                y0 = nw[1] - 2
                y1 = nums[i + 1][1] - 2 if i + 1 < len(nums) else page_bottom
                body = [w for w in ws if y0 <= (w[1] + w[3]) / 2 < y1 and w[0] > nw[2] + 1]
                body.sort(key=lambda w: (round((w[1] + w[3]) / 2 / 3), w[0]))
                n = int(nw[4].rstrip("."))
                crit[n] = " ".join(w[4] for w in body).strip()
    return crit


def extract_criteria(pages: list[tuple[str, str]], page_range=(11, 12)) -> dict[int, str]:
    """TA100: '1.' .. '38.' ile başlayan maddeler."""
    lines: list[str] = []
    for pno in range(page_range[0], page_range[1] + 1):
        if pno - 1 < len(pages):
            lines.extend(pages[pno - 1][0].splitlines())
    crit: dict[int, str] = {}
    cur = None
    for raw in lines:
        line = raw.strip()
        m = re.match(r"^(\d{1,2})\s*[.)\-]\s*(.*)$", line)
        if m and 1 <= int(m.group(1)) <= 38 and (cur is None or int(m.group(1)) >= cur):
            cur = int(m.group(1))
            crit[cur] = m.group(2).strip()
        elif cur is not None and line:
            if len(crit[cur]) < 600:
                crit[cur] = (crit[cur] + " " + line).strip()
    return crit

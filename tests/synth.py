"""Beklenen sonuçları önceden bilinen sentetik teknik resim PDF'leri.

Gerçek şirket verisi içermez: adlar, değerler ve logo tamamen uydurmadır.
"""
from __future__ import annotations

import io
import zipfile
from copy import deepcopy
from pathlib import Path

import numpy as np
import pymupdf as fitz

MM = 72 / 25.4
A3 = (420 * MM, 297 * MM)
A4L = (297 * MM, 210 * MM)

NOTE1 = "(*) İle Belirtilen Ölçüler Kritik Ölçülerdir."
NOTE2 = "Genel Toleranslar, Tork Tablosu, Yüzey Kaplama Kodları ve Sınıfları İçin TA200 Nolu Talimatı Dikkate Alınız."

LABELS = {
    "NOTLAR": "NOTLAR / NOTES",
    "PARCA_ADI": "PARÇA ADI / PART NAME",
    "MALZEME": "MALZEME / MATERIAL",
    "EBATLAR": "EBATLAR / DIMENSIONS",
    "KAPLAMA": "BOYA/PAINTING–KAPLAMA COATING",
    "YUZEY_ALANI": "YÜZEY ALANI / SURF.AREA(m2)",
    "AGIRLIK": "AĞIRLIK / WEIGHT (kg)",
    "TOLERANS": "TOLERANS/TORK VE KAP.STD.",
    "TARIH": "TARİH / DATE",
    "CIZEN": "ÇİZEN / DRAWN",
    "KONTROL": "KONTROL / CHECKED",
    "ONAY": "ONAY / APPROVED",
    "REFERANS": "REFERANS / REFERENCE",
    "PARCA_NO": "PARÇA NO / PART NO",
    "SAYFA": "SAYFA / SHEET",
    "OLCEK": "ÖLÇEK / SCALE",
    "BOYUT": "BOYUT / SIZE",
    "EK": "E/K",
}

ROWS = [
    (45, [("NOTLAR", 360), ("LOGO", 160)]),
    (30, [("PARCA_ADI", 230), ("MALZEME", 150), ("EBATLAR", 140)]),
    (30, [("KAPLAMA", 190), ("YUZEY_ALANI", 110), ("AGIRLIK", 90), ("TOLERANS", 130)]),
    (30, [("TARIH", 85), ("CIZEN", 85), ("KONTROL", 85), ("ONAY", 85), ("PROJ", 80), ("REFERANS", 100)]),
    (40, [("PARCA_NO", 250), ("SAYFA", 70), ("OLCEK", 70), ("BOYUT", 60), ("EK", 70)]),
]
TB_W = 520

DEFAULT = {
    "PARCA_NO": "TR002-P00-00222RA",
    "PARCA_ADI": "BAĞLANTI PLAKASI",
    "MALZEME": "EN 10025-2 S355J2",
    "EBATLAR": "4x270x1068",
    "KAPLAMA": "YK01 - SICAK DALDIRMA GALVANİZ",
    "YUZEY_ALANI": "",
    "AGIRLIK": "9,05",
    "TOLERANS": "TA200",
    "TARIH": "12.03.2026",
    "CIZEN": "A.YILMAZ",
    "KONTROL": "B.KAYA",
    "ONAY": "C.DEMİR",
    "REFERANS": "",
    "SAYFA": "1/1",
    "OLCEK": "1:5",
    "BOYUT": "A3",
    "EK": "",
}


def _font(page):
    page.insert_font(fontname="nsr", fontbuffer=fitz.Font("notos").buffer)
    page.insert_font(fontname="nsb", fontbuffer=fitz.Font("notosbo").buffer)


def _logo_png() -> bytes:
    n = 120
    y, x = np.mgrid[0:n, 0:n]
    img = np.full((n, n, 3), 255, np.uint8)
    r = np.hypot(x - n / 2, y - n / 2)
    img[(r < 50) & (r > 38)] = (20, 60, 140)
    img[(abs(x - n / 2) < 8) & (r < 38)] = (20, 60, 140)
    pix = fitz.Pixmap(fitz.csRGB, n, n, img.tobytes(), False)
    return pix.tobytes("png")


class Spec(dict):
    """Çizim seçenekleri. Bilinmeyen anahtarlar sessizce yok sayılmaz."""


def spec(**kw) -> dict:
    s = {
        "values": dict(DEFAULT),
        "notes": [NOTE1, NOTE2],
        "rev_rows": [("RA", "12.03.2026", "İLK YAYIN", "C.D.")],
        "main_caption": "ÖN GÖRÜNÜŞ (1:5)",
        "geom_scale": 1 / 5,
        "detail_caption": "DETAY B (2:1)",
        "thickness_note": "t=4",
        "logo": True,
        "proj": True,
        "mm": True,
        "frame_letters": True,
        "supplier": None,            # (metin, x, y, boyut)
        "extra_texts": [],           # (x, y, metin, boyut, renk)
        "value_style": {},           # alan -> {"size":..,"dx":..,"dy":..,"color":..}
        "faint_last": [],            # son harfi silik alanlar
        "clip": [],                  # değeri hücrede kırpılan alanlar
        "page": A3,
        "bom": False,
        "labels": {},                # etiket metni değişikliği (alan -> metin)
        "frame": True,               # çizim çerçevesi
        "strip_note": None,          # çerçeve şeridindeki mülkiyet notu (şablon öğesi)
        "ext_touch": False,          # uzatma çizgileri geometriye değer
        "shapes": [],                # çizim alanına eklenen öğeler (sırayla çizilir)
        "bom_at": (640, 470),        # parça listesinin sol üst köşesi
    }
    vals = kw.pop("values", None)
    if vals:
        s["values"].update(vals)
    s.update(kw)
    return s


def _tb_cells(W, H):
    xR, yB = W - 10 * MM, H - 10 * MM
    x0 = xR - TB_W
    h_total = sum(h for h, _ in ROWS)
    y = yB - h_total
    cells = {}
    for h, row in ROWS:
        x = x0
        for key, w in row:
            cells[key] = (x, y, x + w, y + h)
            x += w
        y += h
    return cells, (x0, yB - h_total, xR, yB)


def draw_page(page: fitz.Page, s: dict):
    W, H = page.rect.width, page.rect.height
    _font(page)
    sh = page.new_shape()
    frame = fitz.Rect(20 * MM, 10 * MM, W - 10 * MM, H - 10 * MM)
    if s["frame"]:
        sh.draw_rect(frame)
        sh.finish(color=(0, 0, 0), width=1.0)
    # bölge işaretleri
    if s["frame_letters"] and s["frame"]:
        for i, L in enumerate("ABCD"):
            yc = frame.y0 + (i + 0.5) * frame.height / 4
            page.insert_text((frame.x0 - 14, yc + 3), L, fontname="nsr", fontsize=8)
            page.insert_text((frame.x1 + 4, yc + 3), L, fontname="nsr", fontsize=8)
        for i in range(8):
            xc = frame.x0 + (i + 0.5) * frame.width / 8
            page.insert_text((xc - 2, frame.y0 - 8), str(i + 1), fontname="nsr", fontsize=8)
            page.insert_text((xc - 2, frame.y1 + 12), str(i + 1), fontname="nsr", fontsize=8)
    cells, tb = _tb_cells(W, H)
    for key, r in cells.items():
        sh.draw_rect(fitz.Rect(r))
    sh.finish(color=(0, 0, 0), width=0.6)
    # ana görünüş: sac plaka
    g = s["geom_scale"]
    L, B = 1068 * g * MM, 270 * g * MM
    ox, oy = 110, 200
    sh.draw_rect(fitz.Rect(ox, oy, ox + L, oy + B))
    sh.draw_circle((ox + 40, oy + B / 2), 8)
    sh.draw_circle((ox + L - 40, oy + B / 2), 8)
    sh.finish(color=(0, 0, 0), width=0.9)
    # ölçü çizgileri
    yd = oy + B + 25
    gap = 0 if s["ext_touch"] else 3
    sh.draw_line((ox, yd), (ox + L, yd))
    sh.draw_line((ox, oy + B + gap), (ox, yd + 4))
    sh.draw_line((ox + L, oy + B + gap), (ox + L, yd + 4))
    l2 = 500 * g * MM
    yd2 = oy - 20
    sh.draw_line((ox, yd2), (ox + l2, yd2))
    sh.draw_line((ox, oy - gap), (ox, yd2 - 4))
    sh.draw_line((ox + l2, oy - gap), (ox + l2, yd2 - 4))
    sh.finish(color=(0, 0, 0), width=0.4)
    page.insert_text((ox + L / 2 - 10, yd - 3), "1068", fontname="nsr", fontsize=8)
    page.insert_text((ox + l2 / 2 - 7, yd2 - 3), "500", fontname="nsr", fontsize=8)
    if s["main_caption"]:
        page.insert_text((ox + L / 2 - 40, yd + 30), s["main_caption"], fontname="nsb", fontsize=9)
    if s["thickness_note"]:
        page.insert_text((ox + L + 25, oy + B / 2), s["thickness_note"], fontname="nsr", fontsize=8)
    # detay görünüş
    if s["detail_caption"]:
        cx, cy = 930, 300
        sh.draw_circle((cx, cy), 60)
        sh.finish(color=(0, 0, 0), width=0.6)
        ld = 20 * 2 * MM
        sh.draw_line((cx - ld / 2, cy + 30), (cx + ld / 2, cy + 30))
        sh.finish(color=(0, 0, 0), width=0.4)
        page.insert_text((cx - 5, cy + 27), "20", fontname="nsr", fontsize=8)
        page.insert_text((cx - 40, cy + 80), s["detail_caption"], fontname="nsb", fontsize=9)
    # revizyon bloğu
    if s["rev_rows"] is not None:
        rx1 = W - 10 * MM
        cols = [40, 70, 140, 50]
        rx0 = rx1 - sum(cols)
        ry0 = 10 * MM
        rh = 14
        n = 1 + len(s["rev_rows"])
        heads = ["REV", "TARİH / DATE", "AÇIKLAMA / DESCRIPTION", "ONAY"]
        for ri in range(n):
            x = rx0
            for ci, cw in enumerate(cols):
                sh.draw_rect(fitz.Rect(x, ry0 + ri * rh, x + cw, ry0 + (ri + 1) * rh))
                txt = heads[ci] if ri == 0 else s["rev_rows"][ri - 1][ci]
                page.insert_text((x + 3, ry0 + ri * rh + 10), txt, fontname="nsr", fontsize=5.5 if ri == 0 else 7)
                x += cw
        sh.finish(color=(0, 0, 0), width=0.5)
    if s["bom"]:
        bx0, by0 = s["bom_at"]
        cols = [30, 160, 40]
        heads = ["POZ", "PARÇA ADI / DESCRIPTION", "ADET"]
        rows = [("1", "TR002-P00-00222RA", "2"), ("2", "TR002-P00-00223RA", "1")]
        for ri in range(3):
            x = bx0
            for ci, cw in enumerate(cols):
                sh.draw_rect(fitz.Rect(x, by0 + ri * 14, x + cw, by0 + (ri + 1) * 14))
                txt = heads[ci] if ri == 0 else rows[ri - 1][ci]
                page.insert_text((x + 3, by0 + ri * 14 + 10), txt, fontname="nsr", fontsize=6)
                x += cw
        sh.finish(color=(0, 0, 0), width=0.5)
    # izdüşüm simgesi + mm
    if "PROJ" in cells:
        pr = fitz.Rect(cells["PROJ"])
        if s["proj"]:
            cx, cy = pr.x0 + 22, pr.y0 + 15
            sh.draw_circle((cx, cy), 7)
            sh.draw_circle((cx, cy), 3.5)
            sh.draw_polyline([(cx + 13, cy - 7), (cx + 30, cy - 4), (cx + 30, cy + 4), (cx + 13, cy + 7), (cx + 13, cy - 7)])
            sh.finish(color=(0, 0, 0), width=0.5)
        if s["mm"]:
            page.insert_text((pr.x1 - 20, pr.y1 - 5), "mm", fontname="nsr", fontsize=7)
    sh.commit()
    if s["logo"]:
        lr = fitz.Rect(cells["LOGO"])
        page.insert_image(fitz.Rect(lr.x0 + 55, lr.y0 + 3, lr.x0 + 94, lr.y1 - 3), stream=_logo_png())
    # etiketler ve değerler
    for key, r in cells.items():
        if key in LABELS:
            page.insert_text((r[0] + 2, r[1] + 6.5), s["labels"].get(key, LABELS[key]), fontname="nsr", fontsize=5)
    for key, r in cells.items():
        if key == "NOTLAR":
            lines = s["notes"]
            size = 5.6
            for i, ln in enumerate(lines):
                page.insert_text((r[0] + 4, r[1] + 19 + i * 10.5), ln, fontname="nsr", fontsize=size)
            continue
        val = s["values"].get(key)
        if val is None or val == "" or key not in LABELS:
            continue
        st = s["value_style"].get(key, {})
        size = st.get("size", 12 if key == "PARCA_NO" else 9)
        x = r[0] + 4 + st.get("dx", 0)
        yb = r[3] - (10 if key == "PARCA_NO" else 7) + st.get("dy", 0)
        color = st.get("color", (0, 0, 0))
        font = "nsb" if key == "PARCA_NO" else "nsr"
        if key in s["faint_last"]:
            head, tail = val[:-1], val[-1]
            page.insert_text((x, yb), head, fontname=font, fontsize=size, color=color)
            wlen = fitz.Font("notosbo" if font == "nsb" else "notos").text_length(head, fontsize=size)
            page.insert_text((x + wlen, yb), tail, fontname=font, fontsize=size, color=(0.86, 0.86, 0.86))
        elif key in s["clip"]:
            # değer hücrenin yarısında kırpılır (metin katmanında tam kalır)
            tmp = fitz.open()
            tp = tmp.new_page(width=W, height=H)
            _font(tp)
            tp.insert_text((x, yb), val, fontname=font, fontsize=size, color=color)
            clip = fitz.Rect(r[0], r[1], r[0] + (r[2] - r[0]) * 0.25, r[3])
            page.show_pdf_page(clip, tmp, 0, clip=clip)
        else:
            page.insert_text((x, yb), val, fontname=font, fontsize=size, color=color)
    if s["supplier"]:
        t, x, y, size = s["supplier"]
        page.insert_text((x, y), t, fontname="nsb", fontsize=size, color=(0.1, 0.1, 0.5))
    for (x, y, t, size, *rest) in s["extra_texts"]:
        page.insert_text((x, y), t, fontname="nsr", fontsize=size, color=rest[0] if rest else (0, 0, 0))
    if s["strip_note"]:
        page.insert_text((frame.x0 + 90, H - 12), s["strip_note"], fontname="nsr", fontsize=5)
    for shp in s["shapes"]:
        _draw_shape(page, shp)
    return cells, tb


def _draw_shape(page: fitz.Page, shp: dict):
    """Çizim alanına öğe ekler: rect, line, text, clip_text, mask (beyaz opak dolgu)."""
    k = shp["kind"]
    if k in ("rect", "line"):
        sh = page.new_shape()
        if k == "rect":
            sh.draw_rect(fitz.Rect(shp["r"]))
        else:
            sh.draw_line(shp["a"], shp["b"])
        sh.finish(color=(0, 0, 0), width=shp.get("w", 0.9))
        sh.commit()
    elif k == "text":
        page.insert_text(shp["p"], shp["t"], fontname="nsr", fontsize=shp.get("size", 8))
    elif k == "clip_text":
        W, H = page.rect.width, page.rect.height
        tmp = fitz.open()
        tp = tmp.new_page(width=W, height=H)
        _font(tp)
        tp.insert_text(shp["p"], shp["t"], fontname="nsr", fontsize=shp.get("size", 8))
        clip = fitz.Rect(shp["clip"])
        page.show_pdf_page(clip, tmp, 0, clip=clip)
    elif k == "mask":
        sh = page.new_shape()
        sh.draw_rect(fitz.Rect(shp["r"]))
        sh.finish(color=None, fill=(1, 1, 1), width=0)
        sh.commit()
    else:
        raise ValueError(k)


def make_doc(specs: list[dict]) -> fitz.Document:
    doc = fitz.open()
    for s in specs:
        W, H = s["page"]
        p = doc.new_page(width=W, height=H)
        draw_page(p, s)
    return doc


def save(doc: fitz.Document, path: Path | str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path


def drawing(path, **kw) -> Path:
    return save(make_doc([spec(**kw)]), path)


# ------------------------------------------------------------------ varyantlar

def to_scanned(src: fitz.Document, dpi: int = 200, ocr_layer: bool = False, noise: bool = True) -> fitz.Document:
    out = fitz.open()
    rng = np.random.default_rng(7)
    for p in src:
        pix = p.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(np.int16)
        if noise:
            arr = arr + rng.integers(-12, 12, arr.shape)
            arr = np.clip(arr, 0, 255)
        arr = arr.astype(np.uint8)
        g = fitz.Pixmap(fitz.csGRAY, pix.width, pix.height, arr.tobytes(), False)
        np_ = out.new_page(width=p.rect.width, height=p.rect.height)
        np_.insert_image(np_.rect, stream=g.tobytes("png"))
        if ocr_layer:
            _font(np_)
            for w in p.get_text("words"):
                np_.insert_text((w[0], w[3] - 1.5), w[4], fontname="nsr", fontsize=max(3, (w[3] - w[1]) * 0.75),
                                render_mode=3)
    return out


def to_outlined(src: fitz.Document) -> fitz.Document:
    """CAD yazısı çizgiye dönüştürülmüş: metin vektör yollarına çevrilir."""
    out = fitz.open()
    for p in src:
        svg = p.get_svg_image(text_as_path=True)
        sdoc = fitz.open(stream=svg.encode("utf-8"), filetype="svg")
        pdfb = sdoc.convert_to_pdf()
        tmp = fitz.open("pdf", pdfb)
        np_ = out.new_page(width=p.rect.width, height=p.rect.height)
        np_.show_pdf_page(np_.rect, tmp, 0)
    return out


def to_rotated(src: fitz.Document) -> fitz.Document:
    """Dikey medya kutusu + /Rotate ile görüntüde yatay; içerik döndürülmüş saklanır."""
    best = None
    ref = src[0].get_pixmap(dpi=30, colorspace=fitz.csGRAY)
    ref_arr = np.frombuffer(ref.samples, np.uint8).reshape(ref.height, ref.width).astype(float)
    for show_rot, page_rot in ((90, 90), (90, 270), (270, 90), (270, 270), (-90, 90), (-90, 270)):
        out = fitz.open()
        for p in src:
            W, H = p.rect.width, p.rect.height
            np_ = out.new_page(width=H, height=W)
            np_.show_pdf_page(np_.rect, src, p.number, rotate=show_rot)
            np_.set_rotation(page_rot)
        t = out[0].get_pixmap(dpi=30, colorspace=fitz.csGRAY)
        if (t.width, t.height) == (ref.width, ref.height):
            arr = np.frombuffer(t.samples, np.uint8).reshape(t.height, t.width).astype(float)
            score = float(np.abs(arr - ref_arr).mean())
            if best is None or score < best[0]:
                best = (score, out)
    return best[1]


def with_cropbox_offset(src: fitz.Document, off: float = 40) -> fitz.Document:
    out = fitz.open()
    for p in src:
        W, H = p.rect.width, p.rect.height
        np_ = out.new_page(width=W + 2 * off, height=H + 2 * off)
        np_.show_pdf_page(fitz.Rect(off, off, off + W, off + H), src, p.number)
        np_.set_cropbox(fitz.Rect(off, off, off + W, off + H))
    return out


def with_form_field(path, key="PARCA_ADI", value="FORM ALANLI PLAKA", **kw) -> Path:
    s = spec(**kw)
    s["values"][key] = ""
    doc = make_doc([s])
    page = doc[0]
    cells, _ = _tb_cells(page.rect.width, page.rect.height)
    r = cells[key]
    w = fitz.Widget()
    w.field_name = key.lower()
    w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    w.rect = fitz.Rect(r[0] + 2, r[1] + 9, r[2] - 2, r[3] - 2)
    w.field_value = value
    w.text_fontsize = 9
    w.text_font = "Helv"
    w.border_width = 0
    page.add_widget(w)
    return save(doc, path)


def shared_xobject_doc(path, **kw) -> Path:
    """İki sayfa aynı form XObject'i (aynı çizim) gösterir."""
    base = make_doc([spec(**kw)])
    out = fitz.open()
    for i in range(2):
        p = out.new_page(width=base[0].rect.width, height=base[0].rect.height)
        p.show_pdf_page(p.rect, base, 0)
    return save(out, path)


def encrypted(path) -> Path:
    doc = make_doc([spec()])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="gizli", owner_pw="sahip")
    doc.close()
    return path


def corrupt(path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog >>\nbozuk icerik\n")
    return path


def cover_page_pdf() -> fitz.Document:
    doc = fitz.open()
    p = doc.new_page(width=A4L[0], height=A4L[1])
    _font(p)
    p.insert_text((60, 100), "PAKET KAPAĞI / İÇİNDEKİLER", fontname="nsb", fontsize=20)
    p.insert_text((60, 140), "Bu dosya ekli teknik resimleri içerir.", fontname="nsr", fontsize=11)
    return doc


def portfolio(path, members: dict[str, bytes]) -> Path:
    doc = cover_page_pdf()
    for name, data in members.items():
        doc.embfile_add(name, data, filename=name)
    return save(doc, path)


def pdf_bytes(**kw) -> bytes:
    doc = make_doc([spec(**kw)])
    b = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return b


def zip_package(path, members: dict[str, bytes]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


def zip_bytes(members: dict[str, bytes]) -> bytes:
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return bio.getvalue()


def cells_for(page_size=A3):
    return _tb_cells(*page_size)[0]

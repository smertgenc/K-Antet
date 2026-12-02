"""K-Antet kurulum programını üretir: K-Antet_Kurulum/K-Antet_Setup.exe (Inno Setup 6).

Kurulum bütün kullanıcılara, Program Files'a yapılır; yönetici izni ister. Klasör biçimindeki uygulama
(dist/K-Antet/), TA100/TA200 referans PDF'leri (EXE ile aynı klasörde olunca kendiliğinden bağlanır),
Kod_Donusum_Sablonu.xlsx ve Kullanim_Kilavuzu.pdf (KULLANIM_KILAVUZU.md'den) kurulur.

Önce: build.ps1 (dist/K-Antet/K-Antet.exe). Kullanım: .venv\\Scripts\\python.exe tools\\kurulum_hazirla.py
"""
from __future__ import annotations

import hashlib
import html
import io
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "K-Antet_Kurulum"
EXTRA = ROOT / "dist" / "kurulum_ek"
ISCC_CANDIDATES = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                   Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"), Path(r"C:\Program Files\Inno Setup 6\ISCC.exe")]


def _inline(t: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", t)


def md_to_html(md: str) -> str:
    """Kılavuzda kullanılan sade Markdown'u HTML'e çevirir (başlık, liste, kalın, kod)."""
    out, para, item, in_code, code = [], [], None, False, []

    def flush():
        nonlocal para, item
        if item is not None:
            indent, marker, text = item
            out.append(f"<p class='li' style='margin-left:{1.2 + indent * 1.2:.1f}em'>{marker} {_inline(text)}</p>")
            item = None
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para = []

    for line in md.splitlines():
        if line.strip().startswith("```"):
            if in_code:
                out.append("<pre>" + html.escape("\n".join(code)) + "</pre>")
                code, in_code = [], False
            else:
                flush()
                in_code = True
            continue
        if in_code:
            code.append(line)
            continue
        if not line.strip():
            flush()
            continue
        m_h = re.match(r"^(#{1,3}) (.*)", line)
        m_ul = re.match(r"^( *)- (.*)", line)
        m_ol = re.match(r"^( *)(\d+)\. (.*)", line)
        if m_h:
            flush()
            n = len(m_h.group(1))
            out.append(f"<h{n}>{_inline(m_h.group(2))}</h{n}>")
        elif m_ul:
            flush()
            item = [len(m_ul.group(1)) // 2, "•", m_ul.group(2)]
        elif m_ol:
            flush()
            item = [len(m_ol.group(1)) // 2, m_ol.group(2) + ".", m_ol.group(3)]
        elif item is not None and line.startswith(" "):
            item[2] += " " + line.strip()
        else:
            if item is not None:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)


def guide_pdf(md_path: Path, out_pdf: Path) -> None:
    import pymupdf as fitz
    arch = fitz.Archive()
    arch.add(fitz.Font("notos").buffer, "nr.ttf")
    arch.add(fitz.Font("notosbo").buffer, "nb.ttf")
    css = """
    @font-face {font-family: N; src: url(nr.ttf);}
    @font-face {font-family: N; src: url(nb.ttf); font-weight: bold;}
    body {font-family: N; font-size: 9.5pt; line-height: 1.35;}
    h1 {font-size: 18pt; color: #142548; margin-bottom: 6pt;}
    h2 {font-size: 12.5pt; color: #1D4ED8; margin-top: 12pt; margin-bottom: 3pt;}
    p {margin-top: 2pt; margin-bottom: 3pt;}
    p.li {margin-top: 1pt; margin-bottom: 1pt;}
    code {background-color: #EEF2F7;}
    pre {font-family: N; background-color: #EEF2F7; padding: 4pt;}
    """
    story = fitz.Story(html=f"<body>{md_to_html(md_path.read_text(encoding='utf-8'))}</body>", user_css=css, archive=arch)
    page = fitz.paper_rect("a4")
    where = page + (50, 50, -50, -50)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = True
    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    doc = fitz.open("pdf", buf.getvalue())
    fb = fitz.Font("notos").buffer
    for i, p in enumerate(doc, start=1):
        p.insert_font(fontname="nr", fontbuffer=fb)
        p.insert_text((page.width - 110, page.height - 22), f"K-Antet · Sayfa {i}/{doc.page_count}", fontname="nr", fontsize=7)
    doc.save(out_pdf, garbage=3, deflate=True)
    doc.close()


def main() -> int:
    from antet import APP_VERSION
    app_exe = ROOT / "dist" / "K-Antet" / "K-Antet.exe"
    if not app_exe.exists():
        print("dist\\K-Antet\\K-Antet.exe yok; önce build.ps1 ile derleyin.")
        return 1
    iscc = next((p for p in ISCC_CANDIDATES if p.is_file()), None)
    if iscc is None:
        print("Inno Setup 6 (ISCC.exe) bulunamadı.")
        return 1
    refs = sorted(ROOT.glob("TA100*.pdf")) + sorted(ROOT.glob("TA200*.pdf"))
    if refs and len(refs) != 2:                       # kurum talimat PDF'leri isteğe bağlı (depoda yok)
        print(f"Referans PDF'ler eksik (beklenen 2, bulunan {len(refs)}).")
        return 1
    # kurulacak ek dosyalar
    if EXTRA.exists():
        shutil.rmtree(EXTRA)
    EXTRA.mkdir(parents=True)
    for r in refs:
        shutil.copy2(r, EXTRA / r.name)
    from antet import kodexcel
    kodexcel.write_template(EXTRA / "Kod_Donusum_Sablonu.xlsx")
    guide_pdf(ROOT / "KULLANIM_KILAVUZU.md", EXTRA / "Kullanim_Kilavuzu.pdf")
    # Inno Setup betiği BOM'lu UTF-8 olmalı (Türkçe karakterler)
    iss_src = ROOT / "kurulum" / "K-Antet.iss"
    iss = ROOT / "kurulum" / "K-Antet_build.iss"                # göreli yollar kurulum/ klasörüne göredir
    iss.write_bytes(iss_src.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig"))
    target = ROOT / "dist" / "K-Antet_Setup.exe"
    if target.exists():
        target.unlink()
    r = subprocess.run([str(iscc), f"/DAppVersion={APP_VERSION}", "/Q", str(iss)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    iss.unlink(missing_ok=True)
    if r.returncode != 0 or not target.exists():
        print("ISCC başarısız:", r.returncode)
        print((r.stdout + r.stderr)[-3000:])
        return 1
    # teslim klasörü: kurulum programı + açıklama + özet
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    os.replace(target, OUT / "K-Antet_Setup.exe")
    (OUT / "BENIOKU.txt").write_bytes((ROOT / "kurulum" / "BENIOKU.txt").read_text(encoding="utf-8")
                                      .replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig"))
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(OUT.iterdir())]
    (OUT / "SHA256SUMS.txt").write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    shutil.rmtree(EXTRA, ignore_errors=True)
    for p in sorted(OUT.iterdir()):
        print(f"  {p.stat().st_size / 1e6:9.2f} MB  {p.name}")
    print(f"Hazır: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

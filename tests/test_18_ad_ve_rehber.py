"""Kullanıcı isteği (2026-11-24): uygulama adı K-Antet; kullanım rehberi ve kılavuz yenilendi."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_app_and_build_name_is_k_antet():
    import antet
    assert antet.APP_NAME == "K-Antet"
    spec = (ROOT / "K-Antet.spec").read_text(encoding="utf-8")
    assert 'name="K-Antet"' in spec
    b = (ROOT / "build.ps1").read_text(encoding="utf-8")
    assert "K-Antet.spec" in b and "dist\\K-Antet\\K-Antet.exe" in b and "Antet_Kontrol" not in b   # klasör biçimi
    assert 'prog="K-Antet"' in (ROOT / "antet" / "__main__.py").read_text(encoding="utf-8")


def test_window_name_and_renewed_help_page():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from antet import gui
    w = gui.MainWindow()
    assert w.windowTitle().startswith("K-Antet") and w.brand1.text() == "K-Antet"
    titles = " ".join(t for _n, t, _x in gui.HELP_STEPS)
    text = " ".join(x for _n, _t, x in gui.HELP_STEPS)
    assert "Kod dönüşümü" in titles and "Taşma" in titles
    assert "Değişikliği onayla" in text and "Enter" in text and "Taslağa ekle" not in text
    assert "Antet Kontrol" not in titles + text
    w.close()


def test_user_guide_document_renewed():
    k = (ROOT / "KULLANIM_KILAVUZU.md").read_text(encoding="utf-8")
    assert k.startswith("# K-Antet")
    assert "Antet Kontrol" not in k and "Antet_Kontrol" not in k
    for s in ("Değişikliği onayla", "Kod dönüşümü", "Taşma katmanı", "Kurulum", "K-Antet.exe", "Raporlar"):
        assert s in k, s


def test_icon_title_block_corner_with_check():
    """Kullanıcı kararı (2026-11-29, Faz 3): logo A · Antet köşesi — mürekkep mavisi karo, paftanın sağ alt köşesi (iki
    çerçeve kenarı), köşede beyaz antet bloğu ve bloğun içinde yeşil onay. EXE, kurulum ve pencere aynı simgeyi kullanır;
    SVG ana dosyası ve tek renkli sürüm de üretilir."""
    from PIL import Image
    assets = ROOT / "antet" / "assets"
    ico = assets / "K-Antet.ico"
    assert ico.is_file()
    with Image.open(ico) as im:
        sizes = set(im.info.get("sizes", []))
    assert {(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 256)} <= sizes
    with Image.open(ico) as im:
        im.size = (256, 256)
        px = im.convert("RGB").load()

    def blue(c):
        return c[2] > 110 and c[2] > c[0] + 50

    def white(c):
        return min(c) > 235

    def green(c):
        return c[1] > 120 and c[1] > c[0] + 40 and c[1] > c[2] + 20

    assert blue(px[30, 30])                                               # karo
    assert white(px[70, 210]) and white(px[210, 70])                      # çerçevenin alt ve sağ kenarı
    assert blue(px[70, 120])                                              # paftanın içi boş (antet yalnız köşede)
    block = [px[x, y] for x in range(96, 206) for y in range(132, 206)]
    assert sum(white(c) for c in block) > 0.55 * len(block)              # antet bloğu dolu beyaz
    assert sum(green(c) for c in block) > 150                             # içinde onay işareti
    svg = (assets / "K-Antet.svg").read_text(encoding="utf-8")
    assert svg.lstrip().startswith("<svg") and "#1E3F8F" in svg
    assert (assets / "K-Antet_tek_renk.svg").is_file()
    assert "icon=" in (ROOT / "K-Antet.spec").read_text(encoding="utf-8") and "K-Antet.ico" in (ROOT / "K-Antet.spec").read_text(encoding="utf-8")

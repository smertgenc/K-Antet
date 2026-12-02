"""K-Antet simgesini üretir (logo A · Antet köşesi): antet/assets/K-Antet.ico (16–256 px, her boyut ayrı çizilir),
K-Antet.png (256 px), K-Antet.svg (ana dosya), K-Antet_tek_renk.svg/.png ve boy boy PNG (assets/logo/).

Çizim antet/ui_theme.draw_logo ile yapılır (uygulama içi logo ile aynı).
Kullanım: .venv\\Scripts\\python.exe tools\\simge_uret.py
"""
import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def render(size: int, mono: bool = False) -> Image.Image:
    from antet.ui_theme import draw_logo
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    draw_logo(p, size, mono=mono)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


def main() -> int:
    QGuiApplication.instance() or QGuiApplication([])
    out = ROOT / "antet" / "assets"
    out.mkdir(parents=True, exist_ok=True)
    imgs = {s: render(s) for s in SIZES}
    imgs[256].save(out / "K-Antet.png")
    big = imgs[256]
    big.save(out / "K-Antet.ico", format="ICO", sizes=[(s, s) for s in SIZES],
             append_images=[imgs[s] for s in SIZES if s != 256])
    from antet.ui_theme import logo_svg
    (out / "K-Antet.svg").write_text(logo_svg(), encoding="utf-8")
    (out / "K-Antet_tek_renk.svg").write_text(logo_svg(mono=True), encoding="utf-8")
    render(256, mono=True).save(out / "K-Antet_tek_renk.png")
    sub = out / "logo"
    sub.mkdir(exist_ok=True)
    for s in SIZES:
        imgs[s].save(sub / f"K-Antet_{s}.png")
    print(f"Yazıldı: {out / 'K-Antet.ico'} ({', '.join(str(s) for s in SIZES)} px), SVG, tek renk, PNG'ler")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Faz 4 · Görev 11: ekran görüntüsü regresyonu — her sayfa 1366×728 %100 ve 1920×1080 %125.

Referanslar `artifacts/ui/referans/` altındadır (depoya girer). Tolerans: ortalama mutlak fark ≤ 2,0 / 255 ve değişen
piksel oranı ≤ %1,5 (bir kanalda > 8 fark). Bilinçli bir tasarım değişikliğinden sonra referansları yenilemek için:
`$env:K_ANTET_REF_GUNCELLE="1"; .\\.venv\\Scripts\\python.exe -m pytest tests\\ui\\test_ekran_regresyon.py`
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "artifacts" / "ui" / "referans"
PAGES = ("dash", "inspect", "fix", "reports", "conv", "refs", "rules", "help")
CASES = [("1366x728", 1.0), ("1920x1080", 1.25)]
MEAN_MAX, CHANGED_MAX, CH_TOL = 2.0, 0.015, 8


def _diff(a_path: Path, b_path: Path):
    """(ortalama mutlak fark /255, değişen piksel oranı); boyut farklıysa (inf, 1)."""
    import numpy as np
    from PySide6.QtGui import QImage

    def arr(p):
        im = QImage(str(p)).convertToFormat(QImage.Format_RGB888)
        w, h, bpl = im.width(), im.height(), im.bytesPerLine()
        a = np.frombuffer(im.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)[:, : w * 3]
        return a.reshape(h, w, 3).astype(np.int16)
    a, b = arr(a_path), arr(b_path)
    if a.shape != b.shape:
        return float("inf"), 1.0
    d = np.abs(a - b)
    return float(d.mean()), float((d.max(axis=2) > CH_TOL).mean())


@pytest.mark.parametrize("size,scale", CASES)
def test_pages_match_reference(size, scale, tmp_path):
    env = dict(os.environ, K_ANTET_ANIMASYON="0")
    p = subprocess.run([sys.executable, "-W", "ignore", "-m", "tests.ui.layout_check", "--size", size,
                        "--scale", f"{scale:g}", "--out", str(tmp_path), "--tag", "yeni"],
                       cwd=ROOT, env=env, capture_output=True, timeout=1200)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-1500:]
    sc = f"{scale:g}".replace(".", ",")
    update = os.environ.get("K_ANTET_REF_GUNCELLE") == "1"
    bad = []
    for page in PAGES:
        new = tmp_path / f"yeni_{page}_{size}_{sc}.png"
        ref = REF / f"{page}_{size}_{sc}.png"
        assert new.exists(), new.name
        if update or not ref.exists():
            if not update:
                bad.append(f"{ref.name}: referans yok (K_ANTET_REF_GUNCELLE=1 ile oluşturun)")
                continue
            REF.mkdir(parents=True, exist_ok=True)
            ref.write_bytes(new.read_bytes())
            continue
        mean, changed = _diff(new, ref)
        if mean > MEAN_MAX or changed > CHANGED_MAX:
            keep = ROOT / "artifacts" / "ui" / f"fark_{page}_{size}_{sc}.png"
            keep.write_bytes(new.read_bytes())
            bad.append(f"{page}: ortalama fark {mean:.2f}, değişen piksel %{changed * 100:.2f} (yeni görüntü {keep.name})")
    assert not bad, "\n".join(bad)

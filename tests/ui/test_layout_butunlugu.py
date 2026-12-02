"""Yerleşim bütünlüğü kabul kapısı (staj ekranı hataları G1–G2).

Her ölçek ayrı süreçte çalışır (Qt ölçeği başlamadan ayarlanır). Koşullar: 1366×728 (1,0 ve 1,25) ve 1920×1080
(1,0 / 1,25 / 1,5); "boyut" ekranın fiziksel kullanılabilir alanıdır, pencere onu kaplar. Ekran görüntüleri
`artifacts/ui/<sayfa>_<genişlik>x<yükseklik>_<ölçek>.png` olarak yazılır. Denetimlerin ayrıntısı:
`tests/ui/layout_check.py`. Ekransız (offscreen) Qt ile Windows ARM64 VM'de çalışır.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "ui"
CONDITIONS = [(1.0, "1366x728,1920x1080"), (1.25, "1366x728,1920x1080"), (1.5, "1920x1080")]


@pytest.fixture(scope="module", params=CONDITIONS, ids=lambda c: f"olcek{c[0]:g}")
def result(request):
    scale, sizes = request.param
    env = dict(os.environ)
    env.pop("QT_QPA_PLATFORM", None)
    p = subprocess.run([sys.executable, "-W", "ignore", "-m", "tests.ui.layout_check", "--scale", f"{scale:g}",
                        "--size", sizes, "--out", str(OUT)], cwd=ROOT, capture_output=True, env=env, timeout=1800)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-3000:]
    return json.loads(p.stdout.decode("utf-8"))


def test_fonts_resolve_to_requested_family(result):
    for fam, info in result["fonts"].items():
        assert info["var"] and info["cozulen"] == fam, (fam, info)


def test_window_fits_available_screen(result):
    bad = [f"{r['size']}: {x}" for r in result["runs"] for x in r["window_bad"]]
    assert not bad, "\n".join(bad)


HSCROLL = "sayfa yatay taşıyor"


def test_no_clipped_squeezed_or_overlapping_widgets(result):
    bad = [f"{r['size']} {page}: {x}" for r in result["runs"] for page, xs in r["pages"].items() for x in xs
           if not x.startswith(HSCROLL)]
    assert not bad, f"{len(bad)} ihlal:\n" + "\n".join(bad[:60])


def test_pages_fit_without_horizontal_scroll(result):
    # 1.0.1'de %125 ölçekte (1093 px) bilinen sınırdı; Faz 4 kabuk ve inceleme düzeniyle kapandı (artık her koşulda zorunlu)
    bad = [f"{r['size']} {page}: {x}" for r in result["runs"] for page, xs in r["pages"].items() for x in xs
           if x.startswith(HSCROLL)]
    assert not bad, "\n".join(bad)

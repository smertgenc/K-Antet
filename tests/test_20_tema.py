"""Faz 4 · Görev 1: tema temeli — token'lar (açık/koyu), gömülü yazı tipleri, token'lardan QSS, kontrast."""
import re

import pytest
from PySide6.QtGui import QFontInfo
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def theme():
    QApplication.instance() or QApplication([])
    from antet import ui_theme
    ui_theme.load_fonts()
    yield ui_theme
    ui_theme.set_theme("acik")


def _lum(h: str) -> float:
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_fonts_resolve(theme):
    assert theme.load_fonts() == ("FiraGO", "Fira Mono")
    assert QFontInfo(theme.font_pt(10)).family() == "FiraGO"
    assert QFontInfo(theme.font_pt(10, mono=True)).family() == "Fira Mono"
    assert QFontInfo(theme.font(13)).family() == "FiraGO"                 # eski çağrılar da gömülü yazıya geçer


def test_text_contrast_all_tokens(theme):
    bad = []
    for name, t in theme.TOKENS.items():
        pairs = [(t[k], t["sheet"], k + "/sheet") for k in ("ink", "ink2", "ink3")]
        pairs += [(t[k], t["board"], k + "/board") for k in ("ink", "ink2")]
        pairs += [(t["ink3"], t["rail"], "ink3/rail"), ("#FFFFFF", t["primary"], "beyaz/primary"),
                  (t["select_text"], t["select"], "select_text/select")]
        pairs += [(fg, bg, f"{k}") for k, (fg, bg) in theme.SEV_TOKENS[name].items()]
        bad += [f"{name} {lbl}: {_ratio(a, b):.2f}" for a, b, lbl in pairs if _ratio(a, b) < 4.5]
    assert not bad, bad


def test_qss_has_no_pixel_fonts_or_system_families(theme):
    q = theme.build_qss()
    sizes = re.findall(r"font-size:\s*([0-9.]+)(\w+)", q)
    assert sizes and all(unit == "pt" for _v, unit in sizes), [s for s in sizes if s[1] != "pt"]
    assert "Segoe UI" not in q and "Georgia" not in q


def test_set_theme_switches_tokens(theme):
    theme.set_theme("koyu")
    assert theme.current_theme() == "koyu" and theme.T["sheet"] == "#132F4D"
    assert theme.T["board"] in theme.build_qss()
    theme.set_theme("acik")
    assert theme.T["sheet"] == "#FFFFFF" and theme.PAPER_SEV["KRİTİK"] == "#B8322A"

"""Görünüş başlıkları ve ölçek kanıtı (başlık + ölçü/çizgi oranı)."""
from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field
from typing import Optional

from .pageanalysis import PageAnalysis, r_contains_pt, r_union
from .textnorm import fold

SCALE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*:\s*(\d+(?:[.,]\d+)?)")
MAIN_KW = ("GORUNUS", "VIEW", "GORUNUM")
LOCAL_KW = ("DETAY", "DETAIL", "KESIT", "SECTION", "ACINIM", "ACILIM", "IZOMETRIK", "ISOMETRIC", "PERSPEKTIF", "FLAT")


def parse_scale(s: str) -> Optional[float]:
    m = SCALE_RE.search(s or "")
    if not m:
        return None
    a, b = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
    if a <= 0 or b <= 0:
        return None
    return a / b


@dataclass
class Caption:
    text: str
    rect: tuple
    scale: Optional[float]
    kind: str  # main | local
    dims: list = field(default_factory=list)  # (değer mm, çizgi uzunluğu pt, oran)


@dataclass
class ScaleEvidence:
    captions: list
    main: Optional[Caption]
    main_ratio: Optional[float]
    main_ratio_n: int
    free_ratio: Optional[float]
    free_ratio_n: int


def _ratio_consensus(vals: list[float]) -> tuple[Optional[float], int]:
    if not vals:
        return None, 0
    med = statistics.median(vals)
    close = [v for v in vals if abs(v - med) / med < 0.03]
    return (statistics.median(close), len(close)) if close else (None, 0)


def analyze_scale(pa: PageAnalysis, exclude: list) -> ScaleEvidence:
    captions: list[Caption] = []
    for _lid, words in pa.text_lines().items():
        if any(any(r_contains_pt(ex, w.cx, w.cy) for ex in exclude if ex) for w in words):
            continue
        text = " ".join(w.text for w in words)
        f = fold(text)
        if not (any(k in f for k in MAIN_KW) or any(k in f for k in LOCAL_KW)):
            continue
        rect = None
        for w in words:
            rect = r_union(rect, w.rect)
        kind = "local" if any(k in f for k in LOCAL_KW) else "main"
        captions.append(Caption(text, rect, parse_scale(text), kind))
    # ölçü yazıları ve altlarındaki yatay ölçü çizgileri
    dims = []
    hsegs = [s for s in pa.segments if s.horizontal and s.source == "vector"]
    for w in pa.words:
        if not re.fullmatch(r"\d+(?:[.,]\d+)?", w.text):
            continue
        if any(ex and r_contains_pt(ex, w.cx, w.cy) for ex in exclude):
            continue
        val = float(w.text.replace(",", "."))
        if val <= 0:
            continue
        best = None
        for s in hsegs:
            if 0 <= s.y0 - w.rect[3] <= 6 and s.x0 - 1 <= w.cx <= s.x1 + 1:
                ln = s.x1 - s.x0
                if ln > (w.rect[2] - w.rect[0]) * 1.2 and abs((s.x0 + s.x1) / 2 - w.cx) < ln * 0.25:
                    if best is None or s.y0 < best.y0:
                        best = s
        if best is not None:
            length_mm = (best.x1 - best.x0) * 25.4 / 72
            dims.append((val, best.x1 - best.x0, length_mm / val, w))
    free = []
    for val, ln, ratio, w in dims:
        if captions:
            cap = min(captions, key=lambda c: math.hypot((c.rect[0] + c.rect[2]) / 2 - w.cx, (c.rect[1] + c.rect[3]) / 2 - w.cy))
            cap.dims.append((val, ln, ratio))
        else:
            free.append(ratio)
    mains = [c for c in captions if c.kind == "main"]
    main = None
    if mains:
        main = max(mains, key=lambda c: (len(c.dims), c.scale is not None))
    mr, mn = _ratio_consensus([d[2] for d in main.dims]) if main else (None, 0)
    fr, fn = _ratio_consensus(free)
    return ScaleEvidence(captions, main, mr, mn, fr, fn)


def scale_label(v: Optional[float]) -> str:
    if v is None:
        return "?"
    if v >= 1:
        return f"{v:g}:1"
    return f"1:{1 / v:g}"

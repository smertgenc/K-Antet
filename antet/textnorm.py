"""Etiket bulma için dil/karakter normalizasyonu.

Normalizasyon yalnız etiket eşleştirmeye yardım eder; ham değerler ayrıca saklanır.
"""
from __future__ import annotations

import re
import unicodedata

_TR_MAP = str.maketrans({
    "İ": "I", "I": "I", "ı": "I", "i": "I",
    "Ş": "S", "ş": "S", "Ğ": "G", "ğ": "G",
    "Ü": "U", "ü": "U", "Ö": "O", "ö": "O", "Ç": "C", "ç": "C",
})


def fold(s: str) -> str:
    """Büyük harf, aksansız, tek boşluklu karşılaştırma anahtarı."""
    s = s.translate(_TR_MAP)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.upper()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def fold_compact(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", fold(s))


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def similarity(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()

"""Yerel Tesseract OCR sarmalayıcısı (harici servis yok)."""
from __future__ import annotations

import csv
import io
import os
import subprocess
import tempfile
from dataclasses import dataclass

from . import config


@dataclass
class OcrWord:
    text: str
    conf: float
    x0: float
    y0: float
    x1: float
    y1: float
    line_key: tuple


def available() -> bool:
    return config.tesseract_cmd() is not None


def _run(png_bytes: bytes, psm: int, lang: str, extra: list[str]) -> str:
    cmd = config.tesseract_cmd()
    if not cmd:
        raise RuntimeError("Tesseract bulunamadı")
    env = dict(os.environ)
    td = config.tessdata_dir()
    if td:
        env["TESSDATA_PREFIX"] = td
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.png")
        with open(src, "wb") as f:
            f.write(png_bytes)
        args = [cmd, src, "stdout", "-l", lang, "--psm", str(psm)] + extra
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        out = subprocess.run(args, capture_output=True, env=env, timeout=120, creationflags=flags)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.decode("utf-8", "replace")[:300])
        return out.stdout.decode("utf-8", "replace")


def ocr_words(png_bytes: bytes, psm: int = 11, lang: str = "tur+eng", extra: list | None = None) -> list[OcrWord]:
    """TSV çıktısından kelime kutuları (piksel koordinatı)."""
    txt = _run(png_bytes, psm, lang, list(extra or []) + ["tsv"])
    words: list[OcrWord] = []
    reader = csv.reader(io.StringIO(txt), delimiter="\t", quoting=csv.QUOTE_NONE)
    header = next(reader, None)
    if not header:
        return words
    for row in reader:
        if len(row) < 12 or row[0] != "5":
            continue
        t = row[11].strip()
        if not t:
            continue
        try:
            left, top, w, h = (int(row[6]), int(row[7]), int(row[8]), int(row[9]))
            conf = float(row[10])
        except ValueError:
            continue
        words.append(OcrWord(t, conf, left, top, left + w, top + h,
                             (int(row[1]), int(row[2]), int(row[3]), int(row[4]))))
    return words


def ocr_text(png_bytes: bytes, psm: int = 6, lang: str = "tur+eng") -> str:
    return _run(png_bytes, psm, lang, [])

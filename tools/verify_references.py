"""Proje kökündeki referans PDF'lerin kimlik alanlarını doğrular.

Yalnız kimlik alanlarını yazdırır (doküman no, revizyon, tarih, sayfa, SHA-256);
talimat metni yazdırılmaz.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from antet.references import identify  # noqa: E402


def main(argv):
    paths = [Path(a) for a in argv[1:]] or sorted(p for p in ROOT.glob("*.pdf") if p.name.upper().startswith("TA"))
    for p in paths:
        info = identify(p)
        d = info.to_dict()
        d["path"] = p.name
        print(json.dumps({k: d[k] for k in ("path", "doc_no", "revision", "date", "page_count", "method",
                                             "filename_doc_no", "filename_revision", "consistent_with_filename",
                                             "sha256")}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)

"""Yerel referans talimat PDF'lerinin bağlanması ve revizyon/özet karşılaştırması."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config
from .catalog import Catalog
from .references import identify, sha256_file


@dataclass
class BoundRef:
    doc_no: str
    path: str
    revision: Optional[str]
    date: Optional[str]
    pages: int
    sha256: str
    status: str          # açıklama
    matches_catalog: bool


class RefStore:
    def __init__(self, catalog: Catalog, store_path: Path | None = None):
        self.cat = catalog
        self.path = store_path or (config.user_data_dir() / "referanslar.json")
        self.refs: dict[str, BoundRef] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                for k, v in data.items():
                    if Path(v["path"]).is_file():
                        self.refs[k] = BoundRef(**v)
            except Exception:  # noqa: BLE001
                self.refs = {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: v.__dict__ for k, v in self.refs.items()}, ensure_ascii=False, indent=1),
                             encoding="utf-8")

    def evaluate(self, path: str) -> BoundRef:
        info = identify(path)
        cat_ref = self.cat.references().get(info.doc_no or "", {})
        if not info.doc_no or not cat_ref:
            status = "Katalogda tanımlı bir referans değil"
            ok = False
        elif info.sha256 == cat_ref.get("sha256"):
            status = f"Katalogla aynı dosya (Rev.{cat_ref.get('revision')}) — kurallar bu revizyonla doğrulandı"
            ok = True
        elif info.revision and str(info.revision) != str(cat_ref.get("revision")):
            status = (f"YENİ REVİZYON: dosya Rev.{info.revision}, katalog Rev.{cat_ref.get('revision')} ile doğrulandı. "
                      "Mevcut kurallar yeni revizyonla doğrulanmış sayılmaz.")
            ok = False
        else:
            status = (f"Dosya özeti katalogdakinden farklı (aynı Rev.{info.revision}); içerik değişmiş olabilir — "
                      "kurallar bu dosyayla doğrulanmadı")
            ok = False
        return BoundRef(info.doc_no or "?", str(path), info.revision, info.date, info.page_count, info.sha256, status, ok)

    def bind(self, path: str) -> BoundRef:
        ref = self.evaluate(path)
        if ref.doc_no in self.cat.references():
            self.refs[ref.doc_no] = ref
            self.save()
        return ref

    def autodiscover(self, extra_dirs=()) -> list[BoundRef]:
        """Uygulama/proje klasöründe katalogla birebir aynı referansları bulur."""
        found = []
        dirs = [Path(sys.executable).parent, config.base_dir(), Path.cwd()] + [Path(d) for d in extra_dirs]
        want = {v.get("sha256"): k for k, v in self.cat.references().items()}
        for d in dirs:
            if not d.is_dir():
                continue
            for p in d.glob("*.pdf"):
                if not p.name.upper().startswith("TA"):
                    continue
                try:
                    h = sha256_file(p)
                except OSError:
                    continue
                if h in want and want[h] not in self.refs:
                    found.append(self.bind(str(p)))
        return found

    def hashes(self) -> set[str]:
        hs = {r.sha256 for r in self.refs.values()}
        hs |= {v.get("sha256") for v in self.cat.references().values() if v.get("sha256")}
        return hs

    def path_for(self, doc_no: str) -> Optional[str]:
        r = self.refs.get(doc_no)
        return r.path if r else None

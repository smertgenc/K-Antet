"""Sürümlü kural kataloğu ve 38 kriterlik kapsam matrisi."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import config
from .textnorm import fold


class Catalog:
    def __init__(self, data: dict, extract: dict | None):
        self.data = data
        self.extract = extract or {}
        self.version = data.get("catalog_version", "?")
        self.rules = {r["id"]: r for r in data.get("rules", [])}
        self.settings = data.get("settings", {})
        self.overrides = dict(data.get("severity_overrides", {}))

    def get(self, key, default=None):
        return self.data.get(key, default)

    def rule(self, rid: str) -> dict:
        return self.rules.get(rid, {"id": rid, "title": rid, "basis": "", "severity": None})

    def severity(self, rid: str):
        if rid in self.overrides:
            return self.overrides[rid]
        return self.rule(rid).get("severity")

    def basis(self, rid: str) -> str:
        return self.rule(rid).get("basis", "")

    def references(self) -> dict:
        return self.data.get("references", {})

    def reference_label(self) -> str:
        refs = self.references()
        return "; ".join(f"{k} Rev.{v.get('revision')} ({v.get('date')})" for k, v in refs.items())

    def coating_codes(self) -> dict:
        codes = {k: v for k, v in self.data.get("coating_known", {}).items()}
        for k, v in (self.extract.get("coating_codes") or {}).items():
            codes.setdefault(k, f"TA200")
        return codes

    def material_grades(self) -> list[str]:
        g = list(self.data.get("material_grades_known", []))
        for x in self.extract.get("material_grades", []) or []:
            if x not in g:
                g.append(x)
        return g

    def criteria_text(self, n: int) -> str:
        """Kriter metni; görüntülemede firma kısaltması genel ifadeyle değiştirilir."""
        t = (self.extract.get("criteria_text") or {}).get(str(n), "")
        for a, b in (self.data.get("display_redactions") or {}).items():
            t = t.replace(a, b)
        return t

    def coverage_matrix(self) -> list[dict]:
        """Her kriter için denetim türü ve dayanak."""
        groups = self.data.get("criteria_groups", [])
        classes = self.data.get("criteria_keyword_classes", [])
        rows = []
        for n in range(1, 39):
            text = self.criteria_text(n)
            row = {"no": n, "text": text, "basis": f"TA100 madde {n}",
                   "check": None, "rules": [], "external": "", "note": "", "source": ""}
            for g in groups:
                a, b = g["range"]
                if a <= n <= b:
                    row.update(check=g["check"], rules=list(g.get("rules", [])), external=g.get("external", ""),
                               note=g.get("note", ""), topic=g.get("topic", ""), source=g.get("source", ""))
            rules_hit = [r["id"] for r in self.data.get("rules", []) if n in r.get("criteria", [])]
            for rid in rules_hit:
                if rid not in row["rules"]:
                    row["rules"].append(rid)
            ft = fold(text)
            kw_class = None
            for c in classes:
                if any(k in ft for k in c["keywords"]):
                    kw_class = c
                    break
            if row["check"] is None:
                if kw_class:
                    row["check"] = kw_class["check"]
                    row["external"] = kw_class.get("external", "")
                else:
                    row["check"] = "İnsan doğrulaması gerekir"
                row["source"] = "yerel anahtar kelime sınıflaması — doğrulanmalı"
            elif kw_class and kw_class["check"] == "Harici kaynak gerekir" and row["check"] != "Harici kaynak gerekir":
                row["note"] = (row["note"] + "; " if row["note"] else "") + "Metinde harici kayıt ifadesi var"
            if not row["rules"] and row["check"] == "PDF'den denetlenir":
                row["check"] = "İnsan doğrulaması gerekir"
                row["note"] = (row["note"] + "; " if row["note"] else "") + "Otomatik kural tanımlı değil"
            rows.append(row)
        return rows


@lru_cache(maxsize=1)
def load_catalog(path: str | None = None) -> Catalog:
    p = Path(path) if path else config.CATALOG_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    ext_path = p.parent / "reference_extract.json"
    extract = json.loads(ext_path.read_text(encoding="utf-8")) if ext_path.exists() else None
    return Catalog(data, extract)
